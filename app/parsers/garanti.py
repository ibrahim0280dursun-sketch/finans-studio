"""Garanti BBVA bildirim maili ayrıştırıcısı.

ÖNEMLİ: Bu ilk sürüm, gerçek mail örnekleri görülmeden, Garanti'nin bilinen bildirim
dilinden yola çıkılarak yazıldı. Bu yüzden toleranslı çalışır:
- Tutar + tür kesin bulunursa işlem olarak kaydedilir.
- Emin olunamazsa mail "İncelenecek" listesine düşer; hiçbir mail sessizce kaybolmaz.
Gerçek örnekler toplandıkça tests/fixtures/mails altına eklenip kurallar iyileştirilmeli.
"""

import html
import re
from dataclasses import dataclass
from datetime import date

from app.data.money import parse_tl

SENDER_HINTS = ("garantibbva.com.tr", "garanti.com.tr", "garantibbva")

_AMOUNT = r"(?<!\d)(?<!\d[.,])(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)\s*(?:TL|TRY|₺)"
_AMOUNT_RE = re.compile(_AMOUNT, re.I)
_DATE_RE = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b")
_CARD_RE = re.compile(
    r"(?:\*{2,}|X{2,}|x{2,}|son dört hanesi|son 4 hanesi|ile biten)\s*[:\-]?\s*(\d{4})"
    r"|(\d{4})\s*ile biten", re.I)
_TAKSIT_RE = re.compile(r"(\d{1,2})\s*taksit", re.I)
# taksit reklamı: bu kelimelerin geçtiği cümledeki sayı alışverişin taksidi değildir
_REKLAM = ("fırsat", "firsat", "imkan", "imkân", "avantaj", "kampanya", "seçenek", "secenek", "taksite varan", "takside varan", "peşin fiyat", "pesin fiyat")
_CUMLE = r"(?:[^.\n]|(?<=\d)\.(?=\d))*"        # tutardaki nokta (1.250) cümleyi bitirmez
_MERCHANT_RES = [
    re.compile(r"itibar[iı]yle\s+(.{2,60}?)\s+firmasından", re.I),
    re.compile(r"\b([A-Z0-9ÇĞİÖŞÜ][A-Z0-9ÇĞİÖŞÜ .&*'/\-]{2,60}?)\s+(?:isimli|adlı|unvanlı)?\s*"
               r"(?:üye\s*)?i[sş]yerin(?:de|den)", re.I),
    re.compile(r"(?:i[sş]yeri|üye i[sş]yeri|merchant)\s*[:\-]\s*([^\n\r]{3,60})", re.I),
    re.compile(r"(?:açıklama|aciklama)\s*[:\-]\s*([^\n\r]{3,60})", re.I),
]


@dataclass
class ParsedMail:
    kind: str                 # harcama | iade | kart_odemesi | odeme | gelir
    amount_kurus: int
    date: str                 # YYYY-AA-GG
    description: str
    card: str | None = None
    installments: int = 1     # >1 ise taksitli


def html_to_text(raw: str) -> str:
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\xa0]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def is_bank_mail(sender: str) -> bool:
    s = (sender or "").lower()
    return any(h in s for h in SENDER_HINTS)


def _low(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def classify(subject: str, text: str) -> str | None:
    t = _low(subject + "\n" + text)
    # Bilgi/reklam/şifre mailleri: işlem değil
    if any(k in t for k in ("şifre", "sifre", "doğrulama kodu", "kampanya", "fırsat", "bonus kazan")) \
            and not any(k in t for k in ("harcama", "işlem tutarı", "islem tutari")):
        return None
    if any(k in t for k in ("iade", "iptal edildi")):
        return "iade"
    if any(k in t for k in ("kart borcu", "kredi kartı ödemesi", "kredi karti odemesi",
                            "kartınıza ödeme", "kartiniza odeme", "borç ödemesi", "ekstre borcunuz ödendi")):
        return "kart_odemesi"
    if any(k in t for k in ("kredi taksit", "kredinizin", "kredi ödemesi")):
        return "odeme"
    if any(k in t for k in ("fatura ödemesi", "fatura odemesi", "otomatik ödeme", "otomatik odeme")):
        return "odeme"
    if any(k in t for k in ("hesabınıza", "hesabiniza")) and any(
            k in t for k in ("gelen", "yatırıldı", "yatirildi", "maaş", "maas", "havale geldi", "fast geldi")):
        return "gelir"
    if any(k in t for k in ("harcama", "alışveriş", "alisveris", "işlem yapılmıştır", "islem yapilmistir",
                            "kartınızla", "kartinizla", "kartınız ile", "işlem tutarı", "islem tutari",
                            "provizyon")):
        return "harcama"
    if "ekstre" in t or "hesap özeti" in t:
        return None  # ekstre bildirimi tek bir işlem değil; incelenecek listesine düşer
    return None


def _strip_limits(text: str) -> str:
    """Limit cümlelerini çıkarır; işlem tutarı yerine limit tutarı okunmasın."""
    return re.sub(_CUMLE + "limit" + _CUMLE, " ", text, flags=re.I)


def _taksit_sayisi(text: str) -> int:
    for cumle in re.findall(_CUMLE, text):
        m = _TAKSIT_RE.search(cumle)
        if m and 1 < int(m.group(1)) <= 36 and not any(k in _low(cumle) for k in _REKLAM):
            return int(m.group(1))
    return 1


def find_amount(text: str) -> int | None:
    text = _strip_limits(text)
    # "1.250,00 TL tutarında" / "İşlem tutarı: 1.250,00 TL" kalıplarını tercih et
    m = re.search(_AMOUNT + r"\s*(?:tutar[ıi]nda|tutarl[ıi])", text, re.I)
    if m:
        return parse_tl(m.group(1))
    m = re.search(r"tutar[ıi]?\s*[:\-]?\s*" + _AMOUNT, text, re.I)
    if m:
        return parse_tl(m.group(1))
    m = _AMOUNT_RE.search(text)
    return parse_tl(m.group(1)) if m else None


@dataclass
class AccountMove:
    ref: str                  # dekont numarası (tekil)
    date: str
    description: str
    label: str                # bankanın etiketi: "Kart Ödemesi", "Para Transferi"...
    amount: int               # kuruş; eksi: hesaptan çıkan
    balance: int


_ACC_RE = re.compile(r"Hesap (?:Numarası|No)\s*:\s*[\d*]+\s*-\s*\**(\d{2,})")
_SIGNED = r"(-?\d{1,3}(?:\.\d{3})*,\d{2})"
_BALANCE_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4}) tarihine ait gün sonu bakiye.*?Gün Sonu Bakiye\s*:\s*" + _SIGNED, re.S)
_MOVE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})\n(.+)\n(?:(.+)\n)?" + _SIGNED + r"\n" + _SIGNED
                      + r"\n(\d{4}-\d{2}-\d{2}-[\d.]+)$", re.M)


def _signed(s: str) -> int:
    return int(s.replace(".", "").replace(",", ""))


def parse_account(text: str) -> tuple[str, list[AccountMove], tuple[str, int] | None] | None:
    """Günlük bakiye / hesap hareketleri maili -> (hesap no sonu, hareketler, (gün, gün sonu bakiyesi)). Değilse None."""
    text = "\n".join(ln for ln in (x.strip() for x in text.splitlines()) if ln)
    acc = _ACC_RE.search(text)
    if not acc:
        return None
    moves = [AccountMove(m[8], f"{m[3]}-{m[2]}-{m[1]}", m[4], m[5] or "", _signed(m[6]), _signed(m[7]))
             for m in _MOVE_RE.finditer(text)]
    b = _BALANCE_RE.search(text)
    if not moves and not b:
        return None
    return acc[1], sorted(moves, key=lambda m: m.ref), (f"{b[3]}-{b[2]}-{b[1]}", _signed(b[4])) if b else None


@dataclass
class LimitInfo:
    card: str | None
    available: int
    limit: int | None = None


_AVAIL_RE = re.compile(r"(?:kullan[ıi]labilir|kalan)\s+(?:kart\s+)?limit(?:iniz|i)?\s*[:\-]?\s*" + _AMOUNT, re.I)
_LIMIT_RE = re.compile(r"(?<!kullanılabilir )(?<!kalan )kart\s+limit(?:iniz|i)\s*[:\-]?\s*" + _AMOUNT, re.I)


def parse_limit(text: str) -> LimitInfo | None:
    """Mailde 'kullanılabilir limitiniz 12.345,67 TL' gibi bir bilgi varsa döner."""
    text = html_to_text(text) if "<" in text and ">" in text else text
    flat = re.sub(r"\s+", " ", text)
    m = _AVAIL_RE.search(flat)
    if not m:
        return None
    lm = _LIMIT_RE.search(flat)
    return LimitInfo(find_card(flat), parse_tl(m.group(1)), parse_tl(lm.group(1)) if lm else None)


def is_summary_mail(subject: str, text: str) -> bool:
    """Günlük/dönemsel özet maili mi? (Tek işlem gibi okunmamalı; işlemler ayrı maillerle geliyor.)"""
    t = _low((subject or "") + "\n" + (text or "")[:600])
    return any(k in t for k in ("günlük", "gunluk", "gün sonu", "gun sonu", "haftalık", "haftalik",
                                "hesap hareketleri", "özet bilgi", "ozet bilgi"))


def find_date(text: str, fallback: date | None) -> str | None:
    m = _DATE_RE.search(text)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            pass
    return fallback.isoformat() if fallback else None


def find_card(text: str) -> str | None:
    m = _CARD_RE.search(text)
    if not m:
        return None
    return m.group(1) or m.group(2)


def find_merchant(text: str) -> str | None:
    for rx in _MERCHANT_RES:
        m = rx.search(text)
        if m:
            name = re.sub(r"\s+", " ", m.group(1)).strip(" .:-")
            if len(name) >= 3:
                return name[:60]
    return None


def parse(subject: str, body: str, mail_date: date | None = None) -> ParsedMail | None:
    """Maili ayrıştırır. Emin olunamazsa None döner (mail incelenecek listesine gider)."""
    text = html_to_text(body) if "<" in body and ">" in body else body
    kind = classify(subject or "", text)
    if kind is None:
        return None
    amount = find_amount(text)
    if not amount:
        return None
    d = find_date(text, mail_date)
    if not d:
        return None
    merchant = find_merchant(text)
    if kind == "kart_odemesi":
        desc = "Kredi kartı borç ödemesi"
    elif kind == "gelir":
        desc = merchant or "Hesaba gelen para"
    else:
        desc = merchant or (subject or "Garanti işlemi").strip()
    installments = _taksit_sayisi(text) if kind == "harcama" else 1
    return ParsedMail(kind, amount, d, desc, find_card(text), installments)
