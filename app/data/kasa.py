"""Şifreli veri dosyası (.kasa): veritabanının bütünü AES-256-GCM ile şifrelenir.

Dosya: BAS + başlık (tek satır JSON) + nonce + şifreli veri. Veriyi rastgele bir anahtar şifreler; o anahtar başlıkta iki kez,
paroladan ve kurtarma kodundan (scrypt) türetilen anahtarlarla sarılı durur. Parola değişince anahtar aynı kalır:
eski yedekler sorulmadan açılır (coz). Parola ve kod hiçbir yere yazılmaz; ikisi de kaybolursa veri açılamaz.
"""

import hashlib
import json
import os
import re
import secrets
import time
import unicodedata
from pathlib import Path

BAS = b"FinansStudioKasa1\n"
EN_AZ = 10                                              # parola: çalınan dosyada sınırsız denenebilir
_HARF = "ABCDEFGHJKMNPQRSTVWXYZ23456789"                # I, L, O, U, 0, 1 yok: elle yazarken karışmasın
_N = 2 ** 16


class ParolaYanlis(ValueError):
    pass


def _aes(anahtar: bytes):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM       # açılış parolası kullanmayan yüklemesin
    return AESGCM(anahtar)


def _sifrele(anahtar: bytes, veri: bytes, ek: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + _aes(anahtar).encrypt(nonce, veri, ek)


def _coz(anahtar: bytes, veri: bytes, ek: bytes) -> bytes:
    from cryptography.exceptions import InvalidTag
    try:
        return _aes(anahtar).decrypt(veri[:12], veri[12:], ek)
    except (InvalidTag, ValueError):
        raise ParolaYanlis("Parola yanlış ya da dosya bozuk.") from None


def _turet(tur: str, sir: str, tuz: bytes) -> bytes:
    sir = re.sub(r"[^A-Z0-9]", "", sir.upper()) if tur == "kod" else unicodedata.normalize("NFC", sir)
    return hashlib.scrypt(sir.encode("utf-8"), salt=tuz, n=_N, r=8, p=1, maxmem=2 ** 27, dklen=32)


class Kasa:
    def __init__(self, anahtar: bytes, baslik: bytes = b""):
        self._anahtar, self._baslik = anahtar, baslik

    def parola_yaz(self, parola: str) -> str:
        """Yeni parolayı ve yeni kurtarma kodunu geçerli yapar -> kod (yalnızca burada görülür)."""
        kod = "-".join("".join(secrets.choice(_HARF) for _ in range(4)) for _ in range(6))
        baslik = {}
        for tur, sir in (("parola", parola), ("kod", kod)):
            tuz = os.urandom(16)
            baslik[tur] = [tuz.hex(), _sifrele(_turet(tur, sir, tuz), self._anahtar, tur.encode()).hex()]
        self._baslik = json.dumps(baslik).encode() + b"\n"
        return kod

    def kapat(self, veri: bytes) -> bytes:
        return BAS + self._baslik + _sifrele(self._anahtar, veri, self._baslik)

    def coz(self, dosya: bytes) -> bytes:
        """Aynı anahtarla yazılmış dosya (eski parolayla alınmış yedek de)."""
        baslik, govde = _ayir(dosya)
        return _coz(self._anahtar, govde, baslik)


def yeni(parola: str) -> tuple[Kasa, str]:
    k = Kasa(os.urandom(32))
    return k, k.parola_yaz(parola)


def ac(dosya: bytes, sir: str, *turler: str) -> tuple[Kasa, bytes]:
    """turler: "parola", "kod"; sırayla denenir. Hiçbiri açmazsa ParolaYanlis, dosya kasa değilse ya da bozuksa ValueError."""
    baslik, govde = _ayir(dosya)
    for tur in turler:
        try:
            tuz, sarili = (bytes.fromhex(x) for x in json.loads(baslik)[tur])
        except (ValueError, KeyError, TypeError):
            raise ValueError("Şifreli dosyanın başlığı bozuk.") from None
        try:
            k = Kasa(_coz(_turet(tur, sir, tuz), sarili, tur.encode()), baslik)
        except ParolaYanlis:
            continue
        try:
            return k, k.coz(dosya)
        except ParolaYanlis:             # parola doğru, içerik değil
            raise ValueError("Şifreli dosya bozuk.") from None
    raise ParolaYanlis("Parola yanlış.")


def _ayir(dosya: bytes) -> tuple[bytes, bytes]:
    son = dosya.find(b"\n", len(BAS)) + 1
    if not dosya.startswith(BAS) or not son:
        raise ValueError("Bu dosya şifreli bir Finans Studio dosyası değil.")
    return dosya[len(BAS):son], dosya[son:]


def mi(yol) -> bool:
    try:
        with open(yol, "rb") as f:
            return f.read(len(BAS)) == BAS
    except OSError:
        return False


def dosya_yaz(yol: Path, veri: bytes):
    """Yarıda kesilirse eski dosya olduğu gibi kalır."""
    gecici = yol.with_suffix(".tmp")
    try:
        with open(gecici, "wb") as f:
            f.write(veri)
            f.flush()
            os.fsync(f.fileno())
        for kalan in (3, 2, 1, 0):
            try:
                gecici.replace(yol)
                break
            except PermissionError:      # virüs tarayıcısı dosyayı bir an tutabilir
                if not kalan:
                    raise
                time.sleep(0.1)
    finally:
        gecici.unlink(missing_ok=True)
