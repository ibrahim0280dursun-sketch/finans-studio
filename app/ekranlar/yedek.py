"""Sistem ekranının veri tarafı: yedek alma, geri yükleme, açılış parolası.
Parola varken veri dosyası ve yedekler aynı parolayla şifrelenir (data/kasa.py)."""

import contextlib
import math
import os
import time
from pathlib import Path

from app import paths
from app.data import kasa
from app.data.db import Database
from app.ekranlar.ortak import Hata, Ortak, _a, _kaydet_hata
from app.theme import duvar


class Yedek(Ortak):
    def _yedekle(self, koru=None):
        """Yedek alır, seçildiyse ikinci klasöre de kopyalar -> (yol, kopya hatası). Kopya hatası asıl işi durdurmaz."""
        yol = self._db.backup(paths.backup_dir(), koru=koru)
        ikinci = self._db.get_setting("yedek_klasoru")
        if not ikinci:
            return yol, ""
        try:
            self._db.backup_copy(yol, Path(ikinci), koru=koru)
        except OSError as e:
            _kaydet_hata()
            return yol, f"\nİkinci klasöre kopyalanamadı ({ikinci}): {e.strerror or e}"
        return yol, ""

    def _yedek2_durum(self):
        """Sistem'de görünür: kopya sessizce durduysa buradan anlaşılır."""
        yol = self._db.get_setting("yedek_klasoru")
        if not yol:
            return None
        if not os.path.isdir(yol):
            return {"yol": yol, "durum": "klasöre ulaşılamıyor", "sorun": True}
        son = self._db.yedekler(Path(yol))
        if not son:
            return {"yol": yol, "durum": "içinde yedek yok", "sorun": True}
        t = son[-1].stem                             # finans-YYYYAAGG-SSDDss
        return {"yol": yol, "durum": f"son kopya {t[13:15]}.{t[11:13]}.{t[7:11]} {t[16:18]}:{t[18:20]}", "sorun": False}

    def yedekle(self):
        yol, hata = self._yedekle()
        return {"mesaj": f"Yedek alındı:\n{yol}{hata}"}

    def yedek_klasoru_sec(self):
        """İkinci yedek klasörünü seçtirir; hemen bir yedek kopyalar, yazılamayan klasör kaydedilmez."""
        yol = self._klasor_sec()
        if not yol:
            return {}
        if Path(yol).resolve() == paths.backup_dir().resolve():
            raise Hata("Yedekler zaten bu klasöre alınıyor. Başka bir disk, USB ya da bulut klasörü seç.")
        try:
            hedef = self._db.backup_copy(self._db.backup(paths.backup_dir()), Path(yol))
        except OSError as e:
            raise Hata(f"Bu klasöre yazılamadı: {e.strerror or e}") from None
        self._db.set_setting("yedek_klasoru", yol)
        return {"mesaj": f"Yedekler artık buraya da kopyalanacak. İlk kopya:\n{hedef}"}

    def yedek_klasoru_birak(self):
        self._db.set_setting("yedek_klasoru", "")
        return {"mesaj": "Yedekler artık ikinci klasöre kopyalanmayacak. Oradaki yedekler silinmedi."}

    def geri_yukle(self):
        path = self._dosya(False, tur=("Yedek (*.db;*.kasa)",), klasor=str(paths.backup_dir()))
        if not path:
            return {}
        if not kasa.mi(path):
            return self._geri_yukle(path)
        if self._db.kasa:             # bu bilgisayarın kendi yedeği, eski parolayla alınmış olsa da sorulmadan açılır
            try:
                return self._geri_yukle(path, self._db.kasa.coz(Path(path).read_bytes()))
            except kasa.ParolaYanlis:
                pass
        self._yedek_bekleyen = path
        return {"form": "yedek_parola"}

    def _f_yedek_parola(self, k, ek):
        return {"baslik": "Yedek şifreli", "kaydet": "Geri yükle",
                "not": "Yedeğin alındığı sıradaki parolayı ya da o parolanın kurtarma kodunu yaz.",
                "alanlar": [_a("sir", "Parola ya da kod", "", "sifre")]}

    def _k_yedek_parola(self, k, d, ek):
        if not self._yedek_bekleyen:
            raise Hata("Önce yedek dosyasını seç.")
        _, icerik = self._parola_dene(self._yedek_bekleyen, d.get("sir"), "parola", "kod")
        r = self._geri_yukle(self._yedek_bekleyen, icerik)
        self._yedek_bekleyen = None
        return r

    def _geri_yukle(self, path, icerik=None):
        ikinci = self._db.get_setting("yedek_klasoru", "")
        _, hata = self._yedekle(koru=path)
        try:
            self._db.restore(Path(path), icerik)
        except ValueError as e:
            raise Hata(str(e)) from None
        self._db.set_setting("yedek_klasoru", ikinci)      # bu bilgisayarın ayarı: eski yedek kopyalamayı kapatmasın
        sifresiz = "\nBu bilgisayarda açılış parolası yok: veriler burada şifresiz duruyor." if icerik and not self._db.kasa else ""
        return {"mesaj": f"Yedek geri yüklendi. Önceki veriler de yedeklendi.{hata}{sifresiz}"}

    # ---------- açılış parolası
    def _parola_dene(self, yol, sir, *turler):
        """Dosyayı açar -> (kasa, içerik). Üçüncü yanlıştan sonra bekletir: 5, 10, 20 ... en çok 300 sn."""
        if (kalan := self._bekle - time.monotonic()) > 0:
            raise Hata(f"Çok sayıda yanlış deneme. {math.ceil(kalan)} saniye sonra yeniden dene.")
        try:
            r = kasa.ac(Path(yol).read_bytes(), str(sir or ""), *turler)
        except kasa.ParolaYanlis:
            self._yanlis += 1
            if self._yanlis >= 3:
                self._bekle = time.monotonic() + min(300, 5 * 2 ** min(self._yanlis - 3, 6))
            raise Hata("Kurtarma kodu yanlış." if turler == ("kod",) else "Parola yanlış.") from None
        except OSError as e:
            raise Hata(f"Dosya okunamadı: {e.strerror or e}") from None
        except ValueError as e:
            raise Hata(f"{e} Yedekler: {paths.backup_dir()}") from None
        self._yanlis = 0
        return r

    @staticmethod
    def _yeni_parola(d) -> str:
        p = str(d.get("yeni") or "")
        if len(p) < kasa.EN_AZ:
            raise Hata(f"Parola en az {kasa.EN_AZ} karakter olmalı.")
        if p != str(d.get("tekrar") or ""):
            raise Hata("İki parola aynı değil.")
        return p

    def _db_degistir(self, db):
        eski, self._db, self._geri = self._db, db, None
        eski.close()

    def kilit_ac(self, parola):
        if self._kapali is None:
            return {}
        self._kapaliyi_ac(*self._parola_dene(self._kapali, parola, "parola"))
        return {}

    def parola_sifirla(self, kod, yeni, tekrar):
        """Şifremi unuttum: kurtarma koduyla açar, yeni parolayı yazar -> yeni kod."""
        if self._kapali is None:
            raise Hata("Uygulama zaten açık. Parolayı Sistem'den değiştirebilirsin.")
        parola = self._yeni_parola({"yeni": yeni, "tekrar": tekrar})
        k, icerik = self._parola_dene(self._kapali, kod, "kod")
        yeni_kod = k.parola_yaz(parola)
        self._kapaliyi_ac(k, icerik, zorla=True)
        return {"kod": yeni_kod}

    def _kapaliyi_ac(self, k, icerik, zorla=False):
        db = Database(self._kapali, k, icerik)
        if zorla:
            db._sakla(True)
        self._db_degistir(db)
        self._kapali = None
        duvar.OZEL = db.get_setting("we_path", "") or ""

    def _f_parola(self, k, ek):
        acik = self._db.kasa is not None
        return {"baslik": "Parolayı değiştir" if acik else "Açılış parolası koy", "kaydet": "Değiştir" if acik else "Parolayı koy",
                "not": "Ardından bir kurtarma kodu gösterilir. Parolayı da kodu da kaybedersen verin hiçbir yolla açılamaz."
                       + (" Eski kod güncel veride geçmez olur." if acik else ""),
                "alanlar": ([_a("eski", "Şimdiki parola", "", "sifre")] if acik else [])
                + [_a("yeni", "Yeni parola", "", "sifre", ipucu=f"en az {kasa.EN_AZ} karakter"), _a("tekrar", "Yeni parola (tekrar)", "", "sifre")]}

    def _k_parola(self, k, d, ek):
        parola = self._yeni_parola(d)
        db = self._db
        if db.kasa:
            yeni, _ = self._parola_dene(db.path, d.get("eski"), "parola")
            kod, onceki = yeni.parola_yaz(parola), db.kasa
            db.kasa = yeni
            try:
                db._sakla(True)
            except OSError:
                db.kasa = onceki
                raise
            return {"kod": kod, "mesaj": "Parola değişti."}
        with self._cekme_durdu():
            yol = db.path.with_suffix(".kasa")
            if yol.exists():
                raise Hata("Veri başka bir pencerede şifrelenmiş. Bu pencereyi kapatıp yeniden aç.")
            kopya = db.kopya()
            try:
                veri = kopya.serialize()
            finally:
                kopya.close()
            k_, kod = kasa.yeni(parola)
            yeni = None
            try:
                yeni = Database(yol, k_, veri)
                dosya = yol.read_bytes()          # şifresizi silmeden önce: diskteki dosya ikisiyle de açılıyor mu
                if not kasa.ac(dosya, parola, "parola")[1] == kasa.ac(dosya, kod, "kod")[1] == yeni.conn.serialize():
                    raise RuntimeError("Şifreli dosya doğrulanamadı.")
            except BaseException:
                if yeni:
                    yeni.conn.close()
                yol.unlink(missing_ok=True)
                raise
            self._db_degistir(yeni)
        kaldi = ""
        try:
            db.path.unlink()
        except OSError as e:
            kaldi = f" Şifresiz dosya silinemedi ({e.strerror or e}): Sistem'den yeniden dene."
        return {"kod": kod, "mesaj": "Veri dosyası şifrelendi. Açılışta parola sorulacak." + kaldi}

    def _f_parola_kaldir(self, k, ek):
        return {"baslik": "Parolayı kaldır", "kaydet": "Kaldır", "alanlar": [_a("eski", "Şimdiki parola", "", "sifre")],
                "not": "Açılışta parola sorulmaz, veri dosyası ve yeni yedekler şifresiz olur. Şifreli eski yedekler parolasını sormaya devam eder."}

    def _k_parola_kaldir(self, k, d, ek):
        db = self._db
        if not db.kasa:
            return {}
        self._parola_dene(db.path, d.get("eski"), "parola")
        with self._cekme_durdu():
            yol = db.path.with_suffix(".db")
            if yol.exists():
                raise Hata("Veri klasöründe eski bir şifresiz dosya duruyor. Önce 'Şifresiz kopyaları sil'i kullan.")
            kasa.dosya_yaz(yol, db.conn.serialize())
            yeni = None
            try:
                yeni = Database(yol)
                db.path.unlink()
            except BaseException:       # şifreli dosya duruyorsa geçerli olan odur
                if yeni:
                    yeni.close()
                yol.unlink(missing_ok=True)
                raise
            db.kasa = None              # kapanırken silinen dosyayı yeniden yazmasın
            self._db_degistir(yeni)
        return {"mesaj": "Parola kaldırıldı. Veri dosyası artık şifresiz."}

    @contextlib.contextmanager
    def _cekme_durdu(self):
        """Veritabanı değişirken süren mail çekme eskisine yazmasın."""
        if not self._cekiyor.acquire(blocking=False):
            raise Hata("Mailler çekiliyor. Bitince yeniden dene.")
        try:
            yield
        finally:
            self._cekiyor.release()

    def _sifresizler(self) -> list[Path]:
        """Parola konduktan sonra ortada kalan şifresiz veri: eski veri dosyası ve programın aldığı yedekler."""
        db = self._db
        if not db.kasa:
            return []
        ikinci = db.get_setting("yedek_klasoru")
        klasorler = [paths.backup_dir(), paths.export_dir(), *([Path(ikinci)] if ikinci else [])]      # Belgeler: kaldırmanın son yedeği
        eski = db.path.with_suffix(".db")
        return ([eski] if eski.exists() else []) + [p for k in klasorler for p in db.yedekler(k) if p.suffix == ".db"]

    def sifresiz_sil(self):
        """Onay sayfada, dosyalar adıyla gösterilerek alınır. Önce şifreli yedek alınır: eldeki tek yedekler gitmesin."""
        silinecek = self._sifresizler()
        if not silinecek:
            return {}
        self._db.backup(paths.backup_dir())
        kalan = []
        for p in silinecek:
            try:
                p.unlink(missing_ok=True)
            except OSError as e:
                kalan.append(f"{p}: {e.strerror or e}")
        if kalan:
            raise Hata("Silinemeyenler var:\n" + "\n".join(kalan))
        return {"mesaj": f"{len(silinecek)} şifresiz kopya silindi, yerine şifreli bir yedek alındı."}
