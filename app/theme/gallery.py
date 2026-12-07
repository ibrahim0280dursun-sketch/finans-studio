"""Uygulamalar arası ortak tema galerisi.

Temalar uygulamadan bağımsız bir klasörde, her biri ayrı bir .json dosyası olarak durur:
    Windows : %APPDATA%\\StudioTemalari\\
    diğer   : ~/.studio-temalari/
    (STUDIO_TEMALARI ortam değişkeniyle değiştirilebilir)

Dosya biçimi RGB Studio'nun tema biçimidir, böylece RGB Studio, Finans Studio ve sonraki
uygulamalar aynı temaları okuyabilir:

    {"rgb_studio_tema": 1, "name": "Mor",
     "colors": {"bg": "#0d0817", "card": "#170f26", "surface": "#21163a", "line": "#33245a",
                "accent": "#8b5cf6", "text": "#f1ebff", "danger": "#d7434f", "success": "#2fa36b",
                "anim_ms": 140, "hover": 18, "press": 22, "outline": 3}}

Bu modül arayüzden bağımsızdır (Qt kullanmaz).
"""

import base64
import json
import os
import re
from pathlib import Path

# RGB Studio ile aynı anahtarlar ve sıra
STUDIO_KEYS = (("bg", "Arka plan"), ("card", "Kart"), ("surface", "Yüzey"), ("line", "Çizgi"),
               ("accent", "Vurgu"), ("text", "Yazı"), ("danger", "Sil / vazgeç"), ("success", "Kaydet / onay"))
# Düğme davranışı: (anahtar, ad, en az, en çok, varsayılan)
STUDIO_OPTS = (("anim_ms", "Animasyon süresi (ms, 0 = kapalı)", 0, 400, 140),
               ("hover", "Üzerine gelince açılma (%)", 0, 60, 18),
               ("press", "Tıklayınca koyulaşma (%)", 0, 60, 22),
               ("outline", "Düğme çerçevesi (px)", 0, 6, 3))

# RGB Studio'nun hazır temaları (rgb-studio/program/studio/tema.py ile aynı)
STUDIO_BUILTIN = {
    "Aydınlık": {"bg": "#eceef4", "card": "#ffffff", "surface": "#e4e7ef", "line": "#c9cfdc",
                 "accent": "#6d4aff", "text": "#1b1f2e", "danger": "#d63a3a", "success": "#1f9d55"},
    "Karanlık": {"bg": "#0e1014", "card": "#16191f", "surface": "#1f232b", "line": "#2d333d",
                 "accent": "#3b82f6", "text": "#e6e9ef", "danger": "#d9443f", "success": "#22a35a"},
    "Mor": {"bg": "#0d0817", "card": "#170f26", "surface": "#21163a", "line": "#33245a",
            "accent": "#8b5cf6", "text": "#f1ebff", "danger": "#d7434f", "success": "#2fa36b"},
}

CODE_PREFIX = "RGBSTUDIO-TEMA:"   # RGB Studio'daki "tema kodu" ile aynı, iki yönde de çalışır
_HEX = re.compile(r"#[0-9a-fA-F]{6}")


# ---------------------------------------------------------------- renk yardımcıları
def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(a: str, b: str, t: float) -> str:
    """İki rengi t oranında karıştırır (0 = a, 1 = b)."""
    t = max(0.0, min(1.0, t))
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(x + (y - x) * t))) for x, y in zip(ra, rb))


def luminance(h: str) -> float:
    r, g, b = hex_to_rgb(h)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


# ---------------------------------------------------------------- biçim
def studio_full(colors: dict | None) -> dict:
    """Eksik renkleri Mor temadan, eksik düğme ayarlarını varsayılanlardan tamamlar."""
    colors = colors or {}
    out = {}
    for k, _ in STUDIO_KEYS:
        v = colors.get(k)
        out[k] = v if isinstance(v, str) and _HEX.fullmatch(v) else STUDIO_BUILTIN["Mor"][k]
    for k, _, lo, hi, d in STUDIO_OPTS:
        try:
            out[k] = int(max(lo, min(hi, float(colors.get(k, d)))))
        except (TypeError, ValueError):
            out[k] = d
    return out


def to_app_palette(colors: dict) -> dict:
    """Ortak tema renklerini Finans Studio'nun palet anahtarlarına çevirir."""
    c = studio_full(colors)
    return {
        "bg": c["bg"], "surface": c["card"], "surface2": c["surface"], "text": c["text"],
        "muted": mix(c["text"], c["card"], 0.42), "accent": c["accent"], "border": c["line"],
        "good": c["success"], "bad": c["danger"],
        "hover": c["hover"], "press": c["press"], "outline": c["outline"], "anim_ms": c["anim_ms"],
    }


def from_app_palette(p: dict) -> dict:
    """Finans Studio paletini ortak tema biçimine çevirir (galeriye kaydetmek / paylaşmak için)."""
    out = {"bg": p["bg"], "card": p["surface"], "surface": p["surface2"], "line": p["border"],
           "accent": p["accent"], "text": p["text"], "danger": p["bad"], "success": p["good"]}
    for k, _, _lo, _hi, d in STUDIO_OPTS:
        out[k] = p.get(k, d)
    return studio_full(out)


def theme_to_code(name: str, colors: dict) -> str:
    """Temayı tek satırlık paylaşım koduna çevirir (RGB Studio'ya da yapıştırılabilir)."""
    data = json.dumps(_file_data(name, colors), ensure_ascii=False, separators=(",", ":"))
    return CODE_PREFIX + base64.urlsafe_b64encode(data.encode("utf-8")).decode("ascii")


def theme_from_text(text: str) -> tuple[str, dict]:
    """Paylaşım kodundan ya da tema dosyasının JSON'undan (ad, renkler) döndürür; geçersizse ValueError."""
    t = str(text or "").strip()
    try:
        if t.startswith(CODE_PREFIX):
            raw = t[len(CODE_PREFIX):].strip()
            t = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8")
        d = json.loads(t)
    except Exception:
        raise ValueError("Bu bir tema kodu ya da tema dosyası değil.")
    cols = d.get("colors") if isinstance(d, dict) else None
    if not isinstance(cols, dict):
        raise ValueError("Bu bir tema kodu ya da tema dosyası değil.")
    for k, _ in STUDIO_KEYS:
        if k in cols and not _HEX.fullmatch(str(cols[k])):
            raise ValueError(f"Temadaki '{k}' rengi geçersiz.")
    if not any(k in cols for k, _ in STUDIO_KEYS):
        raise ValueError("Temada hiç renk yok.")
    name = str(d.get("name") or "Paylaşılan tema").strip()[:40] or "Paylaşılan tema"
    return name, studio_full(cols)


def _file_data(name: str, colors: dict) -> dict:
    return {"rgb_studio_tema": 1, "name": str(name), "colors": studio_full(colors)}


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
    path.write_text(json.dumps(_file_data(name, colors), ensure_ascii=False, indent=2), encoding="utf-8")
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


README = """Ortak tema galerisi
===================

Bu klasördeki temalar RGB Studio, Finans Studio ve aynı biçimi okuyan bütün uygulamalarda kullanılır.
Her tema bir .json dosyasıdır. Bir uygulamada "Galeriye kaydet" dediğin tema ötekinde de listede çıkar.
Arkadaşınla paylaşmak için dosyayı gönderebilir ya da uygulamadaki "Tema kodunu kopyala" düğmesini kullanabilirsin.
"""


def seed_gallery(folder: Path | None = None) -> None:
    """Galeri boşsa RGB Studio'nun diğer hazır temalarını ve bir açıklama dosyasını koyar."""
    folder = folder or gallery_dir()
    folder.mkdir(parents=True, exist_ok=True)
    readme = folder / "BENİ OKU.txt"
    if not readme.exists():
        readme.write_text(README, encoding="utf-8")
    if any(folder.glob("*.json")):
        return
    for name, cols in STUDIO_BUILTIN.items():
        if name != "Mor":  # Mor, Finans Studio'da "RGB Studio" adıyla hazır geliyor
            save_theme(f"RGB Studio {name}", cols, folder)
