# -*- coding: utf-8 -*-
"""Finans Studio kurulumu (Kurulum.bat çalıştırır; düzen RGB Studio'nun kurulumuyla aynı).

1) Program klasöründe sanal ortam (.venv) hazırlar ve gerekli paketleri oraya kurar; bilgisayardaki
   Python'a paket eklenmez, kaldırırken klasörle birlikte gider.
2) Adı ve simgesi Finans Studio olan çalıştırıcıyı (.venv/calistir/Finans Studio.exe) hazırlar.
3) Pencerenin kullandığı Microsoft WebView2 yoksa (eski Windows 10) winget ile kurar.
4) Klasöre, Başlat menüsüne ve (sorarak) masaüstüne "Finans Studio" kısayolu koyar, programı Windows'un "Yüklü
   uygulamalar" listesine ekler ve açar.
Kurduklarını kurulum_kaydi.json'a yazar; Kaldir.bat (kaldirma.py) bunları ters sırayla kaldırır.
"""
import ctypes
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile

from app import VERSION, windows_kaydi

APP_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(APP_DIR, "run.py")
VENV = os.path.join(APP_DIR, ".venv")
PYW = os.path.join(VENV, "Scripts", "pythonw.exe")
RECORD = os.path.join(APP_DIR, "kurulum_kaydi.json")   # kaldirma.py neyi kurduğumuzu buradan bilir
NAME = "Finans Studio"
EXE_NAME = NAME + ".exe"
BASE = sys.base_prefix                               # asıl Python klasörü
RUNTIME = os.path.join(VENV, "calistir")             # Finans Studio.exe burada; .venv ile birlikte silinir
ICON = os.path.join(APP_DIR, "app", "simge.ico")
# Paketlerin (pywebview'in kullandığı pythonnet) desteklediği aralık. EN_YENI'yi pythonnet yeni sürümü destekleyince
# artır; Kurulum.bat'taki PYMINOR ile aynı olmalı.
EN_ESKI, EN_YENI = (3, 11), (3, 15)
WEBVIEW2_ADRES = "https://developer.microsoft.com/microsoft-edge/webview2/"


def python_sorunu():
    """Bu Python kurulum için uygun değilse nedeni, uygunsa ""."""
    if struct.calcsize("P") != 8:
        return "32 bit Python kurulu; 64 bit Python gerekli."
    if not EN_ESKI <= sys.version_info[:2] <= EN_YENI:
        return "Python %d.%d ile %d.%d arası bir sürüm gerekli." % (EN_ESKI + EN_YENI)
    return ""


def record(key, value):
    """Kurulumun yüklediklerini kaydeder (kaldırırken yalnızca bizim kurduklarımız kaldırılsın diye)."""
    try:
        data = json.load(open(RECORD, encoding="utf-8"))
    except Exception:
        data = {}
    data[key] = value
    with open(RECORD, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def line(text=""):
    print(text, flush=True)


def head(text):
    line()
    line("=" * 64)
    line("  " + text)
    line("=" * 64)


def install_packages():
    head("1/4  Gerekli paketler kuruluyor (ilk seferde birkaç dakika sürebilir)")
    py = os.path.join(VENV, "Scripts", "python.exe")
    if not os.path.isfile(py):
        line("  •  sanal ortam (.venv) hazırlanıyor ...")
        subprocess.run([sys.executable, "-m", "venv", VENV], check=True)
        record("venv", True)
    r = subprocess.run([py, "-m", "pip", "install", "--upgrade", "--disable-pip-version-check", "-q",
                        "-r", os.path.join(APP_DIR, "requirements.txt")], capture_output=True, text=True)
    if r.returncode:
        line("  KURULAMADI  ->  " + ((r.stderr or r.stdout).strip().splitlines() or ["?"])[-1][:200])
        return False
    line("  tamam")
    return True


# ---- Finans Studio.exe (yöntem RGB Studio'nun kurulumundan)
def _node(key, value=b"", wtype=1, children=(), vlen=None):
    out = bytearray(6) + key.encode("utf-16-le") + b"\0\0"
    while len(out) % 4:
        out += b"\0"
    out += value
    for c in children:
        while len(out) % 4:
            out += b"\0"
        out += c
    if vlen is None:
        vlen = len(value)
    struct.pack_into("<HHH", out, 0, len(out), vlen, wtype)
    return bytes(out)


def version_resource(desc, version, company=NAME, copyright_=NAME):
    """VS_VERSIONINFO: Görev Yöneticisi ve UAC penceresi programın adını buradan okur."""
    v = [int(x) for x in (version.split(".") + ["0", "0", "0"])[:4]]
    ms, ls = (v[0] << 16) | v[1], (v[2] << 16) | v[3]
    fixed = struct.pack("<13I", 0xFEEF04BD, 0x00010000, ms, ls, ms, ls, 0x3F, 0, 0x40004, 1, 0, 0, 0)

    def string(k, val):
        data = val.encode("utf-16-le") + b"\0\0"
        return _node(k, data, 1, vlen=len(val) + 1)

    strings = [string(k, val) for k, val in (
        ("CompanyName", company), ("FileDescription", desc), ("FileVersion", version),
        ("InternalName", NAME), ("LegalCopyright", copyright_), ("OriginalFilename", EXE_NAME),
        ("ProductName", desc), ("ProductVersion", version))]
    table = _node("040904B0", b"", 1, strings, vlen=0)
    sfi = _node("StringFileInfo", b"", 1, [table], vlen=0)
    var = _node("Translation", struct.pack("<HH", 0x0409, 1200), 0)
    vfi = _node("VarFileInfo", b"", 1, [var], vlen=0)
    return _node("VS_VERSION_INFO", fixed, 0, [sfi, vfi])


def icon_resources(ico_path, first_id=9100):
    """.ico dosyasını RT_ICON parçaları ve RT_GROUP_ICON dizinine çevirir."""
    data = open(ico_path, "rb").read()
    _, typ, count = struct.unpack_from("<HHH", data, 0)
    if typ != 1 or not count:
        raise ValueError("geçersiz .ico")
    icons, group = [], bytearray(struct.pack("<HHH", 0, 1, count))
    for i in range(count):
        w, h, cc, res, planes, bits, size, off = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        icons.append((first_id + i, data[off:off + size]))
        group += struct.pack("<BBBBHHIH", w, h, cc, res, planes, bits, size, first_id + i)
    return icons, bytes(group)


def patch_exe(path):
    """Kopyalanan çalıştırıcının adını/açıklamasını ve simgesini Finans Studio yapar (Windows API ile)."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.LoadLibraryExW.restype = ctypes.c_void_p
    k32.LoadLibraryExW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint32]
    k32.FreeLibrary.argtypes = [ctypes.c_void_p]
    k32.BeginUpdateResourceW.restype = ctypes.c_void_p
    k32.BeginUpdateResourceW.argtypes = [ctypes.c_wchar_p, ctypes.c_int]
    k32.UpdateResourceW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint16,
                                    ctypes.c_void_p, ctypes.c_uint32]
    k32.EndUpdateResourceW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    NAMEPROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    LANGPROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint16,
                                  ctypes.c_void_p)
    k32.EnumResourceNamesW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, NAMEPROC, ctypes.c_void_p]
    k32.EnumResourceLanguagesW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, LANGPROC,
                                           ctypes.c_void_p]
    RT_ICON, RT_GROUP_ICON, RT_VERSION = 3, 14, 16

    # 1) mevcut sürüm bilgisi ve simge gruplarını bul (sonra silinecek)
    existing = []
    mod = k32.LoadLibraryExW(path, None, 0x2)          # LOAD_LIBRARY_AS_DATAFILE
    if not mod:
        raise OSError("çalıştırıcı okunamadı")
    try:
        for rtype in (RT_VERSION, RT_GROUP_ICON):
            names = []

            def on_name(h, t, name, lp, names=names):
                n = name or 0
                names.append(int(n) if n < 0x10000 else ctypes.wstring_at(n))
                return 1

            k32.EnumResourceNamesW(mod, rtype, NAMEPROC(on_name), None)
            for n in names:
                langs = []

                def on_lang(h, t, nm, lang, lp, langs=langs):
                    langs.append(lang)
                    return 1

                buf = None if isinstance(n, int) else ctypes.create_unicode_buffer(n)
                key = n if buf is None else ctypes.addressof(buf)
                k32.EnumResourceLanguagesW(mod, rtype, key, LANGPROC(on_lang), None)
                existing += [(rtype, n, lg) for lg in langs]
    finally:
        k32.FreeLibrary(mod)

    # 2) değiştir
    h = k32.BeginUpdateResourceW(path, 0)
    if not h:
        raise OSError(f"kaynak güncellenemedi ({ctypes.get_last_error()})")
    keep = []
    ok = True
    try:
        for rtype, n, lg in existing:
            buf = None if isinstance(n, int) else ctypes.create_unicode_buffer(n)
            keep.append(buf)
            ok &= bool(k32.UpdateResourceW(h, rtype, n if buf is None else ctypes.addressof(buf), lg, None, 0))
        ver = version_resource(NAME, VERSION + ".0")
        vbuf = ctypes.create_string_buffer(ver, len(ver))
        ok &= bool(k32.UpdateResourceW(h, RT_VERSION, 1, 0x0409, vbuf, len(ver)))
        icons, group = icon_resources(ICON)
        bufs = []
        for iid, blob in icons:
            b = ctypes.create_string_buffer(blob, len(blob))
            bufs.append(b)
            ok &= bool(k32.UpdateResourceW(h, RT_ICON, iid, 0x0409, b, len(blob)))
        gbuf = ctypes.create_string_buffer(group, len(group))
        ok &= bool(k32.UpdateResourceW(h, RT_GROUP_ICON, 1, 0x0409, gbuf, len(group)))
    except Exception:
        k32.EndUpdateResourceW(h, 1)        # vazgeç: dosyaya hiç dokunulmaz
        raise
    if not ok:
        k32.EndUpdateResourceW(h, 1)
        raise OSError("kaynak yazılamadı")
    if not k32.EndUpdateResourceW(h, 0):
        raise OSError(f"kaynak kaydedilemedi ({ctypes.get_last_error()})")


def _check(exe, code, timeout=90):
    """exe ile küçük bir Python kodu çalıştırır; çıktısı dosyaya yazılır (pencere açmayan exe'de konsol yok)."""
    fd, out = tempfile.mkstemp(suffix=".txt")
    os.close(fd)
    full = f"import sys\ntry:\n" + "".join("    " + ln + "\n" for ln in code.splitlines()) + \
           f"    r = 'OK'\nexcept BaseException as e:\n    r = 'HATA: ' + repr(e)\nopen({out!r}, 'w', encoding='utf-8').write(r)\n"
    try:
        subprocess.run([exe, "-c", full], timeout=timeout, cwd=APP_DIR)
        res = open(out, encoding="utf-8").read().strip()
    except Exception as e:
        res = f"HATA: {e}"
    finally:
        try:
            os.remove(out)
        except OSError:
            pass
    return res


def build_runtime():
    """Asıl pythonw.exe'nin kopyasından, adı ve simgesi Finans Studio olan bir çalıştırıcı hazırlar (.venv içinde).
    Olmazsa None döner; program .venv'deki pythonw.exe ile açılır (simge ve ad Python'unki kalır)."""
    head(f"2/4  {EXE_NAME} hazırlanıyor")
    ver = f"{sys.version_info.major}{sys.version_info.minor}"
    src = os.path.join(BASE, "pythonw.exe")
    if not (os.path.isfile(src) and os.path.isfile(os.path.join(BASE, f"python{ver}.dll"))):
        line("  Python klasöründe pythonw.exe / python DLL bulunamadı; normal Python ile açılacak.")
        return None
    shutil.rmtree(RUNTIME, ignore_errors=True)
    os.makedirs(RUNTIME)
    exe = os.path.join(RUNTIME, EXE_NAME)
    shutil.copy2(src, exe)
    for name in (f"python{ver}.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        p = os.path.join(BASE, name)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(RUNTIME, name))
    # ._pth: kütüphanelerin yeri (asıl Python + .venv'deki paketler + program klasörü)
    pth = "\n".join([os.path.join(BASE, f"python{ver}.zip"), os.path.join(BASE, "DLLs"), os.path.join(BASE, "Lib"),
                     BASE, os.path.join(VENV, "Lib", "site-packages"), APP_DIR]) + "\n"
    for name in (os.path.splitext(EXE_NAME)[0] + "._pth", f"python{ver}._pth"):
        with open(os.path.join(RUNTIME, name), "w", encoding="utf-8") as f:
            f.write(pth)
    res = _check(exe, "import webview, clr, keyring, openpyxl, pypdf\nimport app.kopru")
    if res != "OK":
        line(f"  Çalıştırıcı denemesi başarısız ({res}); normal Python ile açılacak.")
        shutil.rmtree(RUNTIME, ignore_errors=True)
        return None
    backup = exe + ".yedek"
    shutil.copy2(exe, backup)
    try:
        patch_exe(exe)
        if _check(exe, "pass") != "OK":
            raise OSError("değiştirilen exe çalışmadı")
        line(f"  {EXE_NAME} hazır (Görev Yöneticisi'nde '{NAME}' adıyla görünecek).")
    except Exception as e:
        shutil.copy2(backup, exe)
        line(f"  Ad/simge eklenemedi ({e}); exe yine çalışır ama Görev Yöneticisi'nde 'Python' görünebilir.")
    finally:
        try:
            os.remove(backup)
        except OSError:
            pass
    return exe


def webview2_surumu():
    """Kurulu WebView2 sürümü, yoksa "" (Microsoft'un önerdiği yer: EdgeUpdate kaydındaki pv)."""
    import winreg
    key = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + key),
                       (winreg.HKEY_CURRENT_USER, "Software\\" + key)):
        try:
            with winreg.OpenKey(root, path) as k:
                pv = str(winreg.QueryValueEx(k, "pv")[0])
        except OSError:
            continue
        if pv not in ("", "0.0.0.0"):
            return pv
    return ""


def install_webview2():
    """Program penceresi WebView2 ile çizilir; yoksa kurar. Windows 11'de hazır gelir."""
    head("3/4  Microsoft WebView2")
    if not webview2_surumu():
        line("  Kurulu değil, winget ile kuruluyor (Windows izin isteyebilir) ...")
        try:
            subprocess.run(["winget", "install", "-e", "--id", "Microsoft.EdgeWebView2Runtime", "--silent",
                            "--accept-package-agreements", "--accept-source-agreements"])
        except OSError:
            pass            # winget yok: aşağıda elle kurma adresi yazılır
        if not webview2_surumu():
            line("  KURULAMADI. Program penceresi bununla açılıyor; şu adresten 'Evergreen Bootstrapper'ı indirip kur:")
            line("  " + WEBVIEW2_ADRES)
            return False
    line("  tamam")
    return True


def calistirici():
    """Kısayolun açacağı program: kurulumun hazırladığı exe, yoksa .venv'deki pythonw; ikisi de yoksa ""."""
    return next((p for p in (os.path.join(RUNTIME, EXE_NAME), PYW) if os.path.isfile(p)), "")


def simgeleri_tazele():
    """Windows simgeleri dosya yoluna göre saklar; logo değişince kısayol eski logoyla çizilmesin (SHCNE_ASSOCCHANGED)."""
    import ctypes
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x1000, None, None)


def make_shortcut(lnk, target, special=None):
    """Kısayol oluşturur. special ("Desktop" / "Programs"): lnk yalnızca dosya adıdır, klasör PowerShell içinde bulunur
    ("Masaüstü" / OneDrive gibi Türkçe karakterli yollar konsol kod sayfasında bozulmasın diye)."""
    q = lambda p: str(p).replace("'", "''")      # noqa: E731
    where = (f"(Join-Path ([Environment]::GetFolderPath('{special}')) '{q(lnk)}')" if special else f"'{q(lnk)}'")
    ps = ("$ErrorActionPreference='Stop';$s=(New-Object -ComObject WScript.Shell).CreateShortcut(" + where + ");"
          f"$s.TargetPath='{q(target)}';$s.Arguments='\"{q(SCRIPT)}\"';$s.WorkingDirectory='{q(APP_DIR)}';"
          f"$s.IconLocation='{q(ICON)}';$s.Description='{NAME}';$s.Save()")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                           capture_output=True, text=True, errors="replace", timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))      # uygulamadan çağrılınca siyah pencere açılmasın
    except Exception as e:
        line(f"     ({e})")
        return False
    if r.returncode != 0:
        err = (r.stderr or r.stdout or "").strip().splitlines()
        line("     (" + (err[0][:160] if err else f"kod {r.returncode}") + ")")
        return False
    simgeleri_tazele()
    return True


def shortcuts(target):
    head("4/4  Kısayollar")
    ok = make_shortcut(os.path.join(APP_DIR, NAME + ".lnk"), target)
    line(f"  Klasöre '{NAME}' kısayolu " + ("kondu." if ok else "KONAMADI."))
    ok = make_shortcut(NAME + ".lnk", target, special="Programs")
    line("  Başlat menüsüne kısayol " + ("kondu." if ok else "KONAMADI."))
    try:
        ans = input("  Masaüstüne de kısayol koyayım mı? (E/h): ").strip().lower()
    except EOFError:
        ans = "e"
    if ans in ("", "e", "evet", "y"):
        ok = make_shortcut(NAME + ".lnk", target, special="Desktop")
        line("  Masaüstüne kısayol " + ("kondu." if ok else "KONAMADI."))


def main():
    os.system("")          # konsolda renk/Unicode düzgün çalışsın
    head(f"{NAME} kurulumu")
    line(f"  Python {sys.version.split()[0]}  ({sys.base_prefix})")
    if sys.platform != "win32":
        line("  Bu program sadece Windows'ta çalışır.")
        return 1
    if python_sorunu():
        line(f"  {python_sorunu()} Kurulum.bat'ı çalıştır; uygun Python'u kendisi kurar.")
        return 1
    if "--python" in sys.argv[1:]:            # Kurulum.bat Python'u kendisi kurduysa
        i = sys.argv.index("--python")
        if i + 1 < len(sys.argv):
            record("python", sys.argv[i + 1])
    if not install_packages():
        line("\n  Paketler kurulamadı; internet bağlantısını kontrol edip Kurulum.bat'ı tekrar çalıştır.")
        return 1
    try:
        target = build_runtime() or PYW
    except Exception as e:
        line(f"  Hazırlanamadı ({e}); normal Python ile açılacak.")
        target = PYW
    webview2 = install_webview2()
    shortcuts(target)
    try:
        windows_kaydi.yaz(APP_DIR)
        line("  Windows'un 'Yüklü uygulamalar' listesine eklendi.")
    except OSError as e:
        line(f"  Windows'un 'Yüklü uygulamalar' listesine eklenemedi ({e}).")
    head("Kurulum bitti")
    line(f"  Bundan sonra programı '{NAME}' kısayolu ile aç.")
    line("  Kaldırmak istersen: bu klasördeki Kaldir.bat, uygulamada Sistem > Programı kaldır")
    line("  ya da Windows'ta Ayarlar > Uygulamalar > Yüklü uygulamalar.")
    if not webview2:
        line(f"\n  Önce WebView2'yi kur, sonra programı aç: {WEBVIEW2_ADRES}")
        try:
            input("\n  Kapatmak için Enter'a bas...")
        except EOFError:
            pass
        return 0
    try:
        input("\n  Programı şimdi açmak için Enter'a bas...")
    except EOFError:
        pass
    subprocess.Popen([target, SCRIPT], cwd=APP_DIR)
    return 0


if __name__ == "__main__":
    if "--uygun" in sys.argv[1:]:             # Kurulum.bat bu Python'u kullanabilir mi diye sorar
        sys.exit(1 if python_sorunu() else 0)
    try:
        code = main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        line(f"\n  Kurulumda beklenmeyen hata: {e}")
        code = 1
    if code:
        try:
            input("\n  Kapatmak için Enter'a bas...")
        except EOFError:
            pass
    sys.exit(code)
