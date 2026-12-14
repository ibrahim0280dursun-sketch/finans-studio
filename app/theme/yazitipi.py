"""Yazı tipleri (Tema sayfası): Windows'ta kurulu olanlar ve kullanıcının dosyadan ekledikleri.
Eklenen dosya veri klasöründeki fontlar/ içine kopyalanır (güncelleme app/ içindeki tanımadığı dosyaları siler);
sayfa onu duvar.py'nin yerel sunucusundan yükler. RGB Studio'nun studio/yazitipi.py dosyasından alındı.
"""

import os
import shutil
from urllib.parse import quote

from app.paths import data_dir

from . import duvar
from .tema import DEFAULT_FONT, FONT_RE

IMZA = {".ttf": (b"\x00\x01\x00\x00", b"true"), ".otf": (b"OTTO",), ".woff": (b"wOFF",), ".woff2": (b"wOF2",)}


_HARF = "abcçdefgğhıijklmnoöpqrsştuüvwxyz"


def sirala_anahtari(text):
    """Türkçe alfabeye göre sıralama (ç, ğ, ı, ö, ş, ü doğru yerde)."""
    t = str(text).replace("I", "ı").replace("İ", "i").lower()
    return [(1, _HARF.index(c)) if c in _HARF else (0, ord(c)) for c in t]


def klasor():
    return str(data_dir() / "fontlar")


def eklenenler():
    """{ad: sayfanın yükleyeceği adres}"""
    try:
        dosyalar = os.listdir(klasor())
    except OSError:
        return {}
    duvar.FONTLAR = {quote(d): os.path.join(klasor(), d) for d in dosyalar if os.path.splitext(d)[1].lower() in IMZA}
    return {os.path.splitext(os.path.basename(yol))[0]: duvar.adres("font", ad) for ad, yol in duvar.FONTLAR.items()}


def ekle(yol):
    """Dosyayı programa kopyalar, yazı tipinin adını (dosya adı) döndürür; uygun değilse ValueError."""
    ad, uz = os.path.splitext(os.path.basename(yol))
    uz = uz.lower()
    with open(yol, "rb") as f:
        bas = f.read(4)
    if uz not in IMZA or bas not in IMZA[uz]:
        raise ValueError("bu dosya bir .ttf, .otf, .woff ya da .woff2 yazı tipi değil.")
    ad = "".join(ch for ch in ad if FONT_RE.fullmatch(ch)).strip()[:60] or "Yazı tipi"
    os.makedirs(klasor(), exist_ok=True)
    for u in IMZA:                                  # aynı adın eski kopyası başka uzantıyla kalmasın
        eski = os.path.join(klasor(), ad + u)
        if u != uz and os.path.exists(eski):
            os.remove(eski)
    hedef = os.path.join(klasor(), ad + uz)
    if os.path.normcase(os.path.abspath(yol)) != os.path.normcase(hedef):
        shutil.copyfile(yol, hedef)
    return ad


def kurulu():
    """Windows'ta kurulu yazı tipi aileleri (GDI)."""
    try:
        import ctypes
        from ctypes import wintypes as w
        gdi, user = ctypes.WinDLL("gdi32"), ctypes.WinDLL("user32")
    except (ImportError, AttributeError, OSError):
        return set()

    class LOGFONT(ctypes.Structure):
        _fields_ = [("olcu", w.LONG * 5), ("bayrak", w.BYTE * 8), ("ad", w.WCHAR * 32)]

    adlar = set()
    GERI = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.POINTER(LOGFONT), ctypes.c_void_p, w.DWORD, w.LPARAM)

    def geri(lf, _tm, _tur, _l):
        adlar.add(lf.contents.ad)
        return 1

    user.GetDC.argtypes, user.GetDC.restype = [w.HWND], w.HDC
    user.ReleaseDC.argtypes = [w.HWND, w.HDC]
    gdi.EnumFontFamiliesExW.argtypes = [w.HDC, ctypes.POINTER(LOGFONT), GERI, w.LPARAM, w.DWORD]
    ara = LOGFONT()
    ara.bayrak[3] = 1                               # DEFAULT_CHARSET: hepsi
    dc = user.GetDC(None)
    try:
        gdi.EnumFontFamiliesExW(dc, ctypes.byref(ara), GERI(geri), 0, 0)
    finally:
        user.ReleaseDC(None, dc)
    return {a for a in adlar if FONT_RE.fullmatch(a)}     # "@" ile başlayan dikey türler de elenir


def liste():
    return sorted(kurulu() | set(eklenenler()) | {DEFAULT_FONT}, key=sirala_anahtari)
