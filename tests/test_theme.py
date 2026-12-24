"""Temalar (RGB Studio ile ortak biçim), ortak galeri ve Tema sayfasının Python tarafı."""

import json
import struct
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest
from PIL import Image

from app.data.db import Database
from app.kopru import Kopru
from app.theme import duvar, gallery, renk_uyumu, tema
from app.theme.renk_uyumu import hex_to_rgb as tema_rgb
from app.theme.tema import BUILTIN_THEMES


def test_tema_css_degiskenleri(k):
    assert k.tema_uygula("Aydınlık")["tema"]["--zemin"] == "#eceef4"
    assert "hata" in k.ayar("olmayan_ayar", 1)
    assert k.ayar("aylik_gelir", "45.000") is None and k.sayfa("ayarlar", 2026, 12)["gelir"] == "45.000,00"


def test_kod_ile_paylasim_ve_rgb_studio_uyumu():
    kod = tema.theme_to_code("Gece", BUILTIN_THEMES["Karanlık"])
    assert kod.startswith("RGBSTUDIO-TEMA:")
    ad, geri = tema.theme_from_text(kod)
    assert ad == "Gece" and geri["accent2"] == BUILTIN_THEMES["Karanlık"]["accent2"] and geri["card"].endswith("40")
    _ad, geri = tema.theme_from_text('{"rgb_studio_tema":1,"name":"X","colors":{"accent":"#ff0000"}}')
    assert geri["accent"] == "#ff0000" and geri["heading"] == "#ff000033" and geri["bg"] == BUILTIN_THEMES["Mor"]["bg"]
    for bozuk in ("", "merhaba", '{"colors":{"bg":"kırmızı"}}', '{"colors":{}}'):
        with pytest.raises(ValueError):
            tema.theme_from_text(bozuk)


def test_bozuk_deger_css_e_gecmez():
    t = tema.theme_full({"bg": "red;}", "font": 'x"; }', "dugme_kose": 900, "ustune": "yok-boyle", "duvar": "../a"})
    assert t["bg"] == BUILTIN_THEMES["Mor"]["bg"] and t["font"] == "Segoe UI" and t["dugme_kose"] == 100
    assert t["ustune"] == "yuksel" and t["duvar"] == ""


@pytest.fixture
def k(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_TEMALARI", str(tmp_path / "temalar"))
    monkeypatch.setenv("FINANS_STUDIO_HOME", str(tmp_path / "veri"))
    db = Database(tmp_path / "t.db")
    yield Kopru(db)
    db.close()


def test_benzer_adli_temalar_birbirini_ezmez(tmp_path):
    g = tmp_path / "g"
    for ad, kaynak in (("a/b", "Mor"), ("ab", "Aydınlık"), ("AB", "Karanlık")):
        gallery.save_theme(ad, BUILTIN_THEMES[kaynak], g)
    (g / "bozuk.json").write_text("{", encoding="utf-8")
    temalar = gallery.list_themes(g)
    assert [temalar[a]["bg"] for a in ("a/b", "ab", "AB")] == [BUILTIN_THEMES[k]["bg"] for k in ("Mor", "Aydınlık", "Karanlık")]
    gallery.save_theme("ab", BUILTIN_THEMES["Mor"], g)            # aynı ad kendi dosyasının üzerine yazılır
    assert len(gallery.list_themes(g)) == 3 and gallery.list_themes(g)["ab"]["bg"] == BUILTIN_THEMES["Mor"]["bg"]


def test_tema_sayfasi_kaydet_adlandir_sil(k):
    benim = {**BUILTIN_THEMES["Mor"], "accent": "#112233", "arkaplan": "aurora"}
    assert "hata" in k.tema_kaydet(None, "Mor", benim)              # hazır temanın adı alınamaz
    g = k.tema_kaydet(None, "Benim", benim)
    assert g["tema"]["--vurgu"] == "#112233" and g["arkaplan"] == "aurora" and k.temalar()["secili"] == "Benim"
    k.tema_kaydet("Benim", "Yeni ad", benim)
    assert [t["ad"] for t in k.temalar()["temalar"] if t["benim"]] == ["Yeni ad"]
    assert k.tema_ice(k.tema_kod("Yeni ad")) == {"ad": "Yeni ad 2"}
    assert "hata" in k.tema_ice("saçma")
    k.tema_sil("Yeni ad")
    assert k.temalar()["secili"] == "Karanlık"
    assert k.durum()["gorunum"]["tema"]["--zemin"] == BUILTIN_THEMES["Karanlık"]["bg"]


def test_eski_ozel_tema_tasinir(k):
    k._db.set_setting("tema", "Özel")
    k._db.set_json("ozel_tema", {"bg": "#101010", "surface": "#202020", "surface2": "#303030", "accent": "#abcdef", "border": "#404040"})
    t = k.durum()["gorunum"]["tema"]
    assert t["--zemin"] == "#101010" and t["--vurgu"] == "#abcdef" and t["--kart-dolu"] == "#202020"
    assert k.temalar()["secili"] == "Özel"
    k._db.set_setting("tema", "RGB Studio")                          # eski sürümün adı
    assert k.temalar()["secili"] == "Mor"


def test_eklenen_yazi_tipi_yerel_sunucudan_gelir(k, tmp_path):
    from urllib.request import urlopen

    from app.theme import yazitipi
    f = tmp_path / "Deneme.ttf"
    f.write_bytes(b"\x00\x01\x00\x00veri")
    assert yazitipi.ekle(str(f)) == "Deneme"
    with urlopen(yazitipi.eklenenler()["Deneme"], timeout=5) as r:
        assert r.read() == b"\x00\x01\x00\x00veri"
    (tmp_path / "kotu.ttf").write_bytes(b"MZ..")
    with pytest.raises(ValueError):
        yazitipi.ekle(str(tmp_path / "kotu.ttf"))


def _paket(tex):
    """Tek dokulu en küçük scene.pkg."""
    def s(b):
        return struct.pack("<I", len(b)) + b
    dosyalar = {"scene.json": b'{"objects": [{"text": "x"}, {"image": "m.json"}]}', "m.json": b'{"material": "a.json"}',
                "a.json": b'{"passes": [{"textures": ["a"]}]}', "materials/a.tex": tex}
    bas, govde = s(b"PKGV0001") + struct.pack("<I", len(dosyalar)), b""
    for ad, d in dosyalar.items():
        bas += s(ad.encode()) + struct.pack("<II", len(govde), len(d))
        govde += d
    return bas + govde


def _doku(bayrak):
    veri = bytes((10, 20, 30, 255)) * (1024 * 512)
    return (b"TEXV0005\0TEXI0001\0" + struct.pack("<7i", 0, bayrak, 1024, 512, 1000, 500, 0) + b"TEXB0002\0"
            + struct.pack("<iiiiiII", 1, 1, 1024, 512, 0, 0, len(veri)) + veri)


def test_sahnenin_ana_gorseli_verilir(tmp_path, monkeypatch):
    """Çıkarılamıyorsa (bozuk paket, animasyon kareleri, paketsiz) 404: sayfa bulanık önizlemede kalır."""
    son = {}
    for kimlik, icerik in (("1", _paket(_doku(2))), ("2", b"abc"), ("3", _paket(_doku(6)))):
        (tmp_path / kimlik).write_bytes(icerik)
        son[kimlik] = {"paket": str(tmp_path / kimlik)}
    monkeypatch.setattr(duvar, "_son", {**son, "4": {"paket": None}})
    with urlopen(duvar.adres("1", "gorsel"), timeout=5) as c, Image.open(c) as im:
        assert c.headers["Content-Type"] == "image/jpeg" and im.size == (1000, 500)
    for kimlik in "2345":
        with pytest.raises(HTTPError) as h:
            urlopen(duvar.adres(kimlik, "gorsel"), timeout=5)
        assert h.value.code == 404


def test_renk_uyumu_masaustundeki_duvar_kagidina_uyar(k, tmp_path, monkeypatch):
    we, kagit = tmp_path / "we", tmp_path / "kagit"
    we.mkdir(), kagit.mkdir()
    monkeypatch.setattr(renk_uyumu, "we_klasoru", lambda: str(we))
    monkeypatch.setattr(renk_uyumu, "ana_sira", lambda: 1)
    monkeypatch.setattr(renk_uyumu, "_iz", None)
    monkeypatch.setattr(renk_uyumu, "_renk", None)
    monkeypatch.setenv("USERNAME", "biri")
    secili = {"Monitor0": {"file": "yok/scene.pkg"}, "Monitor1": {"file": str(kagit / "scene.pkg")}}
    (we / "config.json").write_text(json.dumps({"biri": {"general": {"wallpaperconfig": {"layout": 0, "selectedwallpapers": secili}}}}), encoding="utf-8")
    Image.new("RGB", (64, 36), (0, 200, 0)).save(kagit / "p.png")
    (kagit / "project.json").write_text('{"preview": "p.png"}', encoding="utf-8")
    asil = k.durum()["gorunum"]["tema"]["--vurgu"]
    g = k.renk_kaynak("duvar")
    kirmizi, yesil, mavi = tema_rgb(g["gorunum"]["tema"]["--vurgu"])
    assert g["renk"] and yesil > 2 * max(kirmizi, mavi)
    assert k.tema_onizle(None)["tema"]["--vurgu"] == g["gorunum"]["tema"]["--vurgu"]              # Vazgeç uyumu bozmaz
    assert k.tema_onizle({**BUILTIN_THEMES["Mor"]})["tema"]["--vurgu"] == BUILTIN_THEMES["Mor"]["accent"]      # taslak kendi rengiyle
    (we / "config.json").write_text("{", encoding="utf-8")                                           # Wallpaper Engine o an yazıyor
    assert k.renk_uyumu()["renk"]
    assert "hata" in k.renk_kaynak("baska")
    g = k.renk_kaynak("")
    assert g["gorunum"]["tema"]["--vurgu"] == asil and not g["renk"]
