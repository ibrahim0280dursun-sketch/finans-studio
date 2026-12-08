# -*- coding: utf-8 -*-
"""Finans Studio'yu kaldırır (Kaldir.bat çalıştırır; Ayarlar > Programı kaldır da bunu açar).

Kurulumun TERSİ sırayla (düzen RGB Studio'nun kaldırmasıyla aynı):
  1) Açık Finans Studio'yu kapatır.
  2) Kısayolları siler (masaüstü, program klasörü, Başlat menüsü).
  3) Sorarak verileri siler (veritabanı, yedekler, kayıtlı Gmail şifresi). Varsayılan: verilere dokunma.
  4) Sorarak program klasörünü (paketler .venv içinde, onunla gider), en son da kurulumun yüklediği Python'u siler.
Neyi kurulumun yüklediği kurulum_kaydi.json'da yazar. Kayıtta olmayan (senin önceden kurduğun) şeylere dokunmaz.
Belgeler\\FinansStudio içindeki Excel çıktıları senin belgendir, silinmez.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile

APP_DIR = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(APP_DIR, ".venv")
RECORD = os.path.join(APP_DIR, "kurulum_kaydi.json")
NAME = "Finans Studio"
DATA_DIR = os.environ.get("FINANS_STUDIO_HOME") or os.path.join(os.environ.get("APPDATA", ""), "FinansStudio")
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
AUTO = "--evet" in sys.argv          # sessiz kaldırma: her soruya "evet"


def line(text=""):
    print(text, flush=True)


def head(text):
    line()
    line("=" * 64)
    line("  " + text)
    line("=" * 64)


def ask(question, default=True):
    if AUTO:
        return True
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


def remove_data():
    head("3/4  Veriler")
    if not os.path.isdir(DATA_DIR):
        line("  Veri klasörü yok.")
        return
    if not ask(f"Verilerin (veritabanı, yedekler, kayıtlı Gmail şifresi) de silinsin mi? Geri alınamaz. {DATA_DIR}",
               default=False):
        line("  Verilere dokunulmadı; programı yeniden kurarsan kaldığın yerden devam edersin.")
        return
    try:        # Gmail şifresi Windows Kimlik Bilgisi Yöneticisi'nde: adresi veritabanından oku, .venv'deki keyring ile sil
        con = sqlite3.connect(os.path.join(DATA_DIR, "finans.db"))
        row = con.execute("SELECT value FROM settings WHERE key='gmail_adres'").fetchone()
        con.close()
        if row and row[0]:
            r = run([os.path.join(VENV, "Scripts", "python.exe"), "-c",
                     "import sys, keyring; keyring.delete_password('FinansStudio-Gmail', sys.argv[1])", row[0]])
            line("  Kayıtlı Gmail şifresi silindi." if r.returncode == 0 else
                 "  Kayıtlı Gmail şifresi silinemedi (ya da yoktu): Kimlik Bilgisi Yöneticisi'nden bakabilirsin.")
    except sqlite3.Error:
        pass
    remove(DATA_DIR)


def folder_to_delete():
    """Silinecek program klasörü. İçinde .git varsa bu bir geliştirme klasörüdür: yalnızca .venv ve kayıt silinir."""
    return None if os.path.exists(os.path.join(APP_DIR, ".git")) else APP_DIR


def cleanup_script(steps, folder):
    """Kapanınca çalışacak komut dosyası. Klasör, bu pencere (ve onu açan Kaldir.bat) kapanana kadar kullanımda
    olduğu için silinemez: Temp'e geçilir ve klasör silinene kadar 60 sn boyunca tekrar denenir."""
    lines = ["@echo off", "chcp 65001 >nul", 'cd /d "%TEMP%"', "timeout /t 2 /nobreak >nul"]
    lines += steps
    if folder:
        lines += ["set /a n=0",
                  ":tekrar",
                  f'if exist "{folder}" rmdir /s /q "{folder}" >nul 2>&1',
                  f'if exist "{folder}" if %n% lss 30 ( set /a n+=1 & timeout /t 2 /nobreak >nul & goto tekrar )',
                  f'if exist "{folder}" ( echo. & echo  Klasor tam silinemedi: "{folder}" & echo  Elle silebilirsin. '
                  "& pause & goto son )"]
    lines += ["echo.", "echo  Finans Studio kaldirildi.", "timeout /t 4 >nul", ":son", 'del "%~f0"']
    cmd = os.path.join(tempfile.gettempdir(), "finans_studio_kaldir.cmd")
    with open(cmd, "w", encoding="utf-8") as f:          # chcp 65001 sonrası satırlar UTF-8 okunur
        f.write("\r\n".join(lines) + "\r\n")
    return cmd


def final_cleanup(rec):
    """Program klasörü ve Python bu betik çalışırken silinemez: kapanınca çalışacak bir komut dosyası bırakılır."""
    head("4/4  Program klasörü ve Python")
    steps, folder = [], None
    root = folder_to_delete()
    if root is None:
        line("  Bu klasörde .git var (geliştirme klasörü): klasör silinmez, yalnızca kurulan paketler (.venv) silinir.")
        folder = VENV
        remove(RECORD)
    elif ask(f"Program klasörü de silinsin mi? (geri alınamaz) {root}"):
        folder = root
    py = rec.get("python")
    if py and ask(f"Kurulum Python'u da yüklemişti ({py}). O da kaldırılsın mı? "
                  "(başka Python programın varsa 'h' de)", default=False):
        steps.append(f"winget uninstall -e --id {py} --silent --accept-source-agreements")
    if not steps and not folder:
        line("  Program klasörü yerinde bırakıldı.")
        return None
    return cleanup_script(steps, folder)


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
    remove_data()
    cmd = final_cleanup(rec)
    head("Bitti")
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
