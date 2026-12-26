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
from app.share import banka_dosyasi, excel_export, share_file


def test_excel_and_share(db, tmp_path):
    deniz = db.add_person("Deniz")
    db.add_transaction("2026-12-03", "MIGROS", 100000, person_id=deniz)
    db.add_person_move(deniz, "2026-12-06", 200000, VERDIM)
    out = excel_export.export_month(db, 2026, 12, tmp_path / "a.xlsx")
    wb = load_workbook(out)
    assert wb.sheetnames == ["Bu Ay", "Borçlar", "Kişi hareketleri", "Kayıtlar"]

    data = share_file.build_share(db, "İlker", person_id=deniz)
    f = share_file.write_share(data, tmp_path / "paylasim")
    other = Database(tmp_path / "o.db")
    assert share_file.import_share(other, share_file.read_share(f)) == (2, 0)
    assert share_file.import_share(other, share_file.read_share(f)) == (0, 2)
    other.close()


@pytest.mark.parametrize("yazi, kurus", [("-1.250,50", -125050), ("1,234.56", 123456), ("1.234", 123400), ("250,00-", -25000), ("(12,5)", -1250),
                                         ("75 TL", 7500), (-89.9, -8990), ("12a", None), ("01.12.2026", None), (float("nan"), None), ("", None)])
def test_banka_dosyasi_tutari(yazi, kurus):
    assert banka_dosyasi.tutar(yazi) == kurus


BANKA_CSV = """Müşteri;Ali Veli;;
Tarih;Açıklama;Tutar;Bakiye
01.12.2026;MARKET ALIŞVERİŞİ;-250,00;10.000,00
01.12.2026;MARKET ALIŞVERİŞİ;-250,00;9.750,00
02.12.2026 14:05;FAST Ali Veli;-1.000,00;8.750,00
03.12.2026;KREDİ KARTI ÖDEMESİ;-3.000,00;5.750,00
04.12.2026;ELEKTRİK FATURASI;-600,00;5.150,00
05.12.2026;GELEN EFT;2.000,00;7.150,00
06.12.2026;BOZUK SATIR;yok;7.150,00
"""


def banka_kopru(db, tmp_path, metin, ad="hesap.csv", kod="cp1254"):
    k, yol = Kopru(db), tmp_path / ad
    yol.write_bytes(metin.encode(kod))
    k._dosya = lambda *a, **b: str(yol)
    return k


def banka_form(k, **ek):
    r = k.banka_dosyasi_sec()
    assert r == {"secildi": True}, r
    return {a["ad"]: a["deger"] for a in k.form("banka")["alanlar"]} | ek


def test_banka_dosyasi_aktarilir(db, tmp_path):
    db.set_setting("kullanici_adi", "Ali Veli")
    db.set_account_balance("99", "2026-11-30", 500000)
    db.add_transaction("2026-12-04", "Elektrik", 60000, kind="odeme")                    # elle yazılmıştı
    k = banka_kopru(db, tmp_path, BANKA_CSV)
    assert "hata" in k.form("banka")                                                    # dosya seçilmeden
    d = banka_form(k, banka="Yapı Kredi")
    assert (d["tarih"], d["aciklama"], d["tutar"], d["giren"], d["tur"]) == (0, 1, 2, "", "hesap")
    v = k.banka_onizle(d)
    assert v["yeni"] == 5 and "1 satır okunamadı" in v["ozet"] and "1 kayıt atlanacak" in v["ozet"]
    assert "Garanti" in k.kaydet("banka", None, {**d, "banka": "Garanti BBVA"})["hata"]
    assert "hata" in k.kaydet("banka", None, {**d, "banka": ""}) and "hata" in k.banka_onizle({**d, "tutar": 1})
    assert k.kaydet("banka", None, d) == {"geri": "5 kayıt eklendi."}
    turler = sorted(t["kind"] for t in db.transactions() if t["source"] == "dosya")
    assert turler == ["aktarim", "gelir", "kart_odemesi", "odeme", "odeme"]
    assert calc.month_summary(db, 2026, 12).odeme == 110000
    assert calc.bank_accounts(db)[0].balance == 500000                                   # Garanti bakiyesi değişmez
    d2 = banka_form(k)
    assert d2["banka"] == "Yapı Kredi" and k.banka_onizle(d2)["yeni"] == 0               # hatırlanır, ikinci kez yazılmaz
    k.sil("islem", [next(t["id"] for t in db.transactions() if t["kind"] == "gelir")])
    assert k.banka_onizle(d2)["yeni"] == 0                                               # silinen geri gelmez


def test_banka_aktarmasi_geri_alinir(db, tmp_path):
    k = banka_kopru(db, tmp_path, BANKA_CSV, kod="utf-8-sig")
    k.kaydet("banka", None, banka_form(k, banka="X"))
    assert len(db.transactions()) == 6 and k.geri_al() == {"mesaj": "Geri alındı."} and not db.transactions()


def test_banka_kart_dokumu_ve_hesaptaki_odemesi(db, tmp_path):
    hesap = banka_kopru(db, tmp_path, BANKA_CSV)
    hesap.kaydet("banka", None, banka_form(hesap, banka="X"))
    metin = ("Kart No;5400 **** **** 4321;\nİşlem Tarihi;Açıklama;Tutar\n01/12/2026;KİTAPÇI;150,00\n02/12/2026;KİTAPÇI İADE;-50,00\n"
             "03/12/2026;ÖDEMENİZ İÇİN TEŞEKKÜRLER;-3.000,00\n04/12/2026;KAFE;90,00\n")
    k = banka_kopru(db, tmp_path, metin, "kart.csv")
    d = banka_form(k, banka="X")
    assert d["tur"] == "kart_arti" and "4 hane" in k.banka_onizle(d)["hata"]
    assert k.kaydet("banka", None, {**d, "kart": "4321"}) == {"geri": "3 kayıt eklendi."}
    odeme = [t for t in db.transactions() if t["kind"] == "kart_odemesi"]
    assert [(t["card"], t["amount_kurus"]) for t in odeme] == [("4321", 300000)]          # aynı ödeme bir kez, kartı belli oldu
    assert calc.month_summary(db, 2026, 12).harcama == 19000


def test_banka_excel_dokumu_ayri_sutunlu(db, tmp_path):
    from datetime import datetime

    from openpyxl import Workbook
    wb = Workbook()
    wb.active.append(["Boş kapak"])
    ws = wb.create_sheet()
    for s in (["İşlem Tarihi", "Açıklama", "Borç", "Alacak", "Bakiye"], [datetime(2026, 12, 1), "KİRA", 9000.5, None, 100],
              [datetime(2026, 12, 2), "MAAŞ", None, 45000, 45100]):
        ws.append(s)
    wb.save(tmp_path / "h.xlsx")
    satirlar = banka_dosyasi.oku(tmp_path / "h.xlsx")
    d = banka_dosyasi.tahmin(satirlar)
    assert (d["tutar"], d["giren"]) == (2, 3)
    kayitlar, _ = banka_dosyasi.onizle(db, satirlar, {**d, "banka": "X", "kart": ""})
    assert [(k["tarih"], k["miktar"], k["tur"]) for k in kayitlar] == [("2026-12-01", -900050, "odeme"), ("2026-12-02", 4500000, "gelir")]


@pytest.mark.parametrize("veri, yazi", [(b"%PDF-1.7", "PDF"), (b"\xd0\xcf\x11\xe0", ".xls"), (b"<html>", ".xls"), (b"PK bozuk", "Excel"), (b"", "satır yok"), (b"a;b", "satır yok")])
def test_okunamayan_banka_dosyasi(tmp_path, veri, yazi):
    (tmp_path / "d").write_bytes(veri)
    with pytest.raises(ValueError, match=yazi):
        banka_dosyasi.oku(tmp_path / "d")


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
    veri, o = share_file.build_share(db, "İlker", person_id=p, today=bugun), Database(tmp_path / "o.db")
    assert share_file.import_share(o, veri) == (7, 0) and share_file.import_share(o, veri) == (0, 7)
    b = calc.person_balances(o, 2026, 12)
    assert [(x.name, x.toplam) for x in b] == [("İlker", -borc)]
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
