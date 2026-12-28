"""HTML arayüzün Python tarafı (pywebview js_api): sayfadaki JavaScript'in çağırdığı yöntemler.

Burada kabuk durur: menü, genel kapılar, silme / geri alma, korumalar. Her ekranın yöntemleri kendi dosyasında (app/ekranlar/).
Üç genel kapı var, gerisi tek tek eylemler:
  sayfa(ad, yıl, ay, seçim)        -> o ekranın bütün verisi (`_s_<ad>`)
  form(ad, kimlik, ek)             -> pencerede gösterilecek alanlar (`_f_<ad>`)
  kaydet(ad, kimlik, değerler, ek) -> doğrular ve yazar (`_k_<ad>`)
Yalnızca JSON değer alır / döndürür; hata `{"hata": metin}` olarak döner. Alt çizgisiz her yöntem sayfaya açıktır.
pywebview her çağrıyı ayrı iş parçacığında yapar: bütün yöntemler tek kilitle sıraya girer (SQLite bağlantısı tek).
"""

import functools
import json
import threading
import time
from datetime import date, timedelta
from pathlib import Path

from app import VERSION, paths
from app.data import analiz
from app.data.db import Database
from app.data.ornek import ornek_veri
from app.ekranlar.analiz import Analiz
from app.ekranlar.borclar import Borclar
from app.ekranlar.buay import BuAy
from app.ekranlar.kayitlar import Kayitlar
from app.ekranlar.kisiler import Kisiler
from app.ekranlar.ortak import IPUCU, Hata, _kaydet_hata
from app.ekranlar.plan import Plan
from app.ekranlar.sistem import Sistem
from app.ekranlar.tema import Tema
from app.ekranlar.varliklar import Varliklar
from app.ekranlar.yedek import Yedek
from app.secrets_store import Secrets
from app.share import excel_export
from app.theme import duvar

# Menü: (kimlik, ad, sekmeler). Her sekme bir sayfadır (`_s_<kimlik>`, sayfalar.js: SAYFA.<kimlik>); ekranın kimliği ilk sekmesinindir.
EKRANLAR = (("buay", "Bu Ay", (("buay", "Bu Ay"),)),
            ("kayitlar", "Kayıtlar", (("kayitlar", "Tüm kayıtlar"), ("kontrol", "Kontrol et"), ("etiketler", "Etiketler ve kurallar"))),
            ("kisiler", "Kişiler", (("kisiler", "Kişiler"),)),
            ("borclar", "Borçlar", (("borclar", "Genel"), ("kartlar", "Kredi kartları"), ("krediler", "Krediler ve açık hesap"))),
            ("plan", "Plan", (("plan", "Nakit akışı"), ("takvim", "Takvim"), ("butce", "Bütçe ve abonelikler"))),
            ("varliklar", "Varlıklar", (("varliklar", "Varlıklar"),)),
            ("analiz", "Analiz", (("analiz", "Özet"), ("grafikler", "Grafikler"), ("kesinti", "Rapor"))),
            ("tema", "Tema", (("tema", "Tema"),)),
            ("ayarlar", "Sistem", (("ayarlar", "Sistem"),)))
SAYFALAR = tuple(s for _k, _ad, sekmeler in EKRANLAR for s in sekmeler)
# Başka sayfaya taşınan panel ve tabloların hatırlanan ölçüsü: eski adı -> yeni adı
TASINAN = {"takvim:Taksitlerde tarih ve tutarlar": "borclar:Taksitlerde tarih ve tutarlar", "takvim:tarihler": "borclar:tarihler",
           "borclar:Kart ekstreleri geçmişi": "kartlar:Kart ekstreleri geçmişi", "borclar:ekstreler": "kartlar:ekstreler",
           "ayarlar:Excel": "kesinti:Excel"}
# Örnek veriyle gezerken: gerçek ayarlardan taşınan görünüm, ve gerçek veriye / dosyalara / şifreye dokunduğu için kapalı işler
GORUNUM_AYAR = ("tema", "ozel_tema", "renk_kaynak", "we_path", "ipucu", "menu_dar", "sutunlar", "paneller", "katli_paneller")
ORNEKTE_KAPALI = ("mail_cek", "bastan_cek", "acilis", "guncelleme_bak", "guncelle", "yedekle", "geri_yukle", "yedek_klasoru_sec",
                  "yedek_klasoru_birak", "excel", "rapor", "paylas", "ice_aktar", "banka_dosyasi_sec", "duvar_yolu_sec",
                  "sifresiz_sil")
ORNEKTE_KAPALI_FORM = ("gmail", "parola", "parola_kaldir", "yedek_parola")
KAPALIYKEN_ACIK = ("durum", "kilit_ac", "parola_sifirla")        # parola girilmeden çalışanlar; gerisi reddedilir
GERI_AL_SN = 15        # silme bu süre geri alınabilir; sayfadaki düğme 8 sn durur (kopru.js: geriBildir)


class Kopru(BuAy, Kayitlar, Kisiler, Borclar, Plan, Varliklar, Analiz, Tema, Yedek, Sistem):
    def __init__(self, db: Database, secrets: Secrets | None = None, kapali: Path | None = None):
        self._db = db
        self._kapali = kapali         # parolası girilmemiş şifreli veri dosyası; o sırada _db boştur
        self._yanlis, self._bekle = 0, 0.0        # yanlış parola sayısı, yeniden denenebilecek an
        self._yedek_bekleyen = None   # parolası sorulan şifreli yedek (geri_yukle)
        self._asil = None             # örnek veriyle gezerken gerçek veritabanı burada bekler (ornek)
        self._gizli = secrets or Secrets()
        self._kilit = threading.RLock()
        self._cekiyor, self._inen = threading.Lock(), (0, 0)
        duvar.OZEL = db.get_setting("we_path", "") or ""
        self._geri = None             # son silmeden önceki veri: (kopya, silmeden sonraki sürüm, zaman)
        self._banka = None            # seçilen banka dökümü, aktarılana kadar: (dosya adı, satırlar)
        self._pencere = None          # pywebview penceresi (dosya seçme pencereleri için; main.py yazar)

    def durum(self):
        db = self._db
        return {"surum": VERSION, "gorunum": self._gorunum(), "ekranlar": EKRANLAR,
                "bugun": date.today().isoformat(), "sutunlar": self._olculer("sutunlar"),
                "paneller": self._olculer("paneller"), "menu_dar": db.get_setting("menu_dar", "0") == "1",
                "katli": self._katli(), "ipucu": ipucu if (ipucu := db.get_setting("ipucu")) in IPUCU else "soru",
                "acilista_cek": db.get_setting("acilista_cek", "1") == "1" and bool(db.get_setting("gmail_adres")),
                "acilista_kur": db.get_setting("acilista_kur", "1") == "1", "ornek": self._asil is not None,
                "kilitli": self._kapali is not None}

    def ornek(self, ac):
        """Örnek veriyle gezme: bütün ekranlar bellekteki uydurma veriyi gösterir, gerçek veriye dokunulmaz.
        Kapatınca örnekteki her şey atılır. Sayfa ardından kendini yeniden yükler."""
        if bool(ac) == (self._asil is not None):
            return
        self._geri = None             # bir verinin silme kopyası ötekine geri yüklenmesin
        if not ac:
            self._db.close()
            self._db, self._asil = self._asil, None
            return
        db = Database(":memory:")
        ornek_veri(db)
        db.set_setting("basla_gizli", "1")
        for a in GORUNUM_AYAR:
            if (v := self._db.get_setting(a)) is not None:
                db.set_setting(a, v)
        self._db, self._asil = db, self._db

    def _olculer(self, ayar) -> dict:
        try:
            olculer = json.loads(self._db.get_setting(ayar, "") or "{}")
        except ValueError:
            return {}
        if not isinstance(olculer, dict):
            return {}
        for eski, yeni in TASINAN.items():
            if eski in olculer:
                olculer.setdefault(yeni, olculer.pop(eski))
        return olculer

    def sutun(self, tablo, genislikler):
        """Bir tablonun sütun genişliklerini hatırlar; None: ilk haline döner."""
        s = self._olculer("sutunlar")
        if genislikler:
            s[str(tablo)] = [max(40, min(2000, int(g))) for g in genislikler][:40]
        else:
            s.pop(str(tablo), None)
        self._db.set_setting("sutunlar", json.dumps(s))

    def panel(self, ad, boy):
        """Alt kenarından uzatılan panelin yüksekliğini hatırlar; None: ilk haline döner."""
        s = self._olculer("paneller")
        if boy:
            s[str(ad)[:120]] = max(80, min(4000, int(boy)))
        else:
            s.pop(str(ad)[:120], None)
        self._db.set_setting("paneller", json.dumps(s))

    def _katli(self) -> list:
        v = self._db.get_json("katli_paneller")
        return [a for a in v if isinstance(a, str)] if isinstance(v, list) else []

    def katla(self, ad, kapali):
        """Başlığından kapatılan paneli hatırlar ("sayfa:panel")."""
        ad = str(ad)[:120]
        self._db.set_json("katli_paneller", [a for a in self._katli() if a != ad] + ([ad] if kapali else []))

    def acilis(self, mail_tamam=True):
        """Açılış işleri, mailler çekildikten sonra: son yedek 7 günden eskiyse yenisi alınır; iki kez sayılan kredi
        taksitleri ayrılır; geçen ayın Excel'i yazılır (ayar açıksa, ayda bir kez). Mailler çekilemediyse Excel eksik olmasın diye sonraki açılışa kalır; ayın 7'sinden sonra beklenmez."""
        mesaj = []
        try:
            son = self._db.yedekler(paths.backup_dir())
            if not son or son[-1].name < f"finans-{date.today() - timedelta(days=7):%Y%m%d}":
                _, hata = self._yedekle()
                mesaj += [hata.strip()] if hata else []
        except Exception as e:
            _kaydet_hata()
            mesaj.append(f"Otomatik yedek alınamadı: {e}")
        mesaj += [r["mesaj"]] if (r := self._kredi_ayir()) else []
        try:
            p = excel_export.maybe_auto_export(self._db, paths.export_dir()) if mail_tamam or date.today().day > 7 else None
            mesaj += [f"Geçen ayın Excel'i kaydedildi: {p}"] if p else []
        except Exception as e:
            mesaj.append(f"Otomatik Excel aktarılamadı: {e}")
        return {"mesaj": "\n".join(mesaj)} if mesaj else {}

    def sayfa(self, ad, yil, ay, sec=None):
        if ad not in dict(SAYFALAR):
            raise Hata(f"Bilinmeyen sayfa: {ad}")
        v = getattr(self, "_s_" + ad)(int(yil), int(ay), sec or {})
        return {**v, "rozet": {"kontrol": len(self._db.review_mails())},       # sekme adının yanındaki sayı
                "geri_al": self._geri_alinabilir()}

    def form(self, ad, kimlik=None, ek=None):
        return self._kapi("_f_", ad)(kimlik, ek or {})

    def kaydet(self, ad, kimlik, d, ek=None):
        return self._kapi("_k_", ad)(kimlik, d or {}, ek or {}) or {}

    def _kapi(self, on, ad):
        f = getattr(self, on + str(ad), None)
        if f is None:
            raise Hata(f"Bilinmeyen form: {ad}")
        return f

    def sil(self, tur, ids):
        """Onay sayfada sorulur. Kısa süre geri alınabilir (geri_al): önce bütün verinin bellekte kopyası alınır."""
        ids = [i for i in ids or [] if i is not None]
        if not ids:
            return {}
        kopya = self._db.kopya()
        self._sil(tur, ids)
        self._geri = (kopya, self._db._surum(), time.monotonic())
        return {"geri": True}

    def _geri_alinabilir(self) -> bool:
        """Silmeden sonra başka bir şey yazıldıysa ya da süre dolduysa kopya atılır: geri almak yeni veriyi silmesin."""
        if self._geri and (self._geri[1] != self._db._surum() or time.monotonic() - self._geri[2] > GERI_AL_SN):
            self._geri = None
        return self._geri is not None

    def geri_al(self):
        if not self._geri_alinabilir():
            raise Hata("Geri alınamadı: ardından başka bir değişiklik yapıldı ya da süre doldu.")
        self._db.kopyaya_don(self._geri[0])
        self._geri = None
        return {"mesaj": "Geri alındı."}

    def _sil(self, tur, ids):
        """Borçlar tablosunun kimlikleri 'taksit:3' / 'kredi:4' biçimindedir."""
        db = self._db
        if tur in analiz.LISTELER:
            silinecek = {int(i) for i in ids}
            liste = db.get_json(analiz.LISTELER[tur], [])
            db.set_json(analiz.LISTELER[tur], [x for i, x in enumerate(liste) if i not in silinecek])
            return
        sil = {"islem": db.delete_transaction, "taksit": db.delete_plan, "kredi": db.delete_loan,
               "hareket": db.delete_person_move, "etiket": db.delete_tag, "kural": db.delete_rule,
               "avans": db.delete_advance, "avans_hareket": db.delete_advance_move, "kart": db.delete_card}
        for i in ids:
            t, i = str(i).split(":") if tur == "borc" else (tur, i)
            sil[t](i if t == "kart" else int(i))          # kart kimliği 4 hanedir, baştaki sıfır kaybolmasın


def _kilitli(f):
    @functools.wraps(f)
    def sarili(self, *a, **k):
        try:
            with self._kilit:
                return f(self, *a, **k)
        except Hata as e:
            return {"hata": str(e)}
        except Exception as e:
            _kaydet_hata()
            return {"hata": f"Beklenmeyen hata: {e}"}
    return sarili


def _ornekte_kapali(f, kapali):
    @functools.wraps(f)
    def sarili(self, *a, **k):
        if self._asil is not None and kapali(a):
            return {"hata": "Örnek veriyle gezerken bu kapalı. Üstteki 'Kendi verime dön' ile çıkıp kullanabilirsin."}
        return f(self, *a, **k)
    return sarili


for _ad in ORNEKTE_KAPALI:
    setattr(Kopru, _ad, _ornekte_kapali(getattr(Kopru, _ad), lambda a: True))
for _ad in ("form", "kaydet"):        # Gmail ve açılış parolası
    setattr(Kopru, _ad, _ornekte_kapali(getattr(Kopru, _ad), lambda a: a[:1] and a[0] in ORNEKTE_KAPALI_FORM))


def _genel():
    """Sayfaya açık yöntemler, ekranlar/'dan gelenler dahil: [(ad, yöntem)]."""
    return [(ad, f) for ad in dir(Kopru) if not ad.startswith("_") and callable(f := getattr(Kopru, ad))]


KILITSIZ = {"mail_cek", "mail_ilerleme", "kur_cek", "guncelleme_bak", "guncelle"}
for _ad, _f in _genel():
    if _ad not in KILITSIZ:
        setattr(Kopru, _ad, _kilitli(_f))


def _parola_ister(f):
    @functools.wraps(f)
    def sarili(self, *a, **k):
        return f(self, *a, **k) if self._kapali is None else {"hata": "Önce açılış parolasını gir."}
    return sarili


for _ad, _f in _genel():
    if _ad not in KAPALIYKEN_ACIK:
        setattr(Kopru, _ad, _parola_ister(_f))
