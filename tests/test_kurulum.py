"""Kurulum, kısayol, güncelleme, kaldırma, Windows kaydı ve sürüm numarası."""

import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import kaldirma
import kurulum
from app import VERSION, updater, windows_kaydi
from app.data.db import Database


def test_kurulum_python_surumu(monkeypatch):
    bat = (updater.APP_DIR / "Kurulum.bat").read_text(encoding="ascii")
    assert f'set "PYMINOR={kurulum.EN_YENI[1]}"' in bat
    for surum, uygun in (((3, 10), False), ((3, 11), True), (kurulum.EN_YENI, True), ((3, kurulum.EN_YENI[1] + 1), False)):
        monkeypatch.setattr(kurulum.sys, "version_info", surum)
        assert (kurulum.python_sorunu() == "") is uygun, surum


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


def test_sifreli_veri_kilitli_acilir(monkeypatch, tmp_path):
    """finans.kasa varsa pencere kilitli açılır, yanına boş bir finans.db yazılmaz; kapanırken açılmış veri kapanır."""
    from app import main as ana
    from app.data import kasa
    k, _ = kasa.yeni("doğru at pil 7")
    db = Database(tmp_path / "a.kasa", k)
    db.add_person("Deniz")
    db.close()
    verilen = {}

    def basla(**kw):
        api = verilen["js_api"]
        assert api.durum()["kilitli"] and api.kilit_ac("doğru at pil 7") == {}
        assert [p["name"] for p in api._db.people()] == ["Deniz"]
    sahte = SimpleNamespace(create_window=lambda *a, **kw: verilen.update(kw), start=basla)
    monkeypatch.setitem(sys.modules, "webview", sahte)
    monkeypatch.setattr(ana, "db_path", lambda: tmp_path / "a.db")
    monkeypatch.setattr(ana.windows_kaydi, "tazele", lambda klasor: None)
    ana.main()
    assert not (tmp_path / "a.db").exists()
    with pytest.raises(sqlite3.ProgrammingError):
        verilen["js_api"]._db.people()


def test_surum_yukseltme():
    from tools.surum_yukselt import next_version
    assert next_version("0.2.0", ["v0.1.1", "v0.2.0"]) == "0.2.1"      # birleştirmede yama artar
    assert next_version("0.2.0", ["v0.2.9", "v0.2.10"]) == "0.2.11"    # sayısal karşılaştırma
    assert next_version("0.3.0", ["v0.2.5", "eski"]) == "0.3.0"        # elle yükseltilen sürüm korunur


def test_imza():
    """Gerçek anahtarın "deneme" için attığı imza: programdaki açık anahtar onun eşi."""
    imza = "jPxNSAGjADGds7lEK133FDPnzojOEsWO/zuJcw0iVhUNAsqUc+Xs692BZnpnYkMzasIJp9DHz1ZF2NcpcYR2EJi15SS6HN2Fv5TPrPh/yvdxvPBIUcqCJMbr9giVo45O/rz/Mk+/pPZ6tIpt3ik5ie3z8wk2ScSMMCSD+syVQPO35+f+DceEGMfQZB1tUIgCFwDPfep6MuhThcUlU+sTEhlLL3bp6FxZ2Y/TrqD9/n51XOvFB6A4PyrkOP3tDaXXVhsTtkbLAce7H9rJDp4WqyGgcLAtu9Yy7airakntOez8DpopHpamsqsS7BVBzBTAyyWJ3e/5wsJpAs+ACrQ5tx+dlJhdUmrSHFHOWsFVf1djMw/Pr7RfUs5wyQ0dkKFOYAvcb+zfKwFR2PqA6s4ng4b7NGrAdIHAei8Lrk78ZwT7bUpkyVbp3T42OpzMVqOX4gG+EkFDYt129app7AzlinCd/iypXMs5rzaWuaRv7W1U1fcjnYaqaP/HF2QMnoJ4"  # noqa: E501
    assert updater.imza_dogru(b"deneme", imza)
    assert not any(updater.imza_dogru(*x) for x in ((b"Deneme", imza), (b"deneme", ""), (b"deneme", "A" + imza[1:])))


def test_imzasiz_ya_da_baska_surumun_listesi_kurulmaz(tmp_path, monkeypatch):
    _depo(monkeypatch, {"run.py": b"yeni", "app/__init__.py": b"x"})
    with pytest.raises(RuntimeError, match="başka bir sürüme"):
        updater.install("a/b", "v9.9.10", tmp_path)
    monkeypatch.undo()
    monkeypatch.setattr(updater, "_get", lambda url, timeout=15: b"sahte")
    with pytest.raises(RuntimeError, match="doğrulanamadı"):
        updater.install("a/b", "v9.9.9", tmp_path)
    assert not list(tmp_path.iterdir())


def test_surum_listesi_programin_dosyalarini_tasir():
    from tools.surum_listesi import liste
    bas, *satirlar = liste("v1.2.3").decode().splitlines()
    yollar = {s.split("  ", 1)[1] for s in satirlar}
    assert bas == "finans-studio v1.2.3" and {"run.py", "app/__init__.py"} <= yollar and not any(y.startswith("tests/") for y in yollar)


# ---------------------------------------------------------------- güncelleme
def _depo(monkeypatch, dosyalar, bozuk=()):
    """Sahte GitHub: dosyalar = {yol: içerik}. İndirilen yolları döndürür."""
    indirilen = []
    liste = "finans-studio v9.9.9\n" + "".join(f"{hashlib.sha256(d).hexdigest()}  {p}\n" for p, d in dosyalar.items())

    def get(url, timeout=15):
        if "/releases/download/" in url:
            return b"" if url.endswith(".imza") else liste.encode()
        yol = url.split("/v9.9.9/", 1)[1]
        indirilen.append(yol)
        return b"bozuk" if yol in bozuk else dosyalar[yol]
    monkeypatch.setattr(updater, "_get", get)
    monkeypatch.setattr(updater, "imza_dogru", lambda veri, imza: veri == liste.encode())
    return indirilen


def test_surum_denetimi_api_kullanmaz(monkeypatch):
    """api.github.com saatte 60 istekten sonra 403 döner: sürüm yönlendirmeden, notlar Atom akışından okunur."""
    kok, istenen = "https://github.com/a/b/releases", []
    akis = """<feed xmlns="http://www.w3.org/2005/Atom">
      <entry><id>tag:github.com,2008:Repository/1/v9.9.10</id><content type="html">&lt;p&gt;başka sürüm&lt;/p&gt;</content></entry>
      <entry><id>tag:github.com,2008:Repository/1/v9.9.1</id>
        <content type="html">&lt;ul&gt;&lt;li&gt;Hex &amp;amp; renk&lt;/li&gt;&lt;li&gt;İkinci&lt;/li&gt;&lt;/ul&gt;</content></entry></feed>"""
    sayfalar = {kok + "/latest": (kok + "/tag/v9.9.1", b""), kok + ".atom": (kok + ".atom", akis.encode())}

    def urlopen(req, timeout):
        istenen.append(req.full_url)
        adres, veri = sayfalar[req.full_url]        # akış yoksa KeyError: not okunamadı
        yanit = io.BytesIO(veri)
        yanit.url = adres
        return yanit
    monkeypatch.setattr(updater.urllib.request, "urlopen", urlopen)
    assert updater.check_latest("a/b") == ("v9.9.1", "Hex & renk\n İkinci")
    assert istenen == [kok + "/latest", kok + ".atom"]
    sayfalar[kok + ".atom"] = (kok + ".atom", b"bozuk")
    assert updater.check_latest("a/b") == ("v9.9.1", "")        # notlar okunamasa da güncelleme sunulur
    del sayfalar[kok + ".atom"]
    assert updater.check_latest("a/b") == ("v9.9.1", "")
    sayfalar[kok + "/latest"] = (kok, b"")                      # hiç sürüm yok: liste sayfasına yönlenir
    assert updater.check_latest("a/b") is None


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


def test_yarim_kalan_guncelleme_onceki_surume_doner(tmp_path, monkeypatch):
    eski = {"run.py": b"eski", "app/__init__.py": b"e", "app/silinen.py": b"s", "requirements.txt": b"a==1"}
    for p, d in eski.items():
        (tmp_path / p).parent.mkdir(exist_ok=True)
        (tmp_path / p).write_bytes(d)
    _depo(monkeypatch, {"run.py": b"yeni", "app/__init__.py": b"y", "requirements.txt": b"a==2"})

    def pip_dustu(*a, **k):
        assert (tmp_path / "run.py").read_bytes() == b"yeni"        # hata, dosyalar değiştikten sonra
        raise subprocess.CalledProcessError(1, "pip")
    monkeypatch.setattr(updater.subprocess, "run", pip_dustu)
    with pytest.raises(subprocess.CalledProcessError):
        updater.install("a/b", "v9.9.9", tmp_path)
    assert {p: (tmp_path / p).read_bytes() for p in eski} == eski and not (tmp_path / "yedek").exists()
    monkeypatch.setattr(updater.subprocess, "run", lambda *a, **k: None)
    updater.install("a/b", "v9.9.9", tmp_path)
    assert (tmp_path / "yedek" / "run.py").read_bytes() == b"eski"      # yeni sürüm açılana kadar durur
    updater.yedegi_sil(tmp_path)
    assert not (tmp_path / "yedek").exists()


def test_acilamayan_surum_yedekten_doner(tmp_path):
    (tmp_path / "run.py").write_bytes((updater.APP_DIR / "run.py").read_bytes())
    for kok, kod in (("app", "import olmayan_modul"),
                     ("yedek/app", "def main():\n    open('acildi.txt', 'w').close()\n")):
        (tmp_path / kok).mkdir(parents=True)
        (tmp_path / kok / "main.py").write_text(kod)
    r = subprocess.run([sys.executable, "run.py"], cwd=tmp_path, timeout=60)
    son = time.monotonic() + 30
    while not (tmp_path / "acildi.txt").exists() and time.monotonic() < son:
        time.sleep(0.1)
    assert r.returncode == 1 and (tmp_path / "acildi.txt").exists() and not (tmp_path / "yedek").exists()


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
    db.add_person("Deniz")
    db.close()
    for ad, deger in (("APP_DIR", kok), ("VENV", kok / ".venv"), ("RECORD", kok / "kurulum_kaydi.json"),
                      ("DATA_DIR", veri), ("DOCS_DIR", tmp_path / "belgeler")):
        monkeypatch.setattr(kaldirma, ad, str(deger))
    monkeypatch.setattr(kaldirma.tempfile, "gettempdir", lambda: str(tmp_path))
    return kok


def test_gelistirme_klasorunde_yalnizca_venv_silinir(kurulu):
    (kurulu / ".git").mkdir()
    assert kaldirma.program_files() == ([str(kurulu / ".venv")], None, [])


def _temizle():
    yollar, klasor, _ = kaldirma.program_files()
    subprocess.run(["cmd", "/c", kaldirma.cleanup_script([], yollar, klasor)], timeout=60, stdin=subprocess.DEVNULL)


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
    assert [p["name"] for p in db.people()] == ["Deniz"]
    db.close()


def test_parolali_verinin_son_yedegi_sifreli_kopyalanir(kurulu, monkeypatch):
    monkeypatch.setattr(kaldirma, "AUTO", True)
    monkeypatch.setattr(kaldirma, "DELETE_DATA", True)
    veri = Path(kaldirma.DATA_DIR)
    (veri / "finans.db").unlink()
    (veri / "finans.kasa").write_bytes(b"sifreli")
    kaldirma.remove_data({})
    yedek, = Path(kaldirma.DOCS_DIR).iterdir()
    assert yedek.suffix == ".kasa" and yedek.read_bytes() == b"sifreli" and not veri.exists()


def test_yedek_alinamazsa_veriler_silinmez(kurulu, monkeypatch):
    monkeypatch.setattr(kaldirma, "AUTO", True)
    monkeypatch.setattr(kaldirma, "DELETE_DATA", True)
    monkeypatch.setattr(kaldirma, "last_backup", lambda: (_ for _ in ()).throw(OSError("disk dolu")))
    kaldirma.remove_data({})
    assert os.path.isfile(os.path.join(kaldirma.DATA_DIR, "finans.db"))


def test_kayit_ve_kaldirma_ayni_anahtari_kullanir():
    assert windows_kaydi.ANAHTAR == kaldirma.UNINSTALL_KEY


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
