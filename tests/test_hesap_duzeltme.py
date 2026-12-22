"""Aynı parayı iki kez sayan ya da hiç saymayan durumlar (2026-12-21 incelemesi)."""

from datetime import date

import pytest

from app.data import analiz, calc, tahmin
from app.data.db import Database
from app.kopru import Kopru
from app.mail.imap_client import RawMail
from app.mail.sync import SyncResult, import_mails, import_statement
from app.parsers import garanti_ekstre as ek

BUGUN = date(2026, 12, 21)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_TEMALARI", str(tmp_path / "temalar"))
    monkeypatch.setenv("FINANS_STUDIO_HOME", str(tmp_path / "veri"))
    d = Database(tmp_path / "t.db")
    yield d
    d.close()


def _hareket(no, gun, ad, etiket, tutar):
    g = ".".join(reversed(gun.split("-")))
    return RawMail(f"m{no}", "garanti@info.garantibbva.com.tr", "Hesap hareketleriniz", BUGUN,
                   f"Hesap Numarası: 111 - ****4321\n{g}\n{ad}\n{etiket}\n{tutar}\n5.000,00\n{gun}-10.00.01.00000{no}\n")


def _nakit(db):
    return {s[0]: s[1] for s in Kopru(db)._nakit()}


@pytest.mark.parametrize("son_odeme", ["2026-12-28", "2026-12-15"])       # vadesi geçmesi borcu silmez
def test_limiti_bilinmeyen_kartin_borcu_her_yerde_ayni(db, son_odeme):
    db.add_statement("e", "1111", "kredi", "2026-12-05", son_odeme, 500000, 0, "1", "m", None, None)
    db.add_transaction("2026-12-10", "MIGROS", 70000, card="1111")
    db.add_plan("TV", 600000, 6, "2026-12-20", card="1111")                # 100.000 düştü, 500.000 gelecek
    assert _nakit(db)["Kart borçları"] == Kopru(db).sayfa("kartlar", 2026, 12)["kart_borcu"] == 1170000
    assert tahmin.benim_borcum(db, BUGUN)["toplam"] == tahmin.borc_dokumu(db, BUGUN)[0][1][0][1] == 1170000
    assert analiz.hesap_ozeti(db)["toplam"] == -1170000 and tahmin._eldeki(db, BUGUN) == -670000


def test_elle_taksit_karta_baglanir_ve_borc_iki_kez_sayilmaz(db):
    k = Kopru(db)
    db.upsert_card("1111", limit_kurus=10000000, avail_kurus=7000000, avail_date="2026-12-21")
    d = {"description": "Telefon", "total": "30.000", "count": 10, "first": "2027-01-05", "card": "1111", "purchase": "2026-12-20"}
    assert k.kaydet("taksit", None, d) == {}
    assert tahmin.benim_borcum(db, BUGUN)["toplam"] == 3000000 and tahmin._eldeki(db, BUGUN) == 0
    assert {a["ad"]: a["deger"] for a in k.form("taksit", 1)["alanlar"]}["card"] == "1111"
    k.kaydet("taksit", 1, {**d, "purchase": "2026-12-22"})                 # limit bilgisinden sonra alındı: borca eklenir
    assert tahmin.benim_borcum(db, BUGUN)["toplam"] == 6000000
    assert "hata" in k.kaydet("taksit", None, {**d, "card": "9999"})


def test_elle_taksit_ekstrede_gelince_ciftlenmez(db):
    db.add_plan("Telefon", 300000, 3, "2026-12-10")
    st = ek.Statement(card="1111", cut_date=date(2026, 12, 20), total=100000)
    st.lines = [ek.StatementLine(date(2026, 12, 10), "TEKNOSA", 100000, taksit=ek.Taksit(100000, 3, 300000, 1))]
    import_statement(db, st, "b", SyncResult())
    assert [(p["description"], p["card"]) for p in db.plans()] == [("Telefon", "1111")]


@pytest.mark.parametrize("gun,yatan,bugun", [(25, "2026-12-24", date(2026, 12, 24)), (1, "2026-12-31", date(2026, 12, 31))])
def test_erken_yatan_maas_tahminde_bir_kez(db, gun, yatan, bugun):
    db.set_setting("aylik_gelir", 5000000)
    db.set_setting("maas_gunu", gun)
    db.set_account_balance("1", yatan, 5000000)
    db.add_transaction(yatan, "Maaş - ODEME", 5000000, kind="gelir", source="mail")
    s = tahmin.nakit_akisi(db, bugun)["satirlar"]
    assert s[0]["bakiye"] == 5000000 and sum(x["gelir"] for x in s[:3]) == (10000000 if gun == 25 else 5000000)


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


def test_gelen_beklenen_gelir_yeniden_sayilmaz(db):
    b = {"ad": "İkramiye", "tutar": 1000000, "tarih": "2026-12-25"}
    db.set_json("beklenenler", [b, {**b, "ad": "Prim"}])
    db.add_transaction("2026-12-20", "Gelen havale", 1000000, kind="gelir", source="mail")
    assert tahmin.takvim(db, 2026, 12, BUGUN)["giris"] == 2000000         # biri geldi, öteki bekleniyor
    assert tahmin.nakit_akisi(db, BUGUN)["satirlar"][0]["gelir"] == 1000000
    assert [r[3] for r in Kopru(db).sayfa("plan", 2026, 12)["beklenenler"]["s"]] == ["geldi", ""]


def test_kredi_sonradan_eklenince_eski_taksit_kaydi_sayilmaz(db):
    import_mails(db, [_hareket(1, "2026-12-07", "KREDI TAKSIT TAHSILATI", "Kredi", "-10.000,00")])
    db.add_transaction("2026-12-07", "KIRA", 1000000, kind="odeme")
    assert calc.month_summary(db, 2026, 12).odeme == 2000000
    r = Kopru(db).kaydet("kredi", None, {"bank": "G", "description": "İhtiyaç", "monthly": "10.000", "count": 12, "first": "2026-12-05"})
    assert calc.month_summary(db, 2026, 12).odeme == 2000000 and "1 " in r["mesaj"]
    assert len(db.transactions()) == 2                                    # kayıt silinmez, hesaplar arası olur


@pytest.mark.parametrize("once_mail", [True, False])
def test_paracard_harcamasi_iki_kaynaktan_bir_kez(db, once_mail):
    mail = lambda: import_mails(db, [_hareket(1, "2026-12-05", "MIGROS KADIKOY", "Kart Harcaması", "-250,00"),      # noqa: E731
                                     _hareket(2, "2026-12-06", "ATM KADIKOY", "Para Çekme", "-1.000,00")])
    st = ek.Statement(card="9999", card_type="paracard", cut_date=date(2026, 12, 20))
    st.lines = [ek.StatementLine(date(2026, 12, 5), "MIGROS KADIKOY", 25000), ek.StatementLine(date(2026, 12, 5), "BASKA YER", 25000),
                ek.StatementLine(date(2026, 12, 6), "FINDIKLI MAH.", 100000, cash=True)]
    ekstre = lambda: import_statement(db, st, "b", SyncResult())      # noqa: E731
    for f in (mail, ekstre) if once_mail else (ekstre, mail):
        f()
    s = calc.month_summary(db, 2026, 12)
    assert s.harcama + s.odeme == 150000 and len(db.transactions()) == 3


def test_paracard_harcamasi_nakitten_duser(db):
    db.upsert_card("9999", card_type="paracard")
    db.upsert_card("1111")
    db.set_account_balance("1", "2026-12-10", 1000000)
    db.add_transaction("2026-12-15", "MIGROS", 200000, card="9999", source="ekstre")
    db.add_transaction("2026-12-15", "MIGROS", 300000, card="1111", source="ekstre")       # kredi kartı: nakit çıkmaz
    assert _nakit(db)["Nakitim"] == 800000
    assert tahmin.takvim(db, 2026, 12, BUGUN)["cikis"] == 200000
    assert tahmin.nakit_dagilimi(db, 2026, 12, BUGUN) == [["Paracard harcaması", 200000]]


def test_kisiye_verdim_yap_nakdi_geri_artirmaz(db):
    p = db.add_person("Ayşe")
    db.set_account_balance("1", "2026-12-10", 1000000)
    ids = [db.add_transaction("2026-12-15", "Havale → X", 300000, kind="odeme", source=k) for k in ("mail", "elle")]
    assert _nakit(db)["Nakitim"] == 700000                                # elle yazılan banka bakiyesine girmez
    Kopru(db).kaydet("tasi", None, {"person": p}, {"ids": ids})
    assert _nakit(db)["Nakitim"] == 700000 and calc.person_balances(db, 2026, 12)[0].toplam == 600000


def test_gecmis_gelir_duzeltmesi_sonraki_zamlari_korur(db):
    for ay, tutar in ((1, 3000000), (7, 4000000), (12, 5000000)):
        calc.gelir_yaz(db, tutar, date(2026, ay, 1))
    d = {"gelir": "35.000", "gun": "1", "tarih": "2026-03-01"}
    assert Kopru(db).kaydet("maas", None, {**d, "sonra": "koru"}) == {}
    assert [calc.gelir_ayari(db, 2026, a) for a in (2, 3, 7, 12)] == [3000000, 3500000, 4000000, 5000000]
    assert db.get_setting("aylik_gelir") == "5000000"
    Kopru(db).kaydet("maas", None, {**d, "sonra": "degistir"})
    assert [calc.gelir_ayari(db, 2026, a) for a in (2, 3, 12)] == [3000000, 3500000, 3500000]
