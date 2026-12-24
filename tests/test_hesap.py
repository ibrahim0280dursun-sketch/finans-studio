"""Ay özeti, maaş ve gelir, nakit, kart borcu ve limiti, taksit, kredi, avans hesabı, etiket kuralları (calc.py, db.py)."""

from datetime import date

import pytest

from app.data import analiz, calc, grafikler, tahmin
from app.data.db import ALDIM, AVANS_KULLANIM, AVANS_ODEME, Database, KART_ODEMESI, VERDIM
from app.data.money import add_months
from app.kopru import Kopru
from app.mail.sync import import_mails
from tests.ornekler import hareket, nakit, ornek


def test_auto_tag_rules(db):
    tid = db.add_transaction("2026-12-03", "MİGROS KADIKÖY", 85000)
    row = db.get_transaction(tid)
    assert row["tag_id"] == db.tag_id_by_name("Market")


def test_month_summary_and_people(db):
    db.set_setting("aylik_gelir", 4500000)
    beyto = db.add_person("Beyto")
    db.add_transaction("2026-12-03", "MIGROS", 100000)
    db.add_transaction("2026-12-04", "SHELL", 50000, person_id=beyto)
    db.add_transaction("2026-12-05", "Kart borcu", 999999, KART_ODEMESI)  # toplama katılmaz
    db.add_plan("Telefon", 1200000, 12, "2026-10-10", person_id=beyto)    # aylık 1000 TL
    db.add_loan("İhtiyaç kredisi", 300000, 24, "2026-06-15")
    db.add_person_move(beyto, "2026-12-06", 200000, VERDIM)
    db.add_person_move(beyto, "2026-12-07", 50000, ALDIM)

    s = calc.month_summary(db, 2026, 12)
    assert s.harcama == 100000 and s.kisiler_adina == 50000 + 100000      # Beyto'nun harcaması ve taksiti benim giderim değil
    assert s.odeme == 300000
    assert s.kisilere_net == 150000
    assert s.kalan == 4500000 - 100000 - 300000

    b = calc.person_balances(db, 2026, 12)[0]
    assert b.kart == 50000 + 100000
    assert b.verdim == 200000 and b.aldim == 50000
    assert b.bu_ay == 150000 + 150000
    assert b.toplam == 50000 + 3 * 100000 + 150000  # Ekim, Kasım, Aralık taksitleri

    tags = dict((n, a) for n, _c, a in calc.tag_breakdown(db, 2026, 12))
    assert tags["Market"] == 100000
    assert tags["Kredi"] == 300000


def test_plan_rounding(db):
    db.add_plan("X", 100000, 3, "2026-01-01")
    pl = db.plans()[0]
    assert sum(calc.plan_amount_for(pl, i) for i in range(3)) == 100000


def test_bellek_yazinca_yenilenir(db, tmp_path):
    db.add_transaction("2026-12-01", "MIGROS", 1000)
    ilk = db.transactions()
    assert db.transactions() is ilk                                       # değişiklik yokken yeniden okunmaz
    db.conn.execute("UPDATE transactions SET amount_kurus=2000")          # sınıfın yöntemlerinden geçmeyen yazma da görülür
    assert db.transactions()[0]["amount_kurus"] == 2000
    db.conn.commit()
    yedek = db.backup(tmp_path / "yedek")
    baska = Database(db.path)                                             # başka bağlantının yazdığı
    baska.add_transaction("2026-12-02", "SHELL", 500)
    baska.close()
    assert len(db.transactions()) == 2
    db.restore(yedek)
    assert len(db.transactions()) == 1


def test_bellek_kart_ve_kisi_hesabini_bayatlatmaz(db):
    db.upsert_card("1234", limit_kurus=100000, avail_kurus=100000, avail_date="2026-12-01")
    kisi = db.add_person("Ayşe")
    assert calc.card_statuses(db)[0].used == 0 and calc.person_entries(db) == []
    no = db.add_transaction("2026-12-02", "MIGROS", 3000, card="1234")
    db.update_transaction(no, person_id=kisi)
    assert calc.card_statuses(db)[0].used == 3000 and calc.person_entries(db)[0].amount == 3000
    db.delete_transaction(no)
    assert calc.card_statuses(db)[0].used == 0 and calc.person_entries(db) == []


def test_gri_etiketler_bir_kez_renklenir(tmp_path):
    yol = tmp_path / "e.db"
    d = Database(yol)
    renk = lambda d: {t["name"]: t["color"] for t in d.tags()}["Kredi"]      # noqa: E731
    d.conn.execute("UPDATE tags SET color='#64748b' WHERE name='Kredi'")
    d.conn.execute("DELETE FROM settings WHERE key='gri_etiketler'")
    d.conn.commit()
    d.close()
    d = Database(yol)
    assert renk(d) != "#64748b"
    d.update_tag(d.tag_id_by_name("Kredi"), "Kredi", "#64748b", "odeme")     # kullanıcı griyi isteyerek seçti
    d.close()
    d = Database(yol)
    assert renk(d) == "#64748b"
    d.close()


def test_kisa_kural_kelimenin_icinde_eslesmez(db):
    market = db.tag_id_by_name("Market")
    for ad in ("ŞOK 1234 KADIKOY", "SOK-MARKET", "BIM A.S.", "A101", "MIGROSKADIKOY"):
        assert db.match_tag(ad) == market, ad
    for ad in ("GUL SOKAK KAFE", "BIMEKS", "KABIM"):
        assert db.match_tag(ad) is None, ad


BUGUN = date(2026, 12, 12)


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


GUN = "2026-12-08"


def test_nakit_dagilimi_kart_harcamasini_saymaz(db):
    ornek(db)
    db.add_transaction("2026-12-11", "Kart borcu ödemesi", 9000, kind="kart_odemesi", card="1234")
    db.add_transaction("2026-12-11", "Nakit çekim - ATM", 3000)
    assert dict(tahmin.nakit_dagilimi(db, 2026, 12, date(2026, 12, 13))) == {
        "Kart ödemesi": 9000, "Kişilere verilen": 5000, "Nakit çekim": 3000}       # kredi taksidi 20'sinde, henüz çıkmadı


def test_paracard_harcamasi_nakitten_duser(db):
    db.upsert_card("9999", card_type="paracard")
    db.upsert_card("1111")
    db.set_account_balance("1", "2026-12-10", 1000000)
    db.add_transaction("2026-12-15", "MIGROS", 200000, card="9999", source="ekstre")
    db.add_transaction("2026-12-15", "MIGROS", 300000, card="1111", source="ekstre")       # kredi kartı: nakit çıkmaz
    assert nakit(db)["Nakitim"] == 800000
    assert tahmin.takvim(db, 2026, 12, date(2026, 12, 21))["cikis"] == 200000
    assert tahmin.nakit_dagilimi(db, 2026, 12, date(2026, 12, 21)) == [["Paracard harcaması", 200000]]


@pytest.mark.parametrize("gun, yatan, aylar", [
    (1, ("2026-12-01", "2026-12-31"), ((2026, 12), (2027, 1))),          # Ocak maaşı tatil yüzünden erken
    (28, ("2026-12-02", "2026-12-28"), ((2026, 11), (2026, 12))),        # Kasım maaşı geç
])
def test_maas_gununun_ayina_sayilir(db, gun, yatan, aylar):
    db.set_setting("aylik_gelir", 6000000)
    db.set_setting("maas_gunu", gun)
    for g in yatan:
        db.add_transaction(g, "MAAS ODEMESI", 6000000, kind="gelir", source="mail")
    for a in aylar:
        assert calc.month_summary(db, *a).gelir == calc.maas(db, *a) == 6000000
        assert calc.aylik_gelir(db, *a) == 0                             # takvim ve tahmin ikinci kez eklemez


def test_kisinin_havalesi_maas_sayilmaz(db):
    db.set_setting("aylik_gelir", 6000000)
    db.add_transaction("2026-12-10", "Gelen havale ← AYŞE", 100000, kind="gelir", person_id=db.add_person("Ayşe"), note="maaş gelince")
    assert calc.month_summary(db, 2026, 12).gelir == calc.maas(db, 2026, 12) == 6000000


def test_adinda_maas_yazmayan_maas_iki_kez_sayilmaz(db):
    db.set_setting("aylik_gelir", 5000000)
    gelir = lambda: calc.month_summary(db, 2026, 12).gelir      # noqa: E731
    db.add_transaction("2026-12-10", "Gelen havale", 1000000, kind="gelir")
    ali = db.add_person("Ali")
    db.add_transaction("2026-12-02", "Gelen havale ← ALI", 5000000, kind="gelir", person_id=ali)   # borcunu ödedi, maaş değil
    assert gelir() == 6000000
    db.add_transaction("2026-12-01", "Gelen havale ← XYZ A.S.", 5200000, kind="gelir", source="mail")
    assert gelir() == 6200000
    db.set_setting("maas_gunu", 15)                                       # maaş gününden uzakta gelen para maaş sayılmaz
    assert gelir() == 11200000


def test_gelir_degisince_gecmis_ay_degismez(db):
    db.set_setting("aylik_gelir", 1000000)
    k, bugun = Kopru(db), date.today()
    once = add_months(bugun.replace(day=1), -1)
    gelir = lambda a: calc.month_summary(db, a.year, a.month).gelir      # noqa: E731
    k.ayar("aylik_gelir", "12.000")
    assert (gelir(once), gelir(bugun), gelir(add_months(bugun, 5))) == (1000000, 1200000, 1200000)
    k.ayar("aylik_gelir", "13.000")                                      # aynı ayda düzeltme
    assert (gelir(once), gelir(bugun)) == (1000000, 1300000)
    assert k.kaydet("maas", None, {"gelir": "14.000", "gun": "1", "tarih": once.isoformat()}) == {}
    assert (gelir(add_months(once, -1)), gelir(once), gelir(bugun)) == (1000000, 1400000, 1400000)
    assert "hata" in k.kaydet("maas", None, {"gelir": "1", "gun": "1", "tarih": add_months(bugun, 1).isoformat()})


def test_gecmis_gelir_duzeltmesi_sonraki_zamlari_korur(db):
    for ay, tutar in ((1, 3000000), (7, 4000000), (12, 5000000)):
        calc.gelir_yaz(db, tutar, date(2026, ay, 1))
    d = {"gelir": "35.000", "gun": "1", "tarih": "2026-03-01"}
    assert Kopru(db).kaydet("maas", None, {**d, "sonra": "koru"}) == {}
    assert [calc.gelir_ayari(db, 2026, a) for a in (2, 3, 7, 12)] == [3000000, 3500000, 4000000, 5000000]
    assert db.get_setting("aylik_gelir") == "5000000"
    Kopru(db).kaydet("maas", None, {**d, "sonra": "degistir"})
    assert [calc.gelir_ayari(db, 2026, a) for a in (2, 3, 12)] == [3000000, 3500000, 3500000]


@pytest.mark.parametrize("son_odeme", ["2026-12-28", "2026-12-15"])       # vadesi geçmesi borcu silmez
def test_limiti_bilinmeyen_kartin_borcu_her_yerde_ayni(db, son_odeme):
    db.add_statement("e", "1111", "kredi", "2026-12-05", son_odeme, 500000, 0, "1", "m", None, None)
    db.add_transaction("2026-12-10", "MIGROS", 70000, card="1111")
    db.add_plan("TV", 600000, 6, "2026-12-20", card="1111")                # 100.000 düştü, 500.000 gelecek
    assert nakit(db)["Kart borçları"] == Kopru(db).sayfa("kartlar", 2026, 12)["kart_borcu"] == 1170000
    assert tahmin.benim_borcum(db, date(2026, 12, 21))["toplam"] == tahmin.borc_dokumu(db, date(2026, 12, 21))[0][1][0][1] == 1170000
    assert analiz.hesap_ozeti(db)["toplam"] == -1170000 and tahmin._eldeki(db, date(2026, 12, 21)) == -670000


def test_manual_card_limit_entry(db):
    db.upsert_card("2518", name="Bonus", limit_kurus=40000000)
    db.set_card_available("2518", 20648212, "2026-12-04", "elle")
    db.set_card_available("2518", 1, "2026-11-01", "ekstre")   # eski bilgi yenisini ezmez
    cs = calc.card_statuses(db)[0]
    assert cs.available == 20648212 and cs.used == 40000000 - 20648212


def test_ortak_limit_bir_kez_sayilir(db):
    for no, toplam in (("1111", 100000), ("2222", 300000)):
        db.upsert_card(no, card_type="kredi", limit_kurus=1000000, avail_kurus=600000, avail_date="2026-12-01")
        db.add_statement("k" + no, no, "kredi", "2026-12-01", "2026-12-11", toplam, 0, "1", "m" + no, 1000000, 600000)
    a, b = calc.card_statuses(db)
    assert a.shared == ["2222"] and (a.debt, b.debt) == (100000, 300000) and a.used == 400000
    db.upsert_card("2222", shared_with="ayri")
    assert [c.debt for c in calc.card_statuses(db)] == [400000, 400000]


def test_kart_cikar_ve_geri_ekle(db):
    k = Kopru(db)
    assert k.kaydet("kart", None, {"no": "0042", "name": "Deneme", "limit": "10.000"}) == {}
    assert "zaten" in k.kaydet("kart", None, {"no": "0042"})["hata"]
    db.add_transaction(GUN, "MARKET", 1000, card="0042")
    k.sil("kart", ["0042"])
    assert not db.cards() and len(db.transactions()) == 1
    k.kaydet("kart", None, {"no": "0042"})
    assert [c["card"] for c in db.cards()] == ["0042"]


# ---------------------------------------------------------------- avans hesabı
def test_advance_account(db):
    acc = db.add_advance("Açık avans", 2000000, monthly_rate=4.25)
    db.add_advance_move(acc, "2026-12-01", 500000, AVANS_KULLANIM, "Başlangıç borcu")
    db.add_advance_move(acc, "2026-12-05", 300000, AVANS_KULLANIM)
    db.add_advance_move(acc, "2026-12-07", 200000, AVANS_ODEME)
    a = calc.advance_statuses(db)[0]
    assert a.debt == 600000 and a.remaining == 1400000 and a.est_interest == 25500
    db.delete_advance(acc)
    assert calc.advance_statuses(db) == []


def test_loan_schedule_and_update(db):
    ln = db.add_loan("Taşıt", 1000000, 4, "2026-10-01")
    db.update_loan(ln, monthly_kurus=1200000)
    rows = calc.loan_schedule(db, db.loans()[0], today=date(2026, 12, 7))
    assert [r.paid for r in rows] == [True, True, True, False] and rows[0].amount == 1200000


def test_kredi_sonradan_eklenince_eski_taksit_kaydi_sayilmaz(db):
    import_mails(db, [hareket(1, "2026-12-07", "KREDI TAKSIT TAHSILATI", "Kredi", "-10.000,00")])
    db.add_transaction("2026-12-07", "KIRA", 1000000, kind="odeme")
    assert calc.month_summary(db, 2026, 12).odeme == 2000000
    r = Kopru(db).kaydet("kredi", None, {"bank": "G", "description": "İhtiyaç", "monthly": "10.000", "count": 12, "first": "2026-12-05"})
    assert calc.month_summary(db, 2026, 12).odeme == 2000000 and "1 " in r["mesaj"]
    assert len(db.transactions()) == 2                                    # kayıt silinmez, hesaplar arası olur


def test_cekilen_tutar_yazilmayan_kredi_anapara_diye_gosterilmez(db):
    db.add_loan("Faizsiz", 100000, 12, "2026-12-20", 1200000)
    assert not tahmin.net_servet(db, BUGUN)["faizli"]
    db.add_loan("Bilinmeyen", 100000, 12, "2026-12-20")
    ns, satir = tahmin.net_servet(db, BUGUN), Kopru(db).sayfa("krediler", 2026, 12)["maliyet"]["s"]
    assert ns["faizli"] == 1 and dict(ns["satirlar"])["Kalan kredi borcu"] == -2400000
    assert [type(r[4]) for r in satir] == [int, str] and satir[1][4:] == ["bilinmiyor", "bilinmiyor"]
    assert "faiz dahil" in tahmin.borc_dokumu(db, BUGUN)[1][1][1][0]
