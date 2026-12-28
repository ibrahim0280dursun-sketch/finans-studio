"""Sistem ekranı: Gmail, ayarlar, kısayol, kılavuz, güncelleme; mail ve kur çekme. Yedek ve parola: yedek.py."""

import os
import re
import shutil
import webbrowser
from datetime import date
from pathlib import Path

from app import VERSION, kur, updater
from app.data import calc
from app.data.money import parse_tl
from app.ekranlar.ortak import IPUCU, Hata, Ortak, _a, _kaydet_hata, _metin, _tutar, _yazi
from app.mail import imap_client
from app.mail.sync import import_mails

KILAVUZ = Path(__file__).resolve().parents[1] / "kilavuz.pdf"
SERBEST_AYAR = {"kullanici_adi", "acilista_cek", "otomatik_excel", "github_repo"}


class Sistem(Ortak):
    def _s_ayarlar(self, y, m, sec):
        db = self._db
        addr = db.get_setting("gmail_adres", "")
        return {
            "gmail": addr, "sifre_var": bool(addr and self._gizli.get(addr)),
            "gun": int(db.get_setting("ilk_cekme_gun", "90")),
            "acilista_cek": db.get_setting("acilista_cek", "1") == "1",
            "acilista_kur": db.get_setting("acilista_kur", "1") == "1",
            "ad": db.get_setting("kullanici_adi", ""),
            "gelir": _yazi(int(db.get_setting("aylik_gelir", "0") or 0)),
            "depo": db.get_setting("github_repo", updater.DEFAULT_REPO), "surum": VERSION,
            "yedek2": self._yedek2_durum(),
            "sifreli": (self._asil or db).kasa is not None, "sifresizler": [str(p) for p in self._sifresizler()],
        }

    def _f_gmail(self, k, ek):
        db = self._db
        return {"baslik": "Gmail'i bağla", "kaydet": "Kaydet ve bağlantıyı test et",
                "not": "Şifre Windows Kimlik Bilgisi Yöneticisi'nde saklanır. Uygulama yalnızca okur, hiçbir maili değiştirmez.",
                "adimlar": [
                    ["2 Adımlı Doğrulama'yı aç", "Google hesabında açık değilse uygulama şifresi verilmez. Açıksa bu adımı geç.",
                     ["Doğrulama sayfasını aç", "gmail_dogrulama_sayfasi"]],
                    ["Uygulama şifresi oluştur", "Açılan sayfada isim olarak Finans Studio yaz, Oluştur'a bas ve çıkan 16 harfli şifreyi kopyala. "
                     "Sayfa \"kullanılamıyor\" derse 1. adım eksiktir.", ["Şifre sayfasını aç", "gmail_sifre_sayfasi"]],
                    ["Adresini ve şifreyi yaz", "Mailler Garanti BBVA'dan bu adrese gelmeli. Bağlantı kurulunca kendiliğinden çekilir.", None]],
                "alanlar": [
                    _a("adres", "Gmail adresi", db.get_setting("gmail_adres", ""), ipucu="ornek@gmail.com"),
                    _a("sifre", "Uygulama şifresi", "", "sifre", ipucu="16 harfli uygulama şifresi (kaydedildiyse boş bırak)"),
                    _a("gun", "İlk çekmede geriye (gün)", int(db.get_setting("ilk_cekme_gun", "90")), "sayi", enaz=7, encok=730)]}

    def _k_gmail(self, k, d, ek):
        """Adres ve şifre ancak Google kabul edince yazılır: yanlış deneme çalışan bağlantıyı bozmasın."""
        db = self._db
        addr = _metin(d, "adres", "Gmail adresini yaz (3. adım).")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", addr):
            raise Hata("Gmail adresi eksik görünüyor (3. adım). Örnek: ornek@gmail.com")
        yeni = re.sub(r"\s", "", str(d.get("sifre") or ""))
        if yeni and not re.fullmatch(r"[A-Za-z]{16}", yeni):
            raise Hata("Uygulama şifresi 16 harftir. Gmail'in kendi parolası burada çalışmaz; 2. adımdaki düğmeyle oluştur.")
        pw = yeni or self._gizli.get(addr)
        if not pw:
            raise Hata("Uygulama şifresini yaz. Henüz yoksa 2. adımdaki düğmeyle oluştur.")
        try:
            imap_client.test_login(addr, pw)
        except imap_client.MailError as e:
            raise Hata(str(e)) from None
        if yeni:
            try:
                self._gizli.set(addr, yeni)
            except Exception as e:
                raise Hata(f"Şifre güvenli şekilde kaydedilemedi: {e}") from None
        db.set_setting("gmail_adres", addr)
        db.set_setting("ilk_cekme_gun", max(7, int(d.get("gun") or 90)))
        return {"mesaj": "Bağlantı başarılı. Şifre güvenli şekilde kaydedildi.", "cek": True}      # cek: sayfa mailleri çeker

    def gmail_dogrulama_sayfasi(self):
        webbrowser.open("https://myaccount.google.com/signinoptions/twosv")

    def gmail_sifre_sayfasi(self):
        webbrowser.open("https://myaccount.google.com/apppasswords")

    def _f_profil(self, k, ek):
        db = self._db
        return {"baslik": "Adın ve gelirin", "alanlar": [
            _a("ad", "Adın", db.get_setting("kullanici_adi", ""), ipucu="Banka maillerindeki gibi ad soyad"),
            _a("gelir", "Aylık net gelir (₺)", _yazi(int(db.get_setting("aylik_gelir", "0") or 0)), ipucu="ör. 45.000")],
            "not": "Adın, kendi hesapların arasındaki havaleleri tanımak için ve paylaşım dosyalarında kullanılır. "
                   "İkisini de sonra Sistem'den değiştirebilirsin."}

    def _k_profil(self, k, d, ek):
        ad, gelir = _metin(d, "ad", "Adını yaz."), _tutar(d, "gelir")
        self._db.set_setting("kullanici_adi", ad)
        if gelir != int(self._db.get_setting("aylik_gelir", "0") or 0):
            calc.gelir_yaz(self._db, gelir, date.today())

    def kilavuz(self):
        """Kullanım kılavuzunu (PDF) kullanıcının seçtiği yere kopyalar ve açar."""
        if not KILAVUZ.exists():
            raise Hata("Kılavuz dosyası bulunamadı. Güncellemeyi yeniden kur.")
        path = self._dosya(True, "Finans Studio Kilavuzu.pdf", ("PDF (*.pdf)",))
        if not path:
            return {}
        try:
            shutil.copyfile(KILAVUZ, path)
        except OSError as e:
            raise Hata(f"Kaydedilemedi: {e}") from None
        try:
            os.startfile(path)
        except Exception:
            pass
        return {"mesaj": f"Kılavuz kaydedildi:\n{path}"}

    def ayar(self, anahtar, deger):
        db = self._db
        if anahtar == "aylik_gelir":
            try:
                deger = parse_tl(deger) if str(deger).strip() else 0
            except ValueError:
                raise Hata("Geliri sayı olarak yaz.") from None
            return calc.gelir_yaz(db, deger, date.today())
        elif anahtar in ("acilista_cek", "acilista_kur", "otomatik_excel", "otomatik_ogren", "menu_dar", "basla_gizli"):
            deger = "1" if deger else "0"
        elif anahtar == "ipucu":
            if deger not in IPUCU:
                raise Hata("Açıklama görünümü yazı, soru ya da gizli olabilir.")
        elif anahtar not in SERBEST_AYAR:
            raise Hata(f"Bilinmeyen ayar: {anahtar}")
        db.set_setting(anahtar, str(deger).strip())

    def bastan_cek(self):
        """Okunamayan mailleri silip son N günü yeniden çekmeye hazırlar; ardından sayfa mail_cek çağırır."""
        db = self._db
        db.conn.execute("DELETE FROM review_mails WHERE status='bekliyor'")
        db.conn.execute("DELETE FROM settings WHERE key='son_mail_cekme'")
        db.conn.commit()

    def masaustu_kisayolu(self):
        """Kurulumun koyduğu kısayolun aynısını masaüstüne koyar; varsa üstüne yazar."""
        import kurulum
        hedef = kurulum.calistirici()
        if not hedef:
            raise Hata("Programın çalıştırıcısı bulunamadı. Kurulum.bat'ı bir kez çalıştır.")
        if not kurulum.make_shortcut(kurulum.NAME + ".lnk", hedef, special="Desktop"):
            raise Hata("Kısayol oluşturulamadı. Kurulum.bat'ı yeniden çalıştırarak da kısayol koyabilirsin.")
        return {"mesaj": f"Masaüstüne '{kurulum.NAME}' kısayolu oluşturuldu."}

    def kaldir(self):
        """Kaldir.bat'ı ayrı pencerede açar; o, bu uygulamayı kapatıp adım adım sorar (onay sayfada alınır)."""
        import subprocess
        subprocess.Popen(["cmd", "/c", "start", "", str(updater.APP_DIR / "Kaldir.bat")], cwd=str(updater.APP_DIR))

    # ---------- ağ işleri (kilidi kendileri alır: ağ beklerken arayüz donmasın; kopru.KILITSIZ)
    def mail_cek(self):
        if not self._cekiyor.acquire(blocking=False):
            return {"hata": "Mailler zaten çekiliyor."}
        try:
            db = self._db
            with self._kilit:
                addr = db.get_setting("gmail_adres")
                pw = self._gizli.get(addr) if addr else None
                if not addr or not pw:
                    return {"eksik": True, "hata": "Önce Sistem'den Gmail adresini ve uygulama şifresini kaydet."}
                since = imap_client.default_since(db.get_setting("son_mail_cekme"),
                                                  int(db.get_setting("ilk_cekme_gun", "90")))
                known = db.known_mail_ids()
            mails = imap_client.fetch_bank_mails(addr, pw, since, known, ilerleme=self._ilerle)
            with self._kilit:
                return {"mesaj": import_mails(db, mails).message()}
        except imap_client.MailError as e:
            return {"hata": str(e)}
        except Exception as e:
            _kaydet_hata()
            return {"hata": f"Beklenmeyen hata: {e}"}
        finally:
            self._inen = (0, 0)
            self._cekiyor.release()

    def _ilerle(self, *inen):
        self._inen = inen

    def mail_ilerleme(self):
        """Süren çekmede [inen, toplam]; toplam 0: indirilecek yeni mail yok ya da liste henüz okunmadı."""
        return list(self._inen)

    def kur_cek(self):
        """Kurları internetten yeniler. Ağ yoksa ya da bir birim okunamazsa eldeki kur kalır."""
        try:
            yeni, zaman = kur.cek()
        except Exception as e:
            return {"hata": f"Kurlar çekilemedi, eldeki kurlar kullanılıyor: {e}"}
        with self._kilit:
            self._db.set_json("kurlar", {**self._db.get_json("kurlar", {}), **yeni})
            self._db.set_setting("kur_zamani", zaman)
        return {}

    def _depo(self):
        with self._kilit:
            return (self._db.get_setting("github_repo") or updater.DEFAULT_REPO).strip()

    def guncelleme_bak(self):
        try:
            found = updater.check_latest(self._depo())
        except Exception as e:
            return {"hata": f"Güncelleme bilgisine ulaşılamadı: {e}"}
        if not found or not updater.is_newer(found[0], VERSION):
            return {"yeni": False, "mesaj": f"En güncel sürümü kullanıyorsun ({VERSION})."}
        return {"yeni": True, "surum": found[0], "notlar": found[1]}

    def guncelle(self, surum):
        """Veriyi yedekler, değişen dosyaları doğrudan depodan çeker, yeni sürümü başlatıp bu pencereyi kapatır."""
        try:
            with self._kilit:
                self._yedekle()
            updater.install(self._depo(), surum)
        except Exception as e:
            _kaydet_hata()
            return {"hata": f"Güncelleme kurulamadı: {e}"}
        updater.restart()
        if self._pencere is not None:
            self._pencere.destroy()
        return {}
