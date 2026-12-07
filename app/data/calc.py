"""Hesaplamalar: aylık özet, etiket dağılımı, kişi borçları, ileriye dönük takvim.

Kurallar:
- Taksitli alışverişler "taksit planı" olarak tutulur; o aya düşen taksit o ayın harcamasıdır.
- Kart borcu ödemesi (kart_odemesi) toplamlara katılmaz; harcama zaten sayıldı, çift sayım olmasın.
- Kalan = Gelir - Harcama - Ödeme - (kişilere verilen - kişilerden geri alınan)
"""

import re
from dataclasses import dataclass, field
from datetime import date

from .db import GELIR, HARCAMA, IADE, ODEME, VERDIM, Database
from .money import add_months, month_bounds, month_key


def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


def plan_dates(first_date: str, count: int) -> list[date]:
    start = _d(first_date)
    return [add_months(start, i) for i in range(count)]


def plan_amount_for(plan, i: int) -> int:
    """i. taksitin tutarı. Son taksit yuvarlama farkını kapatır."""
    if i < plan["count"] - 1:
        return plan["monthly_kurus"]
    rest = plan["total_kurus"] - plan["monthly_kurus"] * (plan["count"] - 1)
    return rest if rest > 0 else plan["monthly_kurus"]


@dataclass
class DueItem:
    kind: str           # 'taksit' | 'kredi'
    ref_id: int
    description: str
    amount: int
    due: date
    no: int             # kaçıncı taksit (1'den)
    count: int
    tag_name: str | None = None
    tag_color: str | None = None
    person_id: int | None = None
    person_name: str | None = None


def dues_in_month(db: Database, year: int, month: int) -> list[DueItem]:
    key = f"{year:04d}-{month:02d}"
    tag_colors = {t["id"]: t["color"] for t in db.tags()}
    out: list[DueItem] = []
    for pl in db.plans():
        for i, d in enumerate(plan_dates(pl["first_date"], pl["count"])):
            if month_key(d) == key:
                out.append(DueItem("taksit", pl["id"], pl["description"], plan_amount_for(pl, i), d,
                                   i + 1, pl["count"], pl["tag_name"], tag_colors.get(pl["tag_id"]),
                                   pl["person_id"], pl["person_name"]))
    for ln in db.loans():
        for i, d in enumerate(plan_dates(ln["first_date"], ln["term_count"])):
            if month_key(d) == key:
                out.append(DueItem("kredi", ln["id"], f'{ln["bank"]} - {ln["description"]}',
                                   ln["monthly_kurus"], d, i + 1, ln["term_count"], "Kredi"))
    out.sort(key=lambda x: x.due)
    return out


@dataclass
class MonthSummary:
    year: int
    month: int
    gelir: int = 0
    harcama: int = 0
    odeme: int = 0
    kisilere_net: int = 0
    kalan: int = 0
    dues: list = field(default_factory=list)


def month_summary(db: Database, year: int, month: int) -> MonthSummary:
    start, end = month_bounds(year, month)
    s = MonthSummary(year, month)
    s.gelir = int(db.get_setting("aylik_gelir", "0") or 0)
    for t in db.transactions(start, end):
        k = t["kind"]
        if k == GELIR:
            s.gelir += t["amount_kurus"]
        elif k == HARCAMA and t["plan_id"] is None:
            s.harcama += t["amount_kurus"]
        elif k == IADE:
            s.harcama -= t["amount_kurus"]
        elif k == ODEME:
            s.odeme += t["amount_kurus"]
    s.dues = dues_in_month(db, year, month)
    for d in s.dues:
        if d.kind == "taksit":
            s.harcama += d.amount
        else:
            s.odeme += d.amount
    for m in db.person_moves():
        if start <= m["date"] <= end:
            s.kisilere_net += m["amount_kurus"] if m["kind"] == VERDIM else -m["amount_kurus"]
    s.kalan = s.gelir - s.harcama - s.odeme - s.kisilere_net
    return s


def tag_breakdown(db: Database, year: int, month: int) -> list[tuple[str, str, int]]:
    """[(etiket, renk, tutar)] büyükten küçüğe. Etiketsizler 'Etiketsiz'."""
    start, end = month_bounds(year, month)
    totals: dict[str, list] = {}

    def add(name, color, amount):
        name = name or "Etiketsiz"
        color = color or "#94a3b8"
        if name not in totals:
            totals[name] = [color, 0]
        totals[name][1] += amount

    for t in db.transactions(start, end):
        if t["kind"] in (HARCAMA, ODEME) and t["plan_id"] is None:
            add(t["tag_name"], t["tag_color"], t["amount_kurus"])
        elif t["kind"] == IADE:
            add(t["tag_name"], t["tag_color"], -t["amount_kurus"])
    kredi_color = next((t["color"] for t in db.tags() if t["name"] == "Kredi"), "#64748b")
    for d in dues_in_month(db, year, month):
        if d.kind == "taksit":
            add(d.tag_name, d.tag_color, d.amount)
        else:
            add("Kredi", kredi_color, d.amount)
    rows = [(n, c, a) for n, (c, a) in totals.items() if a != 0]
    rows.sort(key=lambda r: r[2], reverse=True)
    return rows


@dataclass
class PersonBalance:
    person_id: int
    name: str
    color: str
    bu_ay: int          # bu ay oluşan net borç
    toplam: int         # ay sonuna kadar toplam net borç
    kart: int = 0       # bu ay kartımdan harcadığı
    verdim: int = 0
    aldim: int = 0


def person_balances(db: Database, year: int, month: int, include_inactive: bool = False) -> list[PersonBalance]:
    start, end = month_bounds(year, month)
    out = []
    plans = db.plans()
    for p in db.people(include_inactive):
        pid = p["id"]
        b = PersonBalance(pid, p["name"], p["color"], 0, 0)
        for t in db.transactions(end=end, person_id=pid):
            if t["kind"] == HARCAMA and t["plan_id"] is None:
                amt = t["amount_kurus"]
            elif t["kind"] == IADE:
                amt = -t["amount_kurus"]
            else:
                continue
            b.toplam += amt
            if t["date"] >= start:
                b.kart += amt
        for pl in plans:
            if pl["person_id"] != pid:
                continue
            for i, d in enumerate(plan_dates(pl["first_date"], pl["count"])):
                ds = d.isoformat()
                if ds <= end:
                    amt = plan_amount_for(pl, i)
                    b.toplam += amt
                    if ds >= start:
                        b.kart += amt
        for m in db.person_moves(pid):
            if m["date"] > end:
                continue
            sign = 1 if m["kind"] == VERDIM else -1
            b.toplam += sign * m["amount_kurus"]
            if m["date"] >= start:
                if m["kind"] == VERDIM:
                    b.verdim += m["amount_kurus"]
                else:
                    b.aldim += m["amount_kurus"]
        b.bu_ay = b.kart + b.verdim - b.aldim
        out.append(b)
    return out


def forward_schedule(db: Database, start_year: int, start_month: int, months: int = 12):
    """İleriye dönük aylık yük: [(yıl, ay, taksit_toplam, kredi_toplam)]"""
    out = []
    d = date(start_year, start_month, 1)
    for i in range(months):
        m = add_months(d, i)
        dues = dues_in_month(db, m.year, m.month)
        tk = sum(x.amount for x in dues if x.kind == "taksit")
        kr = sum(x.amount for x in dues if x.kind == "kredi")
        out.append((m.year, m.month, tk, kr))
    return out


@dataclass
class DebtStatus:
    kind: str
    ref_id: int
    description: str
    total: int
    monthly: int
    count: int
    paid_count: int
    remaining_amount: int
    next_due: date | None
    end_date: date
    person_name: str | None = None


def debt_statuses(db: Database, today: date | None = None) -> list[DebtStatus]:
    today = today or date.today()
    out = []
    for pl in db.plans():
        ds = plan_dates(pl["first_date"], pl["count"])
        paid = sum(1 for d in ds if d <= today)
        remaining = sum(plan_amount_for(pl, i) for i in range(paid, pl["count"]))
        nxt = next((d for d in ds if d > today), None)
        out.append(DebtStatus("taksit", pl["id"], pl["description"], pl["total_kurus"],
                              pl["monthly_kurus"], pl["count"], paid, remaining, nxt, ds[-1],
                              pl["person_name"]))
    for ln in db.loans():
        ds = plan_dates(ln["first_date"], ln["term_count"])
        paid = sum(1 for d in ds if d <= today)
        total = ln["monthly_kurus"] * ln["term_count"]
        nxt = next((d for d in ds if d > today), None)
        out.append(DebtStatus("kredi", ln["id"], f'{ln["bank"]} - {ln["description"]}', total,
                              ln["monthly_kurus"], ln["term_count"], paid,
                              ln["monthly_kurus"] * (ln["term_count"] - paid), nxt, ds[-1]))
    out.sort(key=lambda x: (x.remaining_amount == 0, x.end_date))
    return out


# ---------- hesaplayıcı ----------

def calc_total(monthly: int, count: int) -> int:
    return monthly * count


def calc_monthly(total: int, count: int) -> int:
    return round(total / count)


def calc_last_date(first: date, count: int) -> date:
    return add_months(first, count - 1)


def calc_first_date(last: date, count: int) -> date:
    return add_months(last, -(count - 1))


def calc_first_from_remaining(next_due: date, remaining: int, count: int) -> date:
    """Kalan taksit sayısı ve bir sonraki taksit tarihinden ilk taksit tarihini bulur."""
    paid = count - remaining
    return add_months(next_due, -paid)


def can_move_to_person(kind: str, description: str) -> bool:
    """'Kişiye verdim yap' yalnızca giden havale/ödeme ya da nakit çekim kaydına uygulanır.

    Kart harcaması, iade ya da gelen havale kişiye verilmiş borca dönüştürülmez.
    """
    d = (description or "").lower()
    if kind == ODEME:
        # fatura/kira gibi ödemeler değil, yalnızca havale/EFT
        return "havale" in d or re.search(r"\beft\b", d) is not None
    return kind == HARCAMA and d.startswith("nakit çekim")
