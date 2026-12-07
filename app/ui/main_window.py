"""Ana pencere: yan menü, ay seçici, mail çekme, tema ve güncelleme."""

import webbrowser
from datetime import date

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListWidget, QMainWindow, QPushButton,
                               QStackedWidget, QStatusBar, QVBoxLayout, QWidget)

from app import APP_NAME, VERSION, updater
from app.data.db import Database
from app.data.money import month_label
from app.mail import imap_client
from app.mail.sync import import_mails
from app.paths import backup_dir, export_dir
from app.secrets_store import Secrets
from app.share import excel_export
from app.theme import gallery
from app.theme.themes import CUSTOM, build_qss, palette

from .pages import DashboardPage, DebtsPage, PeoplePage, RecordsPage, SettingsPage, TagsPage
from .pages_kredi import CardsPage, LoansPage
from . import widgets
from .widgets import error, info


class MailWorker(QThread):
    """Ağ işi arka planda; veritabanına yazma ana iş parçacığında yapılır (SQLite kuralı)."""
    done = Signal(list)
    failed = Signal(str)

    def __init__(self, address, password, since, known):
        super().__init__()
        self.args = (address, password, since, known)

    def run(self):
        try:
            self.done.emit(imap_client.fetch_bank_mails(*self.args))
        except imap_client.MailError as e:
            self.failed.emit(str(e))
        except Exception as e:
            self.failed.emit(f"Beklenmeyen hata: {e}")


class UpdateWorker(QThread):
    done = Signal(object)

    def __init__(self, repo):
        super().__init__()
        self.repo = repo

    def run(self):
        self.done.emit(updater.check_latest(self.repo))


class InstallWorker(QThread):
    done = Signal()
    failed = Signal(str)

    def __init__(self, url):
        super().__init__()
        self.url = url

    def run(self):
        try:
            updater.install(self.url)
            self.done.emit()
        except Exception as e:
            self.failed.emit(str(e))


class MainWindow(QMainWindow):
    MENU = ["Bu Ay", "Borçlar", "Kredi kartları", "Krediler", "Kişiler", "Kayıtlar", "Etiketler", "Ayarlar"]
    HEADER_H = 56

    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.secrets = Secrets()
        self.worker = None
        self.upd_worker = None
        self.inst_worker = None
        today = date.today()
        self.year, self.month = today.year, today.month
        self.setWindowTitle(f"{APP_NAME} {VERSION}")
        self.resize(1280, 820)

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QVBoxLayout()
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(0)
        # Başlık şeridi: soldaki marka ile sağdaki üst çubuk aynı yükseklikte ve aynı zeminde
        brand = QFrame()
        brand.setObjectName("brandBar")
        brand.setFixedHeight(self.HEADER_H)
        bl = QHBoxLayout(brand)
        bl.setContentsMargins(18, 0, 8, 0)
        name_lbl = QLabel(APP_NAME)
        name_lbl.setObjectName("brand")
        bl.addWidget(name_lbl)
        self.menu = QListWidget()
        self.menu.setObjectName("sidebar")
        self.menu.addItems(self.MENU)
        self.menu.setFixedWidth(190)
        side_w = QWidget()
        side_w.setLayout(side)
        side.addWidget(brand)
        side.addWidget(self.menu)
        root.addWidget(side_w)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        top_bar = QFrame()
        top_bar.setObjectName("topBar")
        top_bar.setFixedHeight(self.HEADER_H)
        top = QHBoxLayout(top_bar)
        top.setContentsMargins(22, 0, 22, 0)
        prev_b = QPushButton("◀")
        prev_b.setObjectName("flat")
        prev_b.clicked.connect(lambda: self._shift_month(-1))
        next_b = QPushButton("▶")
        next_b.setObjectName("flat")
        next_b.clicked.connect(lambda: self._shift_month(1))
        self.month_lbl = QLabel()
        self.month_lbl.setObjectName("sectionTitle")
        today_b = QPushButton("Bugün")
        today_b.clicked.connect(self._today)
        top.addWidget(prev_b)
        top.addWidget(self.month_lbl)
        top.addWidget(next_b)
        top.addWidget(today_b)
        top.addStretch()
        self.fetch_btn = QPushButton("↻ Mailleri çek")
        self.fetch_btn.setObjectName("primary")
        self.fetch_btn.clicked.connect(self.fetch_mails)
        xl = QPushButton("Excel'e aktar")
        xl.clicked.connect(self.export_excel)
        top.addWidget(xl)
        top.addWidget(self.fetch_btn)
        right.addWidget(top_bar)

        self.stack = QStackedWidget()
        widgets.bind_layout(db.get_json("tablo_duzeni", {}), lambda d: db.set_json("tablo_duzeni", d))
        name = lambda: self.db.get_setting("kullanici_adi") or "Ben"  # noqa: E731
        self.pages = [DashboardPage(db), DebtsPage(db), CardsPage(db), LoansPage(db), PeoplePage(db, name),
                      RecordsPage(db, name),
                      TagsPage(db), SettingsPage(db, self.secrets)]
        for p in self.pages:
            p.changed.connect(self.refresh_all)
            self.stack.addWidget(p)
        settings = self.pages[-1]
        settings.theme_changed.connect(self.apply_theme)
        settings.fetch_requested.connect(self.fetch_mails)
        settings.export_requested.connect(self.export_excel)
        settings.update_check_requested.connect(lambda: self.check_updates(silent=False))
        right.addWidget(self.stack)
        right_w = QWidget()
        right_w.setLayout(right)
        root.addWidget(right_w, 1)
        self.setCentralWidget(central)
        self.setStatusBar(QStatusBar())

        self.menu.currentRowChanged.connect(self._go)
        self.menu.setCurrentRow(0)
        self.apply_theme()
        self._update_month()

    # ---------- başlangıç işleri ----------
    def startup(self):
        try:
            p = excel_export.maybe_auto_export(self.db, export_dir())
            if p:
                self.statusBar().showMessage(f"Geçen ayın Excel'i kaydedildi: {p}", 8000)
        except Exception as e:
            self.statusBar().showMessage(f"Otomatik Excel aktarılamadı: {e}", 8000)
        if self.db.get_setting("acilista_cek", "1") == "1" and self.db.get_setting("gmail_adres"):
            self.fetch_mails(silent=True)
        self.check_updates(silent=True)

    # ---------- gezinme ----------
    def _go(self, row):
        self.stack.setCurrentIndex(row)
        self.pages[row].refresh()

    def _shift_month(self, n):
        m = self.month - 1 + n
        self.year += m // 12
        self.month = m % 12 + 1
        self._update_month()

    def _today(self):
        t = date.today()
        self.year, self.month = t.year, t.month
        self._update_month()

    def _update_month(self):
        self.month_lbl.setText(month_label(self.year, self.month))
        for p in self.pages:
            p.set_month(self.year, self.month)
        self.refresh_all()

    def refresh_all(self):
        cur = self.stack.currentWidget()
        if cur is not None:
            cur.refresh()

    # ---------- tema ----------
    def apply_theme(self):
        name = self.db.get_setting("tema", "Karanlık")
        try:
            gal = gallery.list_themes()
        except OSError:
            gal = {}
        p = palette(name, self.db.get_json("ozel_tema", {}) if name == CUSTOM else None, gal)
        self.setStyleSheet(build_qss(p))
        self.pages[0].set_bar_colors(p["text"], p["surface2"])

    # ---------- mail ----------
    def fetch_mails(self, silent: bool = False):
        if self.worker and self.worker.isRunning():
            return
        addr = self.db.get_setting("gmail_adres")
        pw = self.secrets.get(addr) if addr else None
        if not addr or not pw:
            if not silent:
                info(self, "Önce Ayarlar'dan Gmail adresini ve uygulama şifresini kaydet.")
                self.menu.setCurrentRow(len(self.MENU) - 1)
            return
        since = imap_client.default_since(self.db.get_setting("son_mail_cekme"),
                                          int(self.db.get_setting("ilk_cekme_gun", "90")))
        self.fetch_btn.setEnabled(False)
        self.fetch_btn.setText("Çekiliyor…")
        self.worker = MailWorker(addr, pw, since, self.db.known_mail_ids())
        self.worker.done.connect(lambda mails: self._mails_done(mails, silent))
        self.worker.failed.connect(lambda msg: self._mails_failed(msg, silent))
        self.worker.start()

    def _mails_done(self, mails, silent):
        self.fetch_btn.setEnabled(True)
        self.fetch_btn.setText("↻ Mailleri çek")
        res = import_mails(self.db, mails)
        self.statusBar().showMessage(res.message(), 10000)
        if not silent:
            info(self, res.message())
        self.refresh_all()

    def _mails_failed(self, msg, silent):
        self.fetch_btn.setEnabled(True)
        self.fetch_btn.setText("↻ Mailleri çek")
        self.statusBar().showMessage(msg, 10000)
        if not silent:
            error(self, msg)

    # ---------- excel ----------
    def export_excel(self):
        path = export_dir() / f"FinansStudio-{self.year:04d}-{self.month:02d}.xlsx"
        try:
            excel_export.export_month(self.db, self.year, self.month, path)
        except PermissionError:
            error(self, "Dosya şu an Excel'de açık. Kapatıp tekrar dene.")
            return
        info(self, f"Kaydedildi:\n{path}")
        try:
            import os
            os.startfile(str(path))  # Windows'ta dosyayı açar
        except Exception:
            pass

    # ---------- güncelleme ----------
    def check_updates(self, silent: bool = True):
        repo = (self.db.get_setting("github_repo") or updater.DEFAULT_REPO).strip()
        if not repo:
            return
        self.upd_worker = UpdateWorker(repo)
        self.upd_worker.done.connect(lambda r: self._update_result(r, silent))
        self.upd_worker.start()

    def _update_result(self, result, silent):
        if not result:
            if not silent:
                info(self, "Güncelleme bilgisine ulaşılamadı ya da henüz yayınlanmış sürüm yok.")
            return
        tag, zip_url, page = result
        if updater.is_newer(tag, VERSION):
            from .widgets import confirm
            if not confirm(self, f"Yeni sürüm var: {tag} (sende {VERSION}).\nVerilerin yedeklenip güncelleme "
                                 "kurulsun mu? Uygulama kendiliğinden yeniden açılır.", "Güncelleme"):
                return
            self.db.backup(backup_dir())
            if not zip_url:      # eski tip sürüm (paket yok): elle indirilir
                webbrowser.open(page)
                return
            self.statusBar().showMessage(f"{tag} indiriliyor ve kuruluyor…")
            self.inst_worker = InstallWorker(zip_url)
            self.inst_worker.done.connect(self._update_installed)
            self.inst_worker.failed.connect(lambda msg: error(self, f"Güncelleme kurulamadı: {msg}"))
            self.inst_worker.start()
        elif not silent:
            info(self, f"En güncel sürümü kullanıyorsun ({VERSION}).")

    def _update_installed(self):
        updater.restart()
        self.close()

    def closeEvent(self, ev):
        self.db.set_json("tablo_duzeni", widgets.LAYOUT)
        for w in (self.worker, self.upd_worker, self.inst_worker):
            if w and w.isRunning():
                w.wait(3000)
        super().closeEvent(ev)
