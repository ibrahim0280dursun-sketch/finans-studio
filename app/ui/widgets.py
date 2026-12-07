"""Ortak arayüz parçaları."""

from datetime import date

from PySide6.QtCore import QDate, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHeaderView, QLabel, QMessageBox,
                               QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from app.data.money import fmt_tl

from . import sort_keys

ID_ROLE = Qt.UserRole + 1
SORT_ROLE = Qt.UserRole + 2   # hücrenin sıralama anahtarı
ORDER_ROLE = Qt.UserRole + 3  # satırın ilk (doldurulduğu) sırası


def qdate(d: date | str) -> QDate:
    if isinstance(d, str):
        d = date.fromisoformat(d[:10])
    return QDate(d.year, d.month, d.day)


def pydate(q: QDate) -> date:
    return date(q.year(), q.month(), q.day())


def tr_date(iso: str | None) -> str:
    if not iso:
        return ""
    y, m, d = iso[:10].split("-")
    return f"{d}.{m}.{y}"


def label(text: str = "", obj: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if obj:
        lb.setObjectName(obj)
    lb.setWordWrap(wrap)
    return lb


class Card(QFrame):
    """Başlık + büyük değer gösteren özet kartı."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        self.title = label(title, "cardTitle")
        self.value = label("-", "cardValue")
        self.sub = label("", "muted")
        lay.addWidget(self.title)
        lay.addWidget(self.value)
        lay.addWidget(self.sub)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set(self, kurus: int, sub: str = "", tone: str | None = None):
        self.value.setText(fmt_tl(kurus))
        self.value.setObjectName("cardValue")
        style = ""
        if tone == "good":
            style = "color: #22c55e;"
        elif tone == "bad":
            style = "color: #ef4444;"
        self.value.setStyleSheet(style)
        self.sub.setText(sub)
        self.sub.setVisible(bool(sub))


class Panel(QFrame):
    """Başlıklı kart paneli; içine istediğin widget eklenir."""

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 12, 14, 12)
        self.lay.setSpacing(8)
        if title:
            self.lay.addWidget(label(title, "sectionTitle"))


class BarList(QWidget):
    """Etiket dağılımı için yatay çubuk listesi (ek kütüphane gerektirmez)."""

    ROW_H = 30

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[tuple[str, str, int]] = []
        self.text_color = QColor("#e6e8ef")
        self.track_color = QColor("#232736")
        self.setMinimumHeight(60)

    def set_colors(self, text: str, track: str):
        self.text_color = QColor(text)
        self.track_color = QColor(track)
        self.update()

    def set_rows(self, rows):
        self.rows = list(rows)
        self.setMinimumHeight(max(60, len(self.rows) * self.ROW_H + 8))
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.rows:
            p.setPen(self.text_color)
            p.drawText(self.rect(), Qt.AlignCenter, "Bu ay için kayıt yok")
            return
        w = self.width()
        name_w, amount_w = 110, 110
        bar_w = max(40, w - name_w - amount_w - 16)
        mx = max(abs(a) for _n, _c, a in self.rows) or 1
        f = QFont(self.font())
        p.setFont(f)
        for i, (name, color, amount) in enumerate(self.rows):
            y = 4 + i * self.ROW_H
            p.setPen(self.text_color)
            p.drawText(QRectF(0, y, name_w - 6, self.ROW_H - 6), Qt.AlignVCenter | Qt.AlignLeft, name)
            track = QRectF(name_w, y + 7, bar_w, self.ROW_H - 18)
            p.setPen(Qt.NoPen)
            p.setBrush(self.track_color)
            p.drawRoundedRect(track, 5, 5)
            fill = QRectF(name_w, y + 7, max(4, bar_w * abs(amount) / mx), self.ROW_H - 18)
            p.setBrush(QColor(color))
            p.drawRoundedRect(fill, 5, 5)
            p.setPen(self.text_color)
            p.drawText(QRectF(name_w + bar_w + 8, y, amount_w, self.ROW_H - 6),
                       Qt.AlignVCenter | Qt.AlignRight, fmt_tl(amount))


def make_table(headers: list[str], stretch_col: int | None = None) -> QTableWidget:
    """Başlığa tıklayınca sıralanan tablo: 1. tık A→Z / büyükten küçüğe, 2. tık tersi, 3. tık ilk sıra."""
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setAlternatingRowColors(True)
    t.setShowGrid(False)
    t.setWordWrap(False)
    h = t.horizontalHeader()
    h.setSectionResizeMode(QHeaderView.ResizeToContents)
    if stretch_col is not None:
        h.setSectionResizeMode(stretch_col, QHeaderView.Stretch)
    else:
        h.setStretchLastSection(True)
    h.setSectionsClickable(True)
    h.setSortIndicatorShown(False)
    h.setCursor(Qt.PointingHandCursor)
    h.setToolTip("Sıralamak için sütun başlığına tıkla (3. tık ilk sıraya döner)")
    t.setProperty("sort_state", None)
    h.sectionClicked.connect(lambda col, t=t: _header_clicked(t, col))
    return t


def _column_keys(t: QTableWidget, col: int) -> list:
    keys = []
    for r in range(t.rowCount()):
        it = t.item(r, col)
        keys.append(it.data(SORT_ROLE) if it is not None else None)
    return keys


def _header_clicked(t: QTableWidget, col: int):
    state = t.property("sort_state")
    state = tuple(state) if state else None
    numeric = sort_keys.numeric_column(_column_keys(t, col))
    t.setProperty("sort_state", sort_keys.next_state(state, col, numeric))
    apply_sort(t)


def apply_sort(t: QTableWidget):
    """Tablonun kayıtlı sıralamasını uygular (yoksa satırları ilk sırasına döndürür)."""
    state = t.property("sort_state")
    h = t.horizontalHeader()
    n = t.rowCount()
    if n == 0:
        h.setSortIndicatorShown(bool(state))
        if state:
            h.setSortIndicator(state[0], Qt.DescendingOrder if state[1] else Qt.AscendingOrder)
        return
    if state:
        col, desc = state
        order = sort_keys.sort_rows(_column_keys(t, col), descending=desc)
        h.setSortIndicatorShown(True)
        h.setSortIndicator(col, Qt.DescendingOrder if desc else Qt.AscendingOrder)
    else:
        first = [t.item(r, 0).data(ORDER_ROLE) if t.item(r, 0) is not None else r for r in range(n)]
        order = sorted(range(n), key=lambda r: first[r] if first[r] is not None else r)
        h.setSortIndicatorShown(False)
    if order == list(range(n)):
        return
    cols = t.columnCount()
    sel = set(selected_ids(t))
    rows = [[t.takeItem(r, c) for c in range(cols)] for r in range(n)]
    t.clearSelection()
    for new_r, old_r in enumerate(order):
        for c in range(cols):
            if rows[old_r][c] is not None:
                t.setItem(new_r, c, rows[old_r][c])
    if sel:
        for r in range(n):
            it = t.item(r, 0)
            if it is not None and it.data(ID_ROLE) in sel:
                t.selectRow(r)


def fill_table(t: QTableWidget, rows: list[list], ids: list | None = None,
               money_cols: tuple[int, ...] = ()):
    """rows: hücre değerleri; para sütunları kuruş (int) verilir, biçimlenir ve sağa yaslanır.
    Kullanıcı bir sütuna göre sıraladıysa yeni veriler de o sırayla gösterilir."""
    t.setSortingEnabled(False)
    t.setRowCount(len(rows))
    for r, values in enumerate(rows):
        for c, v in enumerate(values):
            if c in money_cols and isinstance(v, int):
                item = QTableWidgetItem(fmt_tl(v))
                item.setData(Qt.UserRole, v)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            else:
                item = QTableWidgetItem("" if v is None else str(v))
            item.setData(SORT_ROLE, sort_keys.sort_key(v))
            if c == 0:
                item.setData(ORDER_ROLE, r)
                if ids is not None:
                    item.setData(ID_ROLE, ids[r])
            t.setItem(r, c, item)
    apply_sort(t)


def selected_ids(t: QTableWidget) -> list:
    out = []
    for idx in t.selectionModel().selectedRows():
        item = t.item(idx.row(), 0)
        if item is not None and item.data(ID_ROLE) is not None:
            out.append(item.data(ID_ROLE))
    return out


def select_id(t: QTableWidget, row_id) -> bool:
    """Kimliği row_id olan satırı seçer (tablo sıralanmış olabilir); yoksa ilk satırı seçer."""
    for r in range(t.rowCount()):
        it = t.item(r, 0)
        if it is not None and it.data(ID_ROLE) == row_id:
            t.selectRow(r)
            return True
    if t.rowCount():
        t.selectRow(0)
    return False


def current_id(t: QTableWidget):
    """Seçili (ya da imleçteki) satırın kimliği; tablo sıralanmış olsa da doğru satırı verir."""
    r = t.currentRow()
    it = t.item(r, 0) if r >= 0 else None
    return it.data(ID_ROLE) if it is not None else None


def info(parent, text: str, title: str = "Finans Studio"):
    QMessageBox.information(parent, title, text)


def error(parent, text: str, title: str = "Hata"):
    QMessageBox.warning(parent, title, text)


def confirm(parent, text: str, title: str = "Emin misin?") -> bool:
    return QMessageBox.question(parent, title, text, QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) == QMessageBox.Yes
