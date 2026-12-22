"""Tema biçimi: renkler ve bütün arayüz görünümü (RGB Studio'nun studio/tema.py dosyasıyla aynı kurallar; tema kodları ve
dosyaları iki programda da açılır). Renkler "#rrggbb" ya da şeffaflıkla "#rrggbbaa". Temaların saklandığı yer: gallery.py.
"""

import base64
import json
import re

# "heading" artık çizilmez ve düzenleyicide görünmez; eski sürümler onsuz temayı 13.19 öncesi sayıp bozduğu için kodda kalır
THEME_KEYS = (("bg", "Arka plan"), ("card", "Kart"), ("surface", "Yüzey"), ("line", "Çizgi"),
              ("accent", "Vurgu"), ("accent2", "İkinci vurgu"), ("heading", "Başlık zemini"), ("text", "Yazı"),
              ("danger", "Sil / vazgeç"), ("success", "Kaydet / onay"))
BUILTIN_THEMES = {   # alfabetik
    "Aydınlık": {"bg": "#eceef4", "card": "#ffffff40", "surface": "#e4e7ef", "line": "#c9cfdc",
                 "accent": "#6d4aff", "accent2": "#38bdf8", "heading": "#6d4aff33", "text": "#1b1f2e", "danger": "#d63a3a", "success": "#1f9d55"},
    "Karanlık": {"bg": "#0e1014", "card": "#16191f40", "surface": "#1f232b", "line": "#2d333d",
                 "accent": "#3b82f6", "accent2": "#38bdf8", "heading": "#3b82f633", "text": "#e6e9ef", "danger": "#d9443f", "success": "#22a35a"},
    "Mor": {"bg": "#0d0817", "card": "#170f2640", "surface": "#21163a", "line": "#33245a",
            "accent": "#8b5cf6", "accent2": "#38bdf8", "heading": "#8b5cf633", "text": "#f1ebff", "danger": "#d7434f", "success": "#2fa36b"},
}
# Düğme davranışı (temayla birlikte saklanır, tema düzenleyiciden ayarlanır): (anahtar, ad, en az, en çok, varsayılan)
THEME_OPTS = (("anim_ms", "Animasyon süresi (ms, 0 = kapalı)", 0, 400, 140),
              ("hover", "Üzerine gelince parlama (%)", 0, 100, 18),
              ("press", "Tıklayınca koyulaşma (%)", 0, 100, 22),
              ("outline", "Düğme çerçevesi (px)", 0, 6, 1))
# Yalnızca HTML arayüzün kullandığı tema ayarları: (anahtar, en az, en çok, varsayılan) ve (anahtar, seçenekler; ilki varsayılan)
UI_NUMS = (("dugme_kose", 0, 100, 14), ("kart_kose", 0, 100, 27), ("gorunurluk", 10, 100, 40), ("bulaniklik", 0, 30, 14))
UI_CHOICES = (("ustune", ("yuksel", "buyu", "isilda", "supur", "dol", "cerceve", "nabiz", "salla", "egil", "yok")),
              ("basinca", ("kucul", "bas", "sisir", "cevir", "halka", "dalga", "yaylan", "titre", "flas", "yok")),
              ("arkaplan", ("duz", "aurora", "spektrum", "we")),
              ("cubuk", ("klasik", "neon", "hap", "ince", "cam", "cizgili")),       # dikey: sayfaların kaydırma çubuğu
              ("surgu", ("klasik", "neon", "hap", "ince", "cam", "cizgili")))       # yatay: yüzde kaydırıcıları
DEFAULT_FONT = "Segoe UI"
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?")
FONT_RE = re.compile(r"[\w .,+&()-]{1,60}")          # CSS'e tırnak içinde yazılır: tırnak, ters bölü, ; olamaz
DEFAULT = "Mor"
# Eski sürümlerde kaydedilmiş tema adları
ALIASES = {"Mor (RGB Studio)": "Mor", "RGB Studio": "Mor", "RGB Studio Karanlık": "Karanlık", "RGB Studio Aydınlık": "Aydınlık"}
KOSE_PX = 22      # %100 köşe yuvarlaklığı (düğme tam hap biçiminde olur)
# tema rengi -> arayuz/stil.css değişkeni
CSS_VARS = {"bg": "--zemin", "card": "--kart", "surface": "--yuzey", "line": "--cizgi", "accent": "--vurgu",
            "accent2": "--vurgu2", "text": "--yazi", "danger": "--tehlike", "success": "--onay"}


def theme_full(colors):
    """Temayı doğrular ve eksiklerini tamamlar: eksik / bozuk renkler Mor temadan, ayarlar varsayılanlardan.
    13.19 öncesinin temaları (başlık rengi yok) bugünkü görünümlerini koruyacak biçimde çevrilir."""
    c = dict(colors or {})
    if "heading" not in c:
        if "outline" in c:                     # HTML'de çerçeve 2 px ince çiziliyordu; artık yazan değer çizilir
            try:
                c["outline"] = max(min(1, int(c["outline"])), int(c["outline"]) - 2)
            except (TypeError, ValueError):
                pass
        for k, alfa in (("card", "40"), ("line", "59")):       # HTML'de cam gibiydiler: bu iki renk kullanılmıyordu
            if len(str(c.get(k) or "")) == 7:
                c[k] += alfa
    ok = lambda k: COLOR_RE.fullmatch(str(c.get(k) or ""))
    if not ok("heading") and ok("accent"):
        c["heading"] = c["accent"][:7] + "33"
    out = {k: c[k] if ok(k) else BUILTIN_THEMES["Mor"][k] for k, _ in THEME_KEYS}
    for k, lo, hi, d in [(k, lo, hi, d) for k, _, lo, hi, d in THEME_OPTS] + list(UI_NUMS):
        try:
            out[k] = int(max(lo, min(hi, float(c.get(k, d)))))
        except (TypeError, ValueError):
            out[k] = d
    for k, choices in UI_CHOICES:
        out[k] = c[k] if c.get(k) in choices else choices[0]
    font, duvar = str(c.get("font") or ""), str(c.get("duvar") or "")
    out["font"] = font if FONT_RE.fullmatch(font) else DEFAULT_FONT
    out["duvar"] = duvar if re.fullmatch(r"[0-9]{1,20}", duvar) else ""       # Wallpaper Engine atölye kimliği
    return out


def css(t: dict) -> dict:
    """Tema (theme_full) -> stil.css değişkenleri."""
    c = {v: t[k] for k, v in CSS_VARS.items()}
    c["--kart-dolu"] = t["card"][:7]                 # pencere ve menüler: kart şeffaf olsa da okunur
    c["--cam-cizgi"] = t["line"]
    c["--gecis"] = f"{t['anim_ms']}ms"
    c["--ustune"] = str(1 + t["hover"] / 100)
    c["--basinca"] = str(1 - t["press"] / 100)
    c["--dugme-cerceve"] = f"{t['outline']}px"
    c["--kose-kucuk"] = f"{t['dugme_kose'] * KOSE_PX / 100:g}px"
    c["--kose"] = f"{t['kart_kose'] * KOSE_PX / 100:g}px"
    c["--we-gorunurluk"] = str(t["gorunurluk"] / 100)
    c["--bulaniklik"] = f"{t['bulaniklik']}px"
    c["--yazi-tipi"] = f'"{t["font"]}", "Segoe UI", sans-serif'
    return c


def eski_ozel(p: dict) -> dict:
    """0.4 ve öncesinin "Özel" teması (kendi anahtarlarıyla) -> tema biçimi."""
    esle = {"bg": "bg", "card": "surface", "surface": "surface2", "line": "border", "accent": "accent", "text": "text",
            "danger": "bad", "success": "good", "hover": "hover", "press": "press", "outline": "outline", "anim_ms": "anim_ms"}
    return theme_full({k: p[v] for k, v in esle.items() if v in p})


THEME_CODE_PREFIX = "RGBSTUDIO-TEMA:"


def theme_to_code(name, colors):
    """Temayı paylaşılabilir tek satırlık koda çevirir (dosyaya da aynı JSON yazılır)."""
    data = json.dumps({"rgb_studio_tema": 1, "name": str(name), "colors": theme_full(colors)},
                      ensure_ascii=False, separators=(",", ":"))
    return THEME_CODE_PREFIX + base64.urlsafe_b64encode(data.encode("utf-8")).decode("ascii")


def theme_from_text(text):
    """Paylaşım kodundan ya da tema dosyasının JSON'undan (ad, renkler) döndürür; geçersizse ValueError."""
    t = str(text or "").strip()
    try:
        if t.startswith(THEME_CODE_PREFIX):
            raw = t[len(THEME_CODE_PREFIX):].strip()
            t = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8")
        d = json.loads(t)
    except Exception:
        raise ValueError("Bu bir tema kodu ya da tema dosyası değil.")
    cols = d.get("colors") if isinstance(d, dict) else None
    if not isinstance(cols, dict):
        raise ValueError("Bu bir tema kodu ya da tema dosyası değil.")
    for k, _ in THEME_KEYS:
        if k in cols and not COLOR_RE.fullmatch(str(cols[k])):
            raise ValueError(f"Temadaki '{k}' rengi geçersiz.")
    if not any(k in cols for k, _ in THEME_KEYS):
        raise ValueError("Temada hiç renk yok.")
    name = str(d.get("name") or "Paylaşılan tema").strip()[:40] or "Paylaşılan tema"
    return name, theme_full(cols)
