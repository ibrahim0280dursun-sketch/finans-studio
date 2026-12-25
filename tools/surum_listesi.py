"""Sürümün dosya listesi (release.yml imzalar, app/updater.py doğrular):  python tools/surum_listesi.py v0.8.0 > dosyalar.txt

Özetler çalışma klasöründen değil HEAD'den alınır: Windows'ta satır sonları farklı olabilir, uygulama depodaki hâlini indirir."""

import hashlib
import subprocess
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
from app import updater  # noqa: E402


def _git(*args) -> bytes:
    return subprocess.run(["git", *args], cwd=KOK, check=True, capture_output=True).stdout


def liste(tag: str) -> bytes:
    yollar = [y for y in _git("ls-tree", "-r", "-z", "--name-only", "HEAD").decode().split("\0") if y and updater._wanted(y)]
    return "".join([f"finans-studio {tag}\n"] + [f"{hashlib.sha256(_git('cat-file', 'blob', 'HEAD:' + y)).hexdigest()}  {y}\n"
                                                 for y in yollar]).encode()


if __name__ == "__main__":
    sys.stdout.buffer.write(liste(sys.argv[1]))
