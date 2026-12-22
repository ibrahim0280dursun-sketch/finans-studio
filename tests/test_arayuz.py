"""HTML arayüzün Python tarafı (köprü), zip'siz güncelleme ve kaldırma koruması."""

import threading
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import kaldirma
import kurulum
from app import VERSION, updater, windows_kaydi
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


@pytest.fixture
def kayit_defteri(monkeypatch):
    """Gerçek kayıt defterinde, uygulamalar listesinin dışında geçici bir anahtar."""
    winreg = pytest.importorskip("winreg")
    anahtar = rf"Software\FinansStudioTest{os.getpid()}"
    monkeypatch.setattr(windows_kaydi, "ANAHTAR", anahtar)
    monkeypatch.setattr(kaldirma, "UNINSTALL_KEY", anahtar)

    def oku():
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, anahtar) as k:
                return {ad: deger for ad, deger, _ in (winreg.EnumValue(k, i) for i in range(winreg.QueryInfoKey(k)[1]))}
        except FileNotFoundError:
            return None
    yield oku
    if oku() is not None:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, anahtar)


def test_kayit_ve_kaldirma_ayni_anahtari_kullanir():
    assert windows_kaydi.ANAHTAR == kaldirma.UNINSTALL_KEY


def test_uygulama_listesindeki_kaldir_komutu_calisir(kurulu, kayit_defteri):
    (kurulu / "Kaldir.bat").write_bytes(b'@echo off\r\n>"%~dp0calisti.txt" echo [%*]\r\n')
    windows_kaydi.yaz(kurulu)
    kayit = kayit_defteri()
    assert (kayit["DisplayName"], kayit["DisplayVersion"]) == ("Finans Studio", VERSION)
    for ad, beklenen in (("UninstallString", "[]"), ("QuietUninstallString", "[--evet]")):
        subprocess.run(kayit[ad], timeout=60, stdin=subprocess.DEVNULL)
        assert (kurulu / "calisti.txt").read_text().strip() == beklenen


def test_acilista_kayit_yalnizca_kurulu_programda_yenilenir(kurulu, kayit_defteri, monkeypatch, tmp_path):
    windows_kaydi.tazele(kurulu)
    assert kayit_defteri() is None                       # kısayolu yok: kurulmamış, kaynak klasörü
    (kurulu / "Finans Studio.lnk").write_text("x")
    windows_kaydi.tazele(kurulu)
    monkeypatch.setattr(windows_kaydi, "VERSION", "99.0.0")
    windows_kaydi.tazele(kurulu)
    assert kayit_defteri()["DisplayVersion"] == "99.0.0"     # güncellemeden sonra sürüm eski kalmaz
    ikinci = tmp_path / "ikinci"
    ikinci.mkdir()
    (ikinci / "Finans Studio.lnk").write_text("x")
    windows_kaydi.tazele(ikinci)
    assert kayit_defteri()["InstallLocation"] == str(kurulu)     # duran başka kurulumun kaydı ezilmez


def test_kaldirma_yalnizca_kendi_kaydini_siler(kurulu, kayit_defteri, monkeypatch, tmp_path):
    monkeypatch.setattr(kaldirma, "AUTO", True)
    windows_kaydi.yaz(tmp_path)                          # başka klasördeki kurulum
    kaldirma.final_cleanup({})
    assert kayit_defteri() is not None
    windows_kaydi.yaz(kurulu)
    monkeypatch.setattr(kaldirma, "ask", lambda *a, **k: False)
    kaldirma.final_cleanup({})
    assert kayit_defteri() is not None                   # program dosyaları bırakıldı: listede kalsın
    monkeypatch.setattr(kaldirma, "ask", lambda *a, **k: True)
    kaldirma.final_cleanup({})
    assert kayit_defteri() is None


# ---------------------------------------------------------------- kurulum
@pytest.mark.parametrize("surum, kurar, sonuc, winget", [
    (["120.0.1"], True, True, 0),             # zaten var
    (["", "120.0.1"], True, True, 1),         # yoktu, winget kurdu
    (["", ""], True, False, 1),               # winget kuramadı
    (["", ""], False, False, 1),              # winget yok
])
def test_webview2_yoksa_kurulur(monkeypatch, capsys, surum, kurar, sonuc, winget):
    cagrilar = []

    def run(cmd, **kw):
        cagrilar.append(cmd)
        if not kurar:
            raise FileNotFoundError("winget")
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(kurulum, "webview2_surumu", lambda: surum.pop(0))
    monkeypatch.setattr(kurulum.subprocess, "run", run)
    assert kurulum.install_webview2() is sonuc
    assert len(cagrilar) == winget
    assert (kurulum.WEBVIEW2_ADRES in capsys.readouterr().out) is not sonuc     # olmadıysa elle kurma adresi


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


def test_masaustu_kisayolu(k, monkeypatch):
    cagri = []
    monkeypatch.setattr(kurulum, "calistirici", lambda: r"C:\x\Finans Studio.exe")
    monkeypatch.setattr(kurulum, "make_shortcut", lambda *a, **b: cagri.append((a, b)) or True)
    assert k.masaustu_kisayolu() == {"mesaj": "Masaüstüne 'Finans Studio' kısayolu oluşturuldu."}
    assert cagri == [(("Finans Studio.lnk", r"C:\x\Finans Studio.exe"), {"special": "Desktop"})]


def test_kisayol_olmazsa_hata_soylenir(k, monkeypatch):
    cagri = []
    monkeypatch.setattr(kurulum, "make_shortcut", lambda *a, **b: cagri.append(a) and False)
    monkeypatch.setattr(kurulum, "calistirici", lambda: "")
    assert "çalıştırıcısı bulunamadı" in k.masaustu_kisayolu()["hata"] and not cagri
    monkeypatch.setattr(kurulum, "calistirici", lambda: "x.exe")
    assert "oluşturulamadı" in k.masaustu_kisayolu()["hata"] and cagri


def test_calistirici_sirasi(tmp_path, monkeypatch):
    monkeypatch.setattr(kurulum, "RUNTIME", str(tmp_path))
    monkeypatch.setattr(kurulum, "PYW", str(tmp_path / "pythonw.exe"))
    exe, pyw = tmp_path / "Finans Studio.exe", tmp_path / "pythonw.exe"
    exe.touch()
    pyw.touch()
    assert kurulum.calistirici() == str(exe)
    exe.unlink()
    assert kurulum.calistirici() == str(pyw)
    pyw.unlink()
    assert kurulum.calistirici() == ""


@pytest.mark.skipif(os.name != "nt", reason="Windows kısayolu")
def test_kisayol_dosyasi_uzerine_yazilir(tmp_path, monkeypatch):
    tazelendi = []
    monkeypatch.setattr(kurulum, "simgeleri_tazele", lambda: tazelendi.append(1))
    lnk = tmp_path / "deneme.lnk"
    for ad in ("eski.exe", "yeni.exe"):
        (tmp_path / ad).touch()
        assert kurulum.make_shortcut(str(lnk), str(tmp_path / ad))
    oku = f"$k=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');$k.TargetPath;$k.Arguments;$k.IconLocation"
    cikti = subprocess.run(["powershell", "-NoProfile", "-Command", oku], capture_output=True, text=True, timeout=60).stdout
    assert "yeni.exe" in cikti and "eski.exe" not in cikti and "run.py" in cikti and "simge.ico" in cikti
    assert len(tazelendi) == 2       # yoksa Windows kısayolu sakladığı eski logoyla çizer


def test_tasinan_panellerin_verisi_yeni_sayfada(k):
    k._db.add_statement("e1", "1234", "kredi", "2026-11-25", "2026-12-05", 1480000, 300000, "1", "m1", None, None)
    borclar, kartlar, takvim = (k.sayfa(s, 2026, 12, {}) for s in ("borclar", "kartlar", "takvim"))
    assert [r[0] for r in borclar["tarihler"]["s"]] == ["TELEFON"] and "ekstreler" not in borclar
    assert [r[0] for r in kartlar["ekstreler"]["s"]] == ["**** 1234"]
    assert "tarihler" not in takvim
    ay = lambda y, m, **sec: k.sayfa("borclar", y, m, sec)["tarihler"]["s"][0][2]
    assert ay(2026, 12) == ay(2026, 12, ay=3) != ay(2027, 2)        # üstteki aya bağlı, tablodaki aya değil


def test_kart_yokken_ekstre_gecmisi(tmp_path):
    db = Database(tmp_path / "bos.db")
    assert Kopru(db).sayfa("kartlar", 2026, 12, {})["ekstreler"]["s"] == []
    db.close()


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


def test_excel_yalnizca_raporda(k):
    assert k.sayfa("kesinti", 2026, 12)["otomatik_excel"] is True and "otomatik_excel" not in k.sayfa("ayarlar", 2026, 12)
    k.ayar("otomatik_excel", False)
    assert k.sayfa("kesinti", 2026, 12)["otomatik_excel"] is False
    arayuz = Path(kurulum.APP_DIR, "app", "arayuz")
    assert 'id="excel"' not in (arayuz / "index.html").read_text(encoding="utf-8")
    assert '$("excel")' not in (arayuz / "kopru.js").read_text(encoding="utf-8")
    assert (arayuz / "sayfalar.js").read_text(encoding="utf-8").count('yap("excel"') == 1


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


def test_pencere_simgesi_dosyadan_gelir(monkeypatch, tmp_path):
    """Simge verilmezse pywebview onu kurulumdan kalan exe'den alır: logo değişince eskisi görünür."""
    from app import main as ana
    verilen = {}
    sahte = SimpleNamespace(create_window=lambda *a, **kw: None, start=lambda **kw: verilen.update(kw))
    monkeypatch.setitem(sys.modules, "webview", sahte)
    monkeypatch.setattr(ana, "db_path", lambda: tmp_path / "a.db")
    monkeypatch.setattr(ana.windows_kaydi, "tazele", lambda klasor: None)
    ana.main()
    assert Path(verilen["icon"]).name == "simge.ico" and Path(verilen["icon"]).is_file()
