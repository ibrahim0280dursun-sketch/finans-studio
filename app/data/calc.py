"""Hesaplamalar: aylık özet, etiket dağılımı, kişi borçları, ileriye dönük takvim.

Kurallar:
- Taksitli alışverişler "taksit planı" olarak tutulur; o aya düşen taksit o ayın harcamasıdır.
- Kart borcu ödemesi (kart_odemesi) toplamlara katılmaz; harcama zaten sayıldı, çift sayım olmasın.
- Harcama, ödeme, etiket toplamları ve Kalan yalnızca benim payımdır: Kalan = Gelir - Harcama - Ödeme. Kişiler adına ödenen
  ve kişilerle para alışverişi onların borcudur, ayrı durur (kisiler_adina, kisilere_net).
- Paylar (bölme): bir işlem, taksit ya da kredi tutar bazında kişilere bölünebilir
  (ör. 17.500 ₺ kredi: 6.000 Selin, 6.000 Tolga, kalan 5.500 ben). Pay varsa kaydın
  tek kişiye atanması yerine paylar geçerlidir. Kişiye düşen pay o kişinin bana borcudur.
- Kart kullanılabilir limiti: bankanın son bildirdiği değer (ekstre ya da mail) çapa alınır,
  o tarihten sonraki harcama/taksitli alışveriş düşülür, iade ve kart ödemesi eklenir.
  Taksitli alışverişin tamamı limitten düşer (bankalar böyle uygular).
- Aynı müşterinin kartları tek limiti paylaşabilir: ekstreleri aynı gün aynı limiti ve aynı kalanı yazan kartlar ortak
  sayılır (kart formundan değiştirilebilir). Ortak limitin borcu bir kez sayılır, kartlara borçları oranında dağıtılır.
- Kişiye atanmış havale o kişiye verilen, kişiden gelen para geri alınandır; ödeme / gelir sayılmaz. Aynı para ayrıca
  "para verdim" diye yazılmışsa bir kez sayılır.
- Nakit: bankanın bildirdiği son gün sonu bakiyesi + sonraki hesap hareketleri. Eksiyse açık hesaptan kullanılandır.
"""

import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta

from .db import (AKTARIM, ALDIM, AVANS_KULLANIM, GELIR, HARCAMA, IADE, KART_ODEMESI, ODEME, PAY_ISLEM, PAY_KREDI,
                 PAY_TAKSIT, TURLER, VERDIM, Database, _norm, bellekli)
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


@bellekli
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


@bellekli
def kisi_transferleri(db: Database) -> dict[int, str]:
    """{işlem: 'verdim' | 'aldim' | 'cift'}: kişiyle aramızda giden / gelen para olan işlemler.
    'cift': aynı para ayrıca elle kişi hareketi olarak da yazılmış; yalnızca hareket sayılır."""
    hareket = [(m["person_id"], m["kind"], m["amount_kurus"], _d(m["date"])) for m in db.person_moves()]
    out = {}
    for t in db.transactions():
        if not t["person_id"]:
            continue
        if t["kind"] == ODEME and can_move_to_person(ODEME, t["description"]):
            tur = VERDIM
        elif t["kind"] == GELIR:
            tur = ALDIM
        else:
            continue
        es = next((h for h in hareket if h[:3] == (t["person_id"], tur, t["amount_kurus"])
                   and abs((h[3] - _d(t["date"])).days) <= 3), None)
        if es:
            hareket.remove(es)
        out[t["id"]] = "cift" if es else tur
    return out


def maas_gunu(db: Database, year: int, month: int) -> date:
    return date(year, month, min(int(db.get_setting("maas_gunu", "1") or 1), monthrange(year, month)[1]))


def maas_mi(db: Database, t) -> bool:
    """Banka kaydındaki gelen para maaş mı? Açıklamasında yazar; yazmıyorsa tutarı aylık gelire (±%10), günü de yazılmışsa
    maaş gününe (±7) yakın olmalıdır. Kişilerden gelen para maaş değildir."""
    if t["kind"] != GELIR or t["id"] in kisi_transferleri(db):
        return False
    if "MAAS" in _norm(f"{t['description']} {t['note'] or ''}"):
        return True
    g = _d(t["date"])
    gelir = gelir_ayari(db, g.year, g.month)
    if not gelir or abs(t["amount_kurus"] - gelir) * 10 > gelir:
        return False
    aylar = [add_months(g.replace(day=1), i) for i in (-1, 0, 1)]
    return db.get_setting("maas_gunu") is None or any(abs((maas_gunu(db, a.year, a.month) - g).days) <= 7 for a in aylar)


@bellekli
def maaslar(db: Database, year: int, month: int) -> list:
    """O ayın maaşı olarak bankaya yatanlar. Maaş günü yazılmışsa en çok 7 gün erken ya da geç yatan maaş, gününün ayına
    sayılır (1 Ocak maaşı 31 Aralık'ta yatabilir); ötekiler yattığı ayındır."""
    bas, bit = month_bounds(year, month)

    def ayi(g: date) -> str:
        aylar = [add_months(g.replace(day=1), i) for i in (-1, 0, 1)] if db.get_setting("maas_gunu") is not None else []
        yakin = [(abs((maas_gunu(db, a.year, a.month) - g).days), month_key(a)) for a in aylar]
        return min((y for y in yakin if y[0] <= 7), default=(0, month_key(g)))[1]
    return [t for t in db.transactions((_d(bas) - timedelta(days=7)).isoformat(), (_d(bit) + timedelta(days=7)).isoformat(), kind=GELIR)
            if maas_mi(db, t) and ayi(_d(t["date"])) == bas[:7]]


def aylik_gelir(db: Database, year: int, month: int) -> int:
    """Ayarlardaki aylık gelir; o ayın maaşı banka kaydı olarak geldiyse 0 (iki kez sayılmasın)."""
    return 0 if maaslar(db, year, month) else gelir_ayari(db, year, month)


def maas(db: Database, year: int, month: int) -> int:
    """Ayın maaşı: bankaya yatan, yatmadıysa ayarlardaki gelir. Parça parça yatmış olabilir; sonraki ayın maaşı erken yattıysa
    iki maaş toplanmaz: toplam ile en büyüğünden ayardaki gelire yakın olan alınır."""
    ayar = gelir_ayari(db, year, month)
    yatan = [t["amount_kurus"] for t in maaslar(db, year, month)]
    return min((max(yatan), sum(yatan)), key=lambda x: abs(x - ayar)) if yatan else ayar


def gelir_ayari(db: Database, year: int, month: int) -> int:
    """O ay geçerli olan aylık gelir. 'gelir_gecmisi': {"YYYY-AA": kuruş}, değişikliğin başladığı ay; "0000-00" en eskisi."""
    gecmis = db.get_json("gelir_gecmisi", {})
    uyan = [a for a in gecmis if a <= f"{year:04d}-{month:02d}"]
    return gecmis[max(uyan)] if uyan else int(db.get_setting("aylik_gelir", "0") or 0)


def gelir_yaz(db: Database, kurus: int, bas: date, sonrakini_koru: bool = False):
    """Aylık geliri bas ayından itibaren değiştirir; önceki aylar eski gelirle kalır. İlk yazılan gelir her aya uygulanır.
    sonrakini_koru: bas ayından sonra yazılmış değişiklikler (zamlar) durur; yeni gelir ilkine kadar geçerlidir."""
    eski, ay = int(db.get_setting("aylik_gelir", "0") or 0), f"{bas.year:04d}-{bas.month:02d}"
    gecmis = db.get_json("gelir_gecmisi", {}) or ({"0000-00": eski} if eski else {})
    if gecmis:
        gecmis = {**{a: t for a, t in gecmis.items() if a < ay or sonrakini_koru}, ay: kurus}
        db.set_json("gelir_gecmisi", gecmis)
        kurus = gecmis[max(gecmis)]
    db.set_setting("aylik_gelir", kurus)


@dataclass
class MonthSummary:
    year: int
    month: int
    gelir: int = 0
    harcama: int = 0          # benim payım
    odeme: int = 0            # benim payım
    kisiler_adina: int = 0    # harcama ve ödemelerin kişilere yazılan kısmı
    kisilere_net: int = 0     # kişilere verilen - geri alınan para
    kalan: int = 0
    dues: list = field(default_factory=list)


def month_summary(db: Database, year: int, month: int) -> MonthSummary:
    start, end = month_bounds(year, month)
    s = MonthSummary(year, month)
    s.gelir = aylik_gelir(db, year, month) + sum(t["amount_kurus"] for t in maaslar(db, year, month))
    transfer = kisi_transferleri(db)
    for t in db.transactions(start, end):
        if t["id"] in transfer:
            s.kisilere_net += {VERDIM: 1, ALDIM: -1}.get(transfer[t["id"]], 0) * t["amount_kurus"]
        elif t["kind"] == GELIR and not maas_mi(db, t):
            s.gelir += t["amount_kurus"]
    for g in gunluk_kalemler(db, year, month):
        pay = benim_payim(g)
        if g["tur"] in (TURLER[ODEME], "Kredi"):
            s.odeme += pay
        else:
            s.harcama += pay
        s.kisiler_adina += g["sayilan"] - pay
    s.dues = dues_in_month(db, year, month)
    for m in db.person_moves():
        if start <= m["date"] <= end:
            s.kisilere_net += m["amount_kurus"] if m["kind"] == VERDIM else -m["amount_kurus"]
    s.kalan = s.gelir - s.harcama - s.odeme
    return s


def tag_breakdown(db: Database, year: int, month: int) -> list[tuple[str, str, int]]:
    """[(etiket, renk, benim payım)] büyükten küçüğe. Etiketsizler 'Etiketsiz'."""
    renk = {"Etiketsiz": "#94a3b8", "Kredi": "#64748b", **{t["name"]: t["color"] for t in db.tags()}}
    return sorted(((ad, renk.get(ad) or "#94a3b8", t) for ad, t in etiket_payim(db, year, month).items() if t), key=lambda r: -r[2])


def gunluk_kalemler(db: Database, year: int, month: int) -> list[dict]:
    """Bu Ay takvimi ve kişi dökümü: ayın her kaydı, kendi gününde. "sayilan" harcama ve ödemenin kişilerin payı düşülmemiş
    tutarıdır (iade eksi; gelen para, kart ödemesi ve kişilerle para alışverişi 0); ay özetine benim_payim girer."""
    start, end = month_bounds(year, month)
    transfer, splits, out = kisi_transferleri(db), db.all_splits(PAY_ISLEM), []
    for t in db.transactions(start, end):
        if t["plan_id"] is not None or t["kind"] == AKTARIM:
            continue
        tur, sayilan = TURLER[t["kind"]], {HARCAMA: 1, ODEME: 1, IADE: -1}.get(t["kind"], 0) * t["amount_kurus"]
        pay = tx_share_amounts(t, splits.get(t["id"]))
        if t["id"] in transfer:
            tur, sayilan, pay = ("Kişiye verilen" if t["kind"] == ODEME else "Kişiden gelen"), 0, []
        isaret = -1 if t["kind"] == IADE else 1
        out.append({"hedef": PAY_ISLEM, "id": t["id"], "gun": t["date"], "ad": t["description"], "tutar": t["amount_kurus"],
                    "sayilan": sayilan, "tur": tur, "kisi": t["person_id"], "paylar": [(p, n, isaret * a) for p, n, a in pay],
                    "atanir": t["kind"] != KART_ODEMESI, "etiket": t["tag_name"] or "", "renk": t["tag_color"] or "", "kart": t["card"] or ""})
    for d in dues_in_month(db, year, month):
        tek = d.shares[0][0] if len(d.shares) == 1 and d.my_share == 0 else None
        out.append({"hedef": PAY_TAKSIT if d.kind == "taksit" else PAY_KREDI, "id": d.ref_id, "gun": d.due.isoformat(),
                    "ad": f"{d.description} ({d.no}/{d.count})", "tutar": d.amount, "sayilan": d.amount,
                    "tur": "Taksit" if d.kind == "taksit" else "Kredi", "kisi": tek, "paylar": list(d.shares),
                    "atanir": True, "etiket": d.tag_name or "", "renk": d.tag_color or "", "kart": d.card or ""})
    return sorted(out, key=lambda k: (k["gun"], -k["tutar"]))


def benim_payim(kalem: dict) -> int:
    """Kalemin kişilere yazılmayan kısmı (iade eksi)."""
    return kalem["sayilan"] - sum(a for _p, _n, a in kalem["paylar"]) if kalem["sayilan"] else 0


def etiket_payim(db: Database, year: int, month: int, son_gun: int = 31) -> dict[str, int]:
    """{etiket: ayın son_gun'üne kadar benim payıma düşen harcama ve ödeme}. Kişilerin payı girmez: o para borçlarıdır."""
    out: dict[str, int] = {}
    for k in gunluk_kalemler(db, year, month):
        pay = benim_payim(k)
        if pay and int(k["gun"][8:]) <= son_gun:
            ad = k["etiket"] or "Etiketsiz"
            out[ad] = out.get(ad, 0) + pay
    return out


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
    kind: str           # harcama | odeme | iade | taksit | kredi | verdim | aldim
    description: str
    amount: int         # borcu artırıyorsa +, azaltıyorsa -
    move_id: int | None = None
    grup: str = "nakit"   # nakit | kart | kredi
    uid: str = ""         # paylaşım dosyasında kalemin değişmeyen kimliği


@bellekli
def person_entries(db: Database) -> list[PersonEntry]:
    """Tüm kişilerin borç kalemleri (geçmiş ve gelecek): kart harcaması / ödeme / iade payları, havaleler,
    taksit ve kredi payları (vade tarihiyle), para verdim / geri aldım."""
    out: list[PersonEntry] = []
    tx_splits = db.all_splits(PAY_ISLEM)
    transfer = kisi_transferleri(db)
    for t in db.transactions():
        if t["id"] in transfer:
            if transfer[t["id"]] != "cift":
                kind = transfer[t["id"]]
                out.append(PersonEntry(t["person_id"], t["date"], kind, t["description"],
                                       t["amount_kurus"] if kind == VERDIM else -t["amount_kurus"], uid=t["uid"]))
            continue
        if t["kind"] in (HARCAMA, ODEME) and t["plan_id"] is None:
            kind, sign = t["kind"], 1
        elif t["kind"] == IADE:
            kind, sign = "iade", -1
        else:
            continue
        for pid, _n, amt in tx_share_amounts(t, tx_splits.get(t["id"])):
            out.append(PersonEntry(pid, t["date"], kind, t["description"], sign * amt, grup="kart" if t["card"] else "nakit", uid=t["uid"]))
    plan_splits = db.all_splits(PAY_TAKSIT)
    for pl in db.plans():
        sp = plan_splits.get(pl["id"])
        if not sp and not pl["person_id"]:
            continue
        for i, d in enumerate(plan_dates(pl["first_date"], pl["count"])):
            for pid, _n, amt in plan_share_amounts(pl, sp, i):
                out.append(PersonEntry(pid, d.isoformat(), "taksit",
                                       f'{pl["description"]} ({i + 1}/{pl["count"]})', amt, grup="kart", uid=f'taksit:{pl["id"]}:{i}'))
    loan_splits = db.all_splits(PAY_KREDI)
    for ln in db.loans():
        shares = loan_share_amounts(ln, loan_splits.get(ln["id"]))
        for i, d in enumerate(plan_dates(ln["first_date"], ln["term_count"]) if shares else ()):
            for pid, _n, amt in shares:
                out.append(PersonEntry(pid, d.isoformat(), "kredi",
                                       f'{ln["bank"]} - {ln["description"]} ({i + 1}/{ln["term_count"]})', amt, grup="kredi",
                                       uid=f'kredi:{ln["id"]}:{i}'))
    for m in db.person_moves():
        verdim = m["kind"] == VERDIM
        out.append(PersonEntry(m["person_id"], m["date"], "verdim" if verdim else "aldim",
                               m["note"] or m["method"] or "", m["amount_kurus"] if verdim else -m["amount_kurus"],
                               m["id"], uid=m["uid"]))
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
    cut_date: str | None = None
    paid_since: int = 0        # son kesimden sonra yapılan kart ödemesi
    group: str = ""            # limiti ortak kartlar aynı değeri taşır
    shared: list = field(default_factory=list)   # limiti ortak olan diğer kartlar
    debt: int | None = None    # bu kartın borcu; ortak limitte used kartlara dağıtılır (toplamı used), limit yoksa ekstreden

    @property
    def statement_left(self) -> int:
        return max(0, (self.statement_total or 0) - self.paid_since)


def limit_gruplari(db: Database) -> dict[str, str]:
    """{kart: grup}: limiti ortak kartlar aynı gruptadır."""
    latest, out, imza = {r["card"]: r for r in db.latest_statements()}, {}, {}
    kartlar = {c["card"]: c for c in db.cards()}
    for no, c in kartlar.items():
        st, ortak = latest.get(no), c["shared_with"]
        if ortak in kartlar:
            out[no] = out.setdefault(ortak, ortak)
        elif c["card_type"] == "kredi" and not ortak and st and st["limit_kurus"] and st["avail_kurus"] is not None:
            grup = imza.setdefault((st["cut_date"], st["limit_kurus"], st["avail_kurus"]), out.get(no, no))
            out[no] = grup
        else:
            out.setdefault(no, no)
    for no in out:                       # zincir: A, B'ye; B, C'ye bağlıysa hepsi C'dir
        while out[out[no]] != out[no]:
            out[no] = out[out[no]]
    return out


def _kart_borcu(db: Database, card: str, st) -> int:
    """Kartın kendi kayıtlarından borcu: ekstre + sonraki harcama − ödeme / iade + henüz ekstreye girmemiş taksitler."""
    cut = st["cut_date"] if st else ""
    spent = sum({HARCAMA: 1, IADE: -1, KART_ODEMESI: -1}.get(t["kind"], 0) * t["amount_kurus"]
                for t in db.conn.execute("SELECT * FROM transactions WHERE card=? AND date>? AND plan_id IS NULL", (card, cut)))
    taksit = sum(plan_amount_for(pl, i) for pl in db.plans() if pl["card"] == card
                 for i, d in enumerate(plan_dates(pl["first_date"], pl["count"])) if d.isoformat() > cut)
    return max(0, (st["total_kurus"] or 0 if st else 0) + spent + taksit)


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
        for pl in db.conn.execute("SELECT * FROM installment_plans WHERE card=? AND COALESCE(purchase_date, first_date)>?", (card, after)):
            spent += pl["total_kurus"]
    return spent, freed


@bellekli
def card_statuses(db: Database) -> list[CardStatus]:
    latest, gruplar = {r["card"]: r for r in db.latest_statements()}, limit_gruplari(db)
    out, satir = [], {c["card"]: c for c in db.cards()}
    for c in satir.values():
        st = latest.get(c["card"])
        cs = CardStatus(c["card"], c["name"] or "", c["card_type"], c["limit_kurus"], None, None,
                        c["avail_date"], c["avail_source"])
        if st:
            cs.statement_total, cs.statement_min, cs.due_date = st["total_kurus"], st["min_kurus"], st["due_date"]
            cs.cut_date = st["cut_date"]
            cs.paid_since = db.conn.execute("SELECT COALESCE(SUM(amount_kurus),0) FROM transactions WHERE kind=? AND card=? "
                                            "AND date>?", (KART_ODEMESI, c["card"], st["cut_date"] or "")).fetchone()[0]
        cs.group = gruplar[c["card"]]
        uyeler = [x for x in satir.values() if gruplar[x["card"]] == cs.group]
        cs.shared = [x["card"] for x in uyeler if x["card"] != c["card"]]
        if cs.limit is None:
            cs.limit = next((x["limit_kurus"] for x in uyeler if x["limit_kurus"] is not None), None)
        bilinen = [x for x in uyeler if x["avail_kurus"] is not None and x["avail_date"]]
        if bilinen:
            son = max(bilinen, key=lambda x: (x["avail_date"], x["card"] == c["card"]))     # grubun en yeni bilgisi
            cs.anchor_date, cs.anchor_source = son["avail_date"], son["avail_source"]
            hareket = [card_movement_since(db, x["card"], son["avail_date"]) for x in uyeler]
            cs.since_spent, cs.since_freed = (sum(h[i] for h in hareket) for i in (0, 1))
            cs.available = son["avail_kurus"] - cs.since_spent + cs.since_freed
            if cs.limit is not None:
                cs.available = min(cs.available, cs.limit)
                cs.used = cs.limit - cs.available
        out.append(cs)
    for grup in dict.fromkeys(c.group for c in out):
        uyeler = [c for c in out if c.group == grup]
        if uyeler[0].used is None:                      # limit bilinmiyor: borç ekstre ve sonraki kayıtlardan
            for c in uyeler:
                if c.card_type == "kredi" and c.statement_total is not None:
                    c.debt = _kart_borcu(db, c.card, latest[c.card])
            continue
        if uyeler[0].card_type != "kredi":
            continue
        kendi = [_kart_borcu(db, c.card, latest.get(c.card)) if len(uyeler) > 1 else 1 for c in uyeler]
        kalan = uyeler[0].used
        for c, k in list(zip(uyeler, kendi))[1:]:
            c.debt = round(uyeler[0].used * k / sum(kendi)) if sum(kendi) else 0
            kalan -= c.debt
        uyeler[0].debt = kalan
    return out


# ---------- banka hesabı ----------

@dataclass
class BankAccount:
    account: str
    date: str              # bankanın bildirdiği son gün
    reported: int          # o günün sonundaki bakiye
    balance: int           # sonraki hareketlerle güncel tahmin


def paracardlar(db: Database) -> set[str]:
    """Banka kartları: harcaması borç yazılmaz, hesaptan hemen çıkar."""
    return {r[0] for r in db.conn.execute("SELECT card FROM cards WHERE card_type='paracard'")}


def bank_accounts(db: Database) -> list[BankAccount]:
    son = {r["account"]: r for r in db.account_balances()}
    out = [BankAccount(a, r["date"], r["balance_kurus"], r["balance_kurus"]) for a, r in son.items()]
    if out:
        # hesabı yazmayan kayıtlar en son bilgi gelen hesaba sayılır. shortcut: tek vadesiz hesap varsayar; ikinci
        # hesabın bildirimi gelirse işlemlere hesap sütunu ekle.
        ana = max(out, key=lambda b: b.date)
        for t in db.conn.execute("SELECT * FROM transactions WHERE date>? AND source<>'dosya' AND (kind=? OR (source='mail' AND card IS NULL) "
                                 "OR card IN (SELECT card FROM cards WHERE card_type='paracard'))", (ana.date, KART_ODEMESI)):
            giden = t["kind"] in (ODEME, KART_ODEMESI, HARCAMA) or (t["kind"] == "aktarim" and "←" not in t["description"])
            ana.balance += -t["amount_kurus"] if giden else t["amount_kurus"]
        # 'Kişiye verdim yap' ile kişi hareketine çevrilmiş banka kayıtları (Kopru._k_tasi): para yine hesaptan çıktı
        ana.balance -= db.conn.execute("SELECT COALESCE(SUM(amount_kurus),0) FROM person_moves WHERE uid LIKE 'tx:%' AND date>?",
                                       (ana.date,)).fetchone()[0]
    return out


def overdraft(db: Database) -> int:
    """Açık hesaptan (ek hesap) şu an kullanılan tutar."""
    return sum(max(0, -b.balance) for b in bank_accounts(db))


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
    auto: bool = False         # borç banka bakiyesinden okunuyor


def advance_statuses(db: Database) -> list[AdvanceStatus]:
    out, hesaplar = [], db.advances()
    # Bakiye bildirimi geliyorsa açık hesabın borcu odur; elle hareketi olmayan ilk avans hesabına yazılır.
    oto = None
    if bank_accounts(db) and hesaplar:
        oto = next((a["id"] for a in hesaplar if not db.advance_moves(a["id"])), hesaplar[0]["id"])
    for a in hesaplar:
        debt = overdraft(db) if a["id"] == oto else 0
        for m in db.advance_moves(a["id"]) if a["id"] != oto else ():
            debt += m["amount_kurus"] if m["kind"] == AVANS_KULLANIM else -m["amount_kurus"]
        rate = a["monthly_rate"]
        est = round(max(debt, 0) * rate / 100) if rate else None
        out.append(AdvanceStatus(a["id"], a["name"], a["bank"], a["limit_kurus"], debt,
                                 a["limit_kurus"] - debt, rate, est, a["id"] == oto))
    return out


# ---------- kredi ödeme tablosu ----------

@dataclass
class LoanRow:
    no: int
    due: date
    amount: int
    paid: bool
    shares: list


def kredi_kayitlarini_ayir(db: Database) -> int:
    """Kredi eklenmeden önce mailden 'ödeme' olarak yazılmış taksitler plandan da sayılır. Kayıt silinmez, hesaplar arası
    (aktarim) yapılır. Tutar aynı, günü taksite yakın (±5) ve açıklaması kredi / taksit olmalı; kişiye yazılmışa dokunulmaz."""
    adaylar = [t for t in db.transactions(kind=ODEME) if t["source"] == "mail" and not t["person_id"] and not db.splits(PAY_ISLEM, t["id"])
               and any(k in _norm(t["description"]) for k in ("KREDI", "TAKSIT"))]
    n = 0
    for ln in db.loans() if adaylar else ():
        for g in plan_dates(ln["first_date"], ln["term_count"]):
            es = next((t for t in adaylar if t["amount_kurus"] == ln["monthly_kurus"] and abs((_d(t["date"]) - g).days) <= 5), None)
            if es:
                adaylar.remove(es)
                db.update_transaction(es["id"], kind=AKTARIM)
                n += 1
    return n


def loan_schedule(db: Database, loan, today: date | None = None) -> list[LoanRow]:
    today = today or date.today()
    shares = loan_share_amounts(loan, db.splits(PAY_KREDI, loan["id"]))
    return [LoanRow(i + 1, d, loan["monthly_kurus"], d <= today, shares)
            for i, d in enumerate(plan_dates(loan["first_date"], loan["term_count"]))]
