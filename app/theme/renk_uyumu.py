"""Renk uyumu (Tema sayfası): masaüstündeki Wallpaper Engine duvar kağıdının rengini bulur ve temanın vurgu renklerine
okunur parlaklıkta çevirir. RGB Studio'nun studio/renk_uyumu.py dosyasından alındı; görev çubuğu yalnızca orada boyanır.
Hiçbir dosyaya yazmaz."""

import colorsys
import json
import os

from . import duvar
from .duvar import RESIM
from .tema import COLOR_RE

BAS = "window.TASARIM = "      # RGB Studio'nun Duvar kağıdı sayfasında yapılanların tasarim.js'i böyle başlar
RENKLI = .1                # en büyük - en küçük kanal: bunun altı siyah / gri, yani renk belirtilmemiş sayılır
TONLAR, ESIK = 24, .0002   # önizleme: ton kovası sayısı ve en az renklilik (cizim.js palet ile aynı kural)


def acik_duvar(ayar, ana):
    """Ana ekrandaki duvar kağıdının klasörü ya da "". ayar: proje.we_ayari; ana: ana ekranın Windows'taki sırası."""
    secili = ayar.get("selectedwallpapers") if isinstance(ayar, dict) else None
    if not isinstance(secili, dict):
        return ""
    d = secili.get("Monitor0" if ayar.get("layout") else f"Monitor{ana}") or secili.get("Monitor0")
    dosya = d.get("file") if isinstance(d, dict) else None
    return os.path.dirname(dosya) if isinstance(dosya, str) else ""


def _hex(rgb):
    return "#" + "".join(f"{round(max(0, min(1, x)) * 255):02x}" for x in rgb)


def _renkli(h):
    return isinstance(h, str) and COLOR_RE.fullmatch(h) and max(hex_to_rgb(h[:7])) - min(hex_to_rgb(h[:7])) >= RENKLI * 255


def _yazili(p):
    """project.json'daki schemecolor ("r g b", 0..1). Bazı dosyalarda sayının sonunda fazladan nokta var."""
    try:
        r, g, b = (float(x.rstrip(".")) for x in p["general"]["properties"]["schemecolor"]["value"].split())
        return _hex((r, g, b))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _tasarim(klasor):
    """Duvar kağıdı sayfasında yapılmışsa kaydedilen iki renk."""
    try:
        with open(os.path.join(klasor, "tasarim.js"), encoding="utf-8") as f:
            v = json.loads(f.read().strip().removeprefix(BAS.strip()).rstrip(";"))["arkaRenk"]
        return v if isinstance(v, list) else []
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _resim(yol):
    """Önizleme resminin en baskın bir ya da iki tonu; renksizse []."""
    try:
        from PIL import Image
    except ImportError:                  # güncelleme paketi kuramadıysa program yine açılır, renk resimden bulunmaz
        return []
    try:
        with Image.open(yol) as im:
            b = im.convert("RGB").resize((64, 36)).tobytes()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return []
    kova = [0.0] * TONLAR
    for i in range(0, len(b), 3):
        c = (max(b[i:i + 3]) - min(b[i:i + 3])) / 255
        if c >= .05:
            kova[int(colorsys.rgb_to_hls(*(x / 255 for x in b[i:i + 3]))[0] * TONLAR) % TONLAR] += c * c
    if sum(kova) < len(b) / 3 * ESIK:
        return []
    bir = kova.index(max(kova))
    uzak = [v if min(abs(i - bir), TONLAR - abs(i - bir)) >= 3 else 0 for i, v in enumerate(kova)]
    iki = uzak.index(max(uzak))
    return [_hex(colorsys.hls_to_rgb((i + .5) / TONLAR, .5, 1)) for i in ([bir, iki] if uzak[iki] > kova[bir] * .12 else [bir])]


def duvar_rengi(klasor):
    """Duvar kağıdının (birinci, ikinci ya da None) rengi; belirgin rengi yoksa None."""
    if not klasor:
        return None
    p = _proje(klasor)
    onizleme = _icindeki(klasor, p.get("preview"))
    for bul in (lambda: [_yazili(p)], lambda: _tasarim(klasor), lambda: _resim(onizleme) if onizleme.lower().endswith(RESIM) else []):
        renkler = [h for h in bul() if _renkli(h)]
        if renkler:
            return renkler[0], renkler[1] if len(renkler) > 1 else None
    return None


def _isik(rgb):
    return sum(k * (v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4) for k, v in zip((.2126, .7152, .0722), rgb))


def _okunur(renk, zemin, ikinci=False):
    """Rengin tonu kalır; parlaklığı hem zeminde hem üstündeki beyaz yazıyla en az 3:1 karşıtlık verecek yere çekilir
    (ikisi birden olmuyorsa zemin kazanır). ikinci: beyaz yazı taşımayan ikinci vurgu, zeminden daha uzak."""
    z = _isik([x / 255 for x in hex_to_rgb(zemin[:7])])
    alt, ust = 3 * (z + .05) - .05, (z + .05) / 3 - .05       # zeminden açık olacaksa en az, koyu olacaksa en çok
    if alt < .30:                                             # .30: beyazla 3:1 sınırı
        hedef = .5 if ikinci else (alt + .30) / 2
    elif ust > 0:
        hedef = min(ust, .30) * (.5 if ikinci else .8)        # koyu yazı da üstünde okunsun
    else:
        hedef = min(1, alt * 1.05)
    ton, a, b = colorsys.rgb_to_hls(*(x / 255 for x in hex_to_rgb(renk[:7])))[0], 0.0, 1.0
    for _ in range(20):
        m = (a + b) / 2
        a, b = (m, b) if _isik(colorsys.hls_to_rgb(ton, m, .75)) < hedef else (a, m)
    return _hex(colorsys.hls_to_rgb(ton, a, .75))


def uyarla(tema, renkler):
    """Tema (theme_full) + duvar_rengi -> vurguları değişmiş yeni tema; şeffaflıklar temadaki gibi kalır."""
    if not renkler:
        return tema
    bir = _okunur(renkler[0], tema["bg"])
    return {**tema, "accent": bir + tema["accent"][7:], "heading": bir + tema["heading"][7:],
            "accent2": _okunur(renkler[1] or renkler[0], tema["bg"], True) + tema["accent2"][7:]}


# ---- masaüstündeki duvar kağıdı ----

def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _icindeki(klasor, ad):
    """project.json'daki ad -> klasörün içindeki dosya (dışarı çıkan ya da olmayan: "")."""
    yol = os.path.join(klasor, os.path.basename(ad.replace("\\", "/"))) if isinstance(ad, str) and ad else ""
    return yol if os.path.isfile(yol) else ""


def _proje(klasor):
    try:
        with open(os.path.join(klasor, "project.json"), encoding="utf-8-sig") as f:
            p = json.load(f)
        return p if isinstance(p, dict) else {}
    except (OSError, ValueError):
        return {}


def we_klasoru():
    """wallpaper_engine klasörü; kurulu değilse "". Elle seçilmiş klasör <kütüphane>/steamapps/workshop/content/431960'tır."""
    elle = [os.path.normpath(os.path.join(duvar.OZEL, *[".."] * 4))] if duvar.OZEL else []
    for y in elle + duvar.steam_kutuphaneleri():
        k = os.path.join(y, "steamapps", "common", "wallpaper_engine")
        if os.path.isfile(os.path.join(k, "wallpaper64.exe")):
            return k
    return ""


def we_ayari(we):
    """Wallpaper Engine'in masaüstü ayarı (layout, selectedwallpapers); okunamazsa None."""
    try:
        with open(os.path.join(we, "config.json"), encoding="utf-8-sig") as f:
            c = json.load(f)
        c = c.get(os.environ.get("USERNAME", "")) or next(v for v in c.values() if isinstance(v, dict) and "general" in v)
        c = c["general"]["wallpaperconfig"]
        return c if isinstance(c, dict) else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
        return None


def ana_sira():
    """Ana ekranın Windows sırası (Wallpaper Engine'in "MonitorN"i)."""
    import ctypes
    from ctypes import wintypes
    ekranlar = []
    tur = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    user = ctypes.WinDLL("user32")
    user.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.c_void_p, tur, wintypes.LPARAM]
    # ana ekranın sol üst köşesi her zaman (0, 0)'dır
    user.EnumDisplayMonitors(None, None, tur(lambda _m, _dc, rc, _p: ekranlar.append((rc[0].left, rc[0].top)) or True), 0)
    return ekranlar.index((0, 0)) if (0, 0) in ekranlar else 0


_iz, _renk = None, None      # son bakılan dosyaların tarihi ve bulunan renk


def _tarih(*yol):
    try:
        return os.stat(os.path.join(*yol)).st_mtime_ns
    except OSError:
        return 0


def masaustu_rengi():
    """Masaüstündeki duvar kağıdının rengi (duvar_rengi); Wallpaper Engine yoksa ya da kağıt renksizse None.
    Ayar dosyası değişmedikçe yeniden okunmaz; o an okunamıyorsa (Wallpaper Engine yazıyor) son renk kalır."""
    global _iz, _renk
    we = we_klasoru()
    if not we:
        return None
    iz = (we, _tarih(we, "config.json"))
    if iz != _iz and (ayar := we_ayari(we)) is not None:
        _renk, _iz = duvar_rengi(acik_duvar(ayar, ana_sira())), iz
    return _renk
