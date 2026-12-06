"""Tema motoru: renk paletinden Qt stil sayfası (QSS) üretir.

Bu modül arayüzden bağımsızdır; RGB Studio'da da aynen kullanılabilir.
"""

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

THEMES: dict[str, dict[str, str]] = {
    "Karanlık": {
        "bg": "#0f1117", "surface": "#181b24", "surface2": "#232736", "text": "#e6e8ef",
        "muted": "#8b90a3", "accent": "#7c5cff", "border": "#2a2f3f", "good": "#22c55e", "bad": "#ef4444",
    },
    "Aydınlık": {
        "bg": "#f4f5f8", "surface": "#ffffff", "surface2": "#ecebff", "text": "#1d2030",
        "muted": "#6b7085", "accent": "#6d4aff", "border": "#dfe1e8", "good": "#16a34a", "bad": "#dc2626",
    },
    "Mor (RGB Studio)": {
        "bg": "#140c24", "surface": "#1e1336", "surface2": "#2d1d52", "text": "#efe8ff",
        "muted": "#a596c9", "accent": "#b06bff", "border": "#3a2766", "good": "#4ade80", "bad": "#fb7185",
    },
}

CUSTOM = "Özel"


def palette(name: str, custom: dict | None = None) -> dict[str, str]:
    if name == CUSTOM and custom:
        base = dict(THEMES["Karanlık"])
        base.update({k: v for k, v in custom.items() if k in PALETTE_KEYS})
        return base
    return dict(THEMES.get(name, THEMES["Karanlık"]))


def build_qss(p: dict[str, str]) -> str:
    return f"""
* {{ font-family: "Segoe UI", "Inter", sans-serif; font-size: 10pt; color: {p['text']}; }}
QMainWindow, QDialog, QWidget#page {{ background: {p['bg']}; }}
QWidget {{ background: transparent; }}
QFrame#card {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 12px; }}
QLabel#cardTitle {{ color: {p['muted']}; font-size: 9pt; }}
QLabel#cardValue {{ font-size: 18pt; font-weight: 600; }}
QLabel#pageTitle {{ font-size: 16pt; font-weight: 600; }}
QLabel#sectionTitle {{ font-size: 11pt; font-weight: 600; }}
QLabel#muted {{ color: {p['muted']}; }}
QLabel#good {{ color: {p['good']}; }}
QLabel#bad {{ color: {p['bad']}; }}
QListWidget#sidebar {{ background: {p['surface']}; border: none; border-right: 1px solid {p['border']};
    padding: 8px; font-size: 11pt; outline: 0; }}
QListWidget#sidebar::item {{ padding: 10px 12px; border-radius: 8px; margin: 2px 0; }}
QListWidget#sidebar::item:selected {{ background: {p['surface2']}; color: {p['accent']}; }}
QListWidget#sidebar::item:hover {{ background: {p['surface2']}; }}
QPushButton {{ background: {p['surface2']}; border: 1px solid {p['border']}; border-radius: 8px;
    padding: 6px 12px; }}
QPushButton:hover {{ border-color: {p['accent']}; }}
QPushButton:disabled {{ color: {p['muted']}; }}
QPushButton#primary {{ background: {p['accent']}; color: white; border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: {p['accent']}; border: 1px solid {p['text']}; }}
QPushButton#flat {{ background: transparent; border: none; font-size: 12pt; padding: 4px 8px; }}
QLineEdit, QComboBox, QDateEdit, QSpinBox, QTextEdit, QPlainTextEdit {{ background: {p['surface']};
    border: 1px solid {p['border']}; border-radius: 6px; padding: 5px 8px; selection-background-color: {p['accent']}; }}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QSpinBox:focus {{ border-color: {p['accent']}; }}
QComboBox QAbstractItemView {{ background: {p['surface']}; border: 1px solid {p['border']};
    selection-background-color: {p['surface2']}; }}
QTableWidget {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 8px;
    gridline-color: {p['border']}; alternate-background-color: {p['bg']}; }}
QTableWidget::item:selected {{ background: {p['surface2']}; color: {p['text']}; }}
QHeaderView::section {{ background: {p['surface2']}; border: none; border-bottom: 1px solid {p['border']};
    padding: 6px; font-weight: 600; }}
QTableCornerButton::section {{ background: {p['surface2']}; border: none; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; padding: 8px 14px; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ border-bottom: 2px solid {p['accent']}; color: {p['accent']}; }}
QGroupBox {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 10px;
    margin-top: 14px; padding: 12px 10px 10px 10px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; }}
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {p['border']}; border-radius: 5px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QToolTip {{ background: {p['surface2']}; border: 1px solid {p['border']}; padding: 4px; }}
QMenu {{ background: {p['surface']}; border: 1px solid {p['border']}; }}
QMenu::item:selected {{ background: {p['surface2']}; }}
"""
