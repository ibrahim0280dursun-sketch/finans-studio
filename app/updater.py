"""Kendini güncelleme (RGB Studio ile aynı yöntem): GitHub Releases'taki en yeni sürüme bakar; daha yeniyse
kullanıcı onaylayınca kaynak zip'ini indirir, program dosyalarının üstüne açar ve program yeniden başlar.

Kullanıcı verisi program klasöründe değil (bkz. paths.py), bu yüzden güncelleme veriye dokunmaz;
zip'te olmayan dosyalar (.venv, .git) da yerinde kalır. Kurmadan önce veritabanı yedeği alınır (main_window).
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

DEFAULT_REPO = "ibrahim0280dursun-sketch/finans-studio"
APP_DIR = Path(__file__).resolve().parents[1]     # run.py'nin durduğu klasör


def parse_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:3]) or (0,)


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def _get(url: str, timeout: float):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "FinansStudio"})
    return urllib.request.urlopen(req, timeout=timeout)


def check_latest(repo: str, timeout: float = 6.0) -> tuple[str, str | None, str] | None:
    """(sürüm etiketi, güncelleme zip adresi ya da None, sürüm sayfası); hiç sürüm yoksa None."""
    try:
        with _get(f"https://api.github.com/repos/{repo}/releases/latest", timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return None
    tag = data.get("tag_name")
    page = data.get("html_url") or f"https://github.com/{repo}/releases/latest"
    zips = [a["browser_download_url"] for a in data.get("assets") or []
            if str(a.get("name", "")).lower().endswith(".zip")]
    return (tag, zips[0] if zips else None, page) if tag else None


def install(url: str, app_dir: Path = APP_DIR):
    """Zip'i indirir, program klasörünün üstüne açar; gereken paketler değiştiyse onları da kurar."""
    app_dir = Path(app_dir)
    tmp = Path(tempfile.mkdtemp(prefix="finans_studio_guncelleme_"))
    try:
        zpath = tmp / "guncelleme.zip"
        with _get(url, 60) as r, open(zpath, "wb") as f:
            shutil.copyfileobj(r, f)
        out = tmp / "acilan"
        with zipfile.ZipFile(zpath) as z:
            z.extractall(out)
        items = list(out.iterdir())   # zip içinde tek klasör varsa onun içi kopyalanır
        src = items[0] if len(items) == 1 and items[0].is_dir() else out
        if not (src / "run.py").is_file() or not (src / "app" / "__init__.py").is_file():
            raise RuntimeError("güncelleme paketi beklenen dosyaları içermiyor")
        req = app_dir / "requirements.txt"
        old_req = req.read_text(encoding="utf-8").split() if req.exists() else []   # satır sonu farkı sayılmaz
        shutil.copytree(src, app_dir, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
        if req.exists() and req.read_text(encoding="utf-8").split() != old_req:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", str(req)], check=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def restart():
    """Yeni sürümü ayrı süreç olarak başlatır; çağıran, uygulamayı kapatır."""
    subprocess.Popen([sys.executable, str(APP_DIR / "run.py")], cwd=str(APP_DIR))
