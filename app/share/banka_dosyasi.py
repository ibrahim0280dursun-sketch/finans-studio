"""Garanti dışındaki bankalardan indirilen hesap / kart dökümünü (.xlsx, .csv) içe aktarma.

oku -> satırlar; tahmin -> hangi sütun ne; onizle -> yazılacak kayıtlar ve atlananların nedeni; yaz -> veritabanına ekler.
Kaynağı "dosya" olan kayıt Garanti bakiyesine ve mail eşleştirmesine karışmaz (calc.bank_accounts, sync._es_kayit).
shortcut: karttaki taksitli alışveriş tek satır olarak yazılır, taksit planı kurulmaz; bankaların taksit sütunu örneği gelince ekle.
"""

import csv
import io
import re
from datetime import date, datetime
from pathlib import Path

from app.data.db import AKTARIM, GELIR, HARCAMA, IADE, KART_ODEMESI, ODEME, Database, _norm

EN_BUYUK = 20 * 1024 * 1024
HESAP, KART_ARTI, KART_EKSI = "hesap", "kart_arti", "kart_eksi"
TURLER = {HESAP: "Hesap hareketleri (eksi tutar para çıkışı)", KART_ARTI: "Kredi kartı (artı tutar harcama)",
          KART_EKSI: "Kredi kartı (eksi tutar harcama)"}
YENI = "yeni"
_TARIH = re.compile(r"(?:(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2}))(?:[ T-]+\d{1,2}[:.]\d{2}.*)?")
_BASLIK = {"tarih": ("ISLEM TARIHI", "TARIH"), "aciklama": ("ACIKLAMA", "ISYERI", "DETAY", "ISLEM"),
           "tutar": ("ISLEM TUTARI", "TUTAR", "BORC", "CIKAN", "GIDEN"), "giren": ("ALACAK", "GIREN", "GELEN", "YATAN")}


def tarih(v) -> str | None:
    if isinstance(v, (datetime, date)):
        return (v.date() if isinstance(v, datetime) else v).isoformat()
    m = _TARIH.fullmatch(str(v or "").strip())
    if not m:
        return None
    y, a, g = (m[1], m[2], m[3]) if m[1] else (m[6], m[5], m[4])
    try:
        return date(int(y) + (2000 if len(y) == 2 else 0), int(a), int(g)).isoformat()
    except ValueError:
        return None


def tutar(v) -> int | None:
    """Hücre -> kuruş. Excel sayısı, 1.234,56 / 1,234.56, sondaki eksi ve (parantez) de okunur; emin değilse None."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return round(v * 100) if abs(v) < 1e12 else None          # nan da burada elenir
    s = re.sub(r"\s|TL|TRY|₺", "", str(v), flags=re.I).replace("−", "-")
    eksi = s.startswith(("-", "(")) or s.endswith("-")
    s = s.strip("+-()")
    if not re.fullmatch(r"\d+|\d{1,3}(\.\d{3})+(,\d{1,2})?|\d{1,3}(,\d{3})+(\.\d{1,2})?|\d+[.,]\d{1,2}", s):
        return None
    m = re.fullmatch(r"(.*?)(?:[.,](\d{1,2}))?", s)
    k = int(re.sub(r"\D", "", m[1])) * 100 + int((m[2] or "0").ljust(2, "0"))
    return -k if eksi else k


def _puan(satirlar) -> int:
    """Hem tarihi hem tutarı okunan satır sayısı: doğru sayfa ve ayraç bununla bulunur."""
    return sum(any(tarih(h) for h in s) and any(tutar(h) is not None for h in s) for s in satirlar)


def oku(yol) -> list[list]:
    """Dosyanın bütün satırları, sütun sayısı eşitlenmiş. Okunamayan dosyada ValueError."""
    yol = Path(yol)
    if yol.stat().st_size > EN_BUYUK:
        raise ValueError("Dosya çok büyük. Daha kısa bir tarih aralığı indir.")
    veri = yol.read_bytes()
    if veri[:2] == b"PK":
        import openpyxl
        try:
            wb = openpyxl.load_workbook(io.BytesIO(veri), read_only=True, data_only=True)
            adaylar = []
            for ws in wb.worksheets:
                ws.reset_dimensions()                   # bankaların dosyasında yazılı boyut yanlış olabiliyor
                adaylar.append([list(s) for s in ws.iter_rows(values_only=True)])
        except Exception as e:
            raise ValueError("Excel dosyası açılamadı. Excel'de açıp .xlsx olarak yeniden kaydet.") from e
    elif veri[:4] == b"%PDF":
        raise ValueError("PDF okunamaz. Bankadan Excel ya da CSV olarak indir.")
    elif veri[:4] == b"\xd0\xcf\x11\xe0" or veri.lstrip()[:1] == b"<":
        raise ValueError("Bu eski Excel biçimi (.xls). Excel'de açıp \"Farklı kaydet\" ile .xlsx yap, sonra onu seç.")
    else:
        for kod in ("utf-16",) if veri[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1254"):
            try:
                metin = veri.decode(kod)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError("Dosyanın yazısı okunamadı.")
        try:
            adaylar = [list(csv.reader(io.StringIO(metin, newline=""), delimiter=a)) for a in ";\t,|"]
        except csv.Error as e:
            raise ValueError("CSV dosyası okunamadı.") from e
    satirlar = max(adaylar, key=_puan, default=[])
    if not _puan(satirlar):
        raise ValueError("Dosyada tarihi ve tutarı okunabilen satır yok. Bankanın Excel ya da CSV dökümünü seç.")
    en = max(map(len, satirlar))
    return [s + [None] * (en - len(s)) for s in satirlar]


def _yazi(v) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def basliklar(satirlar) -> list[str]:
    """Sütun adları: ilk hareketten önceki, tanıdık başlığı en çok olan satır; başlıksız sütun "3. sütun"."""
    ilk = next(i for i, s in enumerate(satirlar) if _puan([s]))
    bilinen = [k for ks in _BASLIK.values() for k in ks]
    bas = max(reversed(satirlar[:ilk]), key=lambda s: sum(any(k in _norm(_yazi(h)) for k in bilinen) for h in s), default=[None] * len(satirlar[0]))
    return [_yazi(h)[:40] or f"{i + 1}. sütun" for i, h in enumerate(bas)]


def tahmin(satirlar) -> dict:
    """{"tarih", "aciklama", "tutar", "giren": sütun sırası (giren yoksa ""), "tur"}"""
    adlar, hareket = [_norm(b) for b in basliklar(satirlar)], [s for s in satirlar if _puan([s])]
    dolu = {"tarih": lambda i: sum(tarih(s[i]) is not None for s in hareket),
            "tutar": lambda i: sum(tutar(s[i]) is not None for s in hareket),
            "aciklama": lambda i: sum(len(_yazi(s[i])) for s in hareket if tarih(s[i]) is None and tutar(s[i]) is None)}
    dolu["giren"] = dolu["tutar"]
    out = {}
    for alan, kelimeler in _BASLIK.items():
        uygun = [i for i in range(len(adlar)) if i not in out.values() and dolu[alan](i)]
        out[alan] = next((i for k in kelimeler for i in uygun if k in adlar[i] and "BAKIYE" not in adlar[i]), None)
        if out[alan] is None and alan != "giren":
            uygun = [i for i in uygun if "BAKIYE" not in adlar[i]] or uygun or [0]
            out[alan] = uygun[0] if alan == "tarih" else max(uygun, key=dolu[alan])
    if out["giren"] is None:
        out["giren"] = ""
    ustu = _norm(" ".join(_yazi(h) for s in satirlar[:satirlar.index(hareket[0])] for h in s))
    tutarlar = [t for s in hareket if (t := tutar(s[out["tutar"]]))]
    kart = "KART" in ustu and "HESAP NO" not in ustu and "IBAN" not in ustu
    out["tur"] = HESAP if not kart else KART_ARTI if sum(t > 0 for t in tutarlar) * 2 >= len(tutarlar) else KART_EKSI
    return out


def _tur(db: Database, aciklama: str, miktar: int, kart: bool) -> str:
    """miktar eksi: para çıktı."""
    n, kelime = _norm(aciklama), set(re.findall(r"[A-Z]+", _norm(aciklama)))
    kart_odemesi = re.search(r"KART\w*\s+(BORC\w*\s+)?ODEME", n)
    if kart:
        return HARCAMA if miktar < 0 else KART_ODEMESI if kart_odemesi or re.search(r"\bODEME(NIZ)?\b|TESEKKUR", n) else IADE
    if miktar < 0 and kart_odemesi:
        return KART_ODEMESI
    ad = _norm(db.get_setting("kullanici_adi") or "").split()
    if len(ad) > 1 and kelime.issuperset(ad) and kelime & {"HAVALE", "EFT", "FAST", "TRANSFER", "HVL", "VIRMAN"}:
        return AKTARIM
    if miktar < 0:
        return HARCAMA if "ATM" in kelime or "PARA CEKME" in n or "NAKIT CEK" in n else ODEME
    if kelime & {"IADE", "IADESI"}:
        return IADE
    return AKTARIM if "KREDI KULLANDIR" in n else GELIR          # çekilen kredi gelir değildir


def onizle(db: Database, satirlar, d: dict) -> tuple[list[dict], int]:
    """(kayıtlar, okunamayan satır sayısı). Kaydın "durum"u YENI ya da atlanma nedenidir."""
    kart = d["kart"] if d["tur"] != HESAP else None
    bilinen, sayac, kayitlar, okunamayan = db.known_mail_ids(), {}, [], 0
    banka = re.sub(r"[^0-9A-Z]", "", _norm(d["banka"]))
    # elle ya da mailden yazılmış aynı kayıt: her biri bir dosya satırıyla eşleşir. Kart ödemesi hem hesabın hem kartın
    # dökümünde vardır: ikinci dosyadaki eşi yazılmaz
    eski = [t for t in db.transactions() if not (t["mail_id"] or "").startswith(f"dosya:{banka}:{kart or ''}:")
            and (t["source"] == "elle" or t["kind"] == KART_ODEMESI or (kart and t["source"] != "dosya" and t["card"] == kart))]
    krediler = [k["monthly_kurus"] for k in db.loans()]
    for s in satirlar:
        gun, t = tarih(s[d["tarih"]]), tutar(s[d["tutar"]])
        if d["giren"] != "":
            giren = tutar(s[d["giren"]])
            t = None if t is None and giren is None else abs(giren or 0) - abs(t or 0)
        elif t is not None and d["tur"] == KART_ARTI:
            t = -t
        if gun is None or t is None:
            okunamayan += bool(_puan([s])) or gun is not None
            continue
        if not t:
            continue
        ad = _yazi(s[d["aciklama"]])[:200] or "Banka hareketi"
        tur, temel = _tur(db, ad, t, bool(kart)), f"dosya:{banka}:{kart or ''}:{gun}:{t}:{_norm(ad)}"
        sayac[temel] = no = sayac.get(temel, 0) + 1              # aynı gün iki aynı alışveriş ikisi de yazılsın
        k = {"kimlik": f"{temel}:{no}", "tarih": gun, "ad": ad, "miktar": t, "tur": tur, "kart": kart, "durum": YENI, "es": None}
        if k["kimlik"] in bilinen:
            k["durum"] = "zaten aktarılmış"
        elif not kart and t < 0 and "KREDI" in _norm(ad) and "TAKSIT" in _norm(ad) and any(abs(x + t) <= 100 for x in krediler):
            k["durum"] = "Krediler'de sayılıyor"
        else:
            es = next((e for e in eski if e["amount_kurus"] == abs(t) and (e["kind"] in (HARCAMA, ODEME) if tur in (HARCAMA, ODEME) else e["kind"] == tur)
                       and (e["card"] in (None, kart) or (not kart and tur == KART_ODEMESI)) and abs((date.fromisoformat(e["date"]) - date.fromisoformat(gun)).days) <= (3 if kart or tur == KART_ODEMESI else 1)), None)
            if es:
                eski.remove(es)
                k["durum"] = "elinde var: " + es["description"]
                if kart and tur == KART_ODEMESI and not es["card"]:
                    k["es"] = es["id"]                       # hangi karta ödendiği bu dökümle belli oldu
        kayitlar.append(k)
    return kayitlar, okunamayan


def yaz(db: Database, kayitlar) -> int:
    """Yeni kayıtları ekler; döner: eklenen sayısı."""
    kart = next((k["kart"] for k in kayitlar if k["kart"]), None)
    if kart:
        db.upsert_card(kart)
    for k in kayitlar:
        if k["es"]:
            db.update_transaction(k["es"], card=kart)
    return sum(db.add_transaction(k["tarih"], k["ad"], k["miktar"], k["tur"], card=k["kart"], source="dosya", mail_id=k["kimlik"]) is not None
               for k in kayitlar if k["durum"] == YENI)
