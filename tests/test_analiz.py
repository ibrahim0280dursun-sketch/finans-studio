"""Analiz, Varlıklar, Grafikler ve Rapor ekranlarının hesapları; etiket öğrenme; kur."""

from datetime import date
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app import kur
from app.data import analiz, calc, grafikler, tahmin, takip
from app.kopru import Kopru
from app.share import rapor


@pytest.fixture
def db(db):
    db.set_setting("aylik_gelir", 1000000)
    return db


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


def test_maas_yeterliligi_yatan_maasa_bakar(db):
    db.set_setting("aylik_gelir", 5000000)
    db.add_transaction("2026-12-01", "Maaş ödemesi", 5600000, kind="gelir")
    db.add_transaction("2026-12-02", "Prim", 100000, kind="gelir")
    assert analiz.maas_yeterliligi(db, 2026, 12)["gelir"] == 5600000
    assert analiz.maas_yeterliligi(db, 2027, 1)["gelir"] == 5000000
    db.add_transaction("2026-12-31", "Maaş ödemesi", 5600000, kind="gelir")      # ocak maaşı erken yattı: iki maaş toplanmaz
    assert analiz.maas_yeterliligi(db, 2026, 12)["gelir"] == 5600000


def test_yalniz_benim_payim_sayilir(db):
    """Başkasının harcaması, taksiti ve geri ödemesi yükü, bütçeyi ve karşılaştırmayı değiştirmez."""
    beyto, market = db.add_person("Beyto"), db.tag_id_by_name("Market")
    db.set_json("butceler", [{"etiket": market, "tutar": 100000}])
    db.add_transaction("2026-12-02", "MIGROS", 50000)
    once = (analiz.ay_ozeti(db, 2026, 12), takip.butceler(db, 2026, 12), analiz.harcama_karsilastirma(db, 2026, 12))
    db.add_transaction("2026-12-03", "MIGROS", 300000, person_id=beyto)
    db.add_transaction("2026-12-04", "MIGROS", 40000, kind="iade", person_id=beyto)
    db.add_plan("TELEFON", 600000, 6, "2026-12-12", person_id=beyto)
    db.add_person_move(beyto, "2026-12-20", 300000, "aldim")
    assert (analiz.ay_ozeti(db, 2026, 12), takip.butceler(db, 2026, 12), analiz.harcama_karsilastirma(db, 2026, 12)) == once
    bolunen = db.add_transaction("2026-12-05", "MIGROS", 30000)
    db.set_splits("islem", bolunen, {beyto: 10000})
    assert takip.butceler(db, 2026, 12)[0]["kullanilan"] == 70000


def test_bos_ay_puan_almaz(db):
    db.add_loan("Kredi", 300000, 12, "2026-12-01")
    assert analiz.saglik_puani(db, 2026, 12)["puan"] is None and analiz.maas_yeterliligi(db, 2026, 12)["durum"] == "kayıt yok"
    db.add_transaction("2026-12-05", "MARKET", 100)
    assert analiz.saglik_puani(db, 2026, 12)["puan"] is not None


def test_vadesi_gecen_hedef_pay_almaz(db):
    db.add_transaction("2026-11-05", "MARKET", 900000)
    h = {"tutar": 90000, "biriken": 0}
    db.set_json("hedefler", [{**h, "ad": "Eski", "tarih": "2026-12-10"}, {**h, "ad": "Yeni", "tarih": "2027-01-15"}])
    eski, yeni = analiz.hedefler(db, 2026, 12, date(2026, 12, 21))["satirlar"]
    assert (eski["gecti"], eski["gereken"], eski["yeter"]) == (True, 0, False)
    assert (yeni["gecti"], yeni["gereken"], yeni["yeter"]) == (False, 90000, True)
    assert not analiz.hedefler(db, 2026, 12, date(2026, 12, 9))["satirlar"][0]["gecti"]


def test_hedefler_ayni_paradan_beslenir(db):
    db.add_transaction("2026-11-05", "MARKET", 900000)          # ayda 100.000 kuruş kalır
    h = {"tutar": 250000, "biriken": 10000, "tarih": "2027-03-15"}
    db.set_json("hedefler", [{**h, "ad": "A"}, {**h, "ad": "B"}])
    a, b = analiz.hedefler(db, 2026, 12)["satirlar"]
    assert (a["gereken"], a["yeter"], b["yeter"]) == (80000, True, False)


def test_bildirimle_gelen_hesap_iki_kez_sayilmaz(db):
    k, gun = Kopru(db), date.today().isoformat()
    for ad in ("Garanti vadesiz", "Ziraat"):
        assert k.kaydet("hesap", None, {"ad": ad, "tur": "Banka", "bakiye": "1.000"}) == {}
    assert analiz.hesap_ozeti(db)["toplam"] == 200000                    # bildirim yokken ikisi de sayılır
    db.set_account_balance("4321", gun, 100000)
    assert analiz.hesap_ozeti(db)["toplam"] == tahmin._eldeki(db, date.today()) == 200000
    assert k.form("hesap", 0)["alanlar"][-1]["deger"] == "evet"
    k.kaydet("hesap", 1, {"ad": "Ziraat", "tur": "Banka", "bakiye": "1.000", "ayni": "evet"})
    assert analiz.hesap_ozeti(db)["toplam"] == tahmin._eldeki(db, date.today()) == 100000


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


def test_kayitlar_toplami_turleri_karistirmaz(db):
    beyto = db.add_person("Beyto")
    for ad, tutar, tur in (("MIGROS", 50000, "harcama"), ("KIRA", 30000, "odeme"), ("MIGROS", 10000, "iade"),
                           ("Prim", 70000, "gelir"), ("Kart", 40000, "kart_odemesi")):
        db.add_transaction("2026-12-05", ad, tutar, kind=tur)
    db.add_transaction("2026-12-06", "Gelen havale", 5000, kind="gelir", person_id=beyto)
    db.add_plan("TELEFON", 60000, 6, "2026-12-12")
    s = calc.month_summary(db, 2026, 12)
    assert s.harcama + s.odeme == 80000
    parcalar = Kopru(db).sayfa("kayitlar", 2026, 12)["toplam"].split(" · ")
    assert parcalar[0] == "7 kayıt" and set(parcalar[1:]) == {"gider 800 ₺ (iadeler düşülmüş)", "gelen para 700 ₺", "kart borcu ödemesi 400 ₺",
                                                              "kişilerden gelen 50 ₺", "1 tanesi bu aya düşen taksit/kredi"}


def test_karsilastirma(db):
    for gun, tutar in (("2026-12-01", 15000), ("2026-11-01", 10000), ("2026-10-01", 10000)):
        db.add_transaction(gun, "MIGROS", tutar)
    k = analiz.harcama_karsilastirma(db, 2026, 12)
    assert k["aylar"] == ["Kasım 2026", "Ekim 2026"]
    assert k["satirlar"] == [["Market", 15000, 10000, 10000, 10000, 50]]


def test_kesinti_geliri_saymaz(db):
    db.add_transaction("2026-05-01", "FAİZ GELIRI", 9000, kind="gelir")
    db.add_transaction("2026-05-01", "BSMV", 1000, kind="odeme")
    db.add_transaction("2026-06-01", "BSMV IADE", 400, kind="iade")
    db.set_setting("brut_gelir", 1400000)
    k = analiz.kesintiler(db, 2026)
    assert (k["toplam"], k["maas"]) == (600, 400000)


def test_kesinti_kisi_adini_saymaz(db):
    for ad in ("Havale → FAIZE HANIM", "Havale - Faize Hanım", "Havale → FAIZ YILMAZ", "Havale → ALI VERGILI"):
        db.add_transaction("2026-12-03", ad, 100000, kind="odeme")
    for ad in ("KKDF VE BSMV KESINTISI", "GECIKME FAIZI", "HAVALE KOMISYONU", "GELIR VERGISI"):
        db.add_transaction("2026-12-03", ad, 1000, kind="odeme")
    assert analiz.kesintiler(db, 2026)["toplam"] == 4000


BUGUN = date(2026, 12, 12)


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


def test_grafikler_hazir_ve_elle_girilen(k):
    k._db.add_transaction("2026-12-09", "BIM", 100000, person_id=1)
    v = k.sayfa("grafikler", 2026, 12)
    hazir = {g["kimlik"]: {s[0]: s[1] for s in g["satirlar"]} for g in v["hazir"]}
    ozet = calc.month_summary(k._db, 2026, 12)
    for ad in ("etiket", "kisi", "kart"):                    # dağılımların toplamı ay özetini tutar
        assert sum(hazir[ad].values()) == ozet.harcama + ozet.odeme + (ozet.kisiler_adina if ad == "kisi" else 0), ad
    assert hazir["kisi"]["Beyto"] == 100000 and hazir["isyeri"] == {"MIGROS": 125050}      # BIM Beyto'nun

    d = {"ad": "Ev", "tur": "pasta", "satirlar": [["Kira", "12.000", "#338ced"], ["", "", ""], ["Market", "4.500,50", "kirmizi"]]}
    assert k.kaydet("grafik", None, d) == {}
    benim = k.sayfa("grafikler", 2026, 12)["benim"]
    assert benim == [{"ad": "Ev", "tur": "pasta", "satirlar": [["Kira", 1200000, "#338ced"], ["Market", 450050, ""]]}]
    for bozuk in ({"ad": ""}, {"tur": "x"}, {"satirlar": []}, {"satirlar": [["a", "beş", ""]]}, {"satirlar": [["a", "inf", ""]]},
                  {"satirlar": [["", "5", ""]]}, {"satirlar": [["a", "-5", ""], ["b", "9", ""]]}):
        assert "hata" in k.kaydet("grafik", None, {**d, **bozuk}), bozuk
    assert k.kaydet("grafik", 0, {"ad": "Ev", "tur": "cizgi", "satirlar": [["Oca", "-500", ""], ["Şub", "900", ""]]}) == {}
    assert k.sayfa("grafikler", 2026, 12)["benim"][0]["satirlar"][0][1] == -50000
    assert calc.month_summary(k._db, 2026, 12) == ozet       # elle girilen grafik hesaplara karışmaz
    k.sil("grafik", [0])
    assert k.sayfa("grafikler", 2026, 12)["benim"] == []


def test_rapor(db):
    db.add_transaction("2026-12-01", "=1+1 BSMV <b>", 123456, kind="odeme")
    wb = load_workbook(BytesIO(rapor.uret(db, 2026, 12, "xlsx")))
    assert wb["Özet"]["B4"].value == 1234.56
    kes = wb["Kesintiler 2026"]
    assert kes["B3"].data_type == "s"                            # formül değil
    assert "1234,56" in rapor.uret(db, 2026, 12, "csv").decode("utf-8-sig")
    assert "&lt;b&gt;" in rapor.uret(db, 2026, 12, "html").decode("utf-8")


def test_kur_cek(db, monkeypatch):
    k = Kopru(db)
    assert k.durum()["acilista_kur"]
    db.set_json("kurlar", {"USD": 1, "EUR": 4500})
    gelen = {"Update_Date": "2026-12-21 21:56:02", "USD": {"Buying": 51.4339}, "EUR": {"Buying": 0}, "GRA": {"Buying": 5987.62}}
    monkeypatch.setattr(kur, "cek", lambda: kur.ayikla(gelen))
    assert k.kur_cek() == {}
    assert db.get_json("kurlar") == {"USD": 5143, "EUR": 4500, "XAU": 598762}      # okunamayan euro eskisi gibi kalır
    assert db.get_setting("kur_zamani") == "2026-12-21 21:56"
    monkeypatch.setattr(kur, "cek", lambda: kur.ayikla({"hata": "bakım"}))
    assert "hata" in k.kur_cek() and db.get_json("kurlar")["USD"] == 5143
    k.ayar("acilista_kur", False)
    assert not k.durum()["acilista_kur"]


def test_kur_yeniden_dener(monkeypatch):
    cevaplar = [ConnectionResetError(), BytesIO(b'{"USD": {"Buying": 40}}')]

    def ac(*_a, **_k):
        c = cevaplar.pop(0)
        if isinstance(c, Exception):
            raise c
        return c
    monkeypatch.setattr(kur.urllib.request, "urlopen", ac)
    monkeypatch.setattr(kur.time, "sleep", lambda _s: None)
    assert kur.cek()[0] == {"USD": 4000}
    cevaplar[:] = [OSError()] * 3
    with pytest.raises(OSError):
        kur.cek()
