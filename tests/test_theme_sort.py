"""Tema galerisi, RGB Studio teması ve tablo sıralama anahtarları."""

from app.theme import gallery
from app.theme.themes import THEMES, build_qss, palette, theme_names
from app.ui.sort_keys import next_state, numeric_column, sort_key, sort_rows


# ---------------------------------------------------------------- sıralama
def _order(values, desc=False):
    keys = [sort_key(v) for v in values]
    return [values[i] for i in sort_rows(keys, descending=desc)]


def test_turkce_alfabe_sirasi():
    names = ["Şefa", "Zeynep", "Can", "Çağla", "İsmail", "Irmak", "Ömer", "Oya", "Ümit", "Uğur"]
    assert _order(names) == ["Can", "Çağla", "Irmak", "İsmail", "Oya", "Ömer", "Şefa", "Uğur", "Ümit", "Zeynep"]


def test_para_sayi_ve_bos_hucre():
    vals = [150000, None, 2500, 99999999, ""]
    assert _order(vals, desc=True) == [99999999, 150000, 2500, None, ""]
    assert _order(vals) == [2500, 150000, 99999999, None, ""]


def test_tarih_ay_adi_ve_oran():
    assert _order(["03.01.2027", "10.12.2026", "17.12.2026"]) == ["10.12.2026", "17.12.2026", "03.01.2027"]
    assert _order(["Ocak 2027", "Aralık 2026", "Şubat 2027"]) == ["Aralık 2026", "Ocak 2027", "Şubat 2027"]
    assert _order(["10/12", "2/3", "1/3"]) == ["1/3", "2/3", "10/12"]
    assert _order(["12 gün", "geçti", "bugün", "3 gün"]) == ["geçti", "bugün", "3 gün", "12 gün"]
    assert _order(["1.250,50 ₺", "999 ₺", "12.500"]) == ["999 ₺", "1.250,50 ₺", "12.500"]


def test_baslik_tiklama_dongusu():
    # yazı: A→Z, Z→A, ilk sıra
    s = next_state(None, 1, numeric=False)
    assert s == (1, False)
    s = next_state(s, 1, numeric=False)
    assert s == (1, True)
    assert next_state(s, 1, numeric=False) is None
    # sayı/tarih: büyükten küçüğe ile başlar
    assert next_state(None, 3, numeric=True) == (3, True)
    assert next_state((3, True), 3, numeric=True) == (3, False)
    # başka sütuna geçince baştan
    assert next_state((3, True), 1, numeric=False) == (1, False)


def test_sayisal_sutun_tespiti():
    assert numeric_column([sort_key(5), sort_key("10.12.2026"), None])
    assert not numeric_column([sort_key(5), sort_key("Taksit")])
    assert not numeric_column([None, None])


# ---------------------------------------------------------------- temalar
def test_rgb_studio_temasi_birebir():
    p = palette("RGB Studio")
    mor = gallery.STUDIO_BUILTIN["Mor"]
    assert p["bg"] == mor["bg"] and p["surface"] == mor["card"] and p["accent"] == mor["accent"]
    assert p["outline"] == 3 and p["hover"] == 18 and p["press"] == 22
    # eski sürümde kaydedilmiş ad da RGB Studio temasına gider
    assert palette("Mor (RGB Studio)") == p


def test_qss_dugme_turleri():
    qss = build_qss(palette("RGB Studio"))
    for sel in ("QPushButton#primary", "QPushButton#danger", "QPushButton#success", "QFrame#brandBar",
                "QFrame#topBar", "QGroupBox::title"):
        assert sel in qss
    assert "3px solid" in qss  # RGB Studio'nun kalın düğme çerçevesi
    for name in THEMES:
        assert "{" in build_qss(palette(name))


def test_kod_ile_paylasim_ve_rgb_studio_uyumu():
    cols = gallery.STUDIO_BUILTIN["Karanlık"]
    code = gallery.theme_to_code("Gece", cols)
    assert code.startswith("RGBSTUDIO-TEMA:")
    name, back = gallery.theme_from_text(code)
    assert name == "Gece" and back["accent"] == cols["accent"] and back["outline"] == 3
    # RGB Studio'nun yazdığı dosya JSON'u da okunur, eksik renkler tamamlanır
    name, back = gallery.theme_from_text('{"rgb_studio_tema":1,"name":"X","colors":{"accent":"#ff0000"}}')
    assert back["accent"] == "#ff0000" and back["bg"] == gallery.STUDIO_BUILTIN["Mor"]["bg"]
    for bad in ("", "merhaba", '{"colors":{"bg":"kırmızı"}}', '{"colors":{}}'):
        try:
            gallery.theme_from_text(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_palet_donusumu_gidip_gelir():
    p = palette("Karanlık")
    studio = gallery.from_app_palette(p)
    back = gallery.to_app_palette(studio)
    for k in ("bg", "surface", "surface2", "accent", "border", "good", "bad", "text"):
        assert back[k] == p[k]


def test_galeri_klasoru(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_TEMALARI", str(tmp_path / "galeri"))
    gallery.seed_gallery()
    themes = gallery.list_themes()
    assert {"RGB Studio Karanlık", "RGB Studio Aydınlık"} <= set(themes)
    gallery.save_theme("Benim: tema/1", gallery.STUDIO_BUILTIN["Aydınlık"])  # dosya adına uygun olmayan harfler
    (tmp_path / "galeri" / "bozuk.json").write_text("{", encoding="utf-8")
    themes = gallery.list_themes()
    assert "Benim: tema/1" in themes
    assert "Benim: tema/1" in theme_names(themes)
    assert palette("Benim: tema/1", gallery_themes=themes)["bg"] == gallery.STUDIO_BUILTIN["Aydınlık"]["bg"]
    assert gallery.delete_theme("Benim: tema/1")
    assert "Benim: tema/1" not in gallery.list_themes()
    gallery.seed_gallery()  # galeri boş değilse tekrar doldurmaz
    assert len(list((tmp_path / "galeri").glob("*.json"))) == 3


def test_benzer_adli_temalar_birbirini_ezmez(tmp_path):
    g = tmp_path / "g"
    gallery.save_theme("a/b", gallery.STUDIO_BUILTIN["Mor"], g)
    gallery.save_theme("ab", gallery.STUDIO_BUILTIN["Aydınlık"], g)
    gallery.save_theme("AB", gallery.STUDIO_BUILTIN["Karanlık"], g)
    themes = gallery.list_themes(g)
    assert themes["a/b"]["bg"] == gallery.STUDIO_BUILTIN["Mor"]["bg"]
    assert themes["ab"]["bg"] == gallery.STUDIO_BUILTIN["Aydınlık"]["bg"]
    assert themes["AB"]["bg"] == gallery.STUDIO_BUILTIN["Karanlık"]["bg"]
    # aynı ad yeniden kaydedilince kendi dosyasının üzerine yazılır
    gallery.save_theme("ab", gallery.STUDIO_BUILTIN["Mor"], g)
    assert len(list(g.glob("*.json"))) == 3
    assert gallery.list_themes(g)["ab"]["bg"] == gallery.STUDIO_BUILTIN["Mor"]["bg"]


# ---------------------------------------------------------------- tablo düzeni
def test_siralama_sutun_genisligini_bozmaz_ve_duzen_saklanir(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from app.ui import widgets
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(widgets, "LAYOUT", {})
    t = widgets.make_table(["Tarih", "Açıklama", "Tutar"], stretch_col=1)
    t.resize(600, 300)
    t.show()
    rows = [["01.12.2026", "kısa", 100], ["02.12.2026", "çok daha uzun bir açıklama", 99999900]]
    widgets.fill_table(t, rows, money_cols=(2,))
    app.processEvents()
    before = widgets._widths(t)
    for col in range(3):
        for _ in range(3):
            widgets._header_clicked(t, col)
            assert widgets._widths(t) == before
    # kullanıcının ayarladığı genişlik ve yükseklik yeniden doldurmada korunur
    widgets._remember(t, w=[80, 200, 150], h=222)
    widgets.fill_table(t, rows, money_cols=(2,))
    assert widgets._widths(t)[:2] == [80, 200] and t.height() == 222
    widgets._reset_columns(t)
    assert widgets._widths(t) == before
