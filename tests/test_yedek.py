"""Veriyi dışarı verme ve geri alma: Excel, paylaşım dosyası, yedek ve geri yükleme, silmeyi geri alma."""

import sqlite3
import threading
from datetime import date, timedelta

import pytest
from openpyxl import load_workbook

from app import kopru
from app.data import calc
from app.data.db import Database, PAY_ISLEM, VERDIM
from app.kopru import Kopru, SAYFALAR
from app.share import excel_export, share_file


def test_excel_and_share(db, tmp_path):
    beyto = db.add_person("Beyto")
    db.add_transaction("2026-12-03", "MIGROS", 100000, person_id=beyto)
    db.add_person_move(beyto, "2026-12-06", 200000, VERDIM)
    out = excel_export.export_month(db, 2026, 12, tmp_path / "a.xlsx")
    wb = load_workbook(out)
    assert wb.sheetnames == ["Bu Ay", "Borçlar", "Kişi hareketleri", "Kayıtlar"]

    data = share_file.build_share(db, "İbrahim", person_id=beyto)
    f = share_file.write_share(data, tmp_path / "paylasim")
    other = Database(tmp_path / "o.db")
    assert share_file.import_share(other, share_file.read_share(f)) == (2, 0)
    assert share_file.import_share(other, share_file.read_share(f)) == (0, 2)
    other.close()


def test_auto_export_once(db, tmp_path):
    assert excel_export.maybe_auto_export(db, tmp_path, today=date(2027, 1, 1)) is None and not list(tmp_path.glob("*.xlsx"))   # yeni kullanıcı
    db.add_transaction("2026-12-10", "MIGROS", 1000)
    p = excel_export.maybe_auto_export(db, tmp_path, today=date(2027, 1, 2))
    assert p and p.name == "FinansStudio-2026-12.xlsx"
    assert excel_export.maybe_auto_export(db, tmp_path, today=date(2027, 1, 5)) is None


def test_otomatik_excel_mailleri_bekler(db, tmp_path, monkeypatch):
    class Gun(date):
        gun = 2

        @classmethod
        def today(cls):
            return cls(2027, 1, cls.gun)
    monkeypatch.setattr(kopru, "date", Gun)
    monkeypatch.setattr(excel_export, "date", Gun)
    monkeypatch.setattr(kopru, "export_dir", lambda: tmp_path)
    db.add_transaction("2026-12-10", "MIGROS", 1000)
    k = Kopru(db)
    assert k.acilis(False) == {}
    Gun.gun = 8                                                          # mailler hiç çekilemiyorsa sonsuza dek beklemez
    assert "Excel" in k.acilis(False)["mesaj"] and k.acilis(True) == {}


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


def _dokum(db):
    return list(db.conn.iterdump())


def test_silme_geri_alinir(k):
    """Bölünmüş ve mailden gelmiş kayıt; taksit, kart ve liste: hepsi olduğu gibi döner."""
    db = k._db
    i = db.add_transaction("2026-12-09", "TRENDYOL", 90000, card="1234", mail_id="m-1", source="mail")
    db.set_splits(PAY_ISLEM, i, {1: 40000})
    k.kaydet("beklenen", None, {"ad": "Prim", "tutar": "100", "tarih": "2026-12-20"})
    for ad, _ in SAYFALAR:
        k.sayfa(ad, 2026, 12)                # kartlar kendiliğinden eklenir: karşılaştırma bundan sonra
    for tur, ids in (("islem", [i, 1]), ("borc", ["taksit:1", "kredi:1"]), ("kart", ["1234"]), ("beklenen", [0])):
        once = _dokum(db)
        assert k.sil(tur, ids) == {"geri": True} and _dokum(db) != once, tur
        for ad, _ in SAYFALAR:               # sayfa çizmek geri almayı bozmaz
            assert k.sayfa(ad, 2026, 12)["geri_al"] is True, (tur, ad)
        assert "mesaj" in k.geri_al() and _dokum(db) == once, tur
        assert k.sayfa("buay", 2026, 12)["geri_al"] is False
    assert db.get_transaction_by_mail("m-1")["amount_kurus"] == 90000      # bellekteki eski sonuç kalmadı
    assert "hata" in k.geri_al()


def test_arada_yazilirsa_geri_alinmaz(k):
    k.sil("islem", [1])
    yeni = k._db.add_transaction("2026-12-10", "YENI", 100)
    assert k.sayfa("buay", 2026, 12)["geri_al"] is False
    assert "hata" in k.geri_al() and [r["description"] for r in k._db.conn.execute("SELECT description FROM transactions WHERE id IN (1, ?)", (yeni,))] == ["YENI"]
    k.sil("islem", [yeni])
    k.katla("buay:Dikkat", True)
    assert "hata" in k.geri_al()


def test_geri_alma_suresi_dolar(k, monkeypatch):
    k.sil("islem", [1])
    monkeypatch.setattr("app.kopru.time.monotonic", lambda: 1e12)
    assert k.sayfa("buay", 2026, 12)["geri_al"] is False and "hata" in k.geri_al() and k._geri is None


def test_bos_silme_geri_alma_sunmaz(k):
    assert not k.sil("islem", []) and not k.sil("islem", [None]) and k._geri is None


def test_kilitli_veritabani_silmeyi_takmaz(tmp_path):
    """Başka program dosyayı kilitlediyse kopya ve geri dönüş sonsuza dek beklemez: hata verir."""
    import sqlite3
    db = Database(tmp_path / "kilit.db")
    db.conn.execute("PRAGMA busy_timeout=50")
    kopya = db.kopya()
    baska = sqlite3.connect(tmp_path / "kilit.db", isolation_level=None)
    baska.execute("PRAGMA locking_mode=EXCLUSIVE")
    baska.execute("BEGIN EXCLUSIVE")
    sonuc = []

    def dene(f, *a):
        try:
            f(*a)
            sonuc.append("yazdı")
        except sqlite3.OperationalError:
            sonuc.append("hata")
    for f, a in ((db.kopya, ()), (db.kopyaya_don, (kopya,))):
        t = threading.Thread(target=dene, args=(f, *a), daemon=True)
        t.start()
        t.join(3)
        takildi = t.is_alive()
        if takildi:
            baska.rollback()
            baska.close()
            t.join(5)
        assert not takildi, f.__name__
    baska.rollback()
    baska.close()
    assert sonuc == ["hata", "hata"]
    db.kopyaya_don(kopya)
