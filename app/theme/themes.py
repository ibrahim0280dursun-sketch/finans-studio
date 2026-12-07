"""Tema motoru: renk paletinden Qt stil sayfası (QSS) üretir.

Bu modül arayüzden bağımsızdır; RGB Studio'da da aynen kullanılabilir.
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


def _button_colors(p: dict) -> dict:
    """RGB Studio'daki flat_button renk kuralları: zemin, yazı, çerçeve, üzerine gelince, tıklayınca."""
    light = gallery.luminance(p["bg"]) > 0.55
    acc_h = gallery.mix(p["accent"], "#000000" if light else "#ffffff", 0.25)
    k = max(0, min(60, int(p.get("hover", 18)))) / 100
    pr = max(0, min(60, int(p.get("press", 22)))) / 100
    rel = min(1.0, k / 0.18) if k else 0.0
    out = {}
    for kind, bg in (("primary", p["accent"]), ("danger", p["bad"]), ("success", p["good"]),
                     ("normal", p["surface2"])):
        if kind == "primary":
            hover = gallery.mix(bg, acc_h, rel)
        elif kind in ("danger", "success"):
            hover = gallery.mix(bg, "#ffffff", k)
        else:
            hover = gallery.mix(bg, p["border"], rel)
        filled = kind != "normal"
        out[kind] = {
            "bg": bg, "fg": "#ffffff" if filled else p["text"],
            "border": gallery.mix(bg, "#ffffff", 0.35) if filled else gallery.mix(bg, acc_h, 0.55),
            "hover": hover, "press": gallery.mix(bg, "#000000", pr),
        }
    return out


def build_qss(p: dict) -> str:
    p = {**BUTTON_DEFAULTS, **p}
    b = _button_colors(p)
    ow = max(0, min(6, int(p["outline"])))
    rad = max(0, min(16, int(p["radius"])))
    card_rad = rad + 4 if rad else 0

    def btn(sel: str, c: dict) -> str:
        return (f"{sel} {{ background: {c['bg']}; color: {c['fg']}; border: {ow}px solid {c['border']}; }}\n"
                f"{sel}:hover {{ background: {c['hover']}; }}\n"
                f"{sel}:pressed {{ background: {c['press']}; }}\n")

    return f"""
* {{ font-family: "Segoe UI", "Inter", sans-serif; font-size: 10pt; font-weight: normal; color: {p['text']}; }}
QMainWindow, QDialog, QWidget#page {{ background: {p['bg']}; }}
QWidget {{ background: transparent; }}
QFrame#card {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: {card_rad}px; }}
QFrame#brandBar {{ background: {p['surface']}; border: none; border-right: 1px solid {p['border']};
    border-bottom: 1px solid {p['border']}; }}
QFrame#topBar {{ background: {p['surface']}; border: none; border-bottom: 1px solid {p['border']}; }}
QLabel#brand {{ font-size: 15pt; font-weight: 600; }}
QLabel#cardTitle {{ color: {p['muted']}; font-size: 9pt; }}
QLabel#cardValue {{ font-size: 18pt; font-weight: 600; }}
QLabel#pageTitle {{ font-size: 16pt; font-weight: 600; }}
QLabel#sectionTitle {{ font-size: 11pt; font-weight: 600; }}
QLabel#muted {{ color: {p['muted']}; }}
QLabel#good {{ color: {p['good']}; }}
QLabel#bad {{ color: {p['bad']}; }}
QListWidget {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: {rad}px;
    padding: 4px; outline: 0; }}
QListWidget::item {{ padding: 6px 8px; border-radius: {max(0, rad - 2)}px; }}
QListWidget::item:selected {{ background: {p['surface2']}; color: {p['accent']}; }}
QListWidget::item:hover {{ background: {p['surface2']}; }}
QListWidget#sidebar {{ background: {p['surface']}; border: none; border-right: 1px solid {p['border']};
    padding: 8px; font-size: 11pt; outline: 0; }}
QListWidget#sidebar::item {{ padding: 10px 12px; border-radius: {rad}px; margin: 2px 0; }}
QListWidget#sidebar::item:selected {{ background: {p['surface2']}; color: {p['accent']}; }}
QListWidget#sidebar::item:hover {{ background: {p['surface2']}; }}
QPushButton {{ border-radius: {rad}px; padding: 6px 14px; font-weight: 600; }}
{btn("QPushButton", b["normal"])}{btn("QPushButton#primary", b["primary"])}{btn("QPushButton#danger", b["danger"])}\
{btn("QPushButton#success", b["success"])}
QPushButton:disabled {{ color: {p['muted']}; }}
QPushButton#flat {{ background: transparent; border: none; font-size: 12pt; padding: 4px 8px; }}
QPushButton#flat:hover {{ background: {p['surface2']}; }}
QLineEdit, QComboBox, QDateEdit, QSpinBox, QTextEdit, QPlainTextEdit {{ background: {p['surface']};
    border: 1px solid {p['border']}; border-radius: {max(0, rad - 2)}px; padding: 5px 8px;
    selection-background-color: {p['accent']}; }}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QSpinBox:focus {{ border-color: {p['accent']}; }}
QComboBox QAbstractItemView {{ background: {p['surface']}; border: 1px solid {p['border']};
    selection-background-color: {p['surface2']}; }}
QTableWidget {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: {rad}px;
    gridline-color: {p['border']}; alternate-background-color: {p['bg']}; }}
QTableWidget::item {{ padding: 0 6px; }}
QTableWidget::item:selected {{ background: {p['surface2']}; color: {p['text']}; }}
QHeaderView::section {{ background: {p['surface2']}; border: none; border-bottom: 1px solid {p['border']};
    padding: 6px 8px; font-weight: 600; }}
QHeaderView::section:hover {{ background: {gallery.mix(p['surface2'], p['border'], 0.6)}; }}
QTableCornerButton::section {{ background: {p['surface2']}; border: none; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; padding: 8px 14px; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ border-bottom: 2px solid {p['accent']}; color: {p['accent']}; }}
QGroupBox {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: {card_rad}px;
    margin-top: 0; padding: 40px 12px 12px 12px; font-size: 11pt; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: padding; subcontrol-position: top left; left: 14px; top: 12px;
    padding: 0; background: {p['surface']}; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {gallery.mix(p['border'], p['text'], 0.3)};
    border-radius: 4px; background: {p['surface']}; }}
QCheckBox::indicator:checked {{ background: {p['accent']}; border-color: {p['accent']}; }}
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {p['border']}; border-radius: 5px; min-height: 24px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {p['border']}; border-radius: 5px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QToolTip {{ background: {p['surface2']}; border: 1px solid {p['border']}; padding: 4px; }}
QMenu {{ background: {p['surface']}; border: 1px solid {p['border']}; }}
QMenu::item:selected {{ background: {p['surface2']}; }}
"""
