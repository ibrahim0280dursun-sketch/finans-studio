"""Hesaplamalar: aylık özet, etiket dağılımı, kişi borçları, ileriye dönük takvim.

Kurallar:
- Taksitli alışverişler "taksit planı" olarak tutulur; o aya düşen taksit o ayın harcamasıdır.
- Kart borcu ödemesi (kart_odemesi) toplamlara katılmaz; harcama zaten sayıldı, çift sayım olmasın.
- Kalan = Gelir - Harcama - Ödeme - (kişilere verilen - kişilerden geri alınan)
- Paylar (bölme): bir işlem, taksit ya da kredi tutar bazında kişilere bölünebilir
  (ör. 17.500 ₺ kredi: 6.000 Beyti, 6.000 Mirac, kalan 5.500 ben). Pay varsa kaydın
  tek kişiye atanması yerine paylar geçerlidir. Kişiye düşen pay o kişinin bana borcudur.
- Kart kullanılabilir limiti: bankanın son bildirdiği değer (ekstre ya da mail) çapa alınır,
  o tarihten sonraki harcama/taksitli alışveriş düşülür, iade ve kart ödemesi eklenir.
  Taksitli alışverişin tamamı limitten düşer (bankalar böyle uygular).
"""

import re
from dataclasses import dataclass, field
from datetime import date

from .db import (AVANS_KULLANIM, GELIR, HARCAMA, IADE, KART_ODEMESI, ODEME, PAY_ISLEM, PAY_KREDI,
                 PAY_TAKSIT, VERDIM, Database)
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
    shares: list = field(default_factory=list)   # [(kişi_id, ad, kuruş)]; benim payım hariç
    card: str | None = None

    @property
    def my_share(self) -> int:
        return self.amount - sum(a for _p, _n, a in self.shares)


def plan_share_amounts(plan, splits, i: int) -> list[tuple[int, str, int]]:
    """Taksitin i. ayında kime ne kadar düştüğü (benim payım hariç)."""
    amount = plan_amount_for(plan, i)
    if splits:
        monthly = plan["monthly_kurus"] or amount
        out = [(s["person_id"], s["person_name"], s["amount_kurus"] if amount == monthly
                else round(s["amount_kurus"] * amount / monthly)) for s in splits]
        return _cap(out, amount)
    if plan["person_id"]:
        return [(plan["person_id"], plan["person_name"], amount)]
    return []


def loan_share_amounts(loan, splits) -> list[tuple[int, str, int]]:
    return _cap([(s["person_id"], s["person_name"], s["amount_kurus"]) for s in splits or []],
                loan["monthly_kurus"])


def tx_share_amounts(tx, splits) -> list[tuple[int, str, int]]:
    if splits:
        return _cap([(s["person_id"], s["person_name"], s["amount_kurus"]) for s in splits], tx["amount_kurus"])
    if tx["person_id"]:
        return [(tx["person_id"], tx["person_name"] if "person_name" in tx.keys() else "", tx["amount_kurus"])]
    return []


def _cap(shares, total):
    """Payların toplamı tutarı geçemez (fazlası sondan kırpılır)."""
    out, left = [], total
    for pid, name, amt in shares:
        amt = max(0, min(amt, left))
        left -= amt
        out.append((pid, name, amt))
    return out


def dues_in_month(db: Database, year: int, month: int) -> list[DueItem]:
    key = f"{year:04d}-{month:02d}"
    tag_colors = {t["id"]: t["color"] for t in db.tags()}
    plan_splits = db.all_splits(PAY_TAKSIT)
    loan_splits = db.all_splits(PAY_KREDI)
    out: list[DueItem] = []
    for pl in db.plans():
        for i, d in enumerate(plan_dates(pl["first_date"], pl["count"])):
            if month_key(d) == key:
                out.append(DueItem("taksit", pl["id"], pl["description"], plan_amount_for(pl, i), d,
                                   i + 1, pl["count"], pl["tag_name"], tag_colors.get(pl["tag_id"]),
                                   pl["person_id"], pl["person_name"],
                                   plan_share_amounts(pl, plan_splits.get(pl["id"]), i), pl["card"]))
    for ln in db.loans():
        for i, d in enumerate(plan_dates(ln["first_date"], ln["term_count"])):
            if month_key(d) == key:
                out.append(DueItem("kredi", ln["id"], f'{ln["bank"]} - {ln["description"]}',
                                   ln["monthly_kurus"], d, i + 1, ln["term_count"], "Kredi",
                                   shares=loan_share_amounts(ln, loan_splits.get(ln["id"]))))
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


@dataclass
class PersonEntry:
    """Bir kişinin borcunu değiştiren tek kalem."""
    person_id: int
    date: str
    kind: str           # harcama | iade | taksit | kredi | verdim | aldim
    description: str
    amount: int         # borcu artırıyorsa +, azaltıyorsa -
    move_id: int | None = None


def person_entries(db: Database) -> list[PersonEntry]:
    """Tüm kişilerin borç kalemleri (geçmiş ve gelecek): kart harcaması/iade payları,
    taksit ve kredi payları (vade tarihiyle), para verdim / geri aldım."""
    out: list[PersonEntry] = []
    tx_splits = db.all_splits(PAY_ISLEM)
    for t in db.transactions():
        if t["kind"] == HARCAMA and t["plan_id"] is None:
            kind, sign = "harcama", 1
        elif t["kind"] == IADE:
            kind, sign = "iade", -1
        else:
            continue
        for pid, _n, amt in tx_share_amounts(t, tx_splits.get(t["id"])):
            out.append(PersonEntry(pid, t["date"], kind, t["description"], sign * amt))
    plan_splits = db.all_splits(PAY_TAKSIT)
    for pl in db.plans():
        sp = plan_splits.get(pl["id"])
        if not sp and not pl["person_id"]:
            continue
        for i, d in enumerate(plan_dates(pl["first_date"], pl["count"])):
            for pid, _n, amt in plan_share_amounts(pl, sp, i):
                out.append(PersonEntry(pid, d.isoformat(), "taksit",
                                       f'{pl["description"]} ({i + 1}/{pl["count"]})', amt))
    loan_splits = db.all_splits(PAY_KREDI)
    for ln in db.loans():
        shares = loan_share_amounts(ln, loan_splits.get(ln["id"]))
        for i, d in enumerate(plan_dates(ln["first_date"], ln["term_count"]) if shares else ()):
            for pid, _n, amt in shares:
                out.append(PersonEntry(pid, d.isoformat(), "kredi",
                                       f'{ln["bank"]} - {ln["description"]} ({i + 1}/{ln["term_count"]})', amt))
    for m in db.person_moves():
        verdim = m["kind"] == VERDIM
        out.append(PersonEntry(m["person_id"], m["date"], "verdim" if verdim else "aldim",
                               m["note"] or m["method"] or "", m["amount_kurus"] if verdim else -m["amount_kurus"],
                               m["id"]))
    return out


def person_balances(db: Database, year: int, month: int, include_inactive: bool = False) -> list[PersonBalance]:
    start, end = month_bounds(year, month)
    people = db.people(include_inactive)
    by_id = {p["id"]: PersonBalance(p["id"], p["name"], p["color"], 0, 0) for p in people}
    for e in person_entries(db):
        b = by_id.get(e.person_id)
        if b is None or e.date > end:
            continue
        b.toplam += e.amount
        if e.date >= start:
            if e.kind == "verdim":
                b.verdim += e.amount
            elif e.kind == "aldim":
                b.aldim -= e.amount
            else:
                b.kart += e.amount
    for b in by_id.values():
        b.bu_ay = b.kart + b.verdim - b.aldim
    return [by_id[p["id"]] for p in people]


@dataclass
class MonthPlan:
    """Bir ayın ödeme planı: kalemler ve kişi bazında dağılım."""
    year: int
    month: int
    dues: list
    taksit: int = 0
    kredi: int = 0
    by_person: dict = field(default_factory=dict)   # {kişi_id: kuruş}
    ben: int = 0

    @property
    def total(self) -> int:
        return self.taksit + self.kredi


def forward_plan(db: Database, start_year: int, start_month: int, months: int = 12) -> list[MonthPlan]:
    """Önümüzdeki aylar: her ay hangi taksit/kredi ödenecek ve kime ne kadar düşüyor."""
    out = []
    d0 = date(start_year, start_month, 1)
    for i in range(months):
        m = add_months(d0, i)
        dues = dues_in_month(db, m.year, m.month)
        mp = MonthPlan(m.year, m.month, dues)
        for x in dues:
            if x.kind == "taksit":
                mp.taksit += x.amount
            else:
                mp.kredi += x.amount
            for pid, _n, amt in x.shares:
                mp.by_person[pid] = mp.by_person.get(pid, 0) + amt
            mp.ben += x.my_share
        out.append(mp)
    return out


def person_future_debt(db: Database, year: int, month: int) -> dict[int, int]:
    """Seçili aydan SONRA vadesi gelecek taksit/kredi paylarından kişi başına toplam (ileriye dönük borç)."""
    _s, end = month_bounds(year, month)
    out: dict[int, int] = {}
    plan_splits = db.all_splits(PAY_TAKSIT)
    for pl in db.plans():
        sp = plan_splits.get(pl["id"])
        for i, d in enumerate(plan_dates(pl["first_date"], pl["count"])):
            if d.isoformat() > end:
                for pid, _n, amt in plan_share_amounts(pl, sp, i):
                    out[pid] = out.get(pid, 0) + amt
    loan_splits = db.all_splits(PAY_KREDI)
    for ln in db.loans():
        shares = loan_share_amounts(ln, loan_splits.get(ln["id"]))
        if not shares:
            continue
        n = sum(1 for d in plan_dates(ln["first_date"], ln["term_count"]) if d.isoformat() > end)
        for pid, _n, amt in shares:
            out[pid] = out.get(pid, 0) + amt * n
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


# ---------- kredi kartı limiti ----------

@dataclass
class CardStatus:
    card: str
    name: str
    card_type: str
    limit: int | None
    available: int | None      # tahmini güncel kullanılabilir limit
    used: int | None           # limit - kullanılabilir
    anchor_date: str | None    # bankanın son bildirdiği tarih
    anchor_source: str | None
    since_spent: int = 0       # o tarihten sonra limitten düşen
    since_freed: int = 0       # o tarihten sonra limite eklenen (iade, ödeme)
    statement_total: int | None = None
    statement_min: int | None = None
    due_date: str | None = None


def card_movement_since(db: Database, card: str, after: str | None) -> tuple[int, int]:
    """(limitten düşen, limite eklenen) - 'after' tarihinden SONRAKİ hareketler."""
    spent = freed = 0
    for t in db.conn.execute("SELECT * FROM transactions WHERE card=? AND (? IS NULL OR date>?)",
                             (card, after, after)):
        if t["kind"] == HARCAMA and t["plan_id"] is None:
            spent += t["amount_kurus"]
        elif t["kind"] in (IADE, KART_ODEMESI):
            freed += t["amount_kurus"]
    if after:
        for pl in db.conn.execute("SELECT * FROM installment_plans WHERE card=? AND first_date>?", (card, after)):
            spent += pl["total_kurus"]
    return spent, freed


def card_statuses(db: Database) -> list[CardStatus]:
    latest = {r["card"]: r for r in db.latest_statements()}
    out = []
    for c in db.cards():
        st = latest.get(c["card"])
        cs = CardStatus(c["card"], c["name"] or "", c["card_type"], c["limit_kurus"], None, None,
                        c["avail_date"], c["avail_source"])
        if st:
            cs.statement_total, cs.statement_min, cs.due_date = st["total_kurus"], st["min_kurus"], st["due_date"]
        if c["avail_kurus"] is not None and c["avail_date"]:
            cs.since_spent, cs.since_freed = card_movement_since(db, c["card"], c["avail_date"])
            cs.available = c["avail_kurus"] - cs.since_spent + cs.since_freed
            if cs.limit is not None:
                cs.available = min(cs.available, cs.limit)
                cs.used = cs.limit - cs.available
        out.append(cs)
    return out


# ---------- avans hesabı ----------

@dataclass
class AdvanceStatus:
    acc_id: int
    name: str
    bank: str
    limit: int
    debt: int
    remaining: int
    monthly_rate: float | None
    est_interest: int | None


def advance_statuses(db: Database) -> list[AdvanceStatus]:
    out = []
    for a in db.advances():
        debt = 0
        for m in db.advance_moves(a["id"]):
            debt += m["amount_kurus"] if m["kind"] == AVANS_KULLANIM else -m["amount_kurus"]
        rate = a["monthly_rate"]
        est = round(max(debt, 0) * rate / 100) if rate else None
        out.append(AdvanceStatus(a["id"], a["name"], a["bank"], a["limit_kurus"], debt,
                                 a["limit_kurus"] - debt, rate, est))
    return out


# ---------- kredi ödeme tablosu ----------

@dataclass
class LoanRow:
    no: int
    due: date
    amount: int
    paid: bool
    shares: list


def loan_schedule(db: Database, loan, today: date | None = None) -> list[LoanRow]:
    today = today or date.today()
    shares = loan_share_amounts(loan, db.splits(PAY_KREDI, loan["id"]))
    return [LoanRow(i + 1, d, loan["monthly_kurus"], d <= today, shares)
            for i, d in enumerate(plan_dates(loan["first_date"], loan["term_count"]))]
