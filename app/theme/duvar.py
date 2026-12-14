"""Wallpaper Engine (Steam uygulaması 431960) kütüphanesi: kullanıcının indirdiği duvar kağıtlarını bulur ve
seçileni programın arka planı olsun diye yalnızca bu bilgisayara (127.0.0.1) açık küçük bir HTTP sunucusundan verir.
Sayfa pywebview'in kendi yerel sunucusundan (http) açıldığı için file:// adresini yükleyemez.

Yalnızca video (hareketli) ve scene (kapalı biçim: yalnızca önizleme resmi) türleri. Web türü başkasının JS'idir,
yönetici çalışan programın penceresine gömülmez; application türü exe'dir. Dosyalar kopyalanmaz, yerinden okunur.

RGB Studio'nun studio/duvar.py dosyasından alındı; farkı: kullanıcının eklediği yazı tiplerini de verir (/font/<dosya>).
"""

import json
import mimetypes
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WE_APP = "431960"
VIDEO = (".mp4", ".webm")
RESIM = (".jpg", ".jpeg", ".png", ".gif", ".webp")

FONTLAR = {}         # {adres: dosya yolu}: yazitipi.py doldurur; sunucu yalnızca bunları verir
OZEL = ""            # kullanıcının seçtiği klasör (ayar: we_path); boş: Steam kütüphaneleri
_son = {}            # son tarama: {kimlik: {"ad", "tur", "dosya", "onizleme"}} (sunucu yalnızca bunları verir)
_sunucu = None
_kilit = threading.Lock()


def steam_klasorleri():
    """Bütün Steam kütüphanelerindeki Wallpaper Engine atölye klasörleri (Steam yoksa boş)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = winreg.QueryValueEx(k, "SteamPath")[0]
    except (ImportError, OSError):
        return []
    yollar = [steam]
    try:
        with open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
            yollar += [y.replace("\\\\", "\\") for y in re.findall(r'"path"\s+"([^"]+)"', f.read())]
    except OSError:
        pass
    cikti = []
    for y in yollar:
        k = os.path.normpath(os.path.join(y, "steamapps", "workshop", "content", WE_APP))
        if os.path.isdir(k) and os.path.normcase(k) not in map(os.path.normcase, cikti):
            cikti.append(k)
    return cikti


def coz(yol):
    """Seçilen klasörden (Steam, kütüphane, wallpaper_engine, atölye klasörü ya da onların içi) duvar kağıtlarının klasörü;
    bulunamazsa ""."""
    yol = os.path.normpath(str(yol))
    for ek in ("", WE_APP):
        k = os.path.join(yol, ek)
        if os.path.isdir(k) and any(a.isdigit() and os.path.isfile(os.path.join(k, a, "project.json")) for a in os.listdir(k)):
            return os.path.normpath(k)
    while True:
        k = os.path.join(yol, "steamapps", "workshop", "content", WE_APP)
        if os.path.isdir(k):
            return k
        ust = os.path.dirname(yol)
        if ust == yol:
            return ""
        yol = ust


def klasorler():
    return [OZEL] if OZEL and os.path.isdir(OZEL) else steam_klasorleri()


def _dosya(klasor, ad, uzantilar):
    """project.json'daki dosya adı -> o klasörün İÇİNDEKİ dosyanın yolu (başka yere çıkan ad ya da tür: None)."""
    if not isinstance(ad, str) or not ad.lower().endswith(uzantilar):
        return None
    yol = os.path.join(klasor, os.path.basename(ad.replace("\\", "/")))
    return yol if os.path.isfile(yol) else None


def liste():
    """Kullanılabilir duvar kağıtları: {kimlik: {"ad", "tur": "video" | "scene", "dosya", "onizleme"}}."""
    global _son
    cikti = {}
    for kok in klasorler():
        for kimlik in filter(str.isdigit, os.listdir(kok)):       # atölye kimliği sayıdır (adreste kaçış gerekmez)
            klasor = os.path.join(kok, kimlik)
            try:
                with open(os.path.join(klasor, "project.json"), encoding="utf-8") as f:
                    p = json.load(f)
                tur = str(p.get("type", "")).lower()
            except (OSError, ValueError, AttributeError):
                continue
            onizleme = _dosya(klasor, p.get("preview"), RESIM)
            dosya = _dosya(klasor, p.get("file"), VIDEO) if tur == "video" else None
            if (tur == "video" and dosya) or (tur == "scene" and onizleme):
                cikti[kimlik] = {"ad": str(p.get("title") or kimlik), "tur": tur, "dosya": dosya, "onizleme": onizleme}
    _son = cikti
    return cikti


class _Istek(BaseHTTPRequestHandler):
    """GET /<kimlik>/<dosya | onizleme>; video sarılabilsin ve döngüye girsin diye Range destekli."""

    def log_message(self, *a):
        pass

    def do_GET(self):
        m = re.fullmatch(r"/([^/]+)/(dosya|onizleme)", self.path)
        font = FONTLAR.get(self.path.removeprefix("/font/")) if self.path.startswith("/font/") else None
        yol = font or (m and (_son.get(m[1]) or {}).get(m[2]))
        try:
            boyut = os.path.getsize(yol)
        except (OSError, TypeError):
            return self.send_error(404)
        bas, son, kod = 0, boyut - 1, 200
        r = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if r and (r[1] or r[2]):
            if r[1]:
                bas, son = int(r[1]), min(int(r[2]), son) if r[2] else son
            else:
                bas = max(0, boyut - int(r[2]))
            if bas > son:
                return self.send_error(416)
            kod = 206
        self.send_response(kod)
        self.send_header("Content-Type", mimetypes.guess_type(yol)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        if font:
            self.send_header("Access-Control-Allow-Origin", "*")      # tarayıcı başka adresten fontu ancak böyle yükler
        self.send_header("Content-Length", str(son - bas + 1))
        if kod == 206:
            self.send_header("Content-Range", f"bytes {bas}-{son}/{boyut}")
        self.end_headers()
        try:
            with open(yol, "rb") as f:
                f.seek(bas)
                kalan = son - bas + 1
                while kalan > 0:
                    parca = f.read(min(kalan, 1 << 16))
                    if not parca:
                        break
                    self.wfile.write(parca)
                    kalan -= len(parca)
        except OSError:
            pass                    # tarayıcı videoyu sararken bağlantıyı kapatır


def son():
    """Son tarama (tema önizlemesi her değişiklikte diski taramasın); hiç taranmadıysa tarar."""
    return _son or liste()


def adres(kimlik, hangi):
    """Sayfanın yükleyeceği adres; sunucu ilk istekte açılır (boş port, yalnızca 127.0.0.1)."""
    global _sunucu
    with _kilit:
        if _sunucu is None:
            _sunucu = ThreadingHTTPServer(("127.0.0.1", 0), _Istek)
            _sunucu.daemon_threads = True
            threading.Thread(target=_sunucu.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{_sunucu.server_address[1]}/{kimlik}/{hangi}"
