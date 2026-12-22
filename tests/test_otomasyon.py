"""Maillerden otomatik işleme (hesap hareketi, kart ödemesi, kişiye havale, bakiye), ortak limit, ekranlardaki kişi ve takvim sayıları."""

from datetime import date

import pytest

from app.data import calc, tahmin
from app.data.db import Database, isim_uyar
from app.kopru import BEN, Kopru
from app.mail.imap_client import RawMail
from app.mail.sync import import_mails

GUN = "2026-12-08"
HAREKET = """Hesap Numarası: 111 - ****4321
08.12.2026
K.Kartı Ödeme 5549 **** **** 1234
Kart Ödemesi
-5.000,00
-1.000,00
2026-12-08-10.00.01.000001
08.12.2026
FAST-Örnek Banka-AYŞE ÖRNEK
Para Transferi
-750,00
-1.750,00
2026-12-08-11.00.01.000002
08.12.2026
HVL-DENEME KULLANICI
Para Transferi
2.000,00
250,00
2026-12-08-12.00.01.000003
"""
BAKIYE = """Hesap Numarası: 111 - ****4321
08.12.2026 tarihine ait gün sonu bakiye bilginiz
Gün Sonu Bakiye: -1.500,00
"""


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_TEMALARI", str(tmp_path / "temalar"))
    monkeypatch.setenv("FINANS_STUDIO_HOME", str(tmp_path / "veri"))
    d = Database(tmp_path / "t.db")
    yield d
    d.close()


def _mail(no, metin, konu="Hesap hareketleriniz"):
    return RawMail(f"m{no}", "garanti@info.garantibbva.com.tr", konu, date(2026, 12, 9), metin)


def _tur(db):
    return sorted((t["kind"], t["amount_kurus"]) for t in db.transactions())


def test_hesap_maili_odeme_havale_ve_bakiye(db):
    db.upsert_card("1234")
    ayse = db.add_person("Ayşe")
    db.set_setting("kullanici_adi", "Deneme")
    import_mails(db, [_mail(1, HAREKET), _mail(2, BAKIYE)])
    assert _tur(db) == [("aktarim", 200000), ("kart_odemesi", 500000), ("odeme", 75000)]
    s = calc.month_summary(db, 2026, 12)
    assert s.harcama == s.odeme == s.gelir == 0 and s.kisilere_net == 75000       # kart ödemesi ve kendi havalesi sayılmaz
    assert calc.person_balances(db, 2026, 12)[0].toplam == 75000 and db.people()[0]["id"] == ayse
    assert next(t["card"] for t in db.transactions() if t["kind"] == "kart_odemesi") == "1234"
    assert calc.overdraft(db) == 150000 and calc.advance_statuses(db)[0].debt == 150000
    import_mails(db, [_mail(3, HAREKET)])                                          # aynı dekontlar yeniden gelirse çiftlenmez
    assert len(db.transactions()) == 3


def test_elle_yazilan_kart_odemesi_mail_gelince_ciftlenmez(db):
    k = Kopru(db)
    db.upsert_card("1234", limit_kurus=1000000, avail_kurus=200000, avail_date="2026-12-01", avail_source="elle")
    d = {"kart": "1234", "amount": "5.000", "date": "2026-12-07"}
    assert "mesaj" in k.kaydet("kart_odeme", None, d)
    assert "zaten kayıtlı" in k.kaydet("kart_odeme", None, {**d, "date": GUN})["hata"]
    assert calc.card_statuses(db)[0].debt == 300000                                # 8.000 - 5.000
    import_mails(db, [_mail(1, HAREKET)])
    assert sum(t["kind"] == "kart_odemesi" for t in db.transactions()) == 1


def test_limit_bilgisiyle_ayni_gun_yapilan_odeme_borcu_dusurur(db):
    for no in ("1111", "2222"):
        db.upsert_card(no, card_type="kredi", limit_kurus=1000000, avail_kurus=600000, avail_date=GUN)
        db.add_statement("k" + no, no, "kredi", "2026-12-01", "2026-12-11", 200000, 0, "1", "m" + no, 1000000, 600000)
    Kopru(db).kaydet("kart_odeme", None, {"kart": "1111", "amount": "1.000", "date": GUN})
    c = calc.card_statuses(db)
    assert c[0].shared == ["2222"] and c[0].used == 300000 and sum(x.debt for x in c) == 300000


def test_maskeli_ad_eslesmesi():
    assert isim_uyar("Ayşe", "AYŞE ÖRNEK") and isim_uyar("Ayşe", "AY** ÖR***")
    assert not isim_uyar("Ayşe", "AYDIN ÖRNEK") and not isim_uyar("Ali", "VELİ ALİ") and not isim_uyar("", "X Y")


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


def _ornek(db):
    a = db.add_person("Ayşe")
    db.upsert_card("1234")
    db.add_transaction(GUN, "MARKET", 10000, card="1234")
    db.add_transaction(GUN, "BENZIN", 6000, card="1234", person_id=a)
    db.add_transaction("2026-12-09", "IADE", 1000, kind="iade", card="1234")
    db.add_transaction("2026-12-09", "Havale → AYŞE ÖRNEK", 5000, kind="odeme", person_id=a)
    db.add_plan("TELEFON", 60000, 6, "2026-12-12", card="1234", person_id=a)
    db.set_splits("kredi", db.add_loan("İhtiyaç", 20000, 12, "2026-12-20"), {a: 8000})
    db.add_person_move(a, "2026-12-10", 2000, "aldim")
    return a


def test_takvim_toplami_ozetle_ayni(db):
    _ornek(db)
    s, gunler = calc.month_summary(db, 2026, 12), calc.gunluk_kalemler(db, 2026, 12)
    assert sum(g["sayilan"] for g in gunler) == s.harcama + s.odeme + s.kisiler_adina == 45000       # 10.000+6.000-1.000+10.000 taksit+20.000 kredi
    b = calc.person_balances(db, 2026, 12)[0]
    assert sum(map(calc.benim_payim, gunler)) == s.harcama + s.odeme == 45000 - b.kart
    v = Kopru(db).sayfa("buay", 2026, 12)
    assert v["kisiler"]["s"][0][:2] == ["Ben", 45000 - b.kart] and v["kisiler"]["k"][0] == BEN
    assert {k["kimlik"].split(":")[0] for g in v["gunler"].values() for k in g} == {"islem", "taksit", "kredi"}


def test_kisi_dokumu_toplam_borca_esit(db):
    a, k = _ornek(db), Kopru(db)
    d = k.kisi_dokum(a, 2026, 12)
    assert [b["toplam"] for b in d["bolumler"]] == [5000, 8000, 16000, -2000]      # nakit, kredi, kart, geri ödediği
    satir = {x: r for x, r in zip(*(k.sayfa("kisiler", 2026, 12)["kisiler"][y] for y in "ks"))}
    assert d["toplam"] == satir[a][-1] == 27000
    assert k.kisi_dokum(BEN, 2026, 12)["toplam"] == satir[BEN][-1]
    assert k.sayfa("kisiler", 2026, 12, {"kisi": BEN, "donem": 2})["hareketler"]["s"]
    assert "hata" in k.kisi_dokum(99, 2026, 12)


def test_krediyi_tek_kisiye_ata(db):
    a, k = _ornek(db), Kopru(db)
    k.ata("kredi", [1], a)
    assert calc.dues_in_month(db, 2026, 12)[-1].my_share == 0
    k.ata("kredi", [1], None)
    assert calc.dues_in_month(db, 2026, 12)[-1].my_share == 20000


def test_nakit_dagilimi_kart_harcamasini_saymaz(db):
    _ornek(db)
    db.add_transaction("2026-12-11", "Kart borcu ödemesi", 9000, kind="kart_odemesi", card="1234")
    db.add_transaction("2026-12-11", "Nakit çekim - ATM", 3000)
    assert dict(tahmin.nakit_dagilimi(db, 2026, 12, date(2026, 12, 13))) == {
        "Kart ödemesi": 9000, "Kişilere verilen": 5000, "Nakit çekim": 3000}       # kredi taksidi 20'sinde, henüz çıkmadı


def test_takvimde_odenen_ekstre_yeniden_istenmez(db):
    db.add_statement("k1", "1234", "kredi", "2026-11-25", "2026-12-05", 400000, 80000, "1", "m1", None, None)
    db.add_transaction("2026-12-03", "Kart borcu ödemesi", 150000, kind="kart_odemesi", card="1234")
    t = tahmin.takvim(db, 2026, 12, date(2026, 12, 13))
    assert t["gunluk"] == {"2026-12-03": 150000, "2026-12-05": 250000}


def test_panel_ve_menu_hatirlanir(db):
    k = Kopru(db)
    k.panel("buay:Kişiler", 5)
    k.ayar("menu_dar", True)
    assert k.durum()["paneller"] == {"buay:Kişiler": 80} and k.durum()["menu_dar"]
    k.panel("buay:Kişiler", None)
    assert k.durum()["paneller"] == {}
