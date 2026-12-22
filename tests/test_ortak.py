"""Ortak görünüm: ortak.css ile stil.css çakışmasın; RGB Studio yanındaysa iki programın ortak.css'i birebir aynı olsun."""

import re
from pathlib import Path

import pytest

from app import updater

KOK = Path(__file__).resolve().parents[1]
ARAYUZ = KOK / "app" / "arayuz"
OTEKI = KOK.parent / "rgb-studio-main" / "program" / "dosyalar" / "arayuz" / "ortak.css"
# iki dosyada da bulunabilen seçiciler: stil.css yalnızca farklı satırları yazar
ISTISNA = {":root", ".kart", ".durum", ".aciklama", "dialog.pencere", ".tema-sayfa > .kart:first-child"}


def oku(ad):
    return (ARAYUZ / ad).read_text(encoding="utf-8")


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


def satirlar(govdeler):
    return {s.strip() for g in govdeler for s in g.split(";") if s.strip()}


def test_ayristirici():
    metin = "/* a { */ .x { a: 1; } @media (m) { .x { b: 2 } .y { c: 3 } } .x { d: 4 } @keyframes k { to { e: 5 } }"
    assert kurallar(metin) == {".x": ["a: 1;", "d: 4"], "@media (m) >> .x": ["b: 2"], "@media (m) >> .y": ["c: 3"], "@keyframes k": ["to { e: 5 }"]}


def test_ortak_ve_stil_cakismaz():
    ortak, stil = kurallar(oku("ortak.css")), kurallar(oku("stil.css"))
    ikisinde = set(ortak) & set(stil)
    assert ikisinde <= ISTISNA
    assert not [k for k in ikisinde if satirlar(ortak[k]) & satirlar(stil[k])]      # istisna aynı satırı yinelemez
    assert not [k for k, v in ortak.items() if len(v) > 1]


def test_sayfa_once_ortagi_yukler():
    assert 0 < oku("index.html").find("ortak.css") < oku("index.html").find("stil.css")


def test_guncelleyici_ortagi_indirir():
    assert updater._wanted("app/arayuz/ortak.css")


@pytest.mark.skipif(not OTEKI.exists(), reason="RGB Studio yan klasörde değil")
def test_rgb_studio_ile_ayni():
    assert oku("ortak.css") == OTEKI.read_text(encoding="utf-8"), "iki programın ortak.css'i farklı: değişikliği ötekine de kopyala"
