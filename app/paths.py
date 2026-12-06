"""Kullanıcı verisinin duracağı klasörler.

Veri, program klasöründe değil kullanıcının kendi klasöründe durur;
böylece güncelleme veya yeniden kurulum veriyi silmez.
"""

import os
from pathlib import Path


def data_dir() -> Path:
    base = os.environ.get("FINANS_STUDIO_HOME")
    if base:
        d = Path(base)
    elif os.name == "nt" and os.environ.get("APPDATA"):
        d = Path(os.environ["APPDATA"]) / "FinansStudio"
    else:
        d = Path.home() / ".finans-studio"
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path() -> Path:
    return data_dir() / "finans.db"


def backup_dir() -> Path:
    d = data_dir() / "yedekler"
    d.mkdir(parents=True, exist_ok=True)
    return d


def export_dir() -> Path:
    """Excel çıktıları: Belgeler\\FinansStudio"""
    docs = Path.home() / "Documents"
    if not docs.exists():
        docs = Path.home()
    d = docs / "FinansStudio"
    d.mkdir(parents=True, exist_ok=True)
    return d
