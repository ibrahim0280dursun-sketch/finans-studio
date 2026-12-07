"""Kart limiti, avans hesabı ve kişilere bölme pencereleri."""

from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QLineEdit, QPushButton

from app.data.db import AVANS_KULLANIM, AVANS_ODEME, Database
from app.data.money import fmt_tl, parse_tl

from .dialogs import _Base, amount_text, date_edit, read_amount
from .widgets import error, pydate


def _opt_amount(parent, edit: QLineEdit) -> tuple[bool, int | None]:
    """Boş bırakılabilen tutar alanı: (geçerli mi, değer)."""
    txt = edit.text().strip()
    if not txt:
        return True, None
    try:
        v = parse_tl(txt)
        if v < 0:
            raise ValueError
        return True, v
    except ValueError:
        error(parent, "Tutarı sayı olarak yaz (ör. 125.000).")
        edit.setFocus()
        return False, None


class SplitDialog(_Base):
    """Bir tutarı kişilere tutar bazında böler. Kalan kısım kullanıcının kendisine kalır.

    Ör. 17.500 ₺ kredi taksiti: Beyti 6.000, Mirac 6.000 -> ben 5.500.
    """

    def __init__(self, db: Database, target: str, target_id: int, total: int, title: str,
                 per_month: bool = False, parent=None):
        super().__init__("Kişilere böl", parent)
        self.setMinimumWidth(460)
        self.db, self.target, self.target_id, self.total = db, target, target_id, total
        head = QLabel(f"{title}\n{'Aylık tutar' if per_month else 'Tutar'}: {fmt_tl(total, True)}"
                      + ("\nYazdığın tutarlar her ay için geçerlidir." if per_month else ""))
        head.setWordWrap(True)
        self.form.addRow(head)
        current = {s["person_id"]: s["amount_kurus"] for s in db.splits(target, target_id)}
        self.edits: dict[int, QLineEdit] = {}
        for p in db.people():
            e = QLineEdit(amount_text(current.get(p["id"])))
            e.setPlaceholderText("0")
            e.textChanged.connect(lambda _t: self._update())
            self.edits[p["id"]] = e
            self.form.addRow(p["name"], e)
        self.mine = QLabel()
        self.mine.setObjectName("sectionTitle")
        self.form.addRow("Bana kalan", self.mine)
        row = QHBoxLayout()
        eq = QPushButton("Herkese eşit böl (ben dahil)")
        eq.clicked.connect(self._equal)
        clr = QPushButton("Temizle")
        clr.clicked.connect(lambda: [e.clear() for e in self.edits.values()])
        row.addWidget(eq)
        row.addWidget(clr)
        self.form.addRow(row)
        self._update()

    def _values(self) -> dict[int, int] | None:
        out = {}
        for pid, e in self.edits.items():
            txt = e.text().strip()
            if not txt:
                continue
            try:
                v = parse_tl(txt)
            except ValueError:
                return None
            if v < 0:
                return None
            out[pid] = v
        return out

    def _update(self):
        vals = self._values()
        if vals is None:
            self.mine.setText("—  (tutarları sayı olarak yaz)")
            return
        rest = self.total - sum(vals.values())
        self.mine.setText(fmt_tl(rest, True) + ("   ⚠ paylar tutarı aşıyor" if rest < 0 else ""))

    def _equal(self):
        n = len(self.edits) + 1
        share = self.total // n
        for e in self.edits.values():
            e.setText(amount_text(share))

    def save(self) -> bool:
        vals = self._values()
        if vals is None:
            error(self, "Tutarları sayı olarak yaz (ör. 6.000).")
            return False
        if sum(vals.values()) > self.total:
            error(self, "Payların toplamı tutarı geçemez.")
            return False
        self.db.set_splits(self.target, self.target_id, vals)
        return True


class CardDialog(_Base):
    """Kart adı, limiti ve bankadaki güncel kullanılabilir limit."""

    def __init__(self, db: Database, card=None, parent=None):
        super().__init__("Kartı düzenle" if card else "Yeni kart", parent)
        self.db, self.card = db, card
        self.no = QLineEdit(card["card"] if card else "")
        self.no.setPlaceholderText("son 4 hane")
        self.no.setMaxLength(4)
        self.no.setEnabled(card is None)
        self.name = QLineEdit((card["name"] or "") if card else "")
        self.name.setPlaceholderText("ör. Bonus, Shop&Fly")
        self.limit = QLineEdit(amount_text(card["limit_kurus"]) if card else "")
        self.avail = QLineEdit()
        self.avail.setPlaceholderText("bankada gördüğün kullanılabilir limit (isteğe bağlı)")
        self.avail_date = date_edit()
        self.form.addRow("Kart (son 4 hane)", self.no)
        self.form.addRow("Ad", self.name)
        self.form.addRow("Kart limiti (₺)", self.limit)
        self.form.addRow("Kullanılabilir limit (₺)", self.avail)
        self.form.addRow("Bu bilginin tarihi", self.avail_date)
        hint = QLabel("Kullanılabilir limiti yazarsan uygulama bu tarihten sonraki harcamaları düşerek "
                      "güncel kalanı hesaplar. Ekstre ya da bildirim maili geldikçe kendiliğinden güncellenir.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        self.form.addRow(hint)

    def save(self) -> bool:
        no = self.no.text().strip()
        if not (len(no) == 4 and no.isdigit()):
            error(self, "Kartın son 4 hanesini yaz.")
            return False
        ok, limit = _opt_amount(self, self.limit)
        if not ok:
            return False
        ok, avail = _opt_amount(self, self.avail)
        if not ok:
            return False
        self.db.upsert_card(no, name=self.name.text().strip() or None, limit_kurus=limit)
        if avail is not None:
            self.db.upsert_card(no, avail_kurus=avail, avail_date=pydate(self.avail_date.date()).isoformat(),
                                avail_source="elle")
        return True


class AdvanceDialog(_Base):
    """Açık avans (ek hesap / KMH) tanımı."""

    def __init__(self, db: Database, acc=None, parent=None):
        super().__init__("Avans hesabını düzenle" if acc else "Yeni avans hesabı", parent)
        self.db, self.acc = db, acc
        self.name = QLineEdit(acc["name"] if acc else "Açık avans")
        self.bank = QLineEdit(acc["bank"] if acc else "Garanti BBVA")
        self.limit = QLineEdit(amount_text(acc["limit_kurus"]) if acc else "")
        self.rate = QDoubleSpinBox()
        self.rate.setRange(0, 20)
        self.rate.setDecimals(2)
        self.rate.setSuffix(" %")
        self.rate.setValue((acc["monthly_rate"] or 0) if acc else 0)
        self.form.addRow("Ad", self.name)
        self.form.addRow("Banka", self.bank)
        self.form.addRow("Limit (₺)", self.limit)
        self.form.addRow("Aylık faiz", self.rate)
        self.debt = None
        if acc is None:
            self.debt = QLineEdit()
            self.debt.setPlaceholderText("şu anki borç, yoksa boş bırak")
            self.form.addRow("Güncel borç (₺)", self.debt)

    def save(self) -> bool:
        if not self.name.text().strip():
            error(self, "Ad yaz.")
            return False
        limit = read_amount(self, self.limit)
        if limit is None:
            return False
        rate = self.rate.value() or None
        if self.acc:
            self.db.update_advance(self.acc["id"], name=self.name.text().strip(), bank=self.bank.text().strip(),
                                   limit_kurus=limit, monthly_rate=rate)
            return True
        ok, debt = _opt_amount(self, self.debt)
        if not ok:
            return False
        acc_id = self.db.add_advance(self.name.text(), limit, self.bank.text().strip() or "Banka", rate)
        if debt:
            from datetime import date
            self.db.add_advance_move(acc_id, date.today().isoformat(), debt, AVANS_KULLANIM, "Başlangıç borcu")
        return True


class AdvanceMoveDialog(_Base):
    def __init__(self, db: Database, acc_id: int, kind: str = AVANS_KULLANIM, parent=None):
        super().__init__("Avans kullanımı" if kind == AVANS_KULLANIM else "Avansa ödeme", parent)
        self.db, self.acc_id = db, acc_id
        self.kind = QComboBox()
        self.kind.addItem("Kullandım (borç artar)", AVANS_KULLANIM)
        self.kind.addItem("Ödedim (borç düşer)", AVANS_ODEME)
        self.kind.setCurrentIndex(0 if kind == AVANS_KULLANIM else 1)
        self.amount = QLineEdit()
        self.date = date_edit()
        self.note = QLineEdit()
        self.form.addRow("Tür", self.kind)
        self.form.addRow("Tutar (₺)", self.amount)
        self.form.addRow("Tarih", self.date)
        self.form.addRow("Not", self.note)

    def save(self) -> bool:
        amt = read_amount(self, self.amount)
        if amt is None:
            return False
        self.db.add_advance_move(self.acc_id, pydate(self.date.date()).isoformat(), amt, self.kind.currentData(),
                                 self.note.text().strip() or None)
        return True
