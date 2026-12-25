"""Excel'e aktarma: sade, okunaklı sayfalar. openpyxl yalnızca aktarırken yüklenir: programın açılışını bekletmesin."""

from datetime import date
from pathlib import Path

from app.data import calc
from app.data.db import TURLER, Database
from app.data.money import month_bounds, month_label

TL_FMT = '#,##0.00 "₺"'


def _tl(k: int) -> float:
    return round(k / 100, 2)


def _header(ws, row: int, values: list[str]):
    from openpyxl.styles import Alignment, Font, PatternFill
    for i, v in enumerate(values, 1):
        c = ws.cell(row=row, column=i, value=v)
        c.fill = PatternFill("solid", fgColor="6D28D9")
        c.font = Font(bold=True, color="FFFFFF")
        c.alignment = Alignment(horizontal="center")


def _widths(ws, widths: list[int]):
    from openpyxl.utils import get_column_letter
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _money_cols(ws, cols: list[int], start_row: int):
    for row in ws.iter_rows(min_row=start_row):
        for c in row:
            if c.column in cols and isinstance(c.value, (int, float)):
                c.number_format = TL_FMT


def export_month(db: Database, year: int, month: int, path: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()

    # --- Bu Ay ---
    ws = wb.active
    ws.title = "Bu Ay"
    s = calc.month_summary(db, year, month)
    ws["A1"] = f"{month_label(year, month)} özeti"
    ws["A1"].font = Font(bold=True, size=14)
    rows = [("Gelir", s.gelir), ("Harcama (senin payın)", s.harcama), ("Ödeme (senin payın)", s.odeme), ("Kalan", s.kalan),
            ("Kişiler adına ödenen", s.kisiler_adina), ("Kişilere verilen (net)", s.kisilere_net)]
    for i, (k, v) in enumerate(rows, 3):
        ws.cell(row=i, column=1, value=k).font = Font(bold=(k == "Kalan"))
        ws.cell(row=i, column=2, value=_tl(v))
    r = 10
    ws.cell(row=r - 1, column=1, value="Etiketlere göre").font = Font(bold=True)
    _header(ws, r, ["Etiket", "Tutar"])
    for i, (name, _c, amt) in enumerate(calc.tag_breakdown(db, year, month), r + 1):
        ws.cell(row=i, column=1, value=name)
        ws.cell(row=i, column=2, value=_tl(amt))
    r = ws.max_row + 3
    ws.cell(row=r - 1, column=1, value="Kişiler").font = Font(bold=True)
    _header(ws, r, ["Kişi", "Bu ay kart", "Verdim", "Geri aldım", "Bu ay net", "Toplam borç"])
    for i, b in enumerate(calc.person_balances(db, year, month), r + 1):
        for j, v in enumerate([b.name, _tl(b.kart), _tl(b.verdim), _tl(b.aldim), _tl(b.bu_ay), _tl(b.toplam)], 1):
            ws.cell(row=i, column=j, value=v)
    _money_cols(ws, [2, 3, 4, 5, 6], 3)
    _widths(ws, [26, 16, 14, 14, 14, 16])

    # --- Borçlar ---
    ws = wb.create_sheet("Borçlar")
    _header(ws, 1, ["Tür", "Açıklama", "Kişi", "Toplam", "Aylık", "Ödenen/Toplam", "Kalan tutar", "Bitiş"])
    for i, d in enumerate(calc.debt_statuses(db), 2):
        vals = ["Taksit" if d.kind == "taksit" else "Kredi", d.description, d.person_name or "",
                _tl(d.total), _tl(d.monthly), f"{d.paid_count}/{d.count}", _tl(d.remaining_amount),
                d.end_date.strftime("%d.%m.%Y")]
        for j, v in enumerate(vals, 1):
            ws.cell(row=i, column=j, value=v)
    r = ws.max_row + 3
    ws.cell(row=r - 1, column=1, value="Önümüzdeki 12 ay").font = Font(bold=True)
    _header(ws, r, ["Ay", "Taksitler", "Krediler", "Toplam"])
    for i, (y, m, tk, kr) in enumerate(calc.forward_schedule(db, year, month, 12), r + 1):
        for j, v in enumerate([month_label(y, m), _tl(tk), _tl(kr), _tl(tk + kr)], 1):
            ws.cell(row=i, column=j, value=v)
    _money_cols(ws, [2, 3, 4, 5, 7], 2)
    _widths(ws, [16, 34, 14, 14, 14, 14, 14, 12])

    # --- Kişi hareketleri ---
    ws = wb.create_sheet("Kişi hareketleri")
    _header(ws, 1, ["Tarih", "Kişi", "Tür", "Tutar", "Yöntem", "Not"])
    for i, m in enumerate(db.person_moves(), 2):
        vals = [m["date"], m["person_name"], "Para verdim" if m["kind"] == "verdim" else "Geri aldım",
                _tl(m["amount_kurus"]), m["method"], m["note"] or ""]
        for j, v in enumerate(vals, 1):
            ws.cell(row=i, column=j, value=v)
    _money_cols(ws, [4], 2)
    _widths(ws, [12, 16, 14, 14, 10, 30])

    # --- Kayıtlar (seçili ay) ---
    ws = wb.create_sheet("Kayıtlar")
    _header(ws, 1, ["Tarih", "Açıklama", "Tür", "Tutar", "Etiket", "Kişi", "Kart", "Kaynak", "Not"])
    start, end = month_bounds(year, month)
    for i, t in enumerate(db.transactions(start, end), 2):
        vals = [t["date"], t["description"], TURLER.get(t["kind"], t["kind"]), _tl(t["amount_kurus"]),
                t["tag_name"] or "", t["person_name"] or "", t["card"] or "", t["source"], t["note"] or ""]
        for j, v in enumerate(vals, 1):
            ws.cell(row=i, column=j, value=v)
    _money_cols(ws, [4], 2)
    _widths(ws, [12, 34, 16, 14, 14, 14, 8, 10, 24])
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def maybe_auto_export(db: Database, folder: Path, today: date | None = None) -> Path | None:
    """Ayar açıksa, yeni ay başladığında bir önceki ayı bir kez Excel'e aktarır."""
    if db.get_setting("otomatik_excel", "1") != "1":
        return None
    today = today or date.today()
    prev_y, prev_m = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    key = f"{prev_y:04d}-{prev_m:02d}"
    if db.get_setting("son_otomatik_excel") == key:
        return None
    if not (db.transactions(*month_bounds(prev_y, prev_m)) or db.plans() or db.loans()):
        return None                   # yeni kullanıcı: boş dosya yazılmaz, o ayın mailleri gelirse sonraki açılışta yazılır
    path = export_month(db, prev_y, prev_m, folder / f"FinansStudio-{key}.xlsx")
    db.set_setting("son_otomatik_excel", key)
    return path
