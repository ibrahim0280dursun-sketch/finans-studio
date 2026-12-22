"""Aynı ad her ekranda aynı rakamı göstermeli: Kalan, Nakit, kişinin borcu, gelir, haftanın günü; etiket ve kesinti eşleşmesi."""

import re
from datetime import date
from pathlib import Path

import pytest

from app.data import analiz, calc, grafikler, tahmin, takip
from app.data.db import Database
from app.kopru import Kopru

BUGUN = date(2026, 12, 12)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_TEMALARI", str(tmp_path / "temalar"))
    monkeypatch.setenv("FINANS_STUDIO_HOME", str(tmp_path / "veri"))
    d = Database(tmp_path / "t.db")
    yield d
    d.close()


def test_kalan_ve_toplamlar_yalniz_benim_payim(db):
    db.set_setting("aylik_gelir", 5000000)
    ali = db.add_person("Ali")
    db.add_transaction("2026-12-03", "MIGROS", 300000)
    db.add_transaction("2026-12-03", "MIGROS", 200000, person_id=ali)
    db.set_splits("kredi", db.add_loan("K", 100000, 12, "2026-12-05"), {ali: 40000})
    db.add_person_move(ali, "2026-12-06", 70000, "verdim")
    s = calc.month_summary(db, 2026, 12)
    assert (s.harcama, s.odeme, s.kisiler_adina, s.kisilere_net, s.kalan) == (300000, 60000, 240000, 70000, 4640000)
    assert analiz.ay_ozeti(db, 2026, 12)["kalan"] == s.kalan
    assert {a: t for a, _r, t in calc.tag_breakdown(db, 2026, 12)} == calc.etiket_payim(db, 2026, 12) == {"Market": 300000, "Kredi": 60000}
    v = Kopru(db).sayfa("buay", 2026, 12)
    assert sum(k["sayilan"] for g in v["gunler"].values() for k in g) == s.harcama + s.odeme
    hazir = {g["kimlik"]: sum(x[1] for x in g["satirlar"]) for g in grafikler.hazir(db, 2026, 12, BUGUN)}
    assert hazir["gelir"] == s.gelir and hazir["etiket"] == hazir["kart"] == s.harcama + s.odeme
    assert "gider 6.000 ₺, senin payın 3.600 ₺" in Kopru(db).sayfa("kayitlar", 2026, 12)["toplam"]


def test_nakitim_elle_yazilan_hesaplari_sayar(db):
    db.set_account_balance("4321", "2026-12-10", 100000)
    db.set_json("hesaplar", [{"ad": "Ziraat", "tur": "Banka", "bakiye": 50000}, {"ad": "Cüzdan", "tur": "Nakit", "bakiye": 7000},
                             {"ad": "Garanti", "tur": "Banka", "bakiye": 99900}, {"ad": "X", "tur": "Diğer borç", "bakiye": 1000}])
    nakitim = Kopru(db).sayfa("buay", 2026, 12)["nakit"][0]
    ns = dict(tahmin.net_servet(db, BUGUN)["satirlar"])
    assert nakitim[:2] == ["Nakitim", 157000] and ns["Banka hesapları"] + ns["Nakit"] == 157000


def test_kisinin_borcu_her_yerde_ay_sonuna_kadar(db):
    ali = db.add_person("Ali")
    db.add_person_move(ali, "2026-12-01", 30000, "verdim")
    db.add_plan("TV", 120000, 12, "2026-12-28", person_id=ali)            # bu ayki taksit henüz gelmedi
    toplam = calc.person_balances(db, 2026, 12)[0].toplam
    ns = tahmin.net_servet(db, BUGUN)
    assert toplam == tahmin.kisi_bakiyeleri(db, BUGUN)[ali] == dict(ns["satirlar"])["Kişilerden alacak"] == 40000
    assert dict(ns["satirlar"])["Kişilerin gelecek taksit ve kredi payları"] == 110000 and ns["net"] == 30000


def test_maas_yeterliligi_yatan_maasa_bakar(db):
    db.set_setting("aylik_gelir", 5000000)
    db.add_transaction("2026-12-01", "Maaş ödemesi", 5600000, kind="gelir")
    db.add_transaction("2026-12-02", "Prim", 100000, kind="gelir")
    assert analiz.maas_yeterliligi(db, 2026, 12)["gelir"] == 5600000
    assert analiz.maas_yeterliligi(db, 2027, 1)["gelir"] == 5000000
    db.add_transaction("2026-12-31", "Maaş ödemesi", 5600000, kind="gelir")      # ocak maaşı erken yattı: iki maaş toplanmaz
    assert analiz.maas_yeterliligi(db, 2026, 12)["gelir"] == 5600000


def test_en_cok_harcanan_gun_grafikle_ayni(db):
    ali = db.add_person("Ali")
    for i in range(10):
        db.add_transaction("2026-12-08", f"M{i}", 1000)                   # salı
    db.add_transaction("2026-12-07", "BUYUK", 900000, person_id=ali)      # pazartesi, başkasının
    db.add_transaction("2026-12-09", "TV", 50000)                         # çarşamba, iade edildi
    db.add_transaction("2026-12-09", "TV", 50000, kind="iade")
    hafta = next(g for g in grafikler.hazir(db, 2026, 12, BUGUN) if g["kimlik"] == "hafta")["satirlar"]
    assert max(hafta, key=lambda s: s[1])[0] == "Salı" and [s[1] for s in hafta][:3] == [0, 10000, 0]
    assert any("gün salı." in y for y in takip.yorumlar(db, 2026, 12, BUGUN))


def test_kisiyle_para_hareketi_takvimde_bir_kez(db):
    ali = db.add_person("Ali")
    db.add_person_move(ali, "2026-12-03", 20000, "verdim")
    db.add_person_move(ali, "2026-12-09", 5000, "aldim")
    db.add_transaction("2026-12-03", "Havale → ALI", 20000, kind="odeme", person_id=ali, source="mail")      # aynı para mailden de geldi
    t = tahmin.takvim(db, 2026, 12, BUGUN)
    assert (t["giris"], t["cikis"]) == (5000, 20000) and tahmin.nakit_dagilimi(db, 2026, 12, BUGUN) == [["Kişilere verilen", 20000]]


def test_cekilen_tutar_yazilmayan_kredi_anapara_diye_gosterilmez(db):
    db.add_loan("Faizsiz", 100000, 12, "2026-12-20", 1200000)
    assert not tahmin.net_servet(db, BUGUN)["faizli"]
    db.add_loan("Bilinmeyen", 100000, 12, "2026-12-20")
    ns, satir = tahmin.net_servet(db, BUGUN), Kopru(db).sayfa("krediler", 2026, 12)["maliyet"]["s"]
    assert ns["faizli"] == 1 and dict(ns["satirlar"])["Kalan kredi borcu"] == -2400000
    assert [type(r[4]) for r in satir] == [int, str] and satir[1][4:] == ["bilinmiyor", "bilinmiyor"]
    assert "faiz dahil" in tahmin.borc_dokumu(db, BUGUN)[1][1][1][0]


def test_paylasilan_abonelik_tahminde_payim_kadar(db):
    ali = db.add_person("Ali")
    db.set_json("abonelikler", [{"ad": "Film", "kalip": "NETFLIX", "tutar": 20000, "dongu": "ay", "tarih": "2026-11-20", "kullanim": True}])
    i = db.add_transaction("2026-11-20", "NETFLIX", 20000)
    once = tahmin.nakit_akisi(db, BUGUN)["satirlar"][-1]["bakiye"]
    db.set_splits("islem", i, {ali: 15000})
    s = tahmin.nakit_akisi(db, BUGUN)["satirlar"]
    assert (s[1]["abonelik"], s[1]["kisiler"]) == (20000, 15000) and s[-1]["bakiye"] == once + 6 * 15000


def test_kisa_kural_kelimenin_icinde_eslesmez(db):
    market = db.tag_id_by_name("Market")
    for ad in ("ŞOK 1234 KADIKOY", "SOK-MARKET", "BIM A.S.", "A101", "MIGROSKADIKOY"):
        assert db.match_tag(ad) == market, ad
    for ad in ("GUL SOKAK KAFE", "BIMEKS", "KABIM"):
        assert db.match_tag(ad) is None, ad


def test_kesinti_kisi_adini_saymaz(db):
    for ad in ("Havale → FAIZE HANIM", "Havale - Faize Hanım", "Havale → FAIZ YILMAZ", "Havale → ALI VERGILI"):
        db.add_transaction("2026-12-03", ad, 100000, kind="odeme")
    for ad in ("KKDF VE BSMV KESINTISI", "GECIKME FAIZI", "HAVALE KOMISYONU", "GELIR VERGISI"):
        db.add_transaction("2026-12-03", ad, 1000, kind="odeme")
    assert analiz.kesintiler(db, 2026)["toplam"] == 4000


def test_her_sayfa_menude_bir_ekranda(db):
    from app.kopru import EKRANLAR, SAYFALAR
    assert [e[1] for e in EKRANLAR] == ["Bu Ay", "Kayıtlar", "Kişiler", "Borçlar", "Plan", "Varlıklar", "Analiz", "Tema", "Sistem"]
    assert dict(SAYFALAR)["ayarlar"] == "Sistem"          # kimlik değişmedi
    assert dict(SAYFALAR)["kesinti"] == "Rapor"
    assert len(dict(SAYFALAR)) == len(SAYFALAR) and all(e[0] == e[2][0][0] for e in EKRANLAR)


def test_eski_ayarlar_adi_kalmadi():
    kok = Path(__file__).resolve().parents[1] / "app"
    kalan = [f"{p.name}:{i}" for p in kok.rglob("*") if p.suffix in (".py", ".js", ".html")
             for i, s in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if re.search(r"\bAyarlar\b", s)]
    assert not kalan, f"sayfanın adı artık Sistem: {kalan}"


def test_her_panelin_basligi_var():
    js = (Path(__file__).resolve().parents[1] / "app" / "arayuz" / "sayfalar.js").read_text(encoding="utf-8")
    assert 'kart(""' not in js
    for ad in ("Taksitler ve krediler", "Krediler", "Kişiler", "Kayıtlar"):       # kayıt adı "liste": uzatılmış boy kaybolmasın
        assert f'kart({{ baslik: "{ad}", ad: "liste" }}' in js, ad


ARAYUZ = Path(__file__).resolve().parents[1] / "app" / "arayuz"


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
