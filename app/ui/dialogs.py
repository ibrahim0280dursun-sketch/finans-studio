"""Ekleme / düzenleme pencereleri."""

from datetime import date

from PySide6.QtCore import QDate
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
                               QFormLayout, QLineEdit, QPushButton, QSpinBox, QVBoxLayout)

from app.data.db import TURLER, VERDIM, Database
from app.data.money import fmt_tl, parse_tl
from app.theme.themes import BUTTON_DEFAULTS, PALETTE_KEYS

from .widgets import error, pydate, qdate


def date_edit(d: date | str | None = None) -> QDateEdit:
    e = QDateEdit()
    e.setCalendarPopup(True)
    e.setDisplayFormat("dd.MM.yyyy")
    e.setDate(qdate(d) if d else QDate.currentDate())
    return e


def amount_text(kurus: int | None) -> str:
    if not kurus:
        return ""
    return fmt_tl(kurus, decimals=True).replace(" ₺", "")


def read_amount(parent, edit: QLineEdit, required: bool = True) -> int | None:
    txt = edit.text().strip()
    if not txt and not required:
        return 0
    try:
        v = parse_tl(txt)
        if v <= 0:
            raise ValueError
        return v
    except ValueError:
        error(parent, "Tutarı sayı olarak yaz (ör. 1.250,50).")
        edit.setFocus()
        return None


def tag_combo(db: Database, current: int | None = None, allow_none: bool = True) -> QComboBox:
    cb = QComboBox()
    if allow_none:
        cb.addItem("— Etiket yok —", None)
    for t in db.tags():
        cb.addItem(t["name"], t["id"])
    if current is not None:
        i = cb.findData(current)
        if i >= 0:
            cb.setCurrentIndex(i)
    return cb


def person_combo(db: Database, current: int | None = None, allow_none: bool = True) -> QComboBox:
    cb = QComboBox()
    if allow_none:
        cb.addItem("— Kimse (benim) —", None)
    for p in db.people():
        cb.addItem(p["name"], p["id"])
    if current is not None:
        i = cb.findData(current)
        if i >= 0:
            cb.setCurrentIndex(i)
    return cb


class _Base(QDialog):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        self.outer = QVBoxLayout(self)
        self.form = QFormLayout()
        self.outer.addLayout(self.form)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Kaydet")
        self.buttons.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        self.buttons.accepted.connect(self._ok)
        self.buttons.rejected.connect(self.reject)
        self.outer.addWidget(self.buttons)

    def _ok(self):
        if self.save():
            self.accept()

    def save(self) -> bool:  # alt sınıflar doldurur
        return True


class TransactionDialog(_Base):
    def __init__(self, db: Database, tx=None, parent=None, preset: dict | None = None):
        super().__init__("İşlemi düzenle" if tx else "Yeni işlem", parent)
        self.db, self.tx = db, tx
        p = preset or {}
        self.date = date_edit(tx["date"] if tx else p.get("date"))
        self.desc = QLineEdit(tx["description"] if tx else p.get("description", ""))
        self.amount = QLineEdit(amount_text(tx["amount_kurus"] if tx else p.get("amount_kurus")))
        self.amount.setPlaceholderText("ör. 1.250,50")
        self.kind = QComboBox()
        for k, v in TURLER.items():
            self.kind.addItem(v, k)
        self.kind.setCurrentIndex(max(0, self.kind.findData(tx["kind"] if tx else p.get("kind", "harcama"))))
        self.tag = tag_combo(db, tx["tag_id"] if tx else None)
        self.person = person_combo(db, tx["person_id"] if tx else None)
        self.note = QLineEdit((tx["note"] or "") if tx else p.get("note", ""))
        self.form.addRow("Tarih", self.date)
        self.form.addRow("Açıklama", self.desc)
        self.form.addRow("Tutar (₺)", self.amount)
        self.form.addRow("Tür", self.kind)
        self.form.addRow("Etiket", self.tag)
        self.form.addRow("Kimin harcaması", self.person)
        self.form.addRow("Not", self.note)
        self.mail_id = p.get("mail_id")

    def save(self) -> bool:
        if not self.desc.text().strip():
            error(self, "Açıklama yaz.")
            return False
        amt = read_amount(self, self.amount)
        if amt is None:
            return False
        fields = dict(date=pydate(self.date.date()).isoformat(), description=self.desc.text().strip(),
                      amount_kurus=amt, kind=self.kind.currentData(), tag_id=self.tag.currentData(),
                      person_id=self.person.currentData(), note=self.note.text().strip() or None)
        if self.tx:
            self.db.update_transaction(self.tx["id"], **fields)
        else:
            self.db.add_transaction(fields.pop("date"), fields.pop("description"), fields.pop("amount_kurus"),
                                    fields.pop("kind"), source="mail" if self.mail_id else "elle",
                                    mail_id=self.mail_id, auto_tag=fields["tag_id"] is None, **fields)
        return True


class PersonMoveDialog(_Base):
    def __init__(self, db: Database, kind: str = VERDIM, person_id: int | None = None, parent=None):
        super().__init__("Para verdim" if kind == VERDIM else "Geri aldım", parent)
        self.db, self.kind = db, kind
        self.person = person_combo(db, person_id, allow_none=False)
        self.amount = QLineEdit()
        self.amount.setPlaceholderText("ör. 2.000")
        self.date = date_edit()
        self.method = QComboBox()
        self.method.addItems(["nakit", "havale/EFT", "diğer"])
        self.note = QLineEdit()
        self.form.addRow("Kişi", self.person)
        self.form.addRow("Tutar (₺)", self.amount)
        self.form.addRow("Tarih", self.date)
        self.form.addRow("Yöntem", self.method)
        self.form.addRow("Not", self.note)

    def save(self) -> bool:
        if self.person.currentData() is None:
            error(self, "Önce Kişiler sekmesinden bir kişi ekle.")
            return False
        amt = read_amount(self, self.amount)
        if amt is None:
            return False
        self.db.add_person_move(self.person.currentData(), pydate(self.date.date()).isoformat(), amt,
                                self.kind, self.method.currentText(), self.note.text().strip())
        return True


class PlanDialog(_Base):
    def __init__(self, db: Database, plan=None, parent=None):
        super().__init__("Taksiti düzenle" if plan else "Yeni taksitli alışveriş", parent)
        self.db, self.plan = db, plan
        self.desc = QLineEdit(plan["description"] if plan else "")
        self.total = QLineEdit(amount_text(plan["total_kurus"]) if plan else "")
        self.count = QSpinBox()
        self.count.setRange(1, 60)
        self.count.setValue(plan["count"] if plan else 3)
        self.first = date_edit(plan["first_date"] if plan else None)
        self.tag = tag_combo(db, plan["tag_id"] if plan else None)
        self.person = person_combo(db, plan["person_id"] if plan else None)
        self.form.addRow("Açıklama", self.desc)
        self.form.addRow("Toplam tutar (₺)", self.total)
        self.form.addRow("Taksit sayısı", self.count)
        self.form.addRow("İlk taksit tarihi", self.first)
        self.form.addRow("Etiket", self.tag)
        self.form.addRow("Kimin", self.person)

    def save(self) -> bool:
        if not self.desc.text().strip():
            error(self, "Açıklama yaz.")
            return False
        total = read_amount(self, self.total)
        if total is None:
            return False
        n = self.count.value()
        vals = dict(description=self.desc.text().strip(), total_kurus=total, count=n,
                    monthly_kurus=round(total / n), first_date=pydate(self.first.date()).isoformat(),
                    tag_id=self.tag.currentData(), person_id=self.person.currentData())
        if self.plan:
            self.db.update_plan(self.plan["id"], **vals)
        else:
            self.db.add_plan(vals["description"], total, n, vals["first_date"], person_id=vals["person_id"],
                             tag_id=vals["tag_id"])
        return True


class LoanDialog(_Base):
    def __init__(self, db: Database, loan=None, parent=None):
        super().__init__("Krediyi düzenle" if loan else "Yeni kredi", parent)
        self.db, self.loan = db, loan
        self.bank = QLineEdit(loan["bank"] if loan else "Garanti BBVA")
        self.desc = QLineEdit(loan["description"] if loan else "")
        self.desc.setPlaceholderText("ör. İhtiyaç kredisi")
        self.monthly = QLineEdit(amount_text(loan["monthly_kurus"]) if loan else "")
        self.count = QSpinBox()
        self.count.setRange(1, 240)
        self.count.setValue(loan["term_count"] if loan else 12)
        self.first = date_edit(loan["first_date"] if loan else None)
        self.principal = QLineEdit(amount_text(loan["principal_kurus"]) if loan else "")
        self.principal.setPlaceholderText("isteğe bağlı")
        self.form.addRow("Banka", self.bank)
        self.form.addRow("Açıklama", self.desc)
        self.form.addRow("Aylık taksit (₺)", self.monthly)
        self.form.addRow("Vade (ay)", self.count)
        self.form.addRow("İlk ödeme tarihi", self.first)
        self.form.addRow("Çekilen tutar (₺)", self.principal)

    def save(self) -> bool:
        if not self.desc.text().strip():
            error(self, "Açıklama yaz.")
            return False
        m = read_amount(self, self.monthly)
        if m is None:
            return False
        pr = read_amount(self, self.principal, required=False)
        if pr is None:
            return False
        vals = dict(description=self.desc.text().strip(), monthly_kurus=m, term_count=self.count.value(),
                    first_date=pydate(self.first.date()).isoformat(), principal_kurus=pr,
                    bank=self.bank.text().strip() or "Banka")
        if self.loan:
            self.db.update_loan(self.loan["id"], **vals)
        else:
            self.db.add_loan(vals["description"], m, vals["term_count"], vals["first_date"], pr, vals["bank"])
        return True


class ColorButton(QPushButton):
    def __init__(self, color: str = "#8b5cf6", parent=None):
        super().__init__(parent)
        self.clicked.connect(self._pick)
        self.set_color(color)

    def set_color(self, color: str):
        self.color = color
        self.setText(color)
        self.setStyleSheet(f"background: {color}; color: white; font-weight: 600;")

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.color), self, "Renk seç")
        if c.isValid():
            self.set_color(c.name())


class TagDialog(_Base):
    KINDS = [("her_ikisi", "Harcama ve ödeme"), ("harcama", "Harcama"), ("odeme", "Ödeme")]

    def __init__(self, db: Database, tag=None, parent=None):
        super().__init__("Etiketi düzenle" if tag else "Yeni etiket", parent)
        self.db, self.tag = db, tag
        self.name = QLineEdit(tag["name"] if tag else "")
        self.color = ColorButton(tag["color"] if tag else "#8b5cf6")
        self.kind = QComboBox()
        for k, v in self.KINDS:
            self.kind.addItem(v, k)
        if tag:
            self.kind.setCurrentIndex(max(0, self.kind.findData(tag["kind"])))
        self.form.addRow("Ad", self.name)
        self.form.addRow("Renk", self.color)
        self.form.addRow("Tür", self.kind)

    def save(self) -> bool:
        name = self.name.text().strip()
        if not name:
            error(self, "Etiket adı yaz.")
            return False
        try:
            if self.tag:
                self.db.update_tag(self.tag["id"], name, self.color.color, self.kind.currentData())
            else:
                self.db.add_tag(name, self.color.color, self.kind.currentData())
        except Exception:
            error(self, "Bu isimde bir etiket zaten var.")
            return False
        return True


class RuleDialog(_Base):
    def __init__(self, db: Database, parent=None, pattern: str = ""):
        super().__init__("Otomatik etiket kuralı", parent)
        self.db = db
        self.pattern = QLineEdit(pattern)
        self.pattern.setPlaceholderText("Açıklamada geçen kelime, ör. MIGROS")
        self.tag = tag_combo(db, allow_none=False)
        self.form.addRow("Açıklama içeriyorsa", self.pattern)
        self.form.addRow("Bu etiketi ver", self.tag)

    def save(self) -> bool:
        if not self.pattern.text().strip():
            error(self, "Bir kelime yaz.")
            return False
        self.db.add_rule(self.pattern.text(), self.tag.currentData())
        return True


class PersonDialog(_Base):
    def __init__(self, db: Database, person=None, parent=None):
        super().__init__("Kişiyi düzenle" if person else "Yeni kişi", parent)
        self.db, self.person = db, person
        self.name = QLineEdit(person["name"] if person else "")
        self.color = ColorButton(person["color"] if person else "#22c55e")
        self.form.addRow("Ad", self.name)
        self.form.addRow("Renk", self.color)

    def save(self) -> bool:
        name = self.name.text().strip()
        if not name:
            error(self, "Ad yaz.")
            return False
        if self.person:
            self.db.rename_person(self.person["id"], name, self.color.color)
        else:
            self.db.add_person(name, self.color.color)
        return True


class ThemeDialog(_Base):
    def __init__(self, current: dict, parent=None):
        super().__init__("Özel tema", parent)
        self.buttons_by_key = {}
        for key, title in PALETTE_KEYS.items():
            b = ColorButton(current.get(key, "#000000"))
            self.buttons_by_key[key] = b
            self.form.addRow(title, b)
        # Düğme görünümü (RGB Studio'daki tema düzenleyiciyle aynı ayarlar)
        self.spins = {}
        for key, title, lo, hi in BUTTON_OPTS:
            sp = QSpinBox()
            sp.setRange(lo, hi)
            sp.setValue(int(current.get(key, BUTTON_DEFAULTS[key])))
            self.spins[key] = sp
            self.form.addRow(title, sp)
        self.result_palette: dict = {}

    def save(self) -> bool:
        self.result_palette = {k: b.color for k, b in self.buttons_by_key.items()}
        self.result_palette.update({k: sp.value() for k, sp in self.spins.items()})
        return True


BUTTON_OPTS = (("hover", "Düğme: üzerine gelince açılma (%)", 0, 60),
               ("press", "Düğme: tıklayınca koyulaşma (%)", 0, 60),
               ("outline", "Düğme çerçevesi (px)", 0, 6),
               ("radius", "Köşe yuvarlaklığı (px)", 0, 16))
