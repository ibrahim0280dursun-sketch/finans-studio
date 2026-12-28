"""Plan (tahmin.py) ve Takip (takip.py): nakit akışı, takvim, senaryo, borç kapatma, bütçe, abonelik, iade, uyarılar."""

from datetime import date

import pytest

from app.data import calc, tahmin, takip
from app.ekranlar.ortak import BEN
from app.kopru import Kopru
from tests.ornekler import ornek

BUGUN = date(2026, 12, 12)


@pytest.fixture
def db(db):
    db.set_setting("aylik_gelir", 5000000)
    return db


def _abone(db, **ek):
    db.set_json("abonelikler", [{"ad": "İnternet", "kalip": "TURKNET", "tutar": 45000, "dongu": "ay",
                                 "tarih": "2026-12-20", "kullanim": True, **ek}])


def test_nakit_akisi_bir_kez_sayar(db):
    db.set_json("hesaplar", [{"ad": "V", "tur": "Banka", "bakiye": 1000000}, {"ad": "x", "tur": "Diğer alacak", "bakiye": 999}])
    db.set_json("beklenenler", [{"ad": "İkramiye", "tutar": 100000, "tarih": "2027-01-15"}])
    _abone(db)
    db.add_transaction("2026-11-05", "MARKET", 300000)
    db.add_transaction("2026-11-20", "TURKNET", 45000)              # abonelik: ortalamaya ikinci kez girmez
    db.add_transaction("2026-12-02", "MARKET", 100000)
    deniz = db.add_person("Deniz")
    i = db.add_plan("TELEFON", 1200000, 6, "2026-12-12")
    db.set_splits("taksit", i, {deniz: 50000})
    a = tahmin.nakit_akisi(db, BUGUN)
    aralik, ocak = a["satirlar"][:2]
    # aralıkta maaş (1'i) ve ilk taksit (bugün) geçti; kalan: abonelik ve ortalamadan geri kalan harcama
    assert (aralik["gelir"], aralik["taksit_kredi"], aralik["abonelik"], aralik["harcama"]) == (0, 0, 45000, 200000)
    assert (ocak["gelir"], ocak["taksit_kredi"], ocak["kisiler"], ocak["harcama"]) == (5100000, 200000, 50000, 300000)
    assert aralik["bakiye"] == 755000 and ocak["bakiye"] == 755000 + ocak["net"] and ocak["net"] == 4605000


def test_kart_borcu_eldekinden_duser_taksiti_iki_kez_dusmez(db):
    db.set_json("hesaplar", [{"ad": "V", "tur": "Banka", "bakiye": 1000000}])
    db.add_plan("TELEFON", 600000, 6, "2026-12-12", card="1234")
    db.upsert_card("1234", card_type="kredi", limit_kurus=2000000, avail_kurus=1300000, avail_date="2026-12-12")
    # 700.000 borç = 500.000 gelecek taksit + 200.000 ödenecek
    assert tahmin.nakit_akisi(db, BUGUN)["baslangic"] == 800000


def test_senaryo_kaydetmez(db):
    r = tahmin.senaryo(db, 2500000, 6, BUGUN, BUGUN)
    assert len(r) == 6 and sum(s["taksit"] for s in r) == 2500000
    assert r[-1]["simdi"] - r[-1]["sonra"] == 2500000 and not db.plans()


def test_geciken_maas_tahminde_kalir(db):
    db.set_setting("aylik_gelir", 6000000)
    db.set_setting("maas_gunu", 15)
    gelir = lambda gun: tahmin.nakit_akisi(db, date(2026, 12, gun))["satirlar"][0]["gelir"]      # noqa: E731
    assert (gelir(14), gelir(16)) == (6000000, 0)                        # maaş bankadan izlenmiyor: elle yazılan bakiyededir
    db.add_transaction("2026-11-15", "MAAS", 6000000, kind="gelir", source="mail")
    assert (gelir(15), gelir(16)) == (6000000, 6000000)
    db.add_transaction("2026-12-16", "MAAS", 6000000, kind="gelir", source="mail")
    assert gelir(16) == 0


@pytest.mark.parametrize("gun,yatan,bugun", [(25, "2026-12-24", date(2026, 12, 24)), (1, "2026-12-31", date(2026, 12, 31))])
def test_erken_yatan_maas_tahminde_bir_kez(db, gun, yatan, bugun):
    db.set_setting("aylik_gelir", 5000000)
    db.set_setting("maas_gunu", gun)
    db.set_account_balance("1", yatan, 5000000)
    db.add_transaction(yatan, "Maaş - ODEME", 5000000, kind="gelir", source="mail")
    s = tahmin.nakit_akisi(db, bugun)["satirlar"]
    assert s[0]["bakiye"] == 5000000 and sum(x["gelir"] for x in s[:3]) == (10000000 if gun == 25 else 5000000)


def test_gelen_beklenen_gelir_yeniden_sayilmaz(db):
    db.set_setting("aylik_gelir", 0)
    b = {"ad": "İkramiye", "tutar": 1000000, "tarih": "2026-12-25"}
    db.set_json("beklenenler", [b, {**b, "ad": "Prim"}])
    db.add_transaction("2026-12-20", "Gelen havale", 1000000, kind="gelir", source="mail")
    assert tahmin.takvim(db, 2026, 12, date(2026, 12, 21))["giris"] == 2000000         # biri geldi, öteki bekleniyor
    assert tahmin.nakit_akisi(db, date(2026, 12, 21))["satirlar"][0]["gelir"] == 1000000
    assert [r[3] for r in Kopru(db).sayfa("plan", 2026, 12)["beklenenler"]["s"]] == ["geldi", ""]


def test_takvim_kart_parasini_son_odemede_sayar(db):
    db.add_statement("k1", "1234", "kredi", "2026-11-25", "2026-12-05", 400000, 80000, "1", "m1", None, None)
    db.add_plan("TELEFON", 1200000, 6, "2026-12-12", card="1234")
    db.add_transaction("2026-12-26", "MARKET", 5000, card="1234")         # kesimden sonra: şubat başı ödenir
    db.add_loan("İhtiyaç", 175000, 12, "2026-12-20")
    ara = tahmin.takvim(db, 2026, 12, BUGUN)
    assert ara["gunluk"] == {"2026-12-05": 400000, "2026-12-20": 175000}  # taksit karta yazılır, o gün para çıkmaz
    ocak = tahmin.takvim(db, 2027, 1, BUGUN)
    assert ocak["gunluk"]["2027-01-04"] == 200000                        # 25 Aralık kesim + 10 gün
    t = tahmin.taksit_tarihleri(db, 2026, 12)[0]
    assert t[1:] == ["2026-12-12", "2026-12-12", "2026-12-25", "2027-01-04", 1200000, 200000, 1000000]


def test_takvim_toplami_ozetle_ayni(db):
    ornek(db)
    s, gunler = calc.month_summary(db, 2026, 12), calc.gunluk_kalemler(db, 2026, 12)
    assert sum(g["sayilan"] for g in gunler) == s.harcama + s.odeme + s.kisiler_adina == 45000       # 10.000+6.000-1.000+10.000 taksit+20.000 kredi
    b = calc.person_balances(db, 2026, 12)[0]
    assert sum(map(calc.benim_payim, gunler)) == s.harcama + s.odeme == 45000 - b.kart
    v = Kopru(db).sayfa("buay", 2026, 12)
    assert v["kisiler"]["s"][0][:2] == ["Ben", 45000 - b.kart] and v["kisiler"]["k"][0] == BEN
    assert {k["kimlik"].split(":")[0] for g in v["gunler"].values() for k in g} == {"islem", "taksit", "kredi"}


def test_takvimde_odenen_ekstre_yeniden_istenmez(db):
    db.add_statement("k1", "1234", "kredi", "2026-11-25", "2026-12-05", 400000, 80000, "1", "m1", None, None)
    db.add_transaction("2026-12-03", "Kart borcu ödemesi", 150000, kind="kart_odemesi", card="1234")
    t = tahmin.takvim(db, 2026, 12, date(2026, 12, 13))
    assert t["gunluk"] == {"2026-12-03": 150000, "2026-12-05": 250000}


def test_kisiyle_para_hareketi_takvimde_bir_kez(db):
    db.set_setting("aylik_gelir", 0)
    ali = db.add_person("Ali")
    db.add_person_move(ali, "2026-12-03", 20000, "verdim")
    db.add_person_move(ali, "2026-12-09", 5000, "aldim")
    db.add_transaction("2026-12-03", "Havale → ALI", 20000, kind="odeme", person_id=ali, source="mail")      # aynı para mailden de geldi
    t = tahmin.takvim(db, 2026, 12, BUGUN)
    assert (t["giris"], t["cikis"]) == (5000, 20000) and tahmin.nakit_dagilimi(db, 2026, 12, BUGUN) == [["Kişilere verilen", 20000]]


def test_borc_kapatma(db):
    i = db.add_loan("İhtiyaç", 1000000, 24, "2026-01-12", 18000000)
    ln = next(x for x in db.loans() if x["id"] == i)
    d = tahmin.kredi_durumu(ln, BUGUN)
    assert d["kalan_taksit"] == 12 and 0.02 < d["oran"] < 0.03
    assert 10000000 < d["anapara"] < 12000000
    bos, r = tahmin.borc_kapat(ln, 0, BUGUN), tahmin.borc_kapat(ln, 2000000, BUGUN)
    assert bos["erken"] == 0 and abs(bos["kazanc"]) < 100
    assert r["erken"] == 2 and 0 < r["kazanc"] < 1000000
    assert tahmin.borc_kapat(ln, 99000000, BUGUN)["yeni_ay"] == 0
    assert tahmin.aylik_oran(0, 1000, 12) is None
    assert tahmin.borc_azalma(db, BUGUN)[0][1] == 12000000 and tahmin.borc_azalma(db, BUGUN)[-1][1] == 1000000


def test_net_servet_toplami(db):
    deniz = db.add_person("Deniz")
    db.add_person_move(deniz, "2026-12-01", 30000, "verdim")
    db.set_json("hesaplar", [{"ad": "V", "tur": "Banka", "bakiye": 500000}, {"ad": "A", "tur": "Diğer borç", "bakiye": 70000}])
    db.add_plan("TELEFON", 600000, 6, "2026-12-12")                       # kartsız: 500.000 kalan
    n = tahmin.net_servet(db, BUGUN)
    assert (n["varlik"], n["borc"], n["net"]) == (530000, 570000, -40000)


def test_butce_esigi(db):
    market = db.tag_id_by_name("Market")
    db.set_json("butceler", [{"etiket": market, "tutar": 100000}, {"etiket": 9999, "tutar": 5}])
    db.add_transaction("2026-12-02", "MIGROS", 79000)
    assert takip.butceler(db, 2026, 12)[0]["durum"] == "uygun"
    db.add_transaction("2026-12-03", "MIGROS", 1000)
    assert takip.butceler(db, 2026, 12)[0]["durum"] == "sınıra yakın" and takip.butceler(db, 2026, 12)[1]["kullanilan"] == 0
    db.add_transaction("2026-12-04", "MIGROS", 30000)
    assert ("Market bütçesi 100 ₺ aşıldı.", "butce", "butce", 0) in takip.uyarilar(db, 2026, 12, BUGUN)


def test_abonelik_zam_oneri_ve_ay_sonu(db):
    for gun, tutar in (("2026-10-20", 45000), ("2026-11-20", 45000), ("2026-12-10", 62000)):
        db.add_transaction(gun, "TURKNET FATURA", tutar, kind="odeme")
        db.add_transaction(gun, "MIGROS A", 5000)
        db.add_transaction(gun, "MIGROS A", 5500)                         # ayda iki kez: abonelik değil
    assert [o["kalip"] for o in takip.abonelik_onerileri(db, BUGUN)] == ["TURKNET FATURA"]
    _abone(db)
    assert takip.abonelik_onerileri(db, BUGUN) == []
    a = takip.abonelikler(db, BUGUN)[0]
    assert (a["artis"], a["guncel"], a["yillik"], a["sonraki"]) == (37.8, 62000, 744000, date(2026, 12, 20))
    assert ("İnternet 450 ₺ iken 620 ₺ oldu (+%37,8).", "butce", "abonelik", 0) in takip.uyarilar(db, 2026, 12, BUGUN)
    ay_sonu = {"dongu": "ay", "tarih": "2026-01-31"}
    assert takip.odeme_gunleri(ay_sonu, date(2026, 2, 1), date(2026, 3, 31)) == [date(2026, 2, 28), date(2026, 3, 31)]


def test_erken_odenen_abonelik_bir_kez(db):
    db.set_json("abonelikler", [{"ad": "Net", "kalip": "TURKNET", "tutar": 50000, "dongu": "ay", "tarih": "2026-10-25", "kullanim": True}])
    abone = lambda: [s["abonelik"] for s in tahmin.nakit_akisi(db, date(2026, 12, 23))["satirlar"][:2]]      # noqa: E731
    assert abone() == [50000, 50000]
    db.add_transaction("2026-12-22", "TURKNET", 50000, kind="odeme")
    assert abone() == [0, 50000]
    assert takip.abonelikler(db, date(2026, 12, 23))[0]["sonraki"] == date(2027, 1, 25)


def test_paylasilan_abonelik_tahminde_payim_kadar(db):
    ali = db.add_person("Ali")
    db.set_json("abonelikler", [{"ad": "Film", "kalip": "NETFLIX", "tutar": 20000, "dongu": "ay", "tarih": "2026-11-20", "kullanim": True}])
    i = db.add_transaction("2026-11-20", "NETFLIX", 20000)
    once = tahmin.nakit_akisi(db, BUGUN)["satirlar"][-1]["bakiye"]
    db.set_splits("islem", i, {ali: 15000})
    s = tahmin.nakit_akisi(db, BUGUN)["satirlar"]
    assert (s[1]["abonelik"], s[1]["kisiler"]) == (20000, 15000) and s[-1]["bakiye"] == once + 6 * 15000


def test_iade_eslesmesi_ve_iptal(db):
    db.set_json("iadeler", [{"ad": "Ayakkabı", "kalip": "TRENDYOL", "tutar": 100000, "tarih": "2026-11-01"},
                            {"ad": "Mont", "kalip": "TRENDYOL", "tutar": 50000, "tarih": "2026-11-01"}])
    db.add_transaction("2026-11-10", "TRENDYOL IADE", 60000, kind="iade", card="1234")
    a, b = takip.iadeler(db, BUGUN)
    assert (a["durum"], a["eksik"], a["yansima"]) == ("eksik iade", 40000, "10.11.2026 (**** 1234)")
    assert b["durum"] == "gecikti"                                        # aynı iade iki beklentiye sayılmaz
    i = db.add_plan("TRENDYOL TELEFON", 600000, 6, "2026-11-01")
    assert [p["id"] for p in takip.iptal_suphesi(db, BUGUN)] == [i]
    Kopru(db).yoksay(f"plan:{i}")
    assert takip.iptal_suphesi(db, BUGUN) == []


def test_supheli_kayitlar(db):
    for gun in ("2026-10-01", "2026-10-08", "2026-11-01"):
        db.add_transaction(gun, "KASAP ALI", 25000)
    buyuk = db.add_transaction("2026-12-01", "KASAP ALI", 250000)
    db.add_transaction("2026-12-02", "BUFE", 9000)
    kopya = db.add_transaction("2026-12-02", "BUFE", 9000)
    assert [(s["id"], s["tur"]) for s in takip.supheliler(db, 2026, 12)] == [(buyuk, "anomali"), (kopya, "kopya")]
    takip.yoksay(db, f"kopya:{kopya}")
    assert len(takip.supheliler(db, 2026, 12)) == 1


def test_yorumlar_ayni_gune_kadar_karsilastirir(db):
    db.add_transaction("2026-11-05", "MIGROS", 100000)
    db.add_transaction("2026-11-28", "MIGROS", 900000)                    # 12'sinden sonra: hesaba katılmaz
    db.add_transaction("2026-12-05", "MIGROS", 160000)
    assert takip.yorumlar(db, 2026, 12, BUGUN)[0] == "Market harcaman geçen ayın aynı gününe göre %60 arttı (1.000 ₺ → 1.600 ₺)."


def test_ortak_harcama_ve_borc_kapatma(db):
    k, (a, b) = Kopru(db), (db.add_person("Ali"), db.add_person("Can"))
    f = {"description": "Yemek", "amount": "9.000", "date": "2026-12-01", f"k{a}": "evet", f"k{b}": "evet"}
    assert "3.000,00" in k.kaydet("ortak", None, f)["mesaj"]
    assert tahmin.kisi_bakiyeleri(db, BUGUN) == {a: 300000, b: 300000}
    k.kaydet("ortak", None, {**f, "odeyen": a})                           # Ali ödedi: 3.000 borcum borcunu siler
    assert tahmin.kisi_bakiyeleri(db, BUGUN)[a] == 0
    assert "hata" in k.kaydet("kapat", b, {"amount": "5.000", "date": "2026-12-02", "method": "nakit"})
    assert k.kaydet("kapat", b, {"amount": "3.000", "date": "2026-12-02", "method": "nakit"}) == {}
    assert tahmin.kisi_bakiyeleri(db, BUGUN)[b] == 0
    assert "hata" in k.kaydet("ortak", None, {"description": "x", "amount": "5", "date": "2026-12-01"})


def test_formlar_ve_eylemler(db):
    k = Kopru(db)
    tag = db.tag_id_by_name("Market")
    assert k.kaydet("butce", None, {"etiket": str(tag), "tutar": "5.000"}) == {}
    assert "hata" in k.kaydet("butce", None, {"etiket": str(tag), "tutar": "1"})
    assert k.kaydet("butce", 0, {"etiket": str(tag), "tutar": "6.000"}) == {}
    assert k.kaydet("abonelik", None, {"ad": "Netflix", "tutar": "230", "tarih": "2026-12-01"}) == {}
    assert k.kaydet("iade", None, {"ad": "Mont", "tutar": "230", "tarih": "2026-12-01"}) == {}
    assert k.kaydet("beklenen", None, {"ad": "Prim", "tutar": "230", "tarih": "2026-12-01"}) == {}
    assert "hata" in k.kaydet("beklenen", None, {"ad": "Prim", "tutar": "230", "tarih": ""})
    assert k.kaydet("maas", None, {"gelir": "50.000", "gun": "15"}) == {} and db.get_setting("maas_gunu") == "15"
    db.add_loan("Kredi", 100000, 12, "2030-01-01")
    for ad in ("butce", "abonelik", "iade", "beklenen", "maas", "ortak"):
        assert ad == "ortak" or k.form(ad, 0)["alanlar"], ad
    assert "çekilen tutar" in k.borc_kapat({"kredi": "1", "ek": "500"})["metin"].lower()
    assert len(k.senaryo({"tutar": "25.000", "taksit": "6", "tarih": "2026-12-12"})["tablo"]["s"]) == 6
    assert "hata" in k.senaryo({"tutar": "", "taksit": "6", "tarih": "2026-12-12"})


def _ekstre(db, kart, son_odeme, tutar, tur="kredi"):
    db.upsert_card(kart, card_type=tur)
    db.add_statement(f"e{kart}", kart, tur, "2026-11-25", son_odeme, tutar, tutar // 5, "1", f"m{kart}", None, None)


def test_son_odeme_uyarisi(db):
    kart = lambda gun=BUGUN: [u for u in tahmin.odeme_uyarilari(db, gun) if u[1] == "kartlar"]      # noqa: E731
    _ekstre(db, "1111", "2026-12-17", 100000)
    _ekstre(db, "2222", "2026-12-12", 50000)
    _ekstre(db, "3333", "2026-12-18", 70000)                        # 6 gün var
    _ekstre(db, "4444", "2026-11-11", 70000)                        # 31 gün önce geçmiş: yeni ekstresi gelmiş olmalıydı
    _ekstre(db, "5555", "2026-12-10", 30000)
    assert kart() == [
        ("**** 5555 ekstresinin son ödeme günü geçti (10.12.2026), 300 ₺ ödenmemiş görünüyor.", "kartlar", "kartlar", "5555"),
        ("**** 2222 ekstresinin son ödeme günü bugün, 500 ₺ ödenecek.", "kartlar", "kartlar", "2222"),
        ("**** 1111 ekstresinin son ödeme gününe 5 gün var (17.12.2026), 1.000 ₺ ödenecek.", "kartlar", "kartlar", "1111")]
    # para önce günü yakın olana sayılır: 300 + 500 yeter, 1.000'in 100'ü kalmıştır
    db.set_json("hesaplar", [{"ad": "V", "tur": "Banka", "bakiye": 90000}])
    assert ["eksik" in u[0] for u in kart()] == [False, False, True] and kart()[2][0].endswith("Banka ve nakitte 900 ₺ eksik.")
    db.add_transaction("2026-12-11", "Kart borcu ödemesi", 100000, kind="kart_odemesi", card="1111")
    assert [u[3] for u in kart()] == ["5555", "2222"]


def test_nakit_eksiye_dusme_uyarisi(db):
    akis = lambda: [u for u in tahmin.odeme_uyarilari(db, BUGUN) if u[1] == "plan"]                 # noqa: E731
    db.add_loan("Kredi", 6000000, 24, "2026-12-20", 30000000)
    assert akis() == []                                             # bakiye yazılmamış: tahmin 0'dan başlar, uyarmaz
    db.set_json("hesaplar", [{"ad": "V", "tur": "Banka", "bakiye": 7500000}])
    satirlar = tahmin.nakit_akisi(db, BUGUN)["satirlar"]
    assert [s["bakiye"] for s in satirlar[:3]] == [1500000, 500000, -500000]
    assert akis() == [("Tahmine göre Şubat 2027 sonunda elindeki para 5.000 ₺ eksiye düşüyor.", "plan", "akis", 2)]
    assert Kopru(db).sayfa("plan", 2026, 12)["akis"]["tablo"]["k"][2] == 2      # düğme o ayın satırını seçer
    db.set_setting("aylik_gelir", 0)
    assert akis() == []                                             # gelir yazılmamış: her tahmin eksi çıkar
