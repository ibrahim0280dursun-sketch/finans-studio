"""Analiz ve Varlıklar ekranlarının hesapları. Tutarlar kuruş (int), tarihler ISO metin.

Çoğu fonksiyon yalnızca işlemleri okur. Elle girilen şeyler (hedefler, döviz/altın, elle hesaplar, kurlar)
ayarlar tablosunda JSON olarak durur. Harcamalarda yalnızca kullanıcının payı sayılır (calc.benim_payim).
"""

import re
from datetime import date

from app.data import calc
from app.data.db import AKTARIM, GELIR, IADE, KART_ODEMESI, ODEME, PAY_ISLEM, TURLER, Database, _norm
from app.data.money import add_months, fmt_tl, month_bounds, month_label

BIRIMLER = {"USD": "Dolar", "EUR": "Euro", "XAU": "Gram altın"}
LISTELER = {"hedef": "hedefler", "varlik": "varliklar", "hesap": "hesaplar",
            "butce": "butceler", "abonelik": "abonelikler", "iade": "iadeler", "beklenen": "beklenenler",
            "grafik": "grafikler"}   # silme / düzenleme anahtarı -> ayar
# tek başına işletmeyi anlatmayan başlangıçlar: bunlardan kural öğrenilmez
GENEL = ("HAVALE", "EFT", "FAST", "PARA", "ODEME", "NAKIT", "ATM", "TRANSFER", "GELEN", "GIDEN")
KESINTI_ANAHTAR = ("BSMV", "KKDF", "VERGI", "STOPAJ", "DAMGA", "FAIZ", "KOMISYON")


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def _onceki(y: int, m: int, i: int) -> tuple[int, int]:
    d = add_months(date(y, m, 1), -i)
    return d.year, d.month


def _yazi(kurus: int) -> str:
    return fmt_tl(kurus, decimals=True).replace(" ₺", "")


def ay_ozeti(db: Database, y: int, m: int) -> dict:
    """Ayın geliri ve benim payıma düşen giderler; taksit ve kredi ayrı durur çünkü gelecek aylarda da kesin düşer.
    Toplamları calc.month_summary ile aynıdır; burada giderin türü ayrılır."""
    o = {"gelir": calc.month_summary(db, y, m).gelir, "degisken": 0, "fatura": 0, "taksit_kredi": 0}
    for k in calc.gunluk_kalemler(db, y, m):
        tur = "taksit_kredi" if k["hedef"] != PAY_ISLEM else "fatura" if k["tur"] == TURLER[ODEME] else "degisken"
        o[tur] += calc.benim_payim(k)
    return {**o, "kalan": o["gelir"] - o["degisken"] - o["fatura"] - o["taksit_kredi"]}


def _dolu_aylar(db: Database, y: int, m: int, geriye: int) -> list[tuple[int, int]]:
    """Önceki aylardan kaydı olanlar. Boş ay ortalamaya girerse gider az, birikim çok görünür."""
    return [a for a in (_onceki(y, m, i) for i in range(1, geriye + 1)) if db.transactions(*month_bounds(*a))]


# 1) Otomatik kategori öğrenme -------------------------------------------------

_KALIP = re.compile(r"(?=[A-Z0-9]{3})[0-9]*[A-Z][A-Z0-9]*(?: [A-Z]{2,})?")


def _kalip(aciklama: str) -> str:
    """İşletmeyi tanıtan ilk bir-iki kelime. Açıklamanın bitişik bir parçası olmalı: kural 'içeriyorsa' diye bakar."""
    m = _KALIP.search(_norm(aciklama))
    return m.group() if m else ""


def kategori_onerileri(db: Database, en_az: int = 2) -> list[dict]:
    """Etiketli geçmişte aynı yerden gelen harcamalar hep aynı etiketi almışsa ve henüz kuralı yoksa öner."""
    gruplar: dict[str, list[int]] = {}
    for t in db.transactions():
        if t["tag_id"] is None:
            continue
        kalip = _kalip(t["description"])
        if kalip and kalip.split()[0] not in GENEL:
            gruplar.setdefault(kalip, []).append(t["tag_id"])
    adlar = {t["id"]: t["name"] for t in db.tags()}
    out = []
    for kalip, etiketler in gruplar.items():
        if len(etiketler) < en_az or db.match_tag(kalip):
            continue
        tag = max(set(etiketler), key=etiketler.count)
        if etiketler.count(tag) == len(etiketler):          # tutarlı değilse öneri yapma
            out.append({"kalip": kalip, "tag_id": tag, "etiket": adlar[tag], "adet": len(etiketler)})
    return sorted(out, key=lambda r: -r["adet"])


def ogren(db: Database) -> list[str]:
    """Bütün önerileri kurala çevirir (ayar açıksa). Kurallar Kayıtlar → Etiketler ve kurallar'da görünür ve silinebilir."""
    if db.get_setting("otomatik_ogren", "1") != "1":
        return []
    oneriler = kategori_onerileri(db)
    for o in oneriler:
        db.add_rule(o["kalip"], o["tag_id"])
    if oneriler:
        db.apply_rules_to_untagged()
    return [f'{o["kalip"]} → {o["etiket"]}' for o in oneriler]


# 3) Maaş yeterlilik analizi ----------------------------------------------------

def maas_yeterliligi(db: Database, y: int, m: int, geriye: int = 3) -> dict:
    """Aylık gelir, ayın beklenen yükünü karşılıyor mu? Yük = o ayın taksit ve kredisi + geçmiş ayların ortalama
    fatura ve değişken harcaması. Geçmiş yoksa ayın kendi harcaması kullanılır."""
    bu = ay_ozeti(db, y, m)
    gecmis = [ay_ozeti(db, *a) for a in _dolu_aylar(db, y, m, geriye)]
    fatura, degisken = (sum(o[k] for o in gecmis or [bu]) // len(gecmis or [bu]) for k in ("fatura", "degisken"))
    gelir = calc.maas(db, y, m)
    kayit = bool(gecmis or db.transactions(*month_bounds(y, m)))
    yuk = bu["taksit_kredi"] + fatura + degisken
    oran = round(yuk * 100 / gelir) if gelir > 0 and kayit else None
    durum = ("gelir yazılmamış" if gelir <= 0 else "kayıt yok" if not kayit else "yeterli" if yuk <= gelir * 0.8
             else "sınırda" if yuk <= gelir else "yetersiz")
    return {"gelir": gelir, "taksit_kredi": bu["taksit_kredi"], "fatura": fatura, "degisken": degisken,
            "yuk": yuk, "kalan": gelir - yuk, "oran": oran, "durum": durum, "gecmis_ay": len(gecmis)}


# 2) Finansal sağlık puanı ------------------------------------------------------

def saglik_puani(db: Database, y: int, m: int) -> dict:
    """100 üzerinden: tasarruf (40) + borç yükü (30) + nakit akışı (30). Ayın beklenen yüküne bakar:
    ayın başında harcama henüz azken puan yüksek çıkmasın."""
    mk = maas_yeterliligi(db, y, m)
    if mk["gelir"] <= 0:
        return {"puan": None, "mesaj": "Önce Ayarlar'dan aylık gelirini yaz; puan gelire göre hesaplanır.",
                "parcalar": []}
    if mk["oran"] is None:
        return {"puan": None, "mesaj": "Bu ayda ve önceki üç ayda kayıt yok; puan hesaplanamaz.", "parcalar": []}
    tasarruf, yuk = mk["kalan"] / mk["gelir"], mk["taksit_kredi"] / mk["gelir"]
    kalanlar = [ay_ozeti(db, *a)["kalan"] for a in _dolu_aylar(db, y, m, 3)] or [mk["kalan"]]
    arti = sum(k >= 0 for k in kalanlar)
    parcalar = [
        ["Tasarruf", 40, round(40 * _clamp(tasarruf / 0.20)), f"Ay sonunda gelirin %{round(tasarruf * 100)} kadarı kalır (hedef %20)"],
        ["Borç yükü", 30, round(30 * _clamp(1 - yuk / 0.40)), f"Taksit ve krediler gelirin %{round(yuk * 100)} kadarı (sınır %40)"],
        ["Nakit akışı", 30, round(30 * arti / len(kalanlar)), f"Bakılan {len(kalanlar)} ayın {arti} tanesi artıda kapandı"],
    ]
    return {"puan": sum(p[2] for p in parcalar), "mesaj": "", "parcalar": parcalar}


# 4) Harcama alışkanlığı karşılaştırması ---------------------------------------

def harcama_karsilastirma(db: Database, y: int, m: int, geriye: int = 3) -> dict:
    """Etiket başına bu ay, önceki dolu aylar, ortalamaları ve değişim yüzdesi (ortalama yoksa None)."""
    aylar = _dolu_aylar(db, y, m, geriye)
    bu, *onceki = [calc.etiket_payim(db, *ay) for ay in [(y, m), *aylar]]
    satirlar = []
    for ad in set(bu).union(*onceki):
        gecmis = [o.get(ad, 0) for o in onceki]
        ort = sum(gecmis) // len(gecmis) if gecmis else 0
        b = bu.get(ad, 0)
        satirlar.append([ad, b, *gecmis, ort, round((b - ort) * 100 / ort) if ort > 0 else None])
    return {"aylar": [month_label(*a) for a in aylar], "satirlar": sorted(satirlar, key=lambda r: (-r[1], r[0]))}


# 5) Hedef birikim -------------------------------------------------------------

def _ay_farki(bas: date, bit: date) -> int:
    return (bit.year - bas.year) * 12 + bit.month - bas.month


def hedefler(db: Database, y: int, m: int, today: date | None = None) -> dict:
    """Her hedef için vadeye kadar aylık gereken birikim; maaştan beklenen kalanla karşılaştırır.
    Hedefler aynı paradan beslenir: sıradaki hedefe öncekilerden artan kalır. Vadesi geçen hedef pay almaz."""
    today = today or date.today()
    bugun = today if (y, m) == (today.year, today.month) else date(y, m, 1)
    beklenen = maas_yeterliligi(db, y, m)["kalan"]
    out, kullanilan = [], 0
    for h in db.get_json("hedefler", []):
        kalan = max(0, h["tutar"] - h["biriken"])
        gecti = kalan > 0 and date.fromisoformat(h["tarih"]) < bugun
        ay = max(1, _ay_farki(date(y, m, 1), date.fromisoformat(h["tarih"])))
        gereken = 0 if gecti else -(-kalan // ay)              # yukarı yuvarla
        kullanilan += gereken
        out.append({**h, "kalan": kalan, "ay": ay, "gereken": gereken, "gecti": gecti,
                    "yeter": not gecti and kullanilan <= max(beklenen, 0)})
    return {"beklenen": beklenen, "satirlar": out}


# 6) Döviz ve altın varlıkları -------------------------------------------------

def varliklar(db: Database) -> dict:
    """Miktar 'kuruş ölçekli' (100 = 1 birim) tutulur. Kurlar: birim başına kuruş (elle girilir ya da app/kur.py çeker)."""
    kur = db.get_json("kurlar", {})
    satirlar = []
    for v in db.get_json("varliklar", []):
        k = int(kur.get(v["tur"], 0) or 0)
        satirlar.append({"tur": v["tur"], "ad": BIRIMLER[v["tur"]], "miktar": _yazi(v["miktar"]),
                         "kur": k, "tl": round(v["miktar"] * k / 100)})
    return {"kurlar": [[c, BIRIMLER[c], int(kur.get(c, 0) or 0)] for c in BIRIMLER],
            "satirlar": satirlar, "toplam": sum(r["tl"] for r in satirlar)}


# 7) Çoklu hesap yönetimi ------------------------------------------------------

def elle_hesaplar(db: Database) -> list[dict]:
    """Elle eklenen hesaplar. "ayni": bankanın bildirimiyle zaten gelen hesap; hiçbir toplama girmez. Kullanıcı
    seçmediyse adında Garanti ya da hesap numarası geçen banka hesabı aynı sayılır."""
    oto = [b.account for b in calc.bank_accounts(db)]
    return [{**h, "ayni": bool(oto) and h["tur"] == "Banka" and h.get("ayni", "GARANTI" in _norm(h["ad"]) or any(o in h["ad"] for o in oto))}
            for h in db.get_json("hesaplar", [])]


def elle_nakit(db: Database, turler=("Banka", "Nakit")) -> int:
    """Elle yazılan banka / nakit hesaplarındaki para; bankanın bildirimiyle zaten gelen hesap sayılmaz."""
    return sum(h["bakiye"] for h in elle_hesaplar(db) if h["tur"] in turler and not h["ayni"])


def hesap_ozeti(db: Database) -> dict:
    """Kartlar, banka bakiyesi ve avans hesapları (kendiliğinden gelir) + elle eklenen banka / nakit hesapları."""
    otomatik = [[f"Garanti vadesiz **** {b.account}", "Banka", max(0, b.balance), ".".join(reversed(b.date.split("-"))) + " bildirimine göre"]
                for b in calc.bank_accounts(db)]
    for c in calc.card_statuses(db):
        ad = f"{c.name} ({c.card})" if c.name else f"**** {c.card}"
        otomatik.append([ad, "Kredi kartı" if c.card_type == "kredi" else "Banka kartı", -(c.debt or 0),
                         "" if c.used is not None or c.card_type != "kredi" else "Limit bilgisi yok; borç son ekstre ve kayıtlardan" if c.debt is not None
                         else "Limit bilgisi ve ekstre yok; borcu bilinmiyor"])
    for a in calc.advance_statuses(db):
        otomatik.append([a.name, "Avans", -a.debt, ""])
    elle, oto = elle_hesaplar(db), bool(calc.bank_accounts(db))
    satirlar = otomatik + [[h["ad"], h["tur"], 0 if h["ayni"] else -h["bakiye"] if h["tur"] == "Diğer borç" else h["bakiye"],
                            f"Banka bildirimiyle geliyor; elle yazılan {fmt_tl(h['bakiye'])} sayılmaz" if h["ayni"]
                            else "Garanti'den ayrı bir hesap olarak sayılıyor" if oto and h["tur"] == "Banka" else ""] for h in elle]
    kimlik = [None] * len(otomatik) + list(range(len(elle)))
    return {"satirlar": satirlar, "kimlik": kimlik, "toplam": sum(r[2] for r in satirlar)}


# 8) Vergi ve kesinti takibi ---------------------------------------------------

def kesintiler(db: Database, y: int) -> dict:
    """Maaştan kesilen (brüt - net) ve açıklamasında vergi / kesinti kelimesi geçen giderler.
    shortcut: yalnızca anahtar kelimeye bakar, ekstrede ayrı satır olmayan kesintiyi görmez."""
    net, brut = (int(db.get_setting(a, "0") or 0) for a in ("aylik_gelir", "brut_gelir"))
    aylik: dict[str, int] = {}
    satirlar = []
    for t in db.transactions(f"{y:04d}-01-01", f"{y:04d}-12-31"):
        if t["kind"] in (GELIR, KART_ODEMESI, AKTARIM):       # faiz geliri kesinti değildir
            continue
        tutar = -t["amount_kurus"] if t["kind"] == IADE else t["amount_kurus"]
        n = re.sub(r"\bFAIZE\b", "", _norm(t["description"].split("→")[0]))      # okun sağı kişi adıdır; Faize de addır
        anahtar = next((k for k in KESINTI_ANAHTAR if k in n), None)
        if anahtar:
            aylik[t["date"][:7]] = aylik.get(t["date"][:7], 0) + tutar
            satirlar.append([t["date"], t["description"], anahtar, tutar])
    return {"toplam": sum(aylik.values()), "aylik": [[k, v] for k, v in sorted(aylik.items())],
            "satirlar": satirlar, "brut": brut, "net": net, "maas": max(0, brut - net) if brut else 0}
