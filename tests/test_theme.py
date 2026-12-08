"""Tema galerisi ve RGB Studio teması."""

from app.theme import gallery
from app.theme.themes import palette, theme_names


# ---------------------------------------------------------------- temalar
def test_rgb_studio_temasi_birebir():
    p = palette("RGB Studio")
    mor = gallery.STUDIO_BUILTIN["Mor"]
    assert p["bg"] == mor["bg"] and p["surface"] == mor["card"] and p["accent"] == mor["accent"]
    assert p["outline"] == 3 and p["hover"] == 18 and p["press"] == 22
    # eski sürümde kaydedilmiş ad da RGB Studio temasına gider
    assert palette("Mor (RGB Studio)") == p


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
