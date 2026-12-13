from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.data import analiz, calc
from app.data.db import Database
from app.kopru import Kopru
from app.share import rapor


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_TEMALARI", str(tmp_path / "temalar"))
    d = Database(tmp_path / "t.db")
    d.set_setting("aylik_gelir", 1000000)
    yield d
    d.close()


def test_ogrenme_sonraki_harcamayi_etiketler(db):
    k, yemek = Kopru(db), db.tag_id_by_name("Yemek")
    f = {"date": "2026-12-01", "amount": "10", "kind": "harcama", "tag": yemek}
    assert k.kaydet("islem", None, {**f, "description": "12 Kahveci*Nur 34"}) == {}
    assert "KAHVECI" in k.kaydet("islem", None, {**f, "description": "12 Kahveci*Nur 77"})["mesaj"]
    i = db.add_transaction("2026-12-05", "12 KAHVECI*NUR 99", 500)
    assert db.get_transaction(i)["tag_id"] == yemek


def test_ogrenme_tutarsiz_genel_ve_kapali(db):
    yemek, market = db.tag_id_by_name("Yemek"), db.tag_id_by_name("Market")
    for ad, etiketler in (("BUFE ALI", (yemek, market)), ("HAVALE AYSE", (yemek, yemek))):
        for e in etiketler:
            db.add_transaction("2026-12-01", ad, 500, tag_id=e)
    assert analiz.kategori_onerileri(db) == []
    for _ in range(2):
        db.add_transaction("2026-12-01", "KAHVECI NUR", 500, tag_id=yemek)
    Kopru(db).ayar("otomatik_ogren", False)
    assert analiz.ogren(db) == [] and len(analiz.kategori_onerileri(db)) == 1


def test_maas_ve_puan_bos_aylari_saymaz(db):
    db.add_transaction("2026-11-05", "MARKET", 300000)
    db.add_transaction("2026-11-06", "KIRA", 300000, kind="odeme")
    db.add_loan("Kredi", 300000, 12, "2026-12-01")
    m = analiz.maas_yeterliligi(db, 2026, 12)
    assert (m["yuk"], m["kalan"], m["durum"], m["gecmis_ay"]) == (900000, 100000, "sınırda", 1)
    # tasarruf %10 -> 20, borç %30 -> 8 (7,5), geçen ay artıda -> 30
    assert analiz.saglik_puani(db, 2026, 12)["puan"] == 58
    assert analiz.ay_ozeti(db, 2026, 11)["kalan"] == calc.month_summary(db, 2026, 11).kalan
    db.set_setting("aylik_gelir", 0)
    assert analiz.saglik_puani(db, 2026, 12)["puan"] is None


def test_karsilastirma(db):
    for gun, tutar in (("2026-12-01", 15000), ("2026-11-01", 10000), ("2026-10-01", 10000)):
        db.add_transaction(gun, "MIGROS", tutar)
    k = analiz.harcama_karsilastirma(db, 2026, 12)
    assert k["aylar"] == ["Kasım 2026", "Ekim 2026"]
    assert k["satirlar"] == [["Market", 15000, 10000, 10000, 10000, 50]]


def test_hedefler_ayni_paradan_beslenir(db):
    db.add_transaction("2026-11-05", "MARKET", 900000)          # ayda 100.000 kuruş kalır
    h = {"tutar": 250000, "biriken": 10000, "tarih": "2027-03-15"}
    db.set_json("hedefler", [{**h, "ad": "A"}, {**h, "ad": "B"}])
    a, b = analiz.hedefler(db, 2026, 12)["satirlar"]
    assert (a["gereken"], a["yeter"], b["yeter"]) == (80000, True, False)


def test_varlik_ve_hesap_formlari(db):
    k = Kopru(db)
    k.kaydet("kurlar", None, {"USD": "40", "XAU": "5.000"})
    k.kaydet("varlik", None, {"tur": "XAU", "miktar": "12,5"})
    assert analiz.varliklar(db)["toplam"] == 6250000
    db.upsert_card("1234", limit_kurus=100000, avail_kurus=70000, avail_date="2026-12-01")
    for ad, bakiye in (("Banka", "1.000"), ("Cüzdan", "50")):
        k.kaydet("hesap", None, {"ad": ad, "tur": "Banka", "bakiye": bakiye})
    assert analiz.hesap_ozeti(db)["toplam"] == 75000
    k.kaydet("hesap", 1, {"ad": "Cüzdan", "tur": "Nakit", "bakiye": "60"})
    k.sil("hesap", [0])
    assert [h["bakiye"] for h in db.get_json("hesaplar")] == [6000]
    assert "hata" in k.kaydet("hedef", None, {"ad": "x", "tutar": "5", "tarih": ""})


def test_kesinti_geliri_saymaz(db):
    db.add_transaction("2026-05-01", "FAİZ GELIRI", 9000, kind="gelir")
    db.add_transaction("2026-05-01", "BSMV", 1000, kind="odeme")
    db.add_transaction("2026-06-01", "BSMV IADE", 400, kind="iade")
    db.set_setting("brut_gelir", 1400000)
    k = analiz.kesintiler(db, 2026)
    assert (k["toplam"], k["maas"]) == (600, 400000)


def test_rapor(db):
    db.add_transaction("2026-12-01", "=1+1 BSMV <b>", 123456, kind="odeme")
    wb = load_workbook(BytesIO(rapor.uret(db, 2026, 12, "xlsx")))
    assert wb["Özet"]["B4"].value == 1234.56
    kes = wb["Kesintiler 2026"]
    assert kes["B3"].data_type == "s"                            # formül değil
    assert "1234,56" in rapor.uret(db, 2026, 12, "csv").decode("utf-8-sig")
    assert "&lt;b&gt;" in rapor.uret(db, 2026, 12, "html").decode("utf-8")
