"""Uygulamanın 6 ekranı."""

from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QLineEdit,
                               QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter,
                               QTabWidget, QVBoxLayout, QWidget)

from app import VERSION
from app.data import calc
from app.data.db import ALDIM, TURLER, VERDIM, Database
from app.data.money import fmt_tl, month_bounds, month_label, parse_tl
from app.share import share_file
from app.theme import gallery
from app.theme.themes import ALIASES, CUSTOM, THEMES, palette, theme_names

from . import dialogs
from .widgets import (ID_ROLE, BarList, Card, Panel, confirm, error, fill_table, info, label, make_table,
                      current_id, pydate, select_id, selected_ids, tr_date)


DANGER_WORDS = ("Sil", "Hareketi sil", "Yoksay")


def button(text: str, slot=None, primary: bool = False, kind: str | None = None) -> QPushButton:
    """Ortak düğme türleri (RGB Studio ile aynı): primary = vurgu, danger = sil / vazgeç,
    success = kaydet / onayla, boş = ikincil. Silme düğmeleri kendiliğinden danger olur."""
    b = QPushButton(text)
    kind = kind or ("primary" if primary else ("danger" if text in DANGER_WORDS else None))
    if kind:
        b.setObjectName(kind)
    if slot:
        b.clicked.connect(slot)
    return b


class Page(QWidget):
    changed = Signal()  # veri değişti -> tüm sayfalar yenilensin

    def __init__(self, db: Database, title: str):
        super().__init__()
        self.setObjectName("page")
        self.db = db
        self.year, self.month = date.today().year, date.today().month
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        inner.setObjectName("page")
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(22, 18, 22, 18)
        self.lay.setSpacing(14)
        title_lbl = label(title, "pageTitle")
        title_lbl.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)  # boş alanı başlık kapmasın
        self.lay.addWidget(title_lbl)
        scroll.setWidget(inner)
        outer.addWidget(scroll)

    def set_month(self, year: int, month: int):
        self.year, self.month = year, month

    def refresh(self):
        pass

    def _changed(self):
        self.changed.emit()


def _days_left(iso: str | None, today: date) -> str:
    if not iso:
        return ""
    n = (date.fromisoformat(iso) - today).days
    if n < 0:
        return "geçti"
    return "bugün" if n == 0 else f"{n} gün"


# ------------------------------------------------------------------ Bu Ay
class DashboardPage(Page):
    def __init__(self, db):
        super().__init__(db, "Bu Ay")
        cards = QHBoxLayout()
        self.c_gelir = Card("Gelir")
        self.c_harcama = Card("Harcama")
        self.c_odeme = Card("Ödeme")
        self.c_kalan = Card("Kalan")
        for c in (self.c_gelir, self.c_harcama, self.c_odeme, self.c_kalan):
            cards.addWidget(c)
        self.lay.addLayout(cards)

        mid = QHBoxLayout()
        tags_panel = Panel("Etiketlere göre")
        self.bars = BarList()
        tags_panel.lay.addWidget(self.bars)
        mid.addWidget(tags_panel, 3)

        people_panel = Panel()
        head = QHBoxLayout()
        head.addWidget(label("Kişiler bu ay", "sectionTitle"))
        head.addStretch()
        head.addWidget(button("+ Para verdim", lambda: self._move(VERDIM), primary=True))
        head.addWidget(button("+ Geri aldım", lambda: self._move(ALDIM)))
        people_panel.lay.addLayout(head)
        self.people_table = make_table(["Kişi", "Bu ay", "Toplam borç"], stretch_col=0)
        self.people_table.setMinimumHeight(150)
        people_panel.lay.addWidget(self.people_table)
        mid.addWidget(people_panel, 2)
        self.lay.addLayout(mid)

        cards_panel = Panel("Kart ekstreleri (ödenecek)")
        self.stmt_table = make_table(["Kart", "Dönem borcu", "Asgari", "Son ödeme", "Kalan gün"], stretch_col=0)
        self.stmt_table.setMaximumHeight(140)
        cards_panel.lay.addWidget(self.stmt_table)
        self.lay.addWidget(cards_panel)

        bottom = QHBoxLayout()
        dues_panel = Panel("Bu ay düşen taksit ve krediler")
        self.dues_table = make_table(["Tarih", "Açıklama", "Taksit", "Tutar"], stretch_col=1)
        self.dues_table.setMinimumHeight(180)
        dues_panel.lay.addWidget(self.dues_table)
        bottom.addWidget(dues_panel, 1)
        last_panel = Panel("Son hareketler")
        self.last_table = make_table(["Tarih", "Açıklama", "Etiket", "Tutar"], stretch_col=1)
        self.last_table.setMinimumHeight(180)
        last_panel.lay.addWidget(self.last_table)
        bottom.addWidget(last_panel, 1)
        self.lay.addLayout(bottom)
        self.lay.addStretch()

    def set_bar_colors(self, text: str, track: str):
        self.bars.set_colors(text, track)

    def _move(self, kind):
        if not self.db.people():
            info(self, "Önce Kişiler sekmesinden kişi ekle (ör. Beyto).")
            return
        if dialogs.PersonMoveDialog(self.db, kind, parent=self).exec():
            self._changed()

    def refresh(self):
        s = calc.month_summary(self.db, self.year, self.month)
        self.c_gelir.set(s.gelir, "Ayarlar'dan aylık gelir + gelen para")
        self.c_harcama.set(s.harcama, "taksitler dahil")
        self.c_odeme.set(s.odeme, "fatura, kredi vb.")
        net = f"kişilere net {fmt_tl(s.kisilere_net)}" if s.kisilere_net else ""
        self.c_kalan.set(s.kalan, net, "good" if s.kalan >= 0 else "bad")
        self.bars.set_rows(calc.tag_breakdown(self.db, self.year, self.month))
        pb = calc.person_balances(self.db, self.year, self.month)
        fill_table(self.people_table, [[b.name, b.bu_ay, b.toplam] for b in pb], money_cols=(1, 2))
        fill_table(self.dues_table, [[d.due.strftime("%d.%m"), d.description, f"{d.no}/{d.count}", d.amount]
                                     for d in s.dues], money_cols=(3,))
        today = date.today()
        sts = self.db.latest_statements()
        fill_table(self.stmt_table, [[f"**** {r['card']}", r["total_kurus"] or 0, r["min_kurus"] or 0,
                                      tr_date(r["due_date"]),
                                      _days_left(r["due_date"], today)] for r in sts], money_cols=(1, 2))
        start, end = month_bounds(self.year, self.month)
        txs = self.db.transactions(start, end)[:15]
        fill_table(self.last_table, [[tr_date(t["date"]), t["description"], t["tag_name"] or "",
                                      t["amount_kurus"]] for t in txs], money_cols=(3,))


# ------------------------------------------------------------------ Borçlar
class DebtsPage(Page):
    def __init__(self, db):
        super().__init__(db, "Borçlar ve Krediler")
        bar = QHBoxLayout()
        bar.addWidget(button("+ Taksitli alışveriş", self._add_plan, primary=True))
        bar.addWidget(button("+ Kredi", self._add_loan))
        bar.addWidget(button("Düzenle", self._edit))
        bar.addWidget(button("Sil", self._delete))
        bar.addStretch()
        self.lay.addLayout(bar)
        self.table = make_table(["Tür", "Açıklama", "Kişi", "Toplam", "Aylık", "Ödenen", "Kalan",
                                 "Sonraki", "Bitiş"], stretch_col=1)
        self.table.setMinimumHeight(220)
        self.table.doubleClicked.connect(self._edit)
        self.lay.addWidget(self.table)

        row = QHBoxLayout()
        sched = Panel("Önümüzdeki 12 ay")
        sched.lay.addWidget(label("Kişi sütunları o aya düşen taksit/kredi paylarıdır. Bir aya tıkla, "
                                  "o ay ödenecekleri aşağıda gör.", "muted", wrap=True))
        self.sched = make_table(["Ay", "Taksitler", "Krediler", "Toplam"], stretch_col=0)
        self.sched.setMinimumHeight(330)
        self.sched.itemSelectionChanged.connect(self._show_month)
        sched.lay.addWidget(self.sched)
        row.addWidget(sched, 3)
        row.addWidget(self._calculator(), 2)
        self.lay.addLayout(row)

        month_panel = Panel()
        mh = QHBoxLayout()
        self.month_title = label("Ayın ödemeleri", "sectionTitle")
        mh.addWidget(self.month_title)
        mh.addStretch()
        mh.addWidget(button("Kişilere böl (aylık)", self._split_due, primary=True))
        month_panel.lay.addLayout(mh)
        self.month_dues = make_table(["Tarih", "Tür", "Açıklama", "Taksit", "Tutar", "Kimin"], stretch_col=2)
        self.month_dues.setMinimumHeight(220)
        self.month_dues.doubleClicked.connect(self._split_due)
        month_panel.lay.addWidget(self.month_dues)
        self.month_sum = label("", "muted", wrap=True)
        month_panel.lay.addWidget(self.month_sum)
        self.lay.addWidget(month_panel)
        self.plan_rows: list = []
        st_panel = Panel("Kart ekstreleri geçmişi")
        self.stmts = make_table(["Kart", "Hesap kesim", "Son ödeme", "Dönem borcu", "Asgari"], stretch_col=0)
        self.stmts.setMinimumHeight(180)
        st_panel.lay.addWidget(self.stmts)
        self.lay.addWidget(st_panel)
        self.lay.addStretch()

    def _calculator(self) -> QGroupBox:
        g = QGroupBox("Hesaplayıcı (bilinmeyen tarih / tutar)")
        f = QFormLayout(g)
        self.k_monthly = QLineEdit()
        self.k_monthly.setPlaceholderText("aylık taksit")
        self.k_total = QLineEdit()
        self.k_total.setPlaceholderText("toplam tutar")
        self.k_count = QSpinBox()
        self.k_count.setRange(1, 240)
        self.k_count.setValue(6)
        self.k_remaining = QSpinBox()
        self.k_remaining.setRange(0, 240)
        self.k_remaining.setValue(0)
        self.k_date = dialogs.date_edit()
        self.k_mode = QComboBox()
        self.k_mode.addItems(["Bu tarih İLK taksit", "Bu tarih SON taksit", "Bu tarih SONRAKİ taksit"])
        self.k_out = label("", wrap=True)
        f.addRow("Aylık", self.k_monthly)
        f.addRow("Toplam", self.k_total)
        f.addRow("Taksit sayısı", self.k_count)
        f.addRow("Kalan taksit", self.k_remaining)
        f.addRow("Tarih", self.k_date)
        f.addRow("", self.k_mode)
        f.addRow(button("Hesapla", self._calc, primary=True))
        f.addRow(self.k_out)
        return g

    def _calc(self):
        n = self.k_count.value()
        lines = []
        try:
            m = parse_tl(self.k_monthly.text()) if self.k_monthly.text().strip() else None
            t = parse_tl(self.k_total.text()) if self.k_total.text().strip() else None
        except ValueError:
            self.k_out.setText("Tutarları sayı olarak yaz.")
            return
        if m and not t:
            lines.append(f"Toplam: {fmt_tl(calc.calc_total(m, n))}")
        elif t and not m:
            lines.append(f"Aylık: {fmt_tl(calc.calc_monthly(t, n))}")
        d = pydate(self.k_date.date())
        mode = self.k_mode.currentIndex()
        if mode == 0:
            first = d
        elif mode == 1:
            first = calc.calc_first_date(d, n)
        else:
            rem = self.k_remaining.value() or n
            first = calc.calc_first_from_remaining(d, rem, n)
        last = calc.calc_last_date(first, n)
        lines.append(f"İlk taksit: {first.strftime('%d.%m.%Y')}")
        lines.append(f"Son taksit: {last.strftime('%d.%m.%Y')}")
        self.k_out.setText("\n".join(lines))

    def _who(self, d) -> str:
        from app.data.db import PAY_KREDI, PAY_TAKSIT
        sp = self.db.splits(PAY_TAKSIT if d.kind == "taksit" else PAY_KREDI, d.ref_id)
        if sp:
            return ", ".join(s["person_name"] for s in sp) + " (bölünmüş)"
        return d.person_name or ""

    def _show_month(self):
        r = current_id(self.sched)  # satır kimliği = plan_rows sırası (tablo sıralanmış olabilir)
        if r is None or not (0 <= r < len(self.plan_rows)):
            self.month_title.setText("Ayın ödemeleri")
            fill_table(self.month_dues, [])
            self.month_sum.setText("")
            return
        mp = self.plan_rows[r]
        self.month_title.setText(f"{month_label(mp.year, mp.month)} ödemeleri")
        from .pages_kredi import shares_text
        fill_table(self.month_dues, [[d.due.strftime("%d.%m.%Y"), "Taksit" if d.kind == "taksit" else "Kredi",
                                      d.description, f"{d.no}/{d.count}", d.amount, shares_text(d.shares, d.amount)]
                                     for d in mp.dues],
                   ids=[f"{d.kind}:{d.ref_id}" for d in mp.dues], money_cols=(4,))
        names = {p["id"]: p["name"] for p in self.db.people(include_inactive=True)}
        parts = [f"{names.get(pid, '?')} {fmt_tl(a)}" for pid, a in mp.by_person.items() if a]
        self.month_sum.setText(f"Toplam {fmt_tl(mp.total)}" + (" · " + " · ".join(parts) if parts else "")
                               + f" · Ben {fmt_tl(mp.ben)}")

    def _split_due(self, *_):
        ids = selected_ids(self.month_dues)
        if not ids:
            info(self, "Önce listeden bir ödeme seç.")
            return
        if not self.db.people():
            info(self, "Önce Kişiler sekmesinden kişi ekle.")
            return
        from app.data.db import PAY_KREDI, PAY_TAKSIT

        from .dialogs_kredi import SplitDialog
        kind, ref = ids[0].split(":")
        ref = int(ref)
        if kind == "taksit":
            pl = next(p for p in self.db.plans() if p["id"] == ref)
            dlg = SplitDialog(self.db, PAY_TAKSIT, ref, pl["monthly_kurus"],
                              f"{pl['description']} ({pl['count']} taksit)", per_month=True, parent=self)
        else:
            ln = next(x for x in self.db.loans() if x["id"] == ref)
            dlg = SplitDialog(self.db, PAY_KREDI, ref, ln["monthly_kurus"], f"{ln['bank']} - {ln['description']}",
                              per_month=True, parent=self)
        if dlg.exec():
            self._changed()

    def _add_plan(self):
        if dialogs.PlanDialog(self.db, parent=self).exec():
            self._changed()

    def _add_loan(self):
        if dialogs.LoanDialog(self.db, parent=self).exec():
            self._changed()

    def _selected(self):
        ids = selected_ids(self.table)
        return ids[0] if ids else None

    def _edit(self, *_):
        sel = self._selected()
        if not sel:
            return
        kind, ref = sel.split(":")
        if kind == "taksit":
            plan = next((p for p in self.db.plans() if p["id"] == int(ref)), None)
            if plan and dialogs.PlanDialog(self.db, plan, parent=self).exec():
                self._changed()
        else:
            loan = next((x for x in self.db.loans() if x["id"] == int(ref)), None)
            if loan and dialogs.LoanDialog(self.db, loan, parent=self).exec():
                self._changed()

    def _delete(self):
        sel = self._selected()
        if not sel or not confirm(self, "Seçili kayıt silinsin mi?"):
            return
        kind, ref = sel.split(":")
        if kind == "taksit":
            self.db.delete_plan(int(ref))
        else:
            self.db.delete_loan(int(ref))
        self._changed()

    def refresh(self):
        st = calc.debt_statuses(self.db)
        fill_table(self.table, [["Taksit" if d.kind == "taksit" else "Kredi", d.description,
                                 self._who(d), d.total, d.monthly, f"{d.paid_count}/{d.count}",
                                 d.remaining_amount, d.next_due.strftime("%d.%m.%Y") if d.next_due else "bitti",
                                 d.end_date.strftime("%d.%m.%Y")] for d in st],
                   ids=[f"{d.kind}:{d.ref_id}" for d in st], money_cols=(3, 4, 6))
        sts = self.db.statements()
        fill_table(self.stmts, [[f"**** {r['card']}", tr_date(r["cut_date"]), tr_date(r["due_date"]),
                                 r["total_kurus"] or 0, r["min_kurus"] or 0] for r in sts], money_cols=(3, 4))
        cur = current_id(self.sched)
        self.plan_rows = calc.forward_plan(self.db, self.year, self.month, 12)
        people = self.db.people()
        heads = ["Ay", "Taksitler", "Krediler", "Toplam"] + [p["name"] for p in people] + ["Ben"]
        self.sched.setColumnCount(len(heads))
        self.sched.setHorizontalHeaderLabels(heads)
        rows = [[month_label(mp.year, mp.month), mp.taksit, mp.kredi, mp.total]
                + [mp.by_person.get(p["id"], 0) for p in people] + [mp.ben] for mp in self.plan_rows]
        if self.plan_rows:
            rows.append(["12 ay toplam", sum(r[1] for r in rows), sum(r[2] for r in rows), sum(r[3] for r in rows)]
                        + [sum(r[4 + i] for r in rows) for i in range(len(people))] + [sum(r[-1] for r in rows)])
        fill_table(self.sched, rows, ids=list(range(len(rows))), money_cols=tuple(range(1, len(heads))))
        select_id(self.sched, cur if cur is not None and 0 <= cur < len(self.plan_rows) else 0)
        self._show_month()


# ------------------------------------------------------------------ Kişiler
class PeoplePage(Page):
    PERIODS = ["Seçili ay", "Gelecek ay", "Tümü"]
    KINDS = {"harcama": "Harcama", "iade": "İade", "taksit": "Taksit", "kredi": "Kredi payı",
             "verdim": "Para verdim", "aldim": "Ödeme (geri aldım)"}

    def __init__(self, db, sender_name_getter):
        super().__init__(db, "Kişiler")
        self.sender_name = sender_name_getter
        box = Panel()
        acts = QHBoxLayout()
        acts.addWidget(button("+ Kişi", self._add, primary=True))
        acts.addWidget(button("Düzenle", self._edit))
        self.archive_btn = button("Arşivle", self._archive)
        acts.addWidget(self.archive_btn)
        acts.addSpacing(16)
        acts.addWidget(button("+ Para verdim", lambda: self._move(VERDIM), primary=True))
        acts.addWidget(button("+ Geri aldım", lambda: self._move(ALDIM)))
        acts.addStretch()
        self.show_archived = QCheckBox("Arşivlenenleri göster")
        self.show_archived.toggled.connect(lambda _v: self.refresh())
        acts.addWidget(self.show_archived)
        acts.addWidget(button("Paylaş (.fstudio)", self._share))
        box.lay.addLayout(acts)
        self.people = make_table(["Kişi", "Harcama", "Verdim", "Ödedi", "Bu ay net", "Gelecek ay",
                                  "İleriye dönük", "Toplam borç"], stretch_col=0)
        self.people.setMinimumHeight(170)
        self.people.itemSelectionChanged.connect(self._show)
        self.people.doubleClicked.connect(lambda *_a: self._edit())
        box.lay.addWidget(self.people)
        box.lay.addWidget(label("Harcama: kartımdan yaptığı harcama ile o aya düşen taksit/kredi payı. "
                                "Gelecek ay: bir sonraki aya düşecek paylar. İleriye dönük: seçili aydan "
                                "sonraki tüm paylar.", "muted", wrap=True))
        head = QHBoxLayout()
        self.title = label("", "sectionTitle")
        head.addWidget(self.title)
        head.addStretch()
        self.period = QComboBox()
        self.period.addItems(self.PERIODS)
        self.period.currentIndexChanged.connect(lambda _i: self._show())
        head.addWidget(self.period)
        head.addWidget(button("Hareketi sil", self._del_move))
        box.lay.addLayout(head)
        self.entries = make_table(["Tarih", "Tür", "Açıklama", "Tutar"], stretch_col=2)
        self.entries.setMinimumHeight(300)
        box.lay.addWidget(self.entries)
        self.summary = label("", "muted", wrap=True)
        box.lay.addWidget(self.summary)
        self.lay.addWidget(box)
        self.lay.addStretch()
        self._entries: list = []

    def _current_id(self):
        return current_id(self.people)

    def _next_month(self) -> tuple[str, str]:
        return month_bounds(self.year + self.month // 12, self.month % 12 + 1)

    def refresh(self):
        cur = self._current_id()
        self._entries = calc.person_entries(self.db)
        n_start, n_end = self._next_month()
        nxt: dict[int, int] = {}
        for e in self._entries:
            if n_start <= e.date <= n_end:
                nxt[e.person_id] = nxt.get(e.person_id, 0) + e.amount
        future = calc.person_future_debt(self.db, self.year, self.month)
        people = self.db.people(include_inactive=self.show_archived.isChecked())
        bal = {b.person_id: b for b in calc.person_balances(self.db, self.year, self.month, include_inactive=True)}
        rows = []
        for p in people:
            b = bal[p["id"]]
            rows.append([p["name"] + ("" if p["active"] else " (arşiv)"), b.kart, b.verdim, b.aldim, b.bu_ay,
                         nxt.get(p["id"], 0), future.get(p["id"], 0), b.toplam])
        self.people.blockSignals(True)
        fill_table(self.people, rows, ids=[p["id"] for p in people], money_cols=tuple(range(1, 8)))
        select_id(self.people, cur)
        self.people.blockSignals(False)
        self._show()

    def _show(self):
        pid = self._current_id()
        person = next((p for p in self.db.people(include_inactive=True) if p["id"] == pid), None)
        if person is None:
            self.title.setText("Henüz kişi yok")
            self.summary.setText("'+ Kişi' ile ekle. İsimler istediğin zaman değiştirilebilir.")
            fill_table(self.entries, [])
            return
        self.archive_btn.setText("Arşivden çıkar" if not person["active"] else "Arşivle")
        period = self.period.currentIndex()
        start, end = (month_bounds(self.year, self.month) if period == 0 else
                      self._next_month() if period == 1 else ("", "9999"))
        rows = sorted((e for e in self._entries if e.person_id == pid and start <= e.date <= end),
                      key=lambda e: e.date, reverse=True)
        fill_table(self.entries, [[tr_date(e.date), self.KINDS[e.kind], e.description, e.amount] for e in rows],
                   ids=[e.move_id for e in rows], money_cols=(3,))
        spent = sum(e.amount for e in rows if e.kind not in ("verdim", "aldim"))
        given = sum(e.amount for e in rows if e.kind == "verdim")
        paid = -sum(e.amount for e in rows if e.kind == "aldim")
        self.title.setText(f"{person['name']} · ödeme ve harcamalar")
        self.summary.setText(f"{self.PERIODS[period]}: harcama {fmt_tl(spent)} + verdim {fmt_tl(given)} − "
                             f"ödedi {fmt_tl(paid)} = {fmt_tl(spent + given - paid)}")

    def _add(self):
        if dialogs.PersonDialog(self.db, parent=self).exec():
            self._changed()

    def _edit(self):
        pid = self._current_id()
        if pid is None:
            return
        person = next(p for p in self.db.people(include_inactive=True) if p["id"] == pid)
        if dialogs.PersonDialog(self.db, person, parent=self).exec():
            self._changed()

    def _archive(self):
        pid = self._current_id()
        if pid is None:
            return
        person = next(p for p in self.db.people(include_inactive=True) if p["id"] == pid)
        if person["active"]:
            if not confirm(self, f"{person['name']} arşivlensin mi? Geçmiş kayıtları silinmez."):
                return
            self.db.archive_person(pid, active=False)
        else:
            self.db.archive_person(pid, active=True)
        self._changed()

    def _move(self, kind):
        if not self.db.people():
            info(self, "Önce bir kişi ekle.")
            return
        if dialogs.PersonMoveDialog(self.db, kind, self._current_id(), parent=self).exec():
            self._changed()

    def _del_move(self):
        ids = selected_ids(self.moves)
        if ids and confirm(self, "Seçili para hareketi silinsin mi?"):
            for i in ids:
                self.db.delete_person_move(i)
            self._changed()

    def _share(self):
        pid = self._current_id()
        if pid is None:
            return
        person = next(p for p in self.db.people(include_inactive=True) if p["id"] == pid)
        data = share_file.build_share(self.db, self.sender_name(), person_id=pid)
        if not data["items"] and not data["moves"]:
            info(self, "Bu kişiye ait paylaşılacak kayıt yok.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Paylaşım dosyasını kaydet",
                                              f"{person['name']}-paylasim.fstudio",
                                              "Finans Studio paylaşım (*.fstudio)")
        if path:
            p = share_file.write_share(data, path)
            info(self, f"Kaydedildi: {p}\n\nBu dosyayı WhatsApp vb. ile gönder; karşı taraf "
                       "Kayıtlar > İçe aktar ile açar.")


# ------------------------------------------------------------------ Kayıtlar
class RecordsPage(Page):
    def __init__(self, db, sender_name_getter):
        super().__init__(db, "Kayıtlar")
        self.sender_name = sender_name_getter
        self.tabs = QTabWidget()
        self.lay.addWidget(self.tabs)

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        filt = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Ara…")
        self.search.textChanged.connect(lambda _t: self.refresh())
        self.f_tag = QComboBox()
        self.f_person = QComboBox()
        self.f_kind = QComboBox()
        self.only_month = QCheckBox("Sadece seçili ay")
        self.only_month.setChecked(True)
        for cb in (self.f_tag, self.f_person, self.f_kind):
            cb.currentIndexChanged.connect(lambda _i: self.refresh())
        self.only_month.toggled.connect(lambda _v: self.refresh())
        filt.addWidget(self.search, 2)
        filt.addWidget(self.f_tag, 1)
        filt.addWidget(self.f_person, 1)
        filt.addWidget(self.f_kind, 1)
        filt.addWidget(self.only_month)
        v.addLayout(filt)
        acts = QHBoxLayout()
        acts.addWidget(button("+ Yeni işlem", self._add, primary=True))
        acts.addWidget(button("Düzenle", self._edit))
        acts.addWidget(button("Sil", self._delete))
        acts.addWidget(button("Etiket ver", self._bulk_tag))
        acts.addWidget(button("Kişiye ata", self._bulk_person))
        conv = button("Kişiye verdim yap", self._to_person_move)
        conv.setToolTip("Seçili havale/nakit kayıtlarını bir kişiye 'para verdim' hareketine çevirir")
        acts.addWidget(conv)
        acts.addStretch()
        acts.addWidget(button("Seçilenleri paylaş", self._share))
        acts.addWidget(button("İçe aktar (.fstudio)", self._import))
        v.addLayout(acts)
        self.table = make_table(["Tarih", "Açıklama", "Tür", "Tutar", "Etiket", "Kişi", "Kart", "Kaynak"],
                                stretch_col=1)
        self.table.setMinimumHeight(420)
        self.table.doubleClicked.connect(self._edit)
        v.addWidget(self.table)
        self.total = label("", "muted")
        v.addWidget(self.total)
        self.tabs.addTab(w, "Tüm kayıtlar")

        r = QWidget()
        rv = QVBoxLayout(r)
        rv.setContentsMargins(0, 8, 0, 0)
        rv.addWidget(label("Uygulamanın otomatik okuyamadığı banka mailleri. İşleme çevir ya da yoksay.",
                           "muted", wrap=True))
        rs = QSplitter(Qt.Horizontal)
        self.review = make_table(["Tarih", "Konu"], stretch_col=1)
        self.review.itemSelectionChanged.connect(self._show_review)
        rs.addWidget(self.review)
        self.review_body = QPlainTextEdit()
        self.review_body.setReadOnly(True)
        rs.addWidget(self.review_body)
        rs.setSizes([380, 520])
        rv.addWidget(rs, 1)
        ra = QHBoxLayout()
        ra.addWidget(button("İşleme çevir", self._review_to_tx, primary=True))
        ra.addWidget(button("Yoksay", self._review_ignore))
        ra.addStretch()
        rv.addLayout(ra)
        self.tabs.addTab(r, "İncelenecek mailler")
        self._fill_filters()

    def _fill_filters(self):
        for cb, first, items in (
                (self.f_tag, "Tüm etiketler", [(t["name"], t["id"]) for t in self.db.tags()]),
                (self.f_person, "Tüm kişiler", [(p["name"], p["id"]) for p in self.db.people(True)]),
                (self.f_kind, "Tüm türler", [(v, k) for k, v in TURLER.items()])):
            cur = cb.currentData()
            cb.blockSignals(True)
            cb.clear()
            cb.addItem(first, None)
            for name, val in items:
                cb.addItem(name, val)
            i = cb.findData(cur)
            cb.setCurrentIndex(i if i >= 0 else 0)
            cb.blockSignals(False)

    def refresh(self):
        self._fill_filters()
        start = end = None
        if self.only_month.isChecked():
            start, end = month_bounds(self.year, self.month)
        txs = self.db.transactions(start, end, search=self.search.text() or None,
                                   tag_id=self.f_tag.currentData(), person_id=self.f_person.currentData(),
                                   kind=self.f_kind.currentData())
        rows = [[tr_date(t["date"]), t["description"], TURLER.get(t["kind"], t["kind"]),
                 t["amount_kurus"], t["tag_name"] or "", t["person_name"] or "",
                 t["card"] or "", t["source"]] for t in txs]
        dues = self._dues() if self.only_month.isChecked() else []
        rows += [[tr_date(d.due.isoformat()), d.description,
                  f"{'Taksit' if d.kind == 'taksit' else 'Kredi'} {d.no}/{d.count}", d.amount, d.tag_name or "",
                  ", ".join(n for _p, n, a in d.shares if a), d.card or "", "plan"] for d in dues]
        # Taksit/kredi satırlarının kimliği yok: düzenleme Borçlar'dan yapılır, buradaki düğmeler onları atlar.
        ids = [t["id"] for t in txs] + [None] * len(dues)
        dates = [t["date"] for t in txs] + [d.due.isoformat() for d in dues]
        order = sorted(range(len(rows)), key=dates.__getitem__, reverse=True)   # tarihe göre iç içe
        fill_table(self.table, [rows[i] for i in order], ids=[ids[i] for i in order], money_cols=(3,))
        total = sum(t["amount_kurus"] for t in txs) + sum(d.amount for d in dues)
        self.total.setText(f"{len(rows)} kayıt · toplam {fmt_tl(total)}"
                           + (f" · {len(dues)} tanesi bu aya düşen taksit/kredi" if dues else ""))
        rv = self.db.review_mails()
        fill_table(self.review, [[tr_date(m["date"]), m["subject"]] for m in rv], ids=[m["id"] for m in rv])
        self.tabs.setTabText(1, f"İncelenecek mailler ({len(rv)})" if rv else "İncelenecek mailler")
        self.review_body.clear()

    def _dues(self) -> list:
        """Seçili aya düşen taksit/kredi kalemleri; ekrandaki süzgeçlere uyanlar."""
        from app.data.db import HARCAMA, ODEME, _norm
        search = _norm(self.search.text())
        tag = self.f_tag.currentText() if self.f_tag.currentData() is not None else None
        pid, kind = self.f_person.currentData(), self.f_kind.currentData()
        return [d for d in calc.dues_in_month(self.db, self.year, self.month)
                if search in _norm(d.description)
                and (tag is None or d.tag_name == tag)
                and (pid is None or any(p == pid and a for p, _n, a in d.shares))
                and kind in (None, HARCAMA if d.kind == "taksit" else ODEME)]

    def _add(self):
        if dialogs.TransactionDialog(self.db, parent=self).exec():
            self._changed()

    def _edit(self, *_):
        ids = selected_ids(self.table)
        if ids:
            tx = self.db.get_transaction(ids[0])
            if dialogs.TransactionDialog(self.db, tx, parent=self).exec():
                self._changed()

    def _delete(self):
        ids = selected_ids(self.table)
        if ids and confirm(self, f"{len(ids)} kayıt silinsin mi?"):
            for i in ids:
                self.db.delete_transaction(i)
            self._changed()

    def _pick(self, title, combo):
        d = dialogs._Base(title, self)
        d.form.addRow("Seç", combo)
        return combo.currentData() if d.exec() else "iptal"

    def _bulk_tag(self):
        ids = selected_ids(self.table)
        if not ids:
            return
        val = self._pick("Etiket ver", dialogs.tag_combo(self.db))
        if val != "iptal":
            for i in ids:
                self.db.update_transaction(i, tag_id=val)
            self._changed()

    def _bulk_person(self):
        ids = selected_ids(self.table)
        if not ids:
            return
        val = self._pick("Kişiye ata", dialogs.person_combo(self.db))
        if val != "iptal":
            for i in ids:
                self.db.update_transaction(i, person_id=val)
            self._changed()

    def _to_person_move(self):
        ids = selected_ids(self.table)
        if not ids:
            info(self, "Önce bir havale ya da nakit çekim kaydı seç.")
            return
        if not self.db.people():
            info(self, "Önce Kişiler sekmesinden kişi ekle.")
            return
        rows = [self.db.get_transaction(i) for i in ids]
        rows = [t for t in rows if t and calc.can_move_to_person(t["kind"], t["description"])]
        skipped = len(ids) - len(rows)
        if not rows:
            info(self, "Yalnızca giden havale ya da nakit çekim kayıtları kişiye taşınabilir.")
            return
        pid = self._pick("Kime verdin?", dialogs.person_combo(self.db, allow_none=False))
        if pid in ("iptal", None):
            return
        for t in rows:
            i = t["id"]
            method = "havale/EFT" if "havale" in t["description"].lower() else "nakit"
            self.db.add_person_move(pid, t["date"], t["amount_kurus"], VERDIM, method,
                                    t["description"], uid=f"tx:{t['uid']}")
            self.db.delete_transaction(i)
        msg = f"{len(rows)} kayıt kişiye 'para verdim' olarak taşındı."
        if skipped:
            msg += f" {skipped} kayıt havale/nakit çekim olmadığı için atlandı."
        info(self, msg)
        self._changed()

    def _share(self):
        ids = selected_ids(self.table)
        if not ids:
            info(self, "Önce tablodan paylaşmak istediğin kayıtları seç (Ctrl/Shift ile çoklu).")
            return
        data = share_file.build_share(self.db, self.sender_name(), tx_ids=ids)
        path, _ = QFileDialog.getSaveFileName(self, "Paylaşım dosyasını kaydet", "paylasim.fstudio",
                                              "Finans Studio paylaşım (*.fstudio)")
        if path:
            info(self, f"Kaydedildi: {share_file.write_share(data, path)}")

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Paylaşım dosyası seç", "",
                                              "Finans Studio paylaşım (*.fstudio)")
        if not path:
            return
        try:
            added, dup = share_file.import_share(self.db, share_file.read_share(path))
        except Exception as e:
            error(self, f"Dosya okunamadı: {e}")
            return
        info(self, f"{added} kayıt eklendi" + (f", {dup} kayıt zaten vardı." if dup else "."))
        self._changed()

    def _review_selected(self):
        ids = selected_ids(self.review)
        if not ids:
            return None
        return next((m for m in self.db.review_mails() if m["id"] == ids[0]), None)

    def _show_review(self):
        m = self._review_selected()
        self.review_body.setPlainText(m["body"] if m else "")

    def _review_to_tx(self):
        m = self._review_selected()
        if not m:
            return
        preset = {"date": m["date"] or date.today().isoformat(), "description": m["subject"] or "",
                  "mail_id": m["mail_id"]}
        if dialogs.TransactionDialog(self.db, parent=self, preset=preset).exec():
            self.db.set_review_status(m["id"], "islendi")
            self._changed()

    def _review_ignore(self):
        m = self._review_selected()
        if m:
            self.db.set_review_status(m["id"], "yoksayildi")
            self._changed()


# ------------------------------------------------------------------ Etiketler
class TagsPage(Page):
    def __init__(self, db):
        super().__init__(db, "Etiketler")
        row = QHBoxLayout()
        left = Panel("Etiketler")
        lb = QHBoxLayout()
        lb.addWidget(button("+ Etiket", self._add, primary=True))
        lb.addWidget(button("Düzenle", self._edit))
        lb.addWidget(button("Sil", self._delete))
        lb.addStretch()
        left.lay.addLayout(lb)
        self.tags = make_table(["Etiket", "Tür", "Bu ay"], stretch_col=0)
        self.tags.setMinimumHeight(380)
        self.tags.doubleClicked.connect(self._edit)
        left.lay.addWidget(self.tags)
        row.addWidget(left, 1)

        right = Panel("Otomatik etiket kuralları")
        right.lay.addWidget(label("Açıklamada bu kelime geçerse etiketi kendiliğinden verilir. "
                                  "Büyük/küçük harf ve Türkçe karakter farkı önemsiz.", "muted", wrap=True))
        rb = QHBoxLayout()
        rb.addWidget(button("+ Kural", self._add_rule, primary=True))
        rb.addWidget(button("Sil", self._del_rule))
        rb.addWidget(button("Etiketsizlere uygula", self._apply))
        rb.addStretch()
        right.lay.addLayout(rb)
        self.rules = make_table(["İçeriyorsa", "Etiket"], stretch_col=0)
        self.rules.setMinimumHeight(340)
        right.lay.addWidget(self.rules)
        row.addWidget(right, 1)
        self.lay.addLayout(row)
        self.lay.addStretch()

    def refresh(self):
        amounts = {n: a for n, _c, a in calc.tag_breakdown(self.db, self.year, self.month)}
        kinds = dict(dialogs.TagDialog.KINDS)
        tags = self.db.tags()
        fill_table(self.tags, [[t["name"], kinds.get(t["kind"], t["kind"]), amounts.get(t["name"], 0)]
                               for t in tags], ids=[t["id"] for t in tags], money_cols=(2,))
        by_id = {t["id"]: t for t in tags}
        for r in range(self.tags.rowCount()):  # satırlar sıralanmış olabilir: kimliğe göre bul
            item = self.tags.item(r, 0)
            t = by_id.get(item.data(ID_ROLE))
            if t:
                item.setText("●  " + t["name"])
                item.setForeground(QColor(t["color"]))
        rules = self.db.rules()
        fill_table(self.rules, [[r["pattern"], r["tag_name"]] for r in rules], ids=[r["id"] for r in rules])

    def _tag(self):
        ids = selected_ids(self.tags)
        return next((t for t in self.db.tags() if t["id"] == ids[0]), None) if ids else None

    def _add(self):
        if dialogs.TagDialog(self.db, parent=self).exec():
            self._changed()

    def _edit(self, *_):
        t = self._tag()
        if t and dialogs.TagDialog(self.db, t, parent=self).exec():
            self._changed()

    def _delete(self):
        t = self._tag()
        if t and confirm(self, f"'{t['name']}' silinsin mi? Bu etiketli kayıtlar etiketsiz kalır."):
            self.db.delete_tag(t["id"])
            self._changed()

    def _add_rule(self):
        if dialogs.RuleDialog(self.db, parent=self).exec():
            n = self.db.apply_rules_to_untagged()
            if n:
                info(self, f"{n} etiketsiz kayıt bu kurala göre etiketlendi.")
            self._changed()

    def _del_rule(self):
        for i in selected_ids(self.rules):
            self.db.delete_rule(i)
        self._changed()

    def _apply(self):
        info(self, f"{self.db.apply_rules_to_untagged()} kayıt etiketlendi.")
        self._changed()


# ------------------------------------------------------------------ Ayarlar
class SettingsPage(Page):
    theme_changed = Signal()
    fetch_requested = Signal()
    export_requested = Signal()
    update_check_requested = Signal()

    def __init__(self, db, secrets):
        super().__init__(db, "Ayarlar")
        self.secrets = secrets

        g = QGroupBox("Gmail bağlantısı (sadece okur, hiçbir maili değiştirmez)")
        f = QFormLayout(g)
        self.mail = QLineEdit(db.get_setting("gmail_adres", ""))
        self.mail.setPlaceholderText("ornek@gmail.com")
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText("16 haneli uygulama şifresi (kaydedildiyse boş bırak)")
        self.days = QSpinBox()
        self.days.setRange(7, 730)
        self.days.setValue(int(db.get_setting("ilk_cekme_gun", "90")))
        self.days.setSuffix(" gün")
        help_lbl = label("Uygulama şifresi nasıl alınır: Google Hesabı → Güvenlik → 2 Adımlı Doğrulama'yı aç → "
                         "'Uygulama şifreleri' → isim olarak 'Finans Studio' yaz → çıkan 16 haneli şifreyi buraya "
                         "yapıştır. Şifre Windows Kimlik Bilgisi Yöneticisi'nde saklanır.", "muted", wrap=True)
        f.addRow("Gmail adresi", self.mail)
        f.addRow("Uygulama şifresi", self.pw)
        f.addRow("İlk çekmede geriye", self.days)
        f.addRow(help_lbl)
        hb = QHBoxLayout()
        hb.addWidget(button("Kaydet ve bağlantıyı test et", self._save_mail, primary=True))
        hb.addWidget(button("Mailleri şimdi çek", lambda: self.fetch_requested.emit()))
        hb.addWidget(button("Baştan çek", self._refetch))
        self.auto_fetch = QCheckBox("Uygulama açılınca mailleri çek")
        self.auto_fetch.setChecked(db.get_setting("acilista_cek", "1") == "1")
        self.auto_fetch.toggled.connect(lambda v: db.set_setting("acilista_cek", "1" if v else "0"))
        hb.addWidget(self.auto_fetch)
        hb.addStretch()
        f.addRow(hb)
        self.lay.addWidget(g)

        g = QGroupBox("Genel")
        f = QFormLayout(g)
        self.name = QLineEdit(db.get_setting("kullanici_adi", ""))
        self.name.setPlaceholderText("Paylaşım dosyalarında görünecek adın")
        self.name.editingFinished.connect(lambda: db.set_setting("kullanici_adi", self.name.text().strip()))
        self.income = QLineEdit(dialogs.amount_text(int(db.get_setting("aylik_gelir", "0") or 0)))
        self.income.setPlaceholderText("ör. 45.000")
        self.income.editingFinished.connect(self._save_income)
        f.addRow("Adın", self.name)
        f.addRow("Aylık gelir (₺)", self.income)
        self.lay.addWidget(g)

        g = QGroupBox("Tema")
        tv = QVBoxLayout(g)
        f = QHBoxLayout()
        self.theme = QComboBox()
        self.theme.setMinimumWidth(220)
        self._fill_themes(db.get_setting("tema", "Karanlık"))
        self.theme.currentTextChanged.connect(self._theme)
        f.addWidget(self.theme)
        f.addWidget(button("Özel temayı düzenle", self._custom_theme))
        f.addStretch()
        tv.addLayout(f)
        tv.addWidget(label("Tema galerisi RGB Studio ve diğer uygulamalarla ortaktır: buraya kaydettiğin tema "
                           "orada da seçilebilir. Arkadaşına tema kodunu gönderebilirsin.", "muted", wrap=True))
        f = QHBoxLayout()
        f.addWidget(button("Galeriye kaydet", self._gallery_save, kind="success"))
        f.addWidget(button("Tema kodunu kopyala", self._theme_copy_code))
        f.addWidget(button("Kod / dosyadan ekle", self._theme_import))
        f.addWidget(button("Galeriden sil", self._gallery_delete, kind="danger"))
        f.addWidget(button("Galeri klasörünü aç", self._gallery_open))
        f.addStretch()
        tv.addLayout(f)
        self.lay.addWidget(g)

        g = QGroupBox("Excel")
        f = QHBoxLayout(g)
        f.addWidget(button("Seçili ayı Excel'e aktar", lambda: self.export_requested.emit(), primary=True))
        self.auto_xl = QCheckBox("Her ay başında önceki ayı otomatik aktar (Belgeler\\FinansStudio)")
        self.auto_xl.setChecked(db.get_setting("otomatik_excel", "1") == "1")
        self.auto_xl.toggled.connect(lambda v: db.set_setting("otomatik_excel", "1" if v else "0"))
        f.addWidget(self.auto_xl)
        f.addStretch()
        self.lay.addWidget(g)

        g = QGroupBox("Güncelleme ve yedek")
        f = QFormLayout(g)
        from app.updater import DEFAULT_REPO
        self.repo = QLineEdit(db.get_setting("github_repo", DEFAULT_REPO))
        self.repo.editingFinished.connect(lambda: db.set_setting("github_repo", self.repo.text().strip()))
        f.addRow("GitHub deposu", self.repo)
        hb = QHBoxLayout()
        hb.addWidget(button("Güncellemeleri kontrol et", lambda: self.update_check_requested.emit()))
        hb.addWidget(button("Şimdi yedekle", self._backup))
        hb.addWidget(button("Yedekten geri yükle", self._restore))
        hb.addStretch()
        f.addRow(hb)
        f.addRow(label(f"Sürüm {VERSION}", "muted"))
        self.lay.addWidget(g)
        self.lay.addStretch()

    def _save_mail(self):
        from app.mail.imap_client import MailError, test_login
        addr = self.mail.text().strip()
        if not addr:
            error(self, "Gmail adresini yaz.")
            return
        self.db.set_setting("gmail_adres", addr)
        self.db.set_setting("ilk_cekme_gun", self.days.value())
        pw = self.pw.text().strip()
        if pw:
            try:
                self.secrets.set(addr, pw)
            except Exception as e:
                error(self, f"Şifre güvenli şekilde kaydedilemedi: {e}")
                return
        else:
            pw = self.secrets.get(addr)
            if not pw:
                error(self, "Uygulama şifresini yaz.")
                return
        try:
            test_login(addr, pw)
        except MailError as e:
            error(self, str(e))
            return
        self.pw.clear()
        info(self, "Bağlantı başarılı. Şifre güvenli şekilde kaydedildi.")

    def _refetch(self):
        if not confirm(self, "Okunamayan mailler silinip son " + str(self.days.value()) +
                       " günün mailleri yeniden çekilsin mi? Mevcut kayıtların çift olmaz."):
            return
        self.db.conn.execute("DELETE FROM review_mails WHERE status='bekliyor'")
        self.db.conn.execute("DELETE FROM settings WHERE key='son_mail_cekme'")
        self.db.conn.commit()
        self.db.set_setting("ilk_cekme_gun", self.days.value())
        self.fetch_requested.emit()

    def _save_income(self):
        t = self.income.text().strip()
        try:
            v = parse_tl(t) if t else 0
        except ValueError:
            error(self, "Geliri sayı olarak yaz.")
            return
        self.db.set_setting("aylik_gelir", v)
        self._changed()

    # ---------- tema ve ortak galeri ----------
    def _gallery(self) -> dict:
        try:
            gallery.seed_gallery()
            return gallery.list_themes()
        except OSError:
            return {}

    def _fill_themes(self, current: str):
        self.theme.blockSignals(True)
        self.theme.clear()
        self.theme.addItems(theme_names(self._gallery()) + [CUSTOM])
        current = ALIASES.get(current, current)
        if self.theme.findText(current) < 0:
            current = "Karanlık"
        self.theme.setCurrentText(current)
        self.theme.blockSignals(False)

    def _current_palette(self) -> dict:
        name = self.theme.currentText()
        return palette(name, self.db.get_json("ozel_tema", {}) if name == CUSTOM else None, self._gallery())

    def _theme(self, name):
        if not name:
            return
        self.db.set_setting("tema", name)
        self.theme_changed.emit()

    def _gallery_save(self):
        from PySide6.QtWidgets import QInputDialog
        cur = self.theme.currentText()
        name, ok = QInputDialog.getText(self, "Galeriye kaydet", "Temanın adı:",
                                        text="" if cur == CUSTOM else cur)
        name = name.strip()
        if not ok or not name:
            return
        if name in THEMES or name == CUSTOM:
            error(self, "Bu ad hazır bir temaya ait. Başka bir ad yaz.")
            return
        if name in self._gallery() and not confirm(self, f"'{name}' galeride var. Üzerine yazılsın mı?"):
            return
        try:
            path = gallery.save_theme(name, gallery.from_app_palette(self._current_palette()))
        except OSError as e:
            error(self, f"Tema kaydedilemedi: {e}")
            return
        self._fill_themes(name)
        self._theme(name)
        info(self, f"Tema galeriye kaydedildi:\n{path}")

    def _theme_copy_code(self):
        from PySide6.QtWidgets import QApplication
        name = self.theme.currentText()
        code = gallery.theme_to_code(name, gallery.from_app_palette(self._current_palette()))
        QApplication.clipboard().setText(code)
        info(self, "Tema kodu panoya kopyalandı. RGB Studio'ya ya da bir arkadaşına yapıştırabilirsin.")

    def _theme_import(self):
        from PySide6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getMultiLineText(
            self, "Tema ekle", "Tema kodunu yapıştır (boş bırakırsan dosya seçersin):")
        if not ok:
            return
        if not text.strip():
            path, _ = QFileDialog.getOpenFileName(self, "Tema dosyası seç", "", "Tema (*.json)")
            if not path:
                return
            try:
                from pathlib import Path
                text = Path(path).read_text(encoding="utf-8")
            except OSError as e:
                error(self, f"Dosya okunamadı: {e}")
                return
        try:
            name, cols = gallery.theme_from_text(text)
        except ValueError as e:
            error(self, str(e))
            return
        if name in THEMES or name == CUSTOM:
            name += " (paylaşılan)"
        gallery.save_theme(name, cols)
        self._fill_themes(name)
        self._theme(name)
        info(self, f"'{name}' galeriye eklendi ve seçildi.")

    def _gallery_delete(self):
        name = self.theme.currentText()
        if name not in self._gallery() or name in THEMES:
            info(self, "Yalnızca galeriden gelen temalar silinebilir. Önce listeden o temayı seç.")
            return
        if not confirm(self, f"'{name}' galeriden silinsin mi? Diğer uygulamalardan da kalkar."):
            return
        gallery.delete_theme(name)
        self._fill_themes("Karanlık")
        self._theme("Karanlık")

    def _gallery_open(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(gallery.gallery_dir())))

    def _custom_theme(self):
        cur = self._current_palette()
        d = dialogs.ThemeDialog(cur, self)
        if d.exec():
            self.db.set_json("ozel_tema", d.result_palette)
            if self.theme.currentText() != CUSTOM:
                self.theme.setCurrentText(CUSTOM)
            else:
                self.theme_changed.emit()

    def _backup(self):
        from app.paths import backup_dir
        p = self.db.backup(backup_dir())
        info(self, f"Yedek alındı:\n{p}")

    def _restore(self):
        from app.paths import backup_dir
        path, _ = QFileDialog.getOpenFileName(self, "Yedek seç", str(backup_dir()), "Yedek (*.db)")
        if path and confirm(self, "Mevcut veriler bu yedekle değiştirilecek. Önce otomatik yedek alınır. Devam?"):
            from pathlib import Path
            self.db.backup(backup_dir())
            self.db.restore(Path(path))
            self._changed()
