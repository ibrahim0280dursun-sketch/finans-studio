"""Tablo sıralaması için anahtarlar (Qt'den bağımsız, test edilebilir).

Hücre yazısından ne olduğunu anlar: tarih (31.12.2026 / 31.12), ay adı (Aralık 2026),
"2/3" gibi oranlar, "12 gün", sayılar ve düz yazı. Yazılar Türkçe alfabe sırasıyla dizilir.
"""

import re

TR_ALPHABET = "abcçdefgğhıijklmnoöprsştuüvyz"
_ORDER = {ch: i for i, ch in enumerate(TR_ALPHABET)}
TR_MONTHS = ["ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül",
             "ekim", "kasım", "aralık"]

_DATE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
_DAY_MONTH = re.compile(r"^(\d{2})\.(\d{2})$")
_FRACTION = re.compile(r"^(\d+)\s*/\s*(\d+)$")
_DAYS = re.compile(r"^(\d+)\s*gün$")
_NUMBER = re.compile(r"^-?[\d.]+(,\d+)?\s*(₺|tl|TL)?$")

# Sıralama sınıfları: sayılar ve tarihler "sayısal", yazılar "metin"
NUM, DATE, TEXT = 0, 1, 2


def tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def tr_text_key(s: str) -> tuple:
    out = []
    for ch in tr_lower(s.strip()):
        if ch in _ORDER:
            out.append(_ORDER[ch] + 1000)
        else:
            out.append(ord(ch) if ord(ch) < 1000 else ord(ch) + 1000)
    return tuple(out)


def _number(s: str) -> float | None:
    if not _NUMBER.match(s):
        return None
    s = re.sub(r"\s*(₺|tl|TL)$", "", s)
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") >= 1 and re.match(r"^-?\d{1,3}(\.\d{3})+$", s):
        s = s.replace(".", "")  # 12.500 -> binlik ayıracı
    try:
        return float(s)
    except ValueError:
        return None


def sort_key(value) -> tuple | None:
    """(sınıf, değer) döndürür; boş hücre için None (her zaman en sona konur)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return (NUM, float(value))
    if isinstance(value, (int, float)):
        return (NUM, float(value))
    s = str(value).strip()
    if not s:
        return None
    if s.startswith("●"):
        s = s.lstrip("● ").strip()
    m = _DATE.match(s)
    if m:
        d, mo, y = m.groups()
        return (DATE, f"{y}-{mo}-{d}")
    m = _DAY_MONTH.match(s)
    if m:
        d, mo = m.groups()
        return (DATE, f"{mo}-{d}")
    parts = s.split()
    if len(parts) == 2 and tr_lower(parts[0]) in TR_MONTHS and parts[1].isdigit():
        return (DATE, f"{int(parts[1]):04d}-{TR_MONTHS.index(tr_lower(parts[0])) + 1:02d}")
    m = _FRACTION.match(s)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return (NUM, a / b if b else float(a))
    m = _DAYS.match(s)
    if m:
        return (NUM, float(m.group(1)))
    low = tr_lower(s)
    if low == "bugün":
        return (NUM, 0.0)
    if low in ("geçti", "bitti"):
        return (NUM, -1.0)
    n = _number(s)
    if n is not None:
        return (NUM, n)
    return (TEXT, tr_text_key(s))


def sort_rows(keys: list, descending: bool = False) -> list[int]:
    """Satır anahtarlarına göre yeni sıra (satır indeksleri). Boşlar her yönde en sonda kalır."""
    filled = [i for i, k in enumerate(keys) if k is not None]
    empty = [i for i, k in enumerate(keys) if k is None]
    filled.sort(key=lambda i: keys[i], reverse=descending)
    return filled + empty


def numeric_column(keys: list) -> bool:
    """Sütundaki dolu hücrelerin hepsi sayı/tarih ise True (ilk tıkta büyükten küçüğe sıralanır)."""
    vals = [k for k in keys if k is not None]
    return bool(vals) and all(k[0] in (NUM, DATE) for k in vals)


# Başlığa tıklama döngüsü: yok -> ilk yön -> ters yön -> yok
def next_state(current: tuple[int, bool] | None, col: int, numeric: bool) -> tuple[int, bool] | None:
    """current: (sütun, azalan_mı) ya da None. Dönen değer yeni durum."""
    first_desc = numeric  # sayı/tarih: büyükten küçüğe; yazı: A'dan Z'ye
    if current is None or current[0] != col:
        return (col, first_desc)
    if current[1] == first_desc:
        return (col, not first_desc)
    return None
