"""Para ve tarih yardımcıları.

Tutarlar veritabanında kuruş (tam sayı) olarak tutulur; ondalık hatası olmaz.
"""

import calendar
import re
from datetime import date


def parse_tl(text: str) -> int:
    """'1.234,56' / '1234,56' / '1234.56' / '1.234' -> kuruş."""
    s = str(text).strip().replace("TL", "").replace("₺", "").replace(" ", "")
    if not s:
        raise ValueError("boş tutar")
    neg = s.startswith("-")
    s = s.lstrip("+-")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    value = round(float(s) * 100)
    return -value if neg else value


def fmt_tl(kurus: int, decimals: bool = False) -> str:
    """kuruş -> '1.234 ₺' (Türkçe biçim)."""
    neg = kurus < 0
    k = abs(int(kurus))
    lira, kr = divmod(k, 100)
    s = f"{lira:,}".replace(",", ".")
    if decimals or kr:
        s += f",{kr:02d}"
    return ("-" if neg else "") + s + " ₺"


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    day = min(d.day, calendar.monthrange(y, m)[1])
    return date(y, m, day)


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def month_bounds(year: int, month: int) -> tuple[str, str]:
    last = calendar.monthrange(year, month)[1]
    return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last:02d}"


AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
         "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def month_label(year: int, month: int) -> str:
    return f"{AYLAR[month - 1]} {year}"
