"""Analiz ekranının hesapları (prototip). Tutarlar kuruş (int), tarihler ISO metin.

Çoğu fonksiyon yalnızca işlemleri okur. Elle girilen şeyler (hedefler, döviz/altın, elle hesaplar, kurlar)
ayarlar tablosunda JSON olarak durur. Aylık toplamlar Bu Ay ekranıyla aynı yerden (calc.month_summary) gelir.
"""

import re
from datetime import date

from app.data import calc
from app.data.db import AKTARIM, GELIR, IADE, KART_ODEMESI, Database, _norm
from app.data.money import add_months, fmt_tl, month_bounds, month_label

BIRIMLER = {"USD": "Dolar", "EUR": "Euro", "XAU": "Gram altın"}
LISTELER = {"hedef": "hedefler", "varlik": "varliklar", "hesap": "hesaplar",
            "butce": "butceler", "abonelik": "abonelikler", "iade": "iadeler", "beklenen": "beklenenler"}   # silme / düzenleme anahtarı -> ayar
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
    """Bu Ay ekranıyla aynı toplamlar; taksit ve kredi ayrı durur çünkü gelecek aylarda da kesin düşer."""
    s = calc.month_summary(db, y, m)
    taksit = sum(d.amount for d in s.dues if d.kind == "taksit")
    kredi = sum(d.amount for d in s.dues if d.kind == "kredi")
    return {"gelir": s.gelir, "degisken": s.harcama - taksit, "fatura": s.odeme - kredi,
            "taksit_kredi": taksit + kredi, "kalan": s.kalan}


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
    """Bütün önerileri kurala çevirir (ayar açıksa). Kurallar Etiketler ekranında görünür ve silinebilir."""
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
    gelir = int(db.get_setting("aylik_gelir", "0") or 0)
    yuk = bu["taksit_kredi"] + fatura + degisken
    oran = round(yuk * 100 / gelir) if gelir > 0 else None
    durum = ("gelir yazılmamış" if oran is None else "yeterli" if yuk <= gelir * 0.8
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
    bu, *onceki = [{ad: a for ad, _, a in calc.tag_breakdown(db, *ay)} for ay in [(y, m), *aylar]]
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


def hedefler(db: Database, y: int, m: int) -> dict:
    """Her hedef için vadeye kadar aylık gereken birikim; maaştan beklenen kalanla karşılaştırır.
    Hedefler aynı paradan beslenir: sıradaki hedefe öncekilerden artan kalır."""
    beklenen = maas_yeterliligi(db, y, m)["kalan"]
    out, kullanilan = [], 0
    for h in db.get_json("hedefler", []):
        kalan = max(0, h["tutar"] - h["biriken"])
        ay = max(1, _ay_farki(date(y, m, 1), date.fromisoformat(h["tarih"])))
        gereken = -(-kalan // ay)                              # yukarı yuvarla
        kullanilan += gereken
        out.append({**h, "kalan": kalan, "ay": ay, "gereken": gereken, "yeter": kullanilan <= max(beklenen, 0)})
    return {"beklenen": beklenen, "satirlar": out}


# 6) Döviz ve altın varlıkları -------------------------------------------------

def varliklar(db: Database) -> dict:
    """Miktar 'kuruş ölçekli' (100 = 1 birim) tutulur. Kurlar: birim başına kuruş (elle girilir, ağa çıkmaz)."""
    kur = db.get_json("kurlar", {})
    satirlar = []
    for v in db.get_json("varliklar", []):
        k = int(kur.get(v["tur"], 0) or 0)
        satirlar.append({"tur": v["tur"], "ad": BIRIMLER[v["tur"]], "miktar": _yazi(v["miktar"]),
                         "kur": k, "tl": round(v["miktar"] * k / 100)})
    return {"kurlar": [[c, BIRIMLER[c], int(kur.get(c, 0) or 0)] for c in BIRIMLER],
            "satirlar": satirlar, "toplam": sum(r["tl"] for r in satirlar)}


# 7) Çoklu hesap yönetimi ------------------------------------------------------

def hesap_ozeti(db: Database) -> dict:
    """Kartlar, banka bakiyesi ve avans hesapları (kendiliğinden gelir) + elle eklenen banka / nakit hesapları."""
    otomatik = [[f"Garanti vadesiz **** {b.account}", "Banka", max(0, b.balance), ".".join(reversed(b.date.split("-"))) + " bildirimine göre"]
                for b in calc.bank_accounts(db)]
    for c in calc.card_statuses(db):
        ad = f"{c.name} ({c.card})" if c.name else f"**** {c.card}"
        otomatik.append([ad, "Kredi kartı" if c.card_type == "kredi" else "Banka kartı", -(c.debt or 0),
                         "" if c.used is not None else "Kartlar ekranında limit bilgisi yok"])
    for a in calc.advance_statuses(db):
        otomatik.append([a.name, "Avans", -a.debt, ""])
    elle = db.get_json("hesaplar", [])
    satirlar = otomatik + [[h["ad"], h["tur"], -h["bakiye"] if h["tur"] == "Diğer borç" else h["bakiye"], ""] for h in elle]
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
        n = _norm(t["description"])
        anahtar = next((k for k in KESINTI_ANAHTAR if k in n), None)
        if anahtar:
            aylik[t["date"][:7]] = aylik.get(t["date"][:7], 0) + tutar
            satirlar.append([t["date"], t["description"], anahtar, tutar])
    return {"toplam": sum(aylik.values()), "aylik": [[k, v] for k, v in sorted(aylik.items())],
            "satirlar": satirlar, "brut": brut, "net": net, "maas": max(0, brut - net) if brut else 0}
