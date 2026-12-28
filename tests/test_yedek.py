"""Veriyi dışarı verme ve geri alma: Excel, paylaşım dosyası, yedek ve geri yükleme, silmeyi geri alma."""

import sqlite3
import threading
from datetime import date, timedelta

import pytest
from openpyxl import load_workbook

from app import kopru, paths
from app.data import calc, kasa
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
    monkeypatch.setattr(paths, "export_dir", lambda: tmp_path)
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
    monkeypatch.setattr(paths, "backup_dir", lambda: tmp_path / "y")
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
    monkeypatch.setattr(paths, "backup_dir", lambda: tmp_path / "y")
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
    monkeypatch.setattr(paths, "backup_dir", lambda: y)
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
    monkeypatch.setattr(paths, "backup_dir", lambda: tmp_path / "y")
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


# ---------------------------------------------------------------- açılış parolası (data/kasa.py)
PAROLA = "doğru at pil 7"


def _parola_koy(k, parola=PAROLA, eski=""):
    r = k.kaydet("parola", None, {"eski": eski, "yeni": parola, "tekrar": parola})
    assert "kod" in r, r
    return r["kod"]


def _yeniden_ac(k, yol):
    k._db.close()
    return Kopru(Database(":memory:"), kapali=yol)


@pytest.fixture
def sifreli(k, tmp_path, monkeypatch):
    """Parola konmuş köprü, kurtarma kodu ve şifreli dosyanın yolu."""
    monkeypatch.setattr(paths, "backup_dir", lambda: tmp_path / "y")
    kod = _parola_koy(k)
    return k, kod, tmp_path / "t.kasa"


def test_parola_konunca_diskte_sifresiz_veri_kalmaz(sifreli, tmp_path):
    k, _, yol = sifreli
    k._db.add_transaction("2026-12-09", "GIZLIKAYIT", 100)
    k.yedekle()
    dosyalar = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert {p.suffix for p in dosyalar} == {".kasa"} and len(dosyalar) == 2
    for p in dosyalar:
        veri = p.read_bytes()
        assert b"GIZLIKAYIT" not in veri and b"SQLite" not in veri
    k = _yeniden_ac(k, yol)
    assert k.durum()["kilitli"] and k.kilit_ac(PAROLA) == {} and not k.durum()["kilitli"]
    assert "GIZLIKAYIT" in [t["description"] for t in k._db.transactions()] and len(k._db.people()) == 2


def test_parola_girilmeden_hicbir_yontem_calismaz(sifreli):
    k = _yeniden_ac(sifreli[0], sifreli[2])
    for ad in dir(Kopru):
        if not ad.startswith("_") and ad not in kopru.KAPALIYKEN_ACIK:
            assert "parolasını gir" in getattr(k, ad)()["hata"], ad
    assert kopru.KAPALIYKEN_ACIK == ("durum", "kilit_ac", "parola_sifirla")
    assert "yanlış" in k.kilit_ac("yanlış")["hata"] and k.durum()["kilitli"]


def test_yanlis_parola_bekletir(sifreli, monkeypatch):
    k, simdi = _yeniden_ac(sifreli[0], sifreli[2]), [1000.0]
    monkeypatch.setattr("app.kopru.time.monotonic", lambda: simdi[0])
    assert [("yanlış." in k.kilit_ac("x")["hata"]) for _ in range(3)] == [True] * 3
    assert "5 saniye" in k.kilit_ac(PAROLA)["hata"]                       # doğrusu da beklemeyi atlatmaz
    simdi[0] += 5
    assert "yanlış." in k.kilit_ac("x")["hata"] and "10 saniye" in k.kilit_ac("x")["hata"]
    simdi[0] += 10
    assert k.kilit_ac(PAROLA) == {}


def test_sifremi_unuttum(sifreli):
    k, kod, yol = sifreli
    k = _yeniden_ac(k, yol)
    assert "yanlış" in k.parola_sifirla("AAAA-BBBB", "yeni parola 1", "yeni parola 1")["hata"]
    assert "en az" in k.parola_sifirla(kod, "kısa", "kısa")["hata"] and "aynı değil" in k.parola_sifirla(kod, "yeni parola 1", "x")["hata"]
    yeni = k.parola_sifirla(kod.lower().replace("-", " "), "yeni parola 1", "yeni parola 1")["kod"]      # elle yazılmış hali
    assert yeni != kod and len(k._db.transactions()) == 1
    k = _yeniden_ac(k, yol)
    assert "hata" in k.kilit_ac(PAROLA) and "hata" in k.parola_sifirla(kod, PAROLA, PAROLA) and k.kilit_ac("yeni parola 1") == {}


def test_parola_degistirme_ve_kaldirma(sifreli, tmp_path):
    k, _, yol = sifreli
    assert "yanlış" in k.kaydet("parola", None, {"eski": "x", "yeni": "yeni parola 1", "tekrar": "yeni parola 1"})["hata"]
    _parola_koy(k, "yeni parola 1", PAROLA)
    assert "yanlış" in k.kaydet("parola_kaldir", None, {"eski": PAROLA})["hata"] and yol.exists()
    assert "kaldırıldı" in k.kaydet("parola_kaldir", None, {"eski": "yeni parola 1"})["mesaj"]
    assert not yol.exists() and not k.sayfa("ayarlar", 2026, 12)["sifreli"]
    k._db.close()
    d = Database(tmp_path / "t.db")
    assert len(d.transactions()) == 1 and len(d.people()) == 2
    d.close()


def test_parola_konamazsa_sifresiz_veri_durur(k, tmp_path, monkeypatch):
    """Diskteki şifreli dosya açılamıyorsa asıl dosya silinmez."""
    monkeypatch.setattr(kasa, "ac", lambda *a: (_ for _ in ()).throw(ValueError("bozuk")))
    assert "hata" in k.kaydet("parola", None, {"yeni": PAROLA, "tekrar": PAROLA})
    assert (tmp_path / "t.db").exists() and not (tmp_path / "t.kasa").exists() and len(k._db.transactions()) == 1
    k._cekiyor.acquire()
    assert "Mailler çekiliyor" in k.kaydet("parola", None, {"yeni": PAROLA, "tekrar": PAROLA})["hata"]


def test_sifreli_yedekten_geri_yukleme(sifreli, tmp_path):
    k, kod, _ = sifreli
    yedek = k._db.backup(tmp_path / "usb")
    k._db.add_transaction("2026-12-11", "YENI", 100)
    _parola_koy(k, "yeni parola 1", PAROLA)
    k._dosya = lambda *a, **kw: str(yedek)
    assert "geri yüklendi" in k.geri_yukle()["mesaj"] and len(k._db.transactions()) == 1       # eski parolanın yedeği sorulmaz
    bas = Kopru(Database(tmp_path / "baska.db"))                          # başka bilgisayar: yedeğin parolası ya da kodu
    bas._dosya = k._dosya
    assert bas.geri_yukle() == {"form": "yedek_parola"} and bas.form("yedek_parola")["alanlar"]
    assert "yanlış" in bas.kaydet("yedek_parola", None, {"sir": "yeni parola 1"})["hata"] and not bas._db.transactions()
    assert "şifresiz duruyor" in bas.kaydet("yedek_parola", None, {"sir": kod})["mesaj"] and len(bas._db.transactions()) == 1
    bas._db.close()


def test_sifreli_veride_silme_ve_geri_yukleme_diske_yazilir(sifreli, tmp_path):
    k, _, yol = sifreli
    k.sil("islem", [1])
    assert "mesaj" in k.geri_al()
    k = _yeniden_ac(k, yol)
    k.kilit_ac(PAROLA)
    assert len(k._db.transactions()) == 1
    bos = Database(tmp_path / "bos.db")
    yedek = bos.backup(tmp_path / "b")
    bos.close()
    k._db.restore(yedek)
    k = _yeniden_ac(k, yol)
    k.kilit_ac(PAROLA)
    assert not k._db.transactions()


def test_yazilamayan_degisiklik_sonraki_kayitta_yazilir(sifreli, monkeypatch):
    k, _, yol = sifreli
    with monkeypatch.context() as m:
        m.setattr("app.data.db.kasa_.dosya_yaz", lambda *a: (_ for _ in ()).throw(OSError("disk dolu")))
        with pytest.raises(OSError):
            k._db.add_person("Bekleyen")
    k._db.set_setting("x", "1")
    k = _yeniden_ac(k, yol)
    k.kilit_ac(PAROLA)
    assert "Bekleyen" in [p["name"] for p in k._db.people()]


def test_ikinci_pencerenin_yazdigi_ezilmez(sifreli):
    k, _, yol = sifreli
    iki = Kopru(Database(":memory:"), kapali=yol)
    iki.kilit_ac(PAROLA)
    iki._db.add_person("İkinci")
    with pytest.raises(OSError, match="başka bir Finans Studio"):
        k._db.add_person("Birinci")
    k._db.conn.close()
    iki = _yeniden_ac(iki, yol)
    iki.kilit_ac(PAROLA)
    adlar = [p["name"] for p in iki._db.people()]
    assert "İkinci" in adlar and "Birinci" not in adlar
    iki._db.close()


def test_sifresiz_kopyalar_onayla_silinir(k, tmp_path, monkeypatch):
    y, usb = tmp_path / "y", tmp_path / "usb"
    monkeypatch.setattr(paths, "backup_dir", lambda: y)
    k._db.backup(y), k._db.backup(usb)
    (usb / "finans-benim.db").write_bytes(b"x")
    k._db.set_setting("yedek_klasoru", str(usb))
    assert k.sayfa("ayarlar", 2026, 12)["sifresizler"] == []              # parola yokken sayılmaz
    _parola_koy(k)
    assert len(k.sayfa("ayarlar", 2026, 12)["sifresizler"]) == 2 and len(list(y.glob("*.db"))) == 1      # kendiliğinden silinmez
    assert "2 şifresiz" in k.sifresiz_sil()["mesaj"]
    assert [p.suffix for p in y.iterdir()] == [".kasa"] and [p.name for p in usb.iterdir()] == ["finans-benim.db"]


def test_bozuk_kasa_yanlis_paroladan_ayrilir(monkeypatch):
    monkeypatch.setattr(kasa, "_N", 2 ** 16)      # değişirse eski dosyalar açılmaz
    k, kod = kasa.yeni(PAROLA)
    dosya = k.kapat(b"veri")
    assert kasa.ac(dosya, kod, "parola", "kod")[1] == b"veri"
    with pytest.raises(kasa.ParolaYanlis):
        kasa.ac(dosya, kod, "parola")
    for bozuk in (dosya[:-1] + bytes([dosya[-1] ^ 1]), b"baska bir dosya", kasa.BAS + b"{}\n" + b"x" * 40):
        with pytest.raises(ValueError) as e:
            kasa.ac(bozuk, PAROLA, "parola")
        assert e.type is ValueError
