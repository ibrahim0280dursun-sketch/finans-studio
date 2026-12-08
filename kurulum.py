# -*- coding: utf-8 -*-
"""Finans Studio kurulumu (Kurulum.bat çalıştırır; düzen RGB Studio'nun kurulumuyla aynı).

1) Program klasöründe sanal ortam (.venv) hazırlar ve gerekli paketleri oraya kurar; bilgisayardaki
   Python'a paket eklenmez, kaldırırken klasörle birlikte gider.
2) Klasöre ve (sorarak) masaüstüne "Finans Studio" kısayolu koyar, programı açar.
Kurduklarını kurulum_kaydi.json'a yazar; Kaldir.bat (kaldirma.py) bunları ters sırayla kaldırır.
"""
import json
import os
import struct
import subprocess
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(APP_DIR, "run.py")
VENV = os.path.join(APP_DIR, ".venv")
PYW = os.path.join(VENV, "Scripts", "pythonw.exe")
RECORD = os.path.join(APP_DIR, "kurulum_kaydi.json")   # kaldirma.py neyi kurduğumuzu buradan bilir
NAME = "Finans Studio"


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
    head("1/2  Gerekli paketler kuruluyor (ilk seferde birkaç dakika sürebilir)")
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


def make_shortcut(lnk, desktop=False):
    """Kısayol oluşturur. desktop=True: lnk yalnızca dosya adıdır, masaüstü klasörü PowerShell içinde bulunur
    ("Masaüstü" / OneDrive gibi Türkçe karakterli yollar konsol kod sayfasında bozulmasın diye)."""
    q = lambda p: str(p).replace("'", "''")      # noqa: E731
    where = (f"(Join-Path ([Environment]::GetFolderPath('Desktop')) '{q(lnk)}')" if desktop else f"'{q(lnk)}'")
    ps = ("$ErrorActionPreference='Stop';$s=(New-Object -ComObject WScript.Shell).CreateShortcut(" + where + ");"
          f"$s.TargetPath='{q(PYW)}';$s.Arguments='\"{q(SCRIPT)}\"';$s.WorkingDirectory='{q(APP_DIR)}';"
          f"$s.Description='{NAME}';$s.Save()")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                           capture_output=True, text=True, errors="replace", timeout=60)
    except Exception as e:
        line(f"     ({e})")
        return False
    if r.returncode != 0:
        err = (r.stderr or r.stdout or "").strip().splitlines()
        line("     (" + (err[0][:160] if err else f"kod {r.returncode}") + ")")
    return r.returncode == 0


def shortcuts():
    head("2/2  Kısayollar")
    ok = make_shortcut(os.path.join(APP_DIR, NAME + ".lnk"))
    line(f"  Klasöre '{NAME}' kısayolu " + ("kondu." if ok else "KONAMADI."))
    try:
        ans = input("  Masaüstüne de kısayol koyayım mı? (E/h): ").strip().lower()
    except EOFError:
        ans = "e"
    if ans in ("", "e", "evet", "y"):
        ok = make_shortcut(NAME + ".lnk", desktop=True)
        line("  Masaüstüne kısayol " + ("kondu." if ok else "KONAMADI."))


def main():
    os.system("")          # konsolda renk/Unicode düzgün çalışsın
    head(f"{NAME} kurulumu")
    line(f"  Python {sys.version.split()[0]}  ({sys.base_prefix})")
    if sys.platform != "win32":
        line("  Bu program sadece Windows'ta çalışır.")
        return 1
    if struct.calcsize("P") != 8:
        line("  32 bit Python kurulu. Lütfen python.org'dan 64 bit Python kurup tekrar dene.")
        return 1
    if sys.version_info < (3, 11):
        line("  Python 3.11 veya daha yeni bir sürüm gerekli. python.org'dan güncel Python'u kur.")
        return 1
    if "--python" in sys.argv[1:]:            # Kurulum.bat Python'u kendisi kurduysa
        i = sys.argv.index("--python")
        if i + 1 < len(sys.argv):
            record("python", sys.argv[i + 1])
    if not install_packages():
        line("\n  Paketler kurulamadı; internet bağlantısını kontrol edip Kurulum.bat'ı tekrar çalıştır.")
        return 1
    shortcuts()
    head("Kurulum bitti")
    line(f"  Bundan sonra programı '{NAME}' kısayolu ile aç.")
    line("  Kaldırmak istersen: bu klasördeki Kaldir.bat (ya da Ayarlar > Programı kaldır).")
    try:
        input("\n  Programı şimdi açmak için Enter'a bas...")
    except EOFError:
        pass
    subprocess.Popen([PYW, SCRIPT], cwd=APP_DIR)
    return 0


if __name__ == "__main__":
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
