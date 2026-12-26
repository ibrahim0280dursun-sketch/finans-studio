# -*- coding: utf-8 -*-
"""Finans Studio'yu kaldırır (Kaldir.bat çalıştırır; Sistem > Programı kaldır da bunu açar).

Kurulumun TERSİ sırayla (düzen RGB Studio'nun kaldırmasıyla aynı):
  1) Açık Finans Studio'yu kapatır.
  2) Kısayolları siler (masaüstü, program klasörü, Başlat menüsü).
  3) Sorarak verileri siler (veritabanı, yedekler, kayıtlı Gmail şifresi). Varsayılan: verilere dokunma.
     Silmeden önce Belgeler\\FinansStudio'ya son bir yedek önerir.
  4) Sorarak program dosyalarını (paketler .venv içinde, onunla gider), en son da kurulumun yüklediği Python'u siler.
     Program dosyaları siliniyorsa Windows'un "Yüklü uygulamalar" listesindeki kaydı da siler.
     Klasörde programa ait olmayan bir şey varsa ona ve klasöre dokunmaz.
Neyi kurulumun yüklediği kurulum_kaydi.json'da yazar. Kayıtta olmayan (senin önceden kurduğun) şeylere dokunmaz.
Belgeler\\FinansStudio içindeki Excel çıktıları senin belgendir, silinmez; geride kalanlar sonda listelenir.
--evet: soru sormaz, her sorunun varsayılan yanıtını kullanır (veriler ve Python kalır). Verileri de silmek için
--verileri-sil eklenir.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(APP_DIR, ".venv")
RECORD = os.path.join(APP_DIR, "kurulum_kaydi.json")
NAME = "Finans Studio"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\FinansStudio"      # app/windows_kaydi.py yazar
DATA_DIR = os.environ.get("FINANS_STUDIO_HOME") or os.path.join(os.environ.get("APPDATA", ""), "FinansStudio")
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
HOME = os.path.expanduser("~")
DOCS = os.path.join(HOME, "Documents")
DOCS_DIR = os.path.join(DOCS if os.path.isdir(DOCS) else HOME, "FinansStudio")      # app/paths.py export_dir ile aynı yer
AUTO = "--evet" in sys.argv                  # sessiz kaldırma: her sorunun varsayılan yanıtı
DELETE_DATA = "--verileri-sil" in sys.argv
# Program klasöründe bize ait adlar (küçük harf). MAYBE_OURS: kaynak zip'inden gelir ama adı kullanıcının kendi
# klasörüyle aynı olabilir; yalnızca klasörde yabancı bir şey yoksa silinir. Kök dosya eklersen buraya da ekle.
OURS = {".venv", "app", "run.py", "requirements.txt", "kurulum.bat", "kaldir.bat", "kurulum.py", "kaldirma.py",
        "kurulum_kaydi.json", "yedek", "license", "finans studio.lnk"}
MAYBE_OURS = {"__pycache__", "docs", "tests", "tools", ".github", ".gitattributes", ".gitignore", "readme.md", "claude.md"}


def line(text=""):
    print(text, flush=True)


def head(text):
    line()
    line("=" * 64)
    line("  " + text)
    line("=" * 64)


def ask(question, default=True):
    if AUTO:
        return default
    hint = "(E/h)" if default else "(e/H)"
    try:
        ans = input(f"  {question} {hint}: ").strip().lower()
    except EOFError:
        return default
    if not ans:
        return default
    return ans in ("e", "evet", "y", "yes")


def run(cmd, **kw):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW,
                              timeout=kw.pop("timeout", 300), **kw)
    except Exception as e:
        return subprocess.CompletedProcess(cmd, 1, "", str(e))


def powershell(script):
    return run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script])


def load_record():
    try:
        return json.load(open(RECORD, encoding="utf-8"))
    except Exception:
        return {}


def remove(path):
    try:
        if os.path.isdir(path):
            shutil.rmtree(path)
        elif os.path.exists(path):
            os.remove(path)
        else:
            return False
        line(f"     silindi: {path}")
        return True
    except OSError as e:
        line(f"     silinemedi: {path} ({e})")
        return False


def close_app():
    head("1/4  Açık Finans Studio kapatılıyor")
    q = VENV.replace("'", "''")
    r = powershell(
        "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne " + str(os.getpid()) +
        " -and $_.ExecutablePath -like '" + q + "\\*' } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $_.ProcessId }")
    pids = [p for p in (r.stdout or "").split() if p.isdigit()]
    line(f"  {len(pids)} işlem kapatıldı." if pids else "  Açık Finans Studio yok.")


def remove_shortcuts():
    head("2/4  Kısayollar")
    r = powershell("[Environment]::GetFolderPath('Desktop'); [Environment]::GetFolderPath('Programs')")
    dirs = [d.strip() for d in (r.stdout or "").splitlines() if d.strip()]
    if not any([remove(os.path.join(d, NAME + ".lnk")) for d in [APP_DIR] + dirs]):
        line("  Kısayol bulunamadı.")


def read_settings():
    """Veritabanındaki ayarlar (Gmail adresi, ikinci yedek klasörü); okunamazsa boş."""
    db = os.path.join(DATA_DIR, "finans.db")
    if not os.path.isfile(db):
        return {}
    try:
        con = sqlite3.connect(db)
        try:
            return dict(con.execute("SELECT key, value FROM settings WHERE key IN ('gmail_adres', 'yedek_klasoru')"))
        finally:
            con.close()
    except sqlite3.Error:
        return {}


def encrypted():
    """Açılış parolası konmuşsa şifreli veri dosyasının yolu (app/data/kasa.py), yoksa None."""
    path = os.path.join(DATA_DIR, "finans.kasa")
    return path if os.path.isfile(path) else None


def last_backup():
    """Veritabanının son halini Belgeler\\FinansStudio'ya kopyalar -> dosya yolu. Alınamazsa hata çağırana gider."""
    os.makedirs(DOCS_DIR, exist_ok=True)
    if encrypted():       # olduğu gibi, şifreli kopyalanır
        return shutil.copyfile(encrypted(), os.path.join(DOCS_DIR, f"finans-{time.strftime('%Y%m%d-%H%M%S')}.kasa"))
    path = os.path.join(DOCS_DIR, f"finans-{time.strftime('%Y%m%d-%H%M%S')}.db")
    src = sqlite3.connect(os.path.join(DATA_DIR, "finans.db"))
    try:
        dst = sqlite3.connect(path)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return path


def remove_data(settings):
    head("3/4  Veriler")
    if not os.path.isdir(DATA_DIR):
        line("  Veri klasörü yok.")
        return
    if not (DELETE_DATA or ask("Verilerin (veritabanı, yedekler, kayıtlı Gmail şifresi) de silinsin mi? Geri alınamaz. "
                               + DATA_DIR, default=False)):
        line("  Verilere dokunulmadı; programı yeniden kurarsan kaldığın yerden devam edersin.")
        return
    if (encrypted() or os.path.isfile(os.path.join(DATA_DIR, "finans.db"))) and ask(f"Önce son bir yedek alınsın mı? {DOCS_DIR}"):
        try:
            line(f"  Yedek alındı: {last_backup()}")
        except (OSError, sqlite3.Error) as e:
            line(f"  Yedek alınamadı ({e}). Verilerin silinmedi.")
            return
    addr = settings.get("gmail_adres")
    if addr:        # şifre Windows Kimlik Bilgisi Yöneticisi'nde: .venv'deki keyring ile silinir
        r = run([os.path.join(VENV, "Scripts", "python.exe"), "-c",
                 "import sys, keyring; keyring.delete_password('FinansStudio-Gmail', sys.argv[1])", addr])
        line("  Kayıtlı Gmail şifresi silindi." if r.returncode == 0 else
             "  Kayıtlı Gmail şifresi silinemedi (ya da yoktu): Kimlik Bilgisi Yöneticisi'nden bakabilirsin.")
    elif encrypted():
        line("  Verilerin parolalı olduğu için Gmail adresin okunamadı. Kayıtlı Gmail şifresini Kimlik Bilgisi Yöneticisi'nden "
             "silebilirsin (FinansStudio-Gmail).")
    remove(DATA_DIR)


def program_files():
    """(silinecek yollar, program klasörü ya da None, klasördeki yabancı adlar).
    .git varsa bu bir geliştirme klasörüdür: yalnızca .venv silinir. Yabancı bir şey varsa (ör. program doğrudan
    Masaüstü'ne açılmışsa) yalnızca adı kesin bizim olanlar silinir, klasör kalır."""
    if os.path.exists(os.path.join(APP_DIR, ".git")):
        return [VENV], None, []
    names = os.listdir(APP_DIR)
    foreign = sorted(n for n in names if n.lower() not in OURS | MAYBE_OURS)
    delete = OURS if foreign else OURS | MAYBE_OURS
    return [os.path.join(APP_DIR, n) for n in names if n.lower() in delete], None if foreign else APP_DIR, foreign


def cleanup_script(steps, paths, folder):
    """Kapanınca çalışacak komut dosyası. Dosyalar bu pencere (ve onu açan Kaldir.bat) kapanana kadar kullanımda
    olabilir: Temp'e geçilir ve hepsi silinene kadar 60 sn boyunca tekrar denenir.
    Program klasörü /s OLMADAN silinir: içinde başka bir şey kaldıysa Windows klasörü silmez."""
    q = lambda p: p.replace("%", "%%")      # noqa: E731
    lines = ["@echo off", "chcp 65001 >nul", 'cd /d "%TEMP%"', "timeout /t 2 /nobreak >nul"]
    lines += steps
    lines += ["set /a n=0", ":tekrar", 'set "kalan="']
    for p in map(q, paths):
        lines += [f'if exist "{p}\\" ( rmdir /s /q "{p}" >nul 2>&1 ) else if exist "{p}" del /f /q "{p}" >nul 2>&1',
                  f'if exist "{p}" set "kalan=1"']
    if folder:
        lines += [f'rmdir "{q(folder)}" >nul 2>&1', f'if exist "{q(folder)}" set "kalan=1"']
    lines += ["if defined kalan if %n% lss 30 ( set /a n+=1 & timeout /t 2 /nobreak >nul & goto tekrar )",
              f'if defined kalan ( echo. & echo  Bazi dosyalar silinemedi: "{q(folder or APP_DIR)}" & echo  Elle silebilirsin. '
              "& pause & goto son )",
              "echo.", "echo  Finans Studio kaldirildi.", "timeout /t 4 >nul", ":son", 'del "%~f0"']
    cmd = os.path.join(tempfile.gettempdir(), "finans_studio_kaldir.cmd")
    with open(cmd, "w", encoding="utf-8", newline="") as f:          # chcp 65001 sonrası satırlar UTF-8 okunur
        f.write("\r\n".join(lines) + "\r\n")
    return cmd


def unregister():
    """"Yüklü uygulamalar" listesindeki kaydı siler; kayıt başka klasördeki bir kurulumunsa dokunmaz."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
            where = winreg.QueryValueEx(k, "InstallLocation")[0]
        if os.path.normcase(where) == os.path.normcase(APP_DIR):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
            line("  Windows'un uygulama listesinden çıkarıldı.")
    except FileNotFoundError:
        pass
    except OSError as e:
        line(f"  Windows'un uygulama listesinden çıkarılamadı ({e}).")


def final_cleanup(rec):
    """Program dosyaları ve Python bu betik çalışırken silinemez: kapanınca çalışacak bir komut dosyası bırakılır."""
    head("4/4  Program dosyaları ve Python")
    steps = []
    paths, folder, foreign = program_files()
    if paths == [VENV]:
        line("  Bu klasörde .git var (geliştirme klasörü): klasör silinmez, yalnızca kurulan paketler (.venv) silinir.")
        remove(RECORD)
    else:
        if foreign:
            line("  Bu klasörde programa ait olmayan dosyalar var; onlara ve klasöre dokunulmayacak:")
            line("     " + ", ".join(foreign[:8]) + (f" ve {len(foreign) - 8} tane daha" if len(foreign) > 8 else ""))
        if not ask(f"Program dosyaları silinsin mi? (geri alınamaz) {APP_DIR}"):
            paths, folder = [], None
    if paths:
        unregister()
    py = rec.get("python")
    if py and ask(f"Kurulum Python'u da yüklemişti ({py}). O da kaldırılsın mı? "
                  "(başka Python programın varsa 'h' de)", default=False):
        steps.append(f"winget uninstall -e --id {py} --silent --accept-source-agreements")
    if not steps and not paths:
        line("  Program dosyaları yerinde bırakıldı.")
        return None
    return cleanup_script(steps, paths, folder)


def leftovers(settings):
    """Kaldırmadan sonra bilgisayarda kalanlar: kullanıcı bilsin, isterse kendisi silsin."""
    out = []
    if os.path.isdir(DATA_DIR):
        out.append(f"Verilerin: {DATA_DIR}")
        if settings.get("gmail_adres") or encrypted():
            out.append("Kayıtlı Gmail şifresi: Windows Kimlik Bilgisi Yöneticisi (FinansStudio-Gmail)")
    if os.path.isdir(DOCS_DIR):
        out.append(f"Excel çıktıların ve yedeğin: {DOCS_DIR}")
    second = settings.get("yedek_klasoru")
    if second:
        out.append(f"İkinci yedek klasörün: {second}")
    themes = os.environ.get("STUDIO_TEMALARI") or os.path.join(os.environ.get("APPDATA", ""), "StudioTemalari")
    if os.path.isdir(themes):
        out.append(f"RGB Studio ile ortak temalar: {themes}")
    return out


def main():
    os.system("")
    head(f"{NAME} kaldırılıyor")
    if sys.platform != "win32":
        line("  Bu araç yalnızca Windows'ta çalışır.")
        return 1
    if not AUTO and not ask(f"{NAME} ve kurulumun yüklediği her şey kaldırılsın mı?"):
        line("  Vazgeçildi.")
        return 0
    rec = load_record()
    close_app()
    remove_shortcuts()
    settings = read_settings()
    remove_data(settings)
    cmd = final_cleanup(rec)
    head("Bitti")
    left = leftovers(settings)
    if left:
        line("  Bilgisayarında kalanlar (istersen elle silebilirsin):")
        for t in left:
            line("     • " + t)
    if settings.get("gmail_adres"):
        line("  Google'daki uygulama şifresi hâlâ geçerli. Kullanmayacaksan iptal et: https://myaccount.google.com/apppasswords")
    if cmd:
        line("  Bu pencereyi kapatınca (Enter) kalan dosyalar silinecek.")
        # klasörün dışından (Temp) başlat: kendi çalışma klasörü silinecek klasörü kilitlemesin
        subprocess.Popen(["cmd", "/c", cmd], cwd=tempfile.gettempdir(), creationflags=0x00000010)
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        line(f"\n  Kaldırmada beklenmeyen hata: {e}")
        code = 1
    if not AUTO:
        try:
            input("\n  Kapatmak için Enter'a bas...")
        except EOFError:
            pass
    sys.exit(code)
