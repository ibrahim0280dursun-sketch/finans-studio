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

_AMOUNT = r"(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})|\d+(?:,\d{1,2})?)\s*(?:TL|TRY|₺)"
_AMOUNT_RE = re.compile(_AMOUNT, re.I)
_DATE_RE = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b")
_CARD_RE = re.compile(
    r"(?:\*{2,}|X{2,}|x{2,}|son dört hanesi|son 4 hanesi|ile biten)\s*[:\-]?\s*(\d{4})"
    r"|(\d{4})\s*ile biten", re.I)
_TAKSIT_RE = re.compile(r"(\d{1,2})\s*taksit", re.I)
_MERCHANT_RES = [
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


def find_amount(text: str) -> int | None:
    # "tutarı" kelimesine en yakın tutarı tercih et
    m = re.search(r"tutar[ıi]?\s*[:\-]?\s*" + _AMOUNT, text, re.I)
    if m:
        return parse_tl(m.group(1))
    m = _AMOUNT_RE.search(text)
    return parse_tl(m.group(1)) if m else None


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
    installments = 1
    if kind == "harcama":
        m = _TAKSIT_RE.search(text)
        if m and 1 < int(m.group(1)) <= 36:
            installments = int(m.group(1))
    return ParsedMail(kind, amount, d, desc, find_card(text), installments)
