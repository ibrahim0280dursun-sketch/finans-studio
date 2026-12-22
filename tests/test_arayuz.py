"""HTML arayüzün Python tarafı (köprü), zip'siz güncelleme ve kaldırma koruması."""

import hashlib
import json
import os
import subprocess
import sys

import pytest

import kaldirma
import kurulum
from app import updater
from app.data import calc
from app.data.db import PAY_ISLEM, Database
from app.kopru import SAYFALAR, Kopru


@pytest.fixture
def k(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_TEMALARI", str(tmp_path / "temalar"))
    db = Database(tmp_path / "t.db")
    db.add_person("Beyto")
    db.add_person("Miraç")
    db.upsert_card("1234")
    db.add_transaction("2026-12-08", "MIGROS", 125050, card="1234")
    db.add_plan("TELEFON", 5400000, 9, "2026-12-08", card="1234")
    db.add_loan("İhtiyaç", 1750000, 24, "2026-12-08", 30000000)
    yield Kopru(db)
    db.close()


def test_butun_sayfalar_json_doner(k):
    for ad, _ in SAYFALAR:
        v = k.sayfa(ad, 2026, 12, {})
        assert "hata" not in v, (ad, v)
        json.dumps(v)        # pywebview yalnızca JSON taşır
    assert k.sayfa("yok", 2026, 12)["hata"]


def test_form_kaydet_ve_dogrulama(k):
    bos = {"date": "2026-12-09", "description": "", "amount": "10", "kind": "harcama"}
    assert k.kaydet("islem", None, bos)["hata"] == "Açıklama yaz."
    assert "hata" in k.kaydet("islem", None, {**bos, "description": "x", "amount": "on lira"})
    assert k.kaydet("islem", None, {**bos, "description": "BIM", "amount": "1.234,56"}) == {}
    satirlar = k.sayfa("kayitlar", 2026, 12, {"ara": "bim"})["kayitlar"]["s"]
    assert [(r[1], r[3]) for r in satirlar] == [("BIM", 123456)]
    assert k.form("yok")["hata"]


def test_kisilere_bolme_tutari_asamaz(k):
    f = k.form("bol", 1, {"hedef": PAY_ISLEM})
    assert f["toplam"] == 125050 and [a["etiket"] for a in f["alanlar"]] == ["Beyto", "Miraç"]
    assert "hata" in k.kaydet("bol", 1, {"1": "1.000", "2": "500"}, {"hedef": PAY_ISLEM})
    assert k.kaydet("bol", 1, {"1": "400", "2": ""}, {"hedef": PAY_ISLEM}) == {}
    kimin = k.sayfa("kartlar", 2026, 12, {})["islemler"]["s"][0][4]
    assert kimin == "Beyto 400 ₺ · Ben 850,50 ₺"
    k.ata(PAY_ISLEM, [1], None)        # bana al: bölme silinir
    assert k.sayfa("kartlar", 2026, 12, {})["islemler"]["s"][0][4] == "Ben"


def test_silme_ve_borc_kimligi(k):
    assert len(k.sayfa("borclar", 2026, 12, {})["borclar"]["s"]) == 2
    k.sil("borc", ["taksit:1", None])
    assert [r[0] for r in k.sayfa("borclar", 2026, 12, {})["borclar"]["s"]] == ["Kredi"]


def test_tema_css_degiskenleri(k):
    assert k.tema_uygula("Aydınlık")["tema"]["--zemin"] == "#eceef4"
    assert "hata" in k.ayar("olmayan_ayar", 1)
    assert k.ayar("aylik_gelir", "45.000") is None and k.sayfa("ayarlar", 2026, 12)["gelir"] == "45.000,00"


# ---------------------------------------------------------------- güncelleme
def _depo(monkeypatch, dosyalar, bozuk=()):
    """Sahte GitHub: dosyalar = {yol: içerik}. İndirilen yolları döndürür."""
    indirilen = []
    agac = {"tree": [{"path": p, "type": "blob", "sha": updater.blob_sha(d)} for p, d in dosyalar.items()]}

    def get(url, timeout=15):
        if "/git/trees/" in url:
            return json.dumps(agac).encode()
        yol = url.split("/v9.9.9/", 1)[1]
        indirilen.append(yol)
        return b"bozuk" if yol in bozuk else dosyalar[yol]
    monkeypatch.setattr(updater, "_get", get)
    return indirilen


def test_blob_ozeti_git_ile_ayni():
    assert updater.blob_sha(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"      # git hash-object
    assert updater.blob_sha(b"") == hashlib.sha1(b"blob 0\0").hexdigest()


def test_yalnizca_degisen_dosyalar_iner(tmp_path, monkeypatch):
    yeni = {"run.py": b"yeni", "app/__init__.py": b"ayni", "app/arayuz/stil.css": b"css",
            "requirements.txt": b"pywebview\n", "tests/test_x.py": b"inmez", ".github/x.yml": b"inmez"}
    (tmp_path / "app" / "ui").mkdir(parents=True)
    (tmp_path / "app" / "__init__.py").write_bytes(b"ayni")
    (tmp_path / "app" / "ui" / "eski.py").write_bytes(b"artik yok")
    (tmp_path / "run.py").write_bytes(b"eski")
    (tmp_path / "requirements.txt").write_bytes(b"pywebview\r\n")       # satır sonu farkı: pip çalışmaz
    (tmp_path / "kurulum_kaydi.json").write_bytes(b"{}")
    indirilen = _depo(monkeypatch, yeni)
    assert updater.install("a/b", "v9.9.9", tmp_path) == 3
    assert sorted(indirilen) == ["app/arayuz/stil.css", "requirements.txt", "run.py"]
    assert (tmp_path / "run.py").read_bytes() == b"yeni"
    assert (tmp_path / "app" / "arayuz" / "stil.css").read_bytes() == b"css"
    assert not (tmp_path / "app" / "ui" / "eski.py").exists()       # yeni sürümde olmayan program dosyası silinir
    assert (tmp_path / "kurulum_kaydi.json").exists() and not (tmp_path / "tests").exists()


def test_bozuk_inen_dosya_hicbir_seyi_degistirmez(tmp_path, monkeypatch):
    (tmp_path / "app").mkdir()
    (tmp_path / "run.py").write_bytes(b"eski")
    _depo(monkeypatch, {"run.py": b"yeni", "app/__init__.py": b"x", "app/kopru.py": b"y"}, bozuk={"app/kopru.py"})
    with pytest.raises(RuntimeError, match="bozuk"):
        updater.install("a/b", "v9.9.9", tmp_path)
    assert (tmp_path / "run.py").read_bytes() == b"eski" and not (tmp_path / "app" / "__init__.py").exists()


# ---------------------------------------------------------------- kaldırma
@pytest.fixture
def kurulu(tmp_path, monkeypatch):
    """Geçici kurulum: program klasörü (adında boşluk, Türkçe harf ve % var), veriler ve Belgeler ayrı yerde."""
    kok = tmp_path / "Program ğ %50"
    for ad in ("app", ".venv", "tests", "docs"):
        (kok / ad).mkdir(parents=True)
        (kok / ad / "x.txt").write_text("x")
    for ad in ("run.py", "Kaldir.bat", "README.md"):
        (kok / ad).write_text("x")
    veri = tmp_path / "veri"
    veri.mkdir()
    db = Database(veri / "finans.db")
    db.add_person("Beyto")
    db.close()
    for ad, deger in (("APP_DIR", kok), ("VENV", kok / ".venv"), ("RECORD", kok / "kurulum_kaydi.json"),
                      ("DATA_DIR", veri), ("DOCS_DIR", tmp_path / "belgeler")):
        monkeypatch.setattr(kaldirma, ad, str(deger))
    monkeypatch.setattr(kaldirma.tempfile, "gettempdir", lambda: str(tmp_path))
    return kok


def _temizle():
    yollar, klasor, _ = kaldirma.program_files()
    subprocess.run(["cmd", "/c", kaldirma.cleanup_script([], yollar, klasor)], timeout=60, stdin=subprocess.DEVNULL)


def test_gelistirme_klasorunde_yalnizca_venv_silinir(kurulu):
    (kurulu / ".git").mkdir()
    assert kaldirma.program_files() == ([str(kurulu / ".venv")], None, [])


@pytest.mark.skipif(sys.platform != "win32", reason="cmd betiği")
def test_kaldirma_kullanicinin_dosyalarina_dokunmaz(kurulu):
    (kurulu / "tatil.jpg").write_text("benim")
    assert kaldirma.program_files()[1:] == (None, ["tatil.jpg"])
    _temizle()
    assert sorted(p.name for p in kurulu.iterdir()) == ["README.md", "docs", "tatil.jpg", "tests"]


@pytest.mark.skipif(sys.platform != "win32", reason="cmd betiği")
def test_kaldirma_temiz_klasoru_tamamen_siler(kurulu):
    _temizle()
    assert not kurulu.exists()


def test_depodaki_kok_dosyalar_kaldirma_listesinde():
    kok = updater.APP_DIR
    adlar = {p.split("/")[0].lower() for p in subprocess.run(["git", "ls-files"], cwd=kok, capture_output=True,
                                                             text=True, check=True).stdout.splitlines()}
    assert adlar and adlar <= kaldirma.OURS | kaldirma.MAYBE_OURS


def test_sessiz_kaldirma_verilere_dokunmaz(kurulu, monkeypatch):
    monkeypatch.setattr(kaldirma, "AUTO", True)
    kaldirma.remove_data({})
    assert os.path.isfile(os.path.join(kaldirma.DATA_DIR, "finans.db"))
    monkeypatch.setattr(kaldirma, "DELETE_DATA", True)
    kaldirma.remove_data({})
    assert not os.path.exists(kaldirma.DATA_DIR)
    yedek, = os.listdir(kaldirma.DOCS_DIR)                     # silmeden önce son yedek alındı
    db = Database(os.path.join(kaldirma.DOCS_DIR, yedek))
    assert [p["name"] for p in db.people()] == ["Beyto"]
    db.close()


def test_yedek_alinamazsa_veriler_silinmez(kurulu, monkeypatch):
    monkeypatch.setattr(kaldirma, "AUTO", True)
    monkeypatch.setattr(kaldirma, "DELETE_DATA", True)
    monkeypatch.setattr(kaldirma, "last_backup", lambda: (_ for _ in ()).throw(OSError("disk dolu")))
    kaldirma.remove_data({})
    assert os.path.isfile(os.path.join(kaldirma.DATA_DIR, "finans.db"))


# ---------------------------------------------------------------- kurulum
def test_kurulum_python_surumu(monkeypatch):
    bat = (updater.APP_DIR / "Kurulum.bat").read_text(encoding="ascii")
    assert f'set "PYMINOR={kurulum.EN_YENI[1]}"' in bat
    for surum, uygun in (((3, 10), False), ((3, 11), True), (kurulum.EN_YENI, True), ((3, kurulum.EN_YENI[1] + 1), False)):
        monkeypatch.setattr(kurulum.sys, "version_info", surum)
        assert (kurulum.python_sorunu() == "") is uygun, surum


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


def test_sutun_genisligi_hatirlanir(k):
    assert k.durum()["sutunlar"] == {}
    k.sutun("buay:islemler", [120, 5, 99999])
    assert k.durum()["sutunlar"] == {"buay:islemler": [120, 40, 2000]}
    k.sutun("buay:islemler", None)
    assert k.durum()["sutunlar"] == {}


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
