"""Raporlanan hatalar: maaşın ayı, silinen kaydın geri gelmesi, aynı tutarlı ikinci kayıt, tutar ve taksit okuma, paylaşım, yedek."""

import sqlite3
from datetime import date, timedelta

import pytest

from app import kopru
from app.data import calc, tahmin, takip
from app.data.db import Database
from app.kopru import Kopru
from app.mail.imap_client import RawMail
from app.mail.sync import SyncResult, import_mails, import_statement
from app.parsers import garanti
from app.parsers.garanti_ekstre import Statement, StatementLine
from app.share import share_file


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_TEMALARI", str(tmp_path / "temalar"))
    monkeypatch.setenv("FINANS_STUDIO_HOME", str(tmp_path / "veri"))
    monkeypatch.setattr(kopru, "export_dir", lambda: tmp_path)          # açılıştaki Excel gerçek Belgeler'e yazılmasın
    d = Database(tmp_path / "t.db")
    yield d
    d.close()


def _hesap_maili(db, gun, ad, etiket, tutar, no="1"):
    g = ".".join(reversed(gun.split("-")))
    govde = f"Hesap Numarası: 111 - ****4321\n{g}\n{ad}\n{etiket}\n{tutar}\n1.000,00\n{gun}-10.00.00.{no}\n"
    return import_mails(db, [RawMail(f"hesap-{gun}-{no}", "bilgi@garantibbva.com.tr", "Hesap hareketleri", date.fromisoformat(gun), govde)])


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


def test_geciken_maas_tahminde_kalir(db):
    db.set_setting("aylik_gelir", 6000000)
    db.set_setting("maas_gunu", 15)
    gelir = lambda gun: tahmin.nakit_akisi(db, date(2026, 12, gun))["satirlar"][0]["gelir"]      # noqa: E731
    assert (gelir(14), gelir(16)) == (6000000, 0)                        # maaş bankadan izlenmiyor: elle yazılan bakiyededir
    db.add_transaction("2026-11-15", "MAAS", 6000000, kind="gelir", source="mail")
    assert (gelir(15), gelir(16)) == (6000000, 6000000)
    db.add_transaction("2026-12-16", "MAAS", 6000000, kind="gelir", source="mail")
    assert gelir(16) == 0


def test_erken_odenen_abonelik_bir_kez(db):
    db.set_json("abonelikler", [{"ad": "Net", "kalip": "TURKNET", "tutar": 50000, "dongu": "ay", "tarih": "2026-10-25", "kullanim": True}])
    abone = lambda: [s["abonelik"] for s in tahmin.nakit_akisi(db, date(2026, 12, 23))["satirlar"][:2]]      # noqa: E731
    assert abone() == [50000, 50000]
    db.add_transaction("2026-12-22", "TURKNET", 50000, kind="odeme")
    assert abone() == [0, 50000]
    assert takip.abonelikler(db, date(2026, 12, 23))[0]["sonraki"] == date(2027, 1, 25)


@pytest.mark.parametrize("eylem", ["tasi", "sil"])
def test_silinen_havale_hesap_mailiyle_geri_gelmez(db, eylem):
    k, p = Kopru(db), db.add_person("Kuzen")
    i = db.add_transaction("2026-12-10", "Havale → ME**** YI****", 500000, kind="odeme", source="mail", mail_id="T1")
    k.kaydet("tasi", None, {"person": p}, {"ids": [i]}) if eylem == "tasi" else k.sil("islem", [i])
    assert _hesap_maili(db, "2026-12-10", "FAST-MEHMET YILMAZ", "Para Transferi", "-5.000,00").added == 0
    assert calc.month_summary(db, 2026, 12).odeme == 0
    assert calc.person_balances(db, 2026, 12)[0].toplam == (500000 if eylem == "tasi" else 0)
    # yalnızca bir kez sayılır: ertesi günün aynı tutarlı havalesi yazılır
    assert _hesap_maili(db, "2026-12-11", "FAST-MEHMET YILMAZ", "Para Transferi", "-5.000,00", "2").added == 1


def test_silinen_kart_harcamasi_ekstreyle_geri_gelmez(db):
    i = db.add_transaction("2026-12-10", "MIGROS KADIKOY", 12500, card="1234", source="mail", mail_id="M1")
    db.delete_transaction(i)
    st = Statement(card="1234", cut_date=date(2026, 12, 20), total=25000,
                   lines=[StatementLine(date(2026, 12, 10), "MIGROS KADIKOY", 12500), StatementLine(date(2026, 12, 11), "BAKKAL", 12500)])
    import_statement(db, st, "E1", SyncResult())
    assert [t["description"] for t in db.transactions()] == ["BAKKAL"]


def test_ayni_tutarli_ikinci_kayit_kaybolmaz(db):
    db.add_transaction("2026-12-07", "Havale → ME**** YI****", 50000, kind="odeme", source="mail", mail_id="T1")
    assert _hesap_maili(db, "2026-12-07", "FAST-MEHMET YILMAZ", "Para Transferi", "-500,00").added == 0
    assert _hesap_maili(db, "2026-12-08", "ISKI SU FATURASI", "Fatura Ödeme", "-500,00", "2").added == 1
    assert calc.month_summary(db, 2026, 12).odeme == 100000


@pytest.mark.parametrize("metin, kurus", [
    ("1.250 TL tutarında", 125000), ("10.000 TL tutarında", 1000000), ("1.234.567,89 TL", 123456789), ("750 TL tutarında", 75000),
    ("1250.50 TL tutarında", None),                                      # anlaşılmayan biçim yanlış okunmaz, incelemeye düşer
    ("Kullanılabilir limitiniz 12.345,67 TL. Market 50,00 TL", 5000)])
def test_tutar_okuma(metin, kurus):
    assert garanti.find_amount(metin) == kurus


@pytest.mark.parametrize("ek, taksit", [
    ("3 taksit fırsatını kaçırmayın.", 1), ("Peşin fiyatına 6 taksit!", 1), ("Bu işlem 6 taksitlidir.", 6),
    ("1.250,00 TL işlem 4 taksitle yapıldı. 9 taksit imkanı sizi bekliyor.", 4)])
def test_taksit_reklami_plan_acmaz(ek, taksit):
    p = garanti.parse("Harcama", f"1234 ile biten kartınızla 1.250,00 TL tutarında harcama yapılmıştır. {ek}", date(2026, 12, 20))
    assert (p.amount_kurus, p.installments) == (125000, taksit)


def test_paylasimda_iki_taraf_ayni_borcu_gorur(db, tmp_path):
    p, bugun = db.add_person("Ayşe"), date(2026, 12, 20)
    db.set_splits("islem", db.add_transaction("2026-12-10", "YEMEK", 100000, card="1234"), {p: 50000})
    db.add_transaction("2026-12-11", "IADE", 5000, kind="iade", card="1234", person_id=p)
    db.add_transaction("2026-12-12", "Havale → AYŞE", 30000, kind="odeme", person_id=p)
    db.add_plan("TELEFON", 300000, 3, "2026-12-01", card="1234", person_id=p)
    db.set_splits("kredi", db.add_loan("K", 20000, 12, "2026-12-05"), {p: 8000})
    db.add_person_move(p, "2026-12-05", 200000, "verdim")
    db.add_person_move(p, "2026-12-06", 40000, "aldim")
    borc = calc.person_balances(db, 2026, 12)[0].toplam
    veri, o = share_file.build_share(db, "İbrahim", person_id=p, today=bugun), Database(tmp_path / "o.db")
    assert share_file.import_share(o, veri) == (7, 0) and share_file.import_share(o, veri) == (0, 7)
    b = calc.person_balances(o, 2026, 12)
    assert [(x.name, x.toplam) for x in b] == [("İbrahim", -borc)]
    s = calc.month_summary(o, 2026, 12)
    assert (s.harcama, s.odeme) == (50000 - 5000 + 100000, 8000)          # havale ve elden verilen para gider değildir
    veri.pop("borc")                                                     # eski sürümün dosyası: kişi açılmaz
    e = Database(tmp_path / "e.db")
    share_file.import_share(e, veri)
    assert not e.people() and len(e.transactions()) == 4
    o.close(), e.close()


def test_geri_yukleme(db, tmp_path):
    db.add_transaction("2026-12-10", "ESKI", 100)
    eski = db.backup(tmp_path / "y")
    c = sqlite3.connect(eski)                                            # eski sürümün şeması
    c.executescript("ALTER TABLE cards DROP COLUMN hidden; ALTER TABLE cards DROP COLUMN shared_with; ALTER TABLE transactions DROP COLUMN hesap_no; DROP TABLE silinenler;")
    c.close()
    db.add_transaction("2026-12-11", "YENI", 100)
    bozuk = tmp_path / "bozuk.db"
    bozuk.write_text("veritabanı değil" * 100, encoding="utf-8")
    sqlite3.connect(tmp_path / "bos.db").close()
    for kotu in (bozuk, tmp_path / "bos.db", tmp_path / "yok.db", db.path):
        with pytest.raises(ValueError):
            db.restore(kotu)
        assert len(db.transactions()) == 2
    db.restore(eski)
    assert [t["description"] for t in db.transactions()] == ["ESKI"] and db.cards() == []
    db.delete_transaction(db.transactions()[0]["id"])


def test_otomatik_excel_mailleri_bekler(db, tmp_path, monkeypatch):
    class Gun(date):
        gun = 2

        @classmethod
        def today(cls):
            return cls(2027, 1, cls.gun)
    monkeypatch.setattr(kopru, "date", Gun)
    monkeypatch.setattr(kopru, "export_dir", lambda: tmp_path)
    k = Kopru(db)
    assert k.acilis(False) == {}
    Gun.gun = 8                                                          # mailler hiç çekilemiyorsa sonsuza dek beklemez
    assert "Excel" in k.acilis(False)["mesaj"] and k.acilis(True) == {}


def test_en_eski_yedek_de_geri_yuklenir(db, tmp_path, monkeypatch):
    monkeypatch.setattr(kopru, "backup_dir", lambda: tmp_path / "y")
    db.add_transaction("2026-12-10", "ESKI", 100)
    ilk = db.backup(tmp_path / "y").rename(tmp_path / "y" / "finans-20200101-000000.db")
    for i in range(9):
        (tmp_path / "y" / f"finans-2021010{i + 1}-000000.db").write_bytes(b"")
    db.add_transaction("2026-12-11", "YENI", 100)
    k = Kopru(db)
    k._dosya = lambda *a, **kw: str(ilk)
    assert "geri yüklendi" in k.geri_yukle()["mesaj"]                    # önce alınan yedek seçileni silmez
    assert ilk.exists() and [t["description"] for t in db.transactions()] == ["ESKI"]


def test_ikinci_yedek_klasoru(db, tmp_path, monkeypatch):
    monkeypatch.setattr(kopru, "backup_dir", lambda: tmp_path / "y")
    ikinci = tmp_path / "usb"
    ikinci.mkdir()
    for i in range(12):
        (ikinci / f"finans-202001{i + 10}-000000.db").write_bytes(b"")
    (ikinci / "finans-benim.db").write_bytes(b"")
    db.add_transaction("2026-12-10", "ESKI", 100)
    eski = db.backup(tmp_path / "ayar_yokken").rename(ikinci / "finans-20190101-000000.db")
    k = Kopru(db)
    k._klasor_sec = lambda: str(tmp_path / "yok")                        # yazılamayan klasör kaydedilmez
    assert "yazılamadı" in k.yedek_klasoru_sec()["hata"] and k._yedek2_durum() is None
    k._klasor_sec = lambda: str(tmp_path / "y")
    assert "zaten" in k.yedek_klasoru_sec()["hata"]
    k._dosya = lambda *a, **kw: str(eski)
    db.set_setting("yedek_klasoru", str(ikinci))
    assert "geri yüklendi" in k.geri_yukle()["mesaj"]                    # ikinci klasördeki en eski yedekten de
    assert eski.exists() and db.get_setting("yedek_klasoru") == str(ikinci)      # eski yedek ayarı kapatmaz
    k._klasor_sec = lambda: str(ikinci)
    assert "İlk kopya" in k.yedek_klasoru_sec()["mesaj"] and not k._yedek2_durum()["sorun"]
    kalan = db.yedekler(ikinci)
    assert len(kalan) == 10 and (ikinci / "finans-benim.db").exists() and not list(ikinci.glob("*.tmp"))
    assert kalan[-1].read_bytes() == (tmp_path / "y" / kalan[-1].name).read_bytes()
    ikinci.rename(tmp_path / "cikarildi")                                # USB çıkarıldı: asıl yedek yine alınır
    m = k.yedekle()["mesaj"]
    assert "Yedek alındı" in m and "kopyalanamadı" in m and k._yedek2_durum()["sorun"] and not ikinci.exists()
    k.yedek_klasoru_birak()
    assert "kopyalanamadı" not in k.yedekle()["mesaj"] and k._yedek2_durum() is None


def test_haftalik_otomatik_yedek(db, tmp_path, monkeypatch):
    y, usb = tmp_path / "y", tmp_path / "usb"
    y.mkdir()
    usb.mkdir()
    monkeypatch.setattr(kopru, "backup_dir", lambda: y)
    db.set_setting("otomatik_excel", 0)
    k = Kopru(db)
    ad = lambda gun: f"finans-{date.today() - timedelta(days=gun):%Y%m%d}-000000.db"        # noqa: E731
    (y / ad(7)).write_bytes(b"")
    assert k.acilis() == {} and len(db.yedekler(y)) == 1            # 7 günlük yedek yeterince yeni
    (y / ad(7)).rename(y / ad(8))
    db.set_setting("yedek_klasoru", str(usb))
    assert k.acilis() == {} and len(db.yedekler(y)) == 2 and len(db.yedekler(usb)) == 1
    assert k.acilis() == {} and len(db.yedekler(y)) == 2
    for f in y.iterdir():
        f.unlink()
    db.set_setting("yedek_klasoru", str(tmp_path / "yok"))
    assert "İkinci klasöre kopyalanamadı" in k.acilis()["mesaj"] and len(db.yedekler(y)) == 1


def test_yarim_kalan_yedek_yedek_sayilmaz(db, tmp_path, monkeypatch):
    def dolu(*a):
        raise OSError("disk dolu")
    monkeypatch.setattr(kopru, "backup_dir", lambda: tmp_path / "y")
    monkeypatch.setattr("app.data.db.Path.replace", dolu)
    assert "disk dolu" in Kopru(db).acilis()["mesaj"]               # açılış sürer, sonraki açılışta yeniden denenir
    assert list((tmp_path / "y").iterdir()) == []
