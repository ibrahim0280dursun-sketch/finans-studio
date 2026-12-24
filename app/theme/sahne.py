"""Wallpaper Engine sahnesinin (scene.pkg) ana görselini çıkarır; atölye klasörü yalnızca okunur.
RGB Studio'nun studio/duvar_studio/kutuphane.py dosyasından alındı: birinde düzelen ötekine de taşınır."""

import json
import struct

from PIL import Image

EN_BUYUK = 512 << 20          # paketteki sayılara güvenilmez: tek görsel en çok bu kadar açılır


def _paket(d):
    """Paketteki dosyalar: {ad: bytes}."""
    def metin(o):
        n = struct.unpack_from("<I", d, o)[0]
        return d[o + 4:o + 4 + n].decode("utf-8"), o + 4 + n
    surum, o = metin(0)
    if not surum.startswith("PKGV"):
        raise ValueError("scene paketi değil")
    n = struct.unpack_from("<I", d, o)[0]
    o += 4
    kayit = []
    for _ in range(n):
        ad, o = metin(o)
        kayit.append((ad, *struct.unpack_from("<II", d, o)))
        o += 8
    return {ad: d[o + bas:o + bas + boy] for ad, bas, boy in kayit}


def _lz4(d, boyut):
    """LZ4 blok açma (standart kütüphanede yok)."""
    if boyut > EN_BUYUK:
        raise ValueError("görsel çok büyük")
    c, i = bytearray(), 0
    while i < len(d):
        b = d[i]
        i += 1
        n = b >> 4
        if n == 15:
            while True:
                n += d[i]
                i += 1
                if d[i - 1] != 255:
                    break
        c += d[i:i + n]
        i += n
        if i >= len(d):
            break
        geri = d[i] | d[i + 1] << 8
        i += 2
        n = (b & 15) + 4
        if n == 19:
            while True:
                n += d[i]
                i += 1
                if d[i - 1] != 255:
                    break
        if not 0 < geri <= len(c) or len(c) + n > boyut:
            raise ValueError("bozuk LZ4")
        bas = len(c) - geri
        parca = bytes(c[bas:bas + n])
        c += (parca * (n // len(parca) + 1))[:n]           # geri < n ise kendini tekrarlar
    if len(c) != boyut:
        raise ValueError("bozuk LZ4")
    return bytes(c)


def _doku(t):
    """.tex -> (dosya baytları, uzantı) ya da (PIL.Image, ".png"); desteklenmeyen biçimde ValueError."""
    i, b = t.find(b"TEXI"), t.find(b"TEXB")
    if i < 0 or b < 0:
        raise ValueError("doku değil")
    bicim, bayrak, _tw, _th, w, h = struct.unpack_from("<6i", t, i + 9)
    if bayrak & 4:
        raise ValueError("animasyon kareleri")              # tek resim değil, yan yana dizilmiş kareler
    surum = int(t[b + 4:b + 8])
    o = b + 9 + 4                                           # görsel sayısı atlanır
    if surum >= 3:
        o += 4
    if surum >= 4:
        if struct.unpack_from("<i", t, o)[0]:
            raise ValueError("video dokusu")
        o += 4
    o += 4                                                  # mipmap sayısı; ilki en büyüğü
    mw, mh = struct.unpack_from("<ii", t, o)
    o += 8
    lz4 = acik = 0
    if surum >= 2:
        lz4, acik = struct.unpack_from("<iI", t, o)
        o += 8
    boy = struct.unpack_from("<I", t, o)[0]
    veri = t[o + 4:o + 4 + boy]
    if lz4:
        veri = _lz4(veri, acik)
    if veri.startswith(b"\x89PNG"):
        return veri, ".png"
    if veri.startswith(b"\xff\xd8\xff"):
        return veri, ".jpg"
    if bicim == 0 and len(veri) == mw * mh * 4:             # ham RGBA; doku 2'nin kuvvetine tamamlanmıştır
        return Image.frombytes("RGBA", (mw, mh), veri).crop((0, 0, min(w, mw), min(h, mh))), ".png"
    raise ValueError("doku biçimi desteklenmiyor")


def _dokular(p):
    """Sahnedeki görsellerin doku adları (nesne -> model -> malzeme -> ilk doku)."""
    for nesne in json.loads(p["scene.json"].decode("utf-8-sig")).get("objects", []):
        try:
            malzeme = json.loads(p[nesne["image"]].decode("utf-8-sig"))["material"]
            yield "materials/" + json.loads(p[malzeme].decode("utf-8-sig"))["passes"][0]["textures"][0] + ".tex"
        except (KeyError, IndexError, TypeError, ValueError):
            continue                                        # görsel olmayan nesne (yazı, ses) ya da hazır malzeme


def sahne_gorseli(pkg, hedef):
    """scene.pkg'nin en büyük görselini hedef + uzantı olarak yazar, yolunu döndürür; bulunamazsa ValueError."""
    try:
        with open(pkg, "rb") as f:
            p = _paket(f.read())
        adaylar = [p[a] for a in dict.fromkeys(_dokular(p)) if a in p]
    except (OSError, KeyError, AttributeError, struct.error, ValueError) as e:
        raise ValueError(f"Bu duvar kağıdının paketi okunamadı ({e}).") from e

    def alan(t):
        i = t.find(b"TEXI")
        w, h = struct.unpack_from("<ii", t, i + 25) if 0 <= i <= len(t) - 33 else (0, 0)
        return w * h
    for t in sorted(adaylar, key=alan, reverse=True):
        if alan(t) < 640 * 360:                             # süs parçası; arka plan olmaz
            break
        try:
            veri, uz = _doku(t)
        except (ValueError, IndexError, struct.error):
            continue
        if isinstance(veri, bytes):
            with open(hedef + uz, "wb") as f:
                f.write(veri)
        else:
            veri.save(hedef + uz)
        return hedef + uz
    raise ValueError("Bu duvar kağıdında çıkarılabilecek bir ana görsel yok.")
