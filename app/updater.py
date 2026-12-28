"""Kendini güncelleme, zip'siz: GitHub Releases'taki en yeni sürüme bakar; daha yeniyse o sürümün dosya
listesini (dosyalar.txt) okur, yalnızca yerelde farklı olan dosyaları doğrudan depodan indirir ve üstüne yazar.

Liste imzalıdır (tools/surum_listesi.py ve release.yml): bizim imzalamadığımız sürüm kurulmaz. Her dosya indirildikten
sonra listedeki özetle doğrulanır; hepsi inmeden hiçbir şey değiştirilmez.
Kullanıcı verisi program klasöründe değil (bkz. paths.py), .venv ve .git de listede yok: dokunulmaz.
Kurmadan önce veritabanı yedeği alınır (kopru.guncelle), o anki program dosyaları da yedek/ klasörüne konur: kurulum
yarım kalırsa install, yeni sürüm açılamazsa run.py onları geri koyar. Yeni sürüm açılınca yedek silinir (main.py).
"""

import base64
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from xml.etree import ElementTree

from app.parsers.garanti import html_to_text

DEFAULT_REPO = "ibrahim0280dursun-sketch/finans-studio"
APP_DIR = Path(__file__).resolve().parents[1]     # run.py'nin durduğu klasör
# Güncellenen yollar: klasörler "/" ile biter. Bunların dışındaki depo dosyaları (testler, belgeler) inmez.
SYNC = ("app/", "run.py", "requirements.txt", "Kurulum.bat", "Kaldir.bat", "kurulum.py", "kaldirma.py", "README.md",
        "LICENSE")
# Sürümleri imzalayan anahtarın herkese açık yarısı. Gizli yarısı GitHub Secrets'ta (GUNCELLEME_ANAHTARI): kaybolursa
# kurulu programlar yeni sürümü kendiliğinden kuramaz.
ACIK_ANAHTAR = "B181BF8126B4827CE9B57E1C1B3D24E618E4F08D00DFAB91F14BB821A715034E4D8415C9A7FAE2198B5ED5DF7AD823B8C7A94DEE3A09B94E7CB0D1B9FF8A5EF3849334FA6D1C8E98B4D8485AB032A83062C0667BA24B159CBAC3BBC31813ADFFDC80A5CCA585AB3664C245C1EE3CEDDCCF0B6D96ED3EB45A4BAAA811FE6E0B9E0A753F98AC25F3ACF68CF7701C9ADEC7B6DE2E754D28DBCEEA6A2AD8FF4BE0B1459C4FAAE2F96A888E404173011A186B7E328F014AA49F90D4C0C32CDF77AF5DEBA7124DD544F6F62F637BC193CC4D5BF1DDC1C5BA04717D28E4F4CE889DDB879483811CD089F10B1E0059305B8EAB21D83736153E851BE2D1F11A889B912B4C28AAEF10A7AED69EFD4FD55525FF93D6ED0952B1A7E99AD0C4BDFCB399F22DCD01F3884C91A6CB2F140ED1809E65A16E15F66B4A78D78F3557E868FEFEA3B9D6AF1F853661FDC8EDD28A81325F067FAF5C32897200E0908F06D5F634371A0F3FC86AB47AE9B7E28C6D34C0346DA14CA077355331C9AD7DA586BF1E33576A6029"  # noqa: E501
YEDEK = "yedek"     # güncellemeden önceki program dosyaları (run.py de bu adı kullanır)
PRUNE = "app/"      # yeni sürümde artık olmayan dosyalar yalnızca burada silinir


def parse_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:3]) or (0,)


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def _ac(url: str, timeout: float):
    req = urllib.request.Request(url, headers={"User-Agent": "FinansStudio"})
    return urllib.request.urlopen(req, timeout=timeout)


def _get(url: str, timeout: float = 15) -> bytes:
    with _ac(url, timeout) as r:
        return r.read()


def check_latest(repo: str, timeout: float = 6.0) -> tuple[str, str] | None:
    """(sürüm etiketi, sürüm notları); hiç sürüm yoksa None. Ağ hatası çağırana gider; notlar okunamazsa boş döner.

    api.github.com kullanılmaz: anahtarsız istek orada IP başına saatte 60 ile sınırlı, dolunca 403 döner."""
    adres = f"https://github.com/{repo}/releases"
    with _ac(adres + "/latest", timeout) as r:       # .../releases/tag/<etiket> adresine yönlenir; sürüm yoksa .../releases
        tag = urllib.parse.unquote(r.url.partition("/releases/tag/")[2])
    if not tag:
        return None
    try:
        return tag, _notlar(_get(adres + ".atom", timeout), tag)
    except Exception:       # notlar okunamasa da güncelleme sunulur
        return tag, ""


def _notlar(akis: bytes, tag: str) -> str:
    """Sürümlerin Atom akışından `tag`in notları, düz yazı olarak."""
    ad = "{http://www.w3.org/2005/Atom}"
    for e in ElementTree.fromstring(akis).iter(ad + "entry"):
        if e.findtext(ad + "id", "").endswith("/" + tag):
            return html_to_text(e.findtext(ad + "content", ""))
    return ""


def imza_dogru(veri: bytes, imza: bytes | str) -> bool:
    """`imza` (base64), `veri` için sürüm anahtarıyla mı atılmış? RSA, PKCS#1 v1.5, SHA-256."""
    n = int(ACIK_ANAHTAR, 16)
    boy = (n.bit_length() + 7) // 8
    ozet = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(veri).digest()
    try:
        sayi = int.from_bytes(base64.b64decode(imza, validate=True), "big")
    except ValueError:
        return False
    return sayi < n and pow(sayi, 65537, n).to_bytes(boy, "big") == b"\0\1" + b"\xff" * (boy - len(ozet) - 3) + b"\0" + ozet


def _ozet(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _liste(repo: str, tag: str) -> dict[str, str]:
    """İmzası doğrulanmış {yol: sha256}. İlk satır sürümü taşır: eski bir liste yenisi diye verilemez."""
    adres = f"https://github.com/{repo}/releases/download/{urllib.parse.quote(tag)}/dosyalar.txt"
    veri = _get(adres)
    if not imza_dogru(veri, _get(adres + ".imza")):
        raise RuntimeError("sürümün imzası doğrulanamadı")
    bas, *satirlar = veri.decode("utf-8").splitlines()
    if bas != f"finans-studio {tag}":
        raise RuntimeError("imza başka bir sürüme ait")
    return {yol: ozet for ozet, yol in (s.split("  ", 1) for s in satirlar) if _wanted(yol)}


def _wanted(path: str) -> bool:
    return any(path.startswith(s) if s.endswith("/") else path == s for s in SYNC)


def _yedekle(app_dir: Path):
    yedek = app_dir / YEDEK
    if yedek.exists():
        shutil.rmtree(yedek)        # silinemezse güncelleme durur: eski yedekle karışmasın
    yedek.mkdir()
    for ad in SYNC:
        kaynak = app_dir / ad
        if kaynak.is_dir():
            shutil.copytree(kaynak, yedek / ad, ignore=shutil.ignore_patterns("__pycache__"))
        elif kaynak.is_file():
            shutil.copy2(kaynak, yedek / ad)


def yedegi_sil(app_dir: Path = APP_DIR):
    shutil.rmtree(Path(app_dir) / YEDEK, ignore_errors=True)


def install(repo: str, tag: str, app_dir: Path = APP_DIR) -> int:
    """`tag` sürümünde değişen dosyaları indirip program klasörüne yazar; kaç dosya değiştiğini döndürür."""
    app_dir = Path(app_dir)
    files = _liste(repo, tag)
    if "run.py" not in files or "app/__init__.py" not in files:
        raise RuntimeError("sürümde beklenen dosyalar yok")
    changed = [p for p, sha in files.items()
               if not (app_dir / p).is_file() or _ozet((app_dir / p).read_bytes()) != sha]
    tmp = Path(tempfile.mkdtemp(prefix="finans_studio_guncelleme_"))
    try:
        for i, p in enumerate(changed):      # önce hepsi insin ve doğrulansın: yarım güncelleme olmasın
            data = _get(f"https://raw.githubusercontent.com/{repo}/{urllib.parse.quote(tag)}/{urllib.parse.quote(p)}",
                        60)
            if _ozet(data) != files[p]:
                raise RuntimeError(f"{p} bozuk indi")
            (tmp / str(i)).write_bytes(data)
        req = app_dir / "requirements.txt"
        old_req = req.read_text(encoding="utf-8").split() if req.exists() else []   # satır sonu farkı sayılmaz
        _yedekle(app_dir)
        try:
            _kur(app_dir, tmp, changed, files, old_req)
        except BaseException:       # yarım kaldı (dosya kilitli, paket kurulamadı): önceki sürüm geri gelsin
            shutil.copytree(app_dir / YEDEK, app_dir, dirs_exist_ok=True)
            yedegi_sil(app_dir)
            raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return len(changed)


def _kur(app_dir: Path, tmp: Path, changed: list[str], files: dict[str, str], old_req: list[str]):
    """İnen dosyaları yerine yazar, artık olmayanları siler, paket listesi değiştiyse paketleri kurar."""
    req = app_dir / "requirements.txt"
    for i, p in enumerate(changed):
        (app_dir / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tmp / str(i), app_dir / p)
    for f in (app_dir / PRUNE).rglob("*"):      # eski sürümden kalan, artık kullanılmayan dosyalar
        rel = f.relative_to(app_dir).as_posix()
        if f.is_file() and "__pycache__" not in rel and rel not in files:
            f.unlink()
    if req.exists() and req.read_text(encoding="utf-8").split() != old_req:
        py = app_dir / ".venv" / "Scripts" / "python.exe"     # Finans Studio.exe ile pip .venv'e kurmaz
        subprocess.run([str(py) if py.is_file() else sys.executable, "-m", "pip", "install", "-q", "-r", str(req)],
                       check=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def restart():
    """Yeni sürümü ayrı süreç olarak başlatır; çağıran, uygulamayı kapatır."""
    subprocess.Popen([sys.executable, str(APP_DIR / "run.py")], cwd=str(APP_DIR))
