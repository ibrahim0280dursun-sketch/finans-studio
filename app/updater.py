"""Kendini güncelleme, zip'siz: GitHub Releases'taki en yeni sürüme bakar; daha yeniyse o sürümün dosya
listesini (git ağacı) okur, yalnızca yerelde farklı olan dosyaları doğrudan depodan indirir ve üstüne yazar.

Her dosya indirildikten sonra git özetiyle doğrulanır; hepsi inmeden hiçbir şey değiştirilmez.
Kullanıcı verisi program klasöründe değil (bkz. paths.py), .venv ve .git de listede yok: dokunulmaz.
Kurmadan önce veritabanı yedeği alınır (kopru.guncelle).
"""

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_REPO = "ibrahim0280dursun-sketch/finans-studio"
APP_DIR = Path(__file__).resolve().parents[1]     # run.py'nin durduğu klasör
# Güncellenen yollar: klasörler "/" ile biter. Bunların dışındaki depo dosyaları (testler, belgeler) inmez.
SYNC = ("app/", "run.py", "requirements.txt", "Kurulum.bat", "Kaldir.bat", "kurulum.py", "kaldirma.py", "README.md")
PRUNE = "app/"      # yeni sürümde artık olmayan dosyalar yalnızca burada silinir


def parse_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:3]) or (0,)


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def _get(url: str, timeout: float = 15) -> bytes:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "FinansStudio"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def check_latest(repo: str, timeout: float = 6.0) -> tuple[str, str] | None:
    """(sürüm etiketi, sürüm notları); hiç sürüm yoksa None. Ağ hatası çağırana gider."""
    data = json.loads(_get(f"https://api.github.com/repos/{repo}/releases/latest", timeout))
    tag = data.get("tag_name")
    return (tag, str(data.get("body") or "").strip()) if tag else None


def blob_sha(data: bytes) -> str:
    """Git'in dosya özeti: GitHub'ın ağaç listesindeki `sha` ile aynı."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _wanted(path: str) -> bool:
    return any(path.startswith(s) if s.endswith("/") else path == s for s in SYNC)


def install(repo: str, tag: str, app_dir: Path = APP_DIR) -> int:
    """`tag` sürümünde değişen dosyaları indirip program klasörüne yazar; kaç dosya değiştiğini döndürür."""
    app_dir = Path(app_dir)
    tree = json.loads(_get(f"https://api.github.com/repos/{repo}/git/trees/{urllib.parse.quote(tag)}?recursive=1"))
    if tree.get("truncated"):
        raise RuntimeError("dosya listesi eksik geldi")
    files = {e["path"]: e["sha"] for e in tree["tree"] if e["type"] == "blob" and _wanted(e["path"])}
    if "run.py" not in files or "app/__init__.py" not in files:
        raise RuntimeError("sürümde beklenen dosyalar yok")
    changed = [p for p, sha in files.items()
               if not (app_dir / p).is_file() or blob_sha((app_dir / p).read_bytes()) != sha]
    tmp = Path(tempfile.mkdtemp(prefix="finans_studio_guncelleme_"))
    try:
        for i, p in enumerate(changed):      # önce hepsi insin ve doğrulansın: yarım güncelleme olmasın
            data = _get(f"https://raw.githubusercontent.com/{repo}/{urllib.parse.quote(tag)}/{urllib.parse.quote(p)}",
                        60)
            if blob_sha(data) != files[p]:
                raise RuntimeError(f"{p} bozuk indi")
            (tmp / str(i)).write_bytes(data)
        req = app_dir / "requirements.txt"
        old_req = req.read_text(encoding="utf-8").split() if req.exists() else []   # satır sonu farkı sayılmaz
        for i, p in enumerate(changed):
            (app_dir / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(tmp / str(i), app_dir / p)
        for f in (app_dir / PRUNE).rglob("*"):      # eski sürümden kalan, artık kullanılmayan dosyalar
            rel = f.relative_to(app_dir).as_posix()
            if f.is_file() and "__pycache__" not in rel and rel not in files:
                f.unlink()
        if req.exists() and req.read_text(encoding="utf-8").split() != old_req:
            py = app_dir / ".venv" / "Scripts" / "python.exe"     # Finans Studio.exe ile pip .venv'e kurmaz
            subprocess.run([str(py) if py.is_file() else sys.executable, "-m", "pip", "install", "-q", "-r", str(req)],
                           check=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return len(changed)


def restart():
    """Yeni sürümü ayrı süreç olarak başlatır; çağıran, uygulamayı kapatır."""
    subprocess.Popen([sys.executable, str(APP_DIR / "run.py")], cwd=str(APP_DIR))
