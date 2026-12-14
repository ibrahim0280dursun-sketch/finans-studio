"""Uygulamalar arası ortak tema galerisi: kullanıcının kendi temaları.

Temalar uygulamadan bağımsız bir klasörde, her biri ayrı bir .json dosyası olarak durur:
    Windows : %APPDATA%\\StudioTemalari\\
    diğer   : ~/.studio-temalari/
    (STUDIO_TEMALARI ortam değişkeniyle değiştirilebilir)
Dosya biçimi RGB Studio'nun tema dosyasıyla aynıdır (tema.py).
"""

import json
import os
import re
from pathlib import Path

from .tema import theme_from_text, theme_full


# ---------------------------------------------------------------- galeri klasörü
def gallery_dir(create: bool = True) -> Path:
    base = os.environ.get("STUDIO_TEMALARI")
    if base:
        d = Path(base)
    elif os.name == "nt" and os.environ.get("APPDATA"):
        d = Path(os.environ["APPDATA"]) / "StudioTemalari"
    else:
        d = Path.home() / ".studio-temalari"
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_filename(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip().strip(".")
    return (s or "tema")[:60] + ".json"


def list_themes(folder: Path | None = None) -> dict[str, dict]:
    """Galerideki temalar: {ad: renkler}. Bozuk dosyalar atlanır."""
    folder = folder or gallery_dir()
    out: dict[str, dict] = {}
    if not folder.exists():
        return out
    for f in sorted(folder.glob("*.json")):
        try:
            name, cols = theme_from_text(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.setdefault(name, cols)
    return out


def save_theme(name: str, colors: dict, folder: Path | None = None) -> Path:
    """Temayı galeriye yazar; aynı adlı tema varsa üzerine yazılır."""
    folder = folder or gallery_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = _file_for(name, folder)
    path.write_text(json.dumps({"rgb_studio_tema": 1, "name": str(name), "colors": theme_full(colors)}, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _theme_name_in(path: Path) -> str | None:
    try:
        return theme_from_text(path.read_text(encoding="utf-8"))[0]
    except (OSError, ValueError):
        return None


def _file_for(name: str, folder: Path) -> Path:
    """Temanın dosyası: aynı adlı tema varsa onun dosyası; yoksa başka bir temanın dosyasıyla
    çakışmayan yeni bir ad ("a/b" ile "ab" ya da Windows'ta "Tema" ile "tema" aynı dosyaya düşmesin)."""
    for f in folder.glob("*.json"):
        if _theme_name_in(f) == name:
            return f
    taken = {f.name.casefold() for f in folder.glob("*.json")}
    base = _safe_filename(name)[:-5]
    cand, i = base + ".json", 2
    while cand.casefold() in taken:
        cand = f"{base} ({i}).json"
        i += 1
    return folder / cand


def delete_theme(name: str, folder: Path | None = None) -> bool:
    folder = folder or gallery_dir()
    for f in folder.glob("*.json"):
        try:
            n, _ = theme_from_text(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if n == name:
            f.unlink()
            return True
    return False
