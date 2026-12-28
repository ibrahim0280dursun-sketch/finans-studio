"""Köprü (kopru.py): sayfalar, menü, pencereler, ilk açılış kartı ve hatırlanan görünüm ayarları."""

import json
import subprocess
import sys
from datetime import date
from pathlib import Path

from app import kopru
from app.data.db import Database
from app.kopru import Kopru, SAYFALAR


def test_butun_sayfalar_json_doner(k, tmp_path):
    bos = Database(tmp_path / "bos.db")          # hiç kayıt yokken de her sayfa açılmalı
    for kopru in (k, Kopru(bos)):
        for ad, _ in SAYFALAR:
            v = kopru.sayfa(ad, 2026, 12, {})
            assert "hata" not in v, (ad, v)
            json.dumps(v)        # pywebview yalnızca JSON taşır
    assert Kopru(bos).sayfa("kartlar", 2026, 12, {})["ekstreler"]["s"] == []
    bos.close()
    assert k.sayfa("yok", 2026, 12)["hata"]


def test_ekran_dosyalari_tek_koprude_birlesir(k):
    """ekranlar/: aynı yöntem iki dosyada yazılırsa biri sessizce kaybolur; kilide girmeyen yöntem veritabanını bozar."""
    yontemler = [ad for s in Kopru.__mro__[1:-1] for ad in vars(s) if not ad.startswith("__")]
    assert len(yontemler) == len(set(yontemler)) and not {ad for ad in vars(Kopru) if ad.startswith("_")} & set(yontemler)

    class Kilit:
        def __enter__(self):
            raise kopru.Hata("kilit")

        def __exit__(self, *a):
            pass
    k._kilit = Kilit()
    for ad in {ad for ad in dir(Kopru) if not ad.startswith("_")} - kopru.KILITSIZ:
        assert getattr(k, ad)() == {"hata": "kilit"}, ad


def test_her_sayfa_menude_bir_ekranda(db):
    from app.kopru import EKRANLAR, SAYFALAR
    assert [e[1] for e in EKRANLAR] == ["Bu Ay", "Kayıtlar", "Kişiler", "Borçlar", "Plan", "Varlıklar", "Analiz", "Tema", "Sistem"]
    assert dict(SAYFALAR)["ayarlar"] == "Sistem"          # kimlik değişmedi
    assert dict(SAYFALAR)["kesinti"] == "Rapor"
    assert len(dict(SAYFALAR)) == len(SAYFALAR) and all(e[0] == e[2][0][0] for e in EKRANLAR)


def test_form_kaydet_ve_dogrulama(k):
    bos = {"date": "2026-12-09", "description": "", "amount": "10", "kind": "harcama"}
    assert k.kaydet("islem", None, bos)["hata"] == "Açıklama yaz."
    assert "hata" in k.kaydet("islem", None, {**bos, "description": "x", "amount": "on lira"})
    assert k.kaydet("islem", None, {**bos, "description": "BIM", "amount": "1.234,56"}) == {}
    satirlar = k.sayfa("kayitlar", 2026, 12, {"ara": "bim"})["kayitlar"]["s"]
    assert [(r[1], r[3]) for r in satirlar] == [("BIM", 123456)]
    assert k.form("yok")["hata"]


def test_baslayalim_karti(tmp_path):
    class Gizli:
        sifre = None

        def get(self, adres):
            return self.sifre

    db = Database(tmp_path / "b.db")
    k = Kopru(db, Gizli())
    basla = lambda: k.sayfa("buay", 2026, 12, {})["basla"]      # noqa: E731
    assert basla() == {"gmail": False, "profil": False, "mail": False}
    assert k.kaydet("profil", None, {"ad": "", "gelir": "45.000"})["hata"] == "Adını yaz."
    assert "hata" in k.kaydet("profil", None, {"ad": "Ali", "gelir": "çok"}) and not db.get_setting("kullanici_adi")
    assert k.kaydet("profil", None, {"ad": "Ali Veli", "gelir": "45.000"}) == {}
    db.set_setting("gmail_adres", "a@example.com")
    assert basla() == {"gmail": False, "profil": True, "mail": False}        # adres var ama şifre bu bilgisayarda yok
    Gizli.sifre = "x"
    db.set_setting("son_mail_cekme", "2026-12-08")
    assert basla() is None
    db.set_setting("son_mail_cekme", "")
    assert basla() and k.ayar("basla_gizli", True) is None and basla() is None
    db.close()


def test_ornek_veriyle_gezme_gercege_dokunmaz(k, db):
    once = "\n".join(db.conn.iterdump())
    db.set_setting("tema", "Okyanus")
    k.sil("islem", [1])
    k.geri_al()
    k.sil("islem", [1])                                                  # geri alma kopyası örneğe taşınmamalı
    gercek = "\n".join(db.conn.iterdump())
    assert gercek != once and k.ornek(True) is None and k.ornek(True) is None and k.durum()["ornek"]
    assert "hata" in k.geri_al() and k._db.get_setting("tema") == "Okyanus"
    for ad, _ in SAYFALAR:
        assert "hata" not in k.sayfa(ad, date.today().year, date.today().month, {}), ad
    assert k.sayfa("buay", 2026, 12, {})["basla"] is None
    for ad in kopru.ORNEKTE_KAPALI:
        assert "Örnek veriyle" in getattr(k, ad)()["hata"], ad
    assert "hata" in k.form("gmail") and "hata" in k.kaydet("gmail", None, {"adres": "a@example.com", "sifre": "x"})
    assert k.kaydet("profil", None, {"ad": "Örnek", "gelir": "1"}) == {}
    k.sil("islem", [1, 2])
    assert k.ornek(False) is None and not k.durum()["ornek"] and "hata" in k.geri_al()
    assert "\n".join(db.conn.iterdump()) == gercek


def test_tasinan_panellerin_verisi_yeni_sayfada(k):
    k._db.add_statement("e1", "1234", "kredi", "2026-11-25", "2026-12-05", 1480000, 300000, "1", "m1", None, None)
    borclar, kartlar, takvim = (k.sayfa(s, 2026, 12, {}) for s in ("borclar", "kartlar", "takvim"))
    assert [r[0] for r in borclar["tarihler"]["s"]] == ["TELEFON"] and "ekstreler" not in borclar
    assert [r[0] for r in kartlar["ekstreler"]["s"]] == ["**** 1234"]
    assert "tarihler" not in takvim
    ay = lambda y, m, **sec: k.sayfa("borclar", y, m, sec)["tarihler"]["s"][0][2]
    assert ay(2026, 12) == ay(2026, 12, ay=3) != ay(2027, 2)        # üstteki aya bağlı, tablodaki aya değil


def test_otomatik_excel_ayari_raporda(k):
    assert k.sayfa("kesinti", 2026, 12)["otomatik_excel"] is True and "otomatik_excel" not in k.sayfa("ayarlar", 2026, 12)
    k.ayar("otomatik_excel", False)
    assert k.sayfa("kesinti", 2026, 12)["otomatik_excel"] is False


def test_menu_sutun_ve_panel_boyu_hatirlanir(k):
    k.ayar("menu_dar", True)
    k.panel("buay:Kişiler", 5)
    assert k.durum()["menu_dar"] and k.durum()["paneller"] == {"buay:Kişiler": 80}
    k.panel("buay:Kişiler", None)
    assert k.durum()["paneller"] == {}
    assert k.durum()["sutunlar"] == {}
    k.sutun("buay:islemler", [120, 5, 99999])
    assert k.durum()["sutunlar"] == {"buay:islemler": [120, 40, 2000]}
    k.sutun("buay:islemler", None)
    assert k.durum()["sutunlar"] == {}


def test_tasinan_panelin_olcusu_korunur(k):
    k._db.set_setting("paneller", json.dumps({"takvim:Taksitlerde tarih ve tutarlar": 300, "borclar:liste": 200}))
    k._db.set_setting("sutunlar", json.dumps({"borclar:ekstreler": [90, 80]}))
    assert k.durum()["paneller"] == {"borclar:Taksitlerde tarih ve tutarlar": 300, "borclar:liste": 200}
    assert k.durum()["sutunlar"] == {"kartlar:ekstreler": [90, 80]}
    k.panel("borclar:Taksitlerde tarih ve tutarlar", None)
    assert k.durum()["paneller"] == {"borclar:liste": 200}          # sıfırlanınca eskisi geri gelmez
    for bozuk in ("5", "null", "{"):
        k._db.set_setting("paneller", bozuk)
        assert k.durum()["paneller"] == {}          # bozuk ayar programın açılışını durdurmasın


def test_kapali_panel_hatirlanir(k):
    assert k.durum()["katli"] == [] and k.durum()["ipucu"] == "soru"
    k.katla("borclar:liste", True); k.katla("borclar:liste", True); k.katla("analiz:Net servet", True)
    assert k.durum()["katli"] == ["borclar:liste", "analiz:Net servet"]
    k.panel("borclar:liste", 300)
    k.katla("borclar:liste", False)
    assert k.durum()["katli"] == ["analiz:Net servet"] and k.durum()["paneller"] == {"borclar:liste": 300}
    for bozuk in ("5", "null", "{", '{"a": 1}'):
        k._db.set_setting("katli_paneller", bozuk)
        assert k.durum()["katli"] == []


def test_aciklama_bicimi(k):
    k.ayar("ipucu", "gizli")
    assert k.durum()["ipucu"] == "gizli"
    assert "hata" in k.ayar("ipucu", "bozuk") and k.durum()["ipucu"] == "gizli"
    k._db.set_setting("ipucu", "eski")
    assert k.durum()["ipucu"] == "soru"


def test_acilista_excel_kutuphanesi_yuklenmez():
    kod = "import sys, app.main; sys.exit('openpyxl' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", kod], cwd=Path(__file__).parents[1]).returncode == 0
