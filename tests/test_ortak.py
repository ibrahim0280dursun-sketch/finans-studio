"""Arayüz dosyalarının denetimi: ortak.css / ortak.js RGB Studio ile aynı mı, stil.css ile çakışıyor mu; paneller, uyarılar, arama listesi, test haritası."""

import re
from pathlib import Path

import pytest

from app import updater


def kurallar(metin, ust=""):
    """CSS metni -> {seçici: [gövde, ...]}; @media içindekiler "@media … >> seçici", @keyframes tek kural."""
    metin, sonuc, i = re.sub(r"/\*.*?\*/", "", metin, flags=re.S), {}, 0
    while (j := metin.find("{", i)) >= 0:
        secici, derinlik, k = " ".join(metin[i:j].split()), 1, j + 1
        while derinlik:
            derinlik += {"{": 1, "}": -1}.get(metin[k], 0)
            k += 1
        govde = metin[j + 1:k - 1]
        if secici.startswith("@media"):
            for s, g in kurallar(govde, secici + " >> ").items():
                sonuc.setdefault(s, []).extend(g)
        else:
            sonuc.setdefault(ust + secici, []).append(" ".join(govde.split()))
        i = k
    return sonuc


def test_ayristirici():
    metin = "/* a { */ .x { a: 1; } @media (m) { .x { b: 2 } .y { c: 3 } } .x { d: 4 } @keyframes k { to { e: 5 } }"
    assert kurallar(metin) == {".x": ["a: 1;", "d: 4"], "@media (m) >> .x": ["b: 2"], "@media (m) >> .y": ["c: 3"], "@keyframes k": ["to { e: 5 }"]}


# iki dosyada da bulunabilen seçiciler: stil.css yalnızca farklı satırları yazar
ISTISNA = {":root", ".kart", ".durum", ".aciklama", "dialog.pencere", ".tema-sayfa > .kart:first-child"}
KOK = Path(__file__).resolve().parents[1]
ARAYUZ = KOK / "app" / "arayuz"


def oku(ad):
    return (ARAYUZ / ad).read_text(encoding="utf-8")


def satirlar(govdeler):
    return {s.strip() for g in govdeler for s in g.split(";") if s.strip()}


def test_ortak_ve_stil_cakismaz():
    ortak, stil = kurallar(oku("ortak.css")), kurallar(oku("stil.css"))
    ikisinde = set(ortak) & set(stil)
    assert ikisinde <= ISTISNA
    assert not [k for k in ikisinde if satirlar(ortak[k]) & satirlar(stil[k])]      # istisna aynı satırı yinelemez
    assert not [k for k, v in ortak.items() if len(v) > 1]


def test_sayfa_once_ortagi_yukler():
    index = oku("index.html")
    assert 0 < index.find("ortak.css") < index.find("stil.css")
    assert 0 < index.find("ortak.js") < index.find("kopru.js")


ORTAK = pytest.mark.parametrize("ad", ("ortak.css", "ortak.js"))


@ORTAK
def test_ortak_dosya_dagitilir(ad):
    assert updater._wanted("app/arayuz/" + ad)
    assert f'"{ad}"' in (KOK / "tools" / "web_prototip.py").read_text(encoding="utf-8")


OTEKI = KOK.parent / "rgb-studio-main" / "program" / "dosyalar" / "arayuz"


@pytest.mark.skipif(not OTEKI.exists(), reason="RGB Studio yan klasörde değil")
@ORTAK
def test_rgb_studio_ile_ayni(ad):
    assert oku(ad) == (OTEKI / ad).read_text(encoding="utf-8"), f"iki programın {ad} dosyası farklı: değişikliği ötekine de kopyala"


def test_her_panelin_basligi_var():
    js = (Path(__file__).resolve().parents[1] / "app" / "arayuz" / "sayfalar.js").read_text(encoding="utf-8")
    assert 'kart(""' not in js
    for ad in ("Taksitler ve krediler", "Krediler", "Kişiler", "Kayıtlar"):       # kayıt adı "liste": uzatılmış boy kaybolmasın
        assert f'kart({{ baslik: "{ad}", ad: "liste" }}' in js, ad


def test_uyari_panelleri_kapanmaz():
    js = (ARAYUZ / "sayfalar.js").read_text(encoding="utf-8")
    for ad in ("Dikkat", "Başlayalım"):
        assert f'kart({{ baslik: "{ad}", hepAcik: true }}' in js, ad


def test_durum_ve_sinir_yazilari_soru_isaretinde_degil():
    """Gizli seçilince rakam, durum ve sınır yazısı kaybolmasın: ipucu() yalnızca sabit yazı alır."""
    js = "".join((ARAYUZ / ad).read_text(encoding="utf-8") for ad in ("sayfalar.js", "tema.js"))
    cagri = len(re.findall(r"(?<![\w.])ipucu\(", js))
    ipuclari = re.findall(r'(?<![\w.])ipucu\(\s*("(?:[^"\\]|\\.)*"(?:\s*\+\s*"(?:[^"\\]|\\.)*")*)\)', js)
    assert len(ipuclari) == cagri >= 24
    for gorunur in ("Tahminidir", "Hiçbir şey kaydedilmez", "bugünün durumu", "hesaba katılmadı", "ayına göre", "henüz bitmedi", "kur girilmedi"):
        assert gorunur in js and not [i for i in ipuclari if gorunur in i], gorunur


def test_aramadaki_her_panel_var():
    """kopru.js ARAMA: [sayfa, panel, eş anlamlılar]; panel o sayfanın kodunda bulunur, yeni panel de aramaya yazılır."""
    from app.kopru import SAYFALAR
    js, kopru = ((ARAYUZ / ad).read_text(encoding="utf-8") for ad in ("sayfalar.js", "kopru.js"))
    arama = re.findall(r'^  \["(\w+)", "([^"]*)", "([^"]*)"\]', re.search(r"const ARAMA = \[(.*?)\n\];", kopru, re.S)[1], re.M)
    parca = re.split(r"\nSAYFA\.(\w+) = ", js)
    kod = dict(zip(parca[1::2], parca[2::2]))
    kod["tema"] = (ARAYUZ / "tema.js").read_text(encoding="utf-8")
    assert {s for s, _, _ in arama} == set(dict(SAYFALAR)) == set(kod)
    for sayfa, panel, _ in arama:
        assert not panel or f'"{panel}"' in kod[sayfa], (sayfa, panel)
    for sayfa, govde in kod.items():
        for a, b in re.findall(r'(?<![\w.])kart\((?:"([^"]+)"|\{ baslik: "([^"]+)")', govde):
            assert (a or b) in {p for s, p, _ in arama if s == sayfa} | {"Dikkat", "Başlayalım"}, (sayfa, a or b)


def test_test_haritasi_eksiksiz():
    """CLAUDE.md'deki harita: her test dosyası bir kez yazılı, her app modülünün testi belli."""
    satirlar_ = re.findall(r"^\| `(test_\w+\.py)` \|.*\| (.+) \|$", (KOK / "CLAUDE.md").read_text(encoding="utf-8"), re.M)
    assert sorted(ad for ad, _ in satirlar_) == sorted(p.name for p in (KOK / "tests").glob("test_*.py"))
    yazili = {y for _, kod in satirlar_ for y in re.findall(r"`([^`]+\.py)`", kod)}
    assert yazili == {p.relative_to(KOK / "app").as_posix() for p in (KOK / "app").rglob("*.py") if p.name != "__init__.py"}
