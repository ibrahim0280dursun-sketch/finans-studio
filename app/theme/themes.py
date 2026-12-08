"""Tema paletleri: hazır temalar ve ad -> palet çevirisi. Palet, app/kopru.py içinde arayüzün CSS
değişkenlerine çevrilir (`Kopru._tema`).
Temalar uygulamalar arası ortak galeriden de gelebilir (bkz. gallery.py).
"""

from . import gallery

PALETTE_KEYS = {
    "bg": "Arka plan",
    "surface": "Kart / panel",
    "surface2": "Seçili / hover",
    "text": "Yazı",
    "muted": "Soluk yazı",
    "accent": "Vurgu rengi",
    "border": "Çizgiler",
    "good": "Pozitif (yeşil)",
    "bad": "Negatif (kırmızı)",
}

# Düğme ayarları (RGB Studio ile aynı anlamda): üzerine gelince açılma %, tıklayınca koyulaşma %,
# çerçeve kalınlığı px; radius köşe yuvarlaklığı px.
BUTTON_DEFAULTS = {"hover": 18, "press": 22, "outline": 1, "radius": 8}

THEMES: dict[str, dict] = {
    "Karanlık": {
        "bg": "#0f1117", "surface": "#181b24", "surface2": "#232736", "text": "#e6e8ef",
        "muted": "#8b90a3", "accent": "#7c5cff", "border": "#2a2f3f", "good": "#22c55e", "bad": "#ef4444",
    },
    "Aydınlık": {
        "bg": "#f4f5f8", "surface": "#ffffff", "surface2": "#ecebff", "text": "#1d2030",
        "muted": "#6b7085", "accent": "#6d4aff", "border": "#dfe1e8", "good": "#16a34a", "bad": "#dc2626",
    },
    # RGB Studio'nun "Mor" teması: renkler ve düğme davranışı birebir aynı
    "RGB Studio": {**gallery.to_app_palette(gallery.STUDIO_BUILTIN["Mor"]), "radius": 4},
}
# Eski sürümlerde kaydedilmiş tema adları
ALIASES = {"Mor (RGB Studio)": "RGB Studio"}

CUSTOM = "Özel"
DEFAULT = "Karanlık"


def theme_names(gallery_themes: dict | None = None) -> list[str]:
    """Seçim listesi: hazır temalar, sonra galerideki temalar (aynı adlılar bir kez)."""
    names = list(THEMES)
    for n in (gallery_themes or {}):
        if n not in names and n != CUSTOM:
            names.append(n)
    return names


def palette(name: str, custom: dict | None = None, gallery_themes: dict | None = None) -> dict:
    """Tema adından tam palet (renkler + düğme ayarları)."""
    name = ALIASES.get(name, name)
    if name == CUSTOM and custom:
        base = dict(THEMES[DEFAULT])
        base.update({k: v for k, v in custom.items() if k in PALETTE_KEYS or k in BUTTON_DEFAULTS})
    elif name in THEMES:
        base = dict(THEMES[name])
    elif gallery_themes and name in gallery_themes:
        base = gallery.to_app_palette(gallery_themes[name])
    else:
        base = dict(THEMES[DEFAULT])
    for k, v in BUTTON_DEFAULTS.items():
        base.setdefault(k, v)
    return base
