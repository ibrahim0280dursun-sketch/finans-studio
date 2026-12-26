"""HTML arayüzün Python tarafı (pywebview js_api): sayfadaki JavaScript'in çağırdığı yöntemler.

Üç genel kapı var, gerisi tek tek eylemler:
  sayfa(ad, yıl, ay, seçim)        -> o ekranın bütün verisi (`_s_<ad>`)
  form(ad, kimlik, ek)             -> pencerede gösterilecek alanlar (`_f_<ad>`)
  kaydet(ad, kimlik, değerler, ek) -> doğrular ve yazar (`_k_<ad>`)
Yalnızca JSON değer alır / döndürür; hata `{"hata": metin}` olarak döner. Alt çizgisiz her yöntem sayfaya açıktır.
pywebview her çağrıyı ayrı iş parçacığında yapar: bütün yöntemler tek kilitle sıraya girer (SQLite bağlantısı tek).
"""

import contextlib
import functools
import json
import math
import os
import re
import shutil
import threading
import time
import traceback
import webbrowser
from datetime import date, timedelta
from pathlib import Path

from app import VERSION, kur, updater
from app.data import analiz, calc, grafikler, kasa, tahmin, takip
from app.data.db import (ALDIM, AVANS_KULLANIM, AVANS_ODEME, GELIR, HARCAMA, IADE, KART_ODEMESI, ODEME, PAY_ISLEM, PAY_KREDI,
                         PAY_TAKSIT, TURLER, VERDIM, Database, _norm)
from app.data.money import fmt_tl, month_bounds, month_label, parse_tl
from app.data.ornek import ornek_veri
from app.mail import imap_client
from app.mail.sync import import_mails
from app.paths import backup_dir, data_dir, export_dir
from app.secrets_store import Secrets
from app.share import banka_dosyasi, excel_export, rapor, share_file
from app.theme import duvar, gallery, renk_uyumu, tema, yazitipi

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
ETIKET_TUR = {"her_ikisi": "Harcama ve ödeme", "harcama": "Harcama", "odeme": "Ödeme"}
KISI_TUR = {"harcama": "Harcama", "odeme": "Ödeme payı", "iade": "İade", "taksit": "Taksit", "kredi": "Kredi payı",
            "verdim": "Para verdim", "aldim": "Ödeme (geri aldım)"}
DONEMLER = ["Seçili ay", "Gelecek ay", "Tümü"]
ARALIKLAR = ["Seçili ay", "Son ekstreden beri", "Tümü"]
HESAP_TUR = ("Banka", "Nakit", "Diğer alacak", "Diğer borç")
FSTUDIO = ("Finans Studio paylaşım (*.fstudio)",)
BANKA_DOSYASI = ("Banka dökümü (*.xlsx;*.csv;*.txt;*.xls)",)
KILAVUZ = Path(__file__).resolve().parent / "kilavuz.pdf"
# Başka sayfaya taşınan panel ve tabloların hatırlanan ölçüsü: eski adı -> yeni adı
TASINAN = {"takvim:Taksitlerde tarih ve tutarlar": "borclar:Taksitlerde tarih ve tutarlar", "takvim:tarihler": "borclar:tarihler",
           "borclar:Kart ekstreleri geçmişi": "kartlar:Kart ekstreleri geçmişi", "borclar:ekstreler": "kartlar:ekstreler",
           "ayarlar:Excel": "kesinti:Excel"}
BEN = "ben"        # Kişiler tablosunda kullanıcının kendi satırı
# Örnek veriyle gezerken: gerçek ayarlardan taşınan görünüm, ve gerçek veriye / dosyalara / şifreye dokunduğu için kapalı işler
GORUNUM_AYAR = ("tema", "ozel_tema", "renk_kaynak", "we_path", "ipucu", "menu_dar", "sutunlar", "paneller", "katli_paneller")
ORNEKTE_KAPALI = ("mail_cek", "bastan_cek", "acilis", "guncelleme_bak", "guncelle", "yedekle", "geri_yukle", "yedek_klasoru_sec",
                  "yedek_klasoru_birak", "excel", "rapor", "paylas", "ice_aktar", "banka_dosyasi_sec", "duvar_yolu_sec",
                  "sifresiz_sil")
ORNEKTE_KAPALI_FORM = ("gmail", "parola", "parola_kaldir", "yedek_parola")
KAPALIYKEN_ACIK = ("durum", "kilit_ac", "parola_sifirla")        # parola girilmeden çalışanlar; gerisi reddedilir
IPUCU = ("yazi", "soru", "gizli")        # açıklamaların görünümü (ortak.css: body[data-ipucu])
GERI_AL_SN = 15        # silme bu süre geri alınabilir; sayfadaki düğme 8 sn durur (kopru.js: geriBildir)
SERBEST_AYAR = {"kullanici_adi", "acilista_cek", "otomatik_excel", "github_repo"}


class Hata(Exception):
    """Kullanıcıya gösterilecek, beklenen hata (eksik alan, yanlış tutar...)."""


def _t(basliklar, satirlar, kimlikler=None, para=(), tarih=()):
    """Tablo: para sütunları kuruş, tarih sütunları ISO metin gider; biçimi ve sıralamayı sayfa yapar."""
    return {"b": basliklar, "s": satirlar, "k": kimlikler, "para": list(para), "tarih": list(tarih)}


def _a(ad, etiket, deger="", tur="metin", **ek):
    return {"ad": ad, "etiket": etiket, "deger": "" if deger is None else deger, "tur": tur, **ek}


def _iso(d) -> str:
    return d.isoformat() if d else ""


def _tr(iso) -> str:
    """'2026-12-08' -> '08.12.2026'."""
    return ".".join(reversed(str(iso).split("-"))) if iso else ""


def _yazi(kurus) -> str:
    return fmt_tl(kurus, decimals=True).replace(" ₺", "") if kurus else ""


def _sayi(v):
    return None if v in ("", None) else int(v)


def _tutar(d, ad, zorunlu=True, sifir=False):
    """Formdaki tutar alanı -> kuruş. Boş ve zorunlu değilse None."""
    txt = str(d.get(ad) or "").strip()
    if not txt and not zorunlu:
        return None
    try:
        v = parse_tl(txt)
    except ValueError:
        v = -1
    if v < 0 or (v == 0 and not sifir):
        raise Hata("Tutarı sayı olarak yaz (ör. 1.250,50).")
    return v


def _metin(d, ad, mesaj):
    v = str(d.get(ad) or "").strip()
    if not v:
        raise Hata(mesaj)
    return v


def paylar(shares, total=None) -> str:
    """[(kişi_id, ad, kuruş)] -> 'Selin 6.000 ₺ · Tolga 6.000 ₺ · Ben 5.500 ₺'."""
    parts = [f"{name} {fmt_tl(amt)}" for _pid, name, amt in shares if amt]
    if not parts:
        return "Ben"
    if total is not None:
        mine = total - sum(a for _p, _n, a in shares)
        if mine > 0:
            parts.append(f"Ben {fmt_tl(mine)}")
    return " · ".join(parts)


def _kalan_gun(iso, today) -> str:
    if not iso:
        return ""
    n = (date.fromisoformat(iso) - today).days
    if n < 0:
        return "geçti"
    return "bugün" if n == 0 else f"{n} gün"


def hesapla_metin(d) -> str:
    """Borçlar ekranındaki hesaplayıcı: bilinmeyen tutar / tarih."""
    n = max(1, int(d.get("sayi") or 1))
    try:
        m = parse_tl(d["aylik"]) if str(d.get("aylik") or "").strip() else None
        t = parse_tl(d["toplam"]) if str(d.get("toplam") or "").strip() else None
        gun = date.fromisoformat(d.get("tarih") or "")
    except ValueError:
        raise Hata("Tutarları sayı olarak yaz, tarihi seç.") from None
    lines = []
    if m and not t:
        lines.append(f"Toplam: {fmt_tl(calc.calc_total(m, n))}")
    elif t and not m:
        lines.append(f"Aylık: {fmt_tl(calc.calc_monthly(t, n))}")
    mod = int(d.get("mod") or 0)
    if mod == 0:
        first = gun
    elif mod == 1:
        first = calc.calc_first_date(gun, n)
    else:
        first = calc.calc_first_from_remaining(gun, int(d.get("kalan") or 0) or n, n)
    lines.append(f"İlk taksit: {first.strftime('%d.%m.%Y')}")
    lines.append(f"Son taksit: {calc.calc_last_date(first, n).strftime('%d.%m.%Y')}")
    return "\n".join(lines)


class Kopru:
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

    # ================================================================ kabuk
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
            son = self._db.yedekler(backup_dir())
            if not son or son[-1].name < f"finans-{date.today() - timedelta(days=7):%Y%m%d}":
                _, hata = self._yedekle()
                mesaj += [hata.strip()] if hata else []
        except Exception as e:
            _kaydet_hata()
            mesaj.append(f"Otomatik yedek alınamadı: {e}")
        mesaj += [r["mesaj"]] if (r := self._kredi_ayir()) else []
        try:
            p = excel_export.maybe_auto_export(self._db, export_dir()) if mail_tamam or date.today().day > 7 else None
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

    # ---------- tema: hazır temalar tema.py'de, kullanıcınınkiler ortak galeride (gallery.py) durur
    def _temalarim(self) -> dict:
        try:
            return {ad: t for ad, t in gallery.list_themes().items() if ad not in tema.BUILTIN_THEMES and ad not in tema.ALIASES}
        except OSError:
            return {}

    def _tema_adi(self) -> str:
        db = self._db
        ad = db.get_setting("tema", "Karanlık")
        ad = tema.ALIASES.get(ad, ad)
        if ad in tema.BUILTIN_THEMES or ad in self._temalarim():
            return ad
        eski = db.get_json("ozel_tema", {})
        if ad == "Özel" and eski:                       # 0.4 ve öncesinin özel teması: galeriye bir kez taşınır
            gallery.save_theme(ad, tema.eski_ozel(eski))
            return ad
        return "Karanlık"

    def _tema_renk(self, ad) -> dict:
        return tema.theme_full(tema.BUILTIN_THEMES.get(ad) or self._temalarim().get(ad))

    def _gorunum(self, taslak=None) -> dict:
        """Temanın sayfaya yazılacak hâli (kopru.js: gorunumYaz): kullanılan tema ya da düzenlenen taslak."""
        t = tema.theme_full(taslak) if taslak else self._tema_renk(self._tema_adi())
        if not taslak and self._db.get_setting("renk_kaynak") == "duvar":
            t = renk_uyumu.uyarla(t, renk_uyumu.masaustu_rengi())
        d = {"tema": tema.css(t), **{k: t[k] for k, _ in tema.UI_CHOICES},
             "font": t["font"], "font_dosya": yazitipi.eklenenler().get(t["font"])}
        if t["arkaplan"] == "we":
            we = (duvar.son() if taslak else duvar.liste()).get(t["duvar"])
            if we:
                d["duvar"] = self._duvar(t["duvar"], we)
            else:
                d["arkaplan"] = "duz"            # duvar kağıdı bu bilgisayarda yok (silinmiş ya da tema paylaşılmış)
        return d

    def _duvar(self, kimlik, d):
        return {"id": kimlik, "ad": d["ad"], "tur": d["tur"], "onizleme": d["onizleme"] and duvar.adres(kimlik, "onizleme"),
                "dosya": d["dosya"] and duvar.adres(kimlik, "dosya"), "gorsel": d["paket"] and duvar.adres(kimlik, "gorsel")}

    def _kisi_sec(self, bos="— Kimse (benim) —"):
        return ([["", bos]] if bos else []) + [[p["id"], p["name"]] for p in self._db.people()]

    def _etiket_sec(self, bos="— Etiket yok —"):
        return ([["", bos]] if bos else []) + [[t["id"], t["name"]] for t in self._db.tags()]

    def _kisi_gerek(self):
        if not self._db.people():
            raise Hata("Önce Kişiler ekranından kişi ekle (ör. Deniz).")

    def _dosya(self, kaydet, ad="", tur=(), klasor=""):
        """Dosya seçme / kaydetme penceresi; vazgeçilirse None."""
        if self._pencere is None:
            raise Hata("Dosya penceresi yalnızca uygulama penceresinde açılır.")
        import webview
        r = self._pencere.create_file_dialog(webview.SAVE_DIALOG if kaydet else webview.OPEN_DIALOG,
                                             directory=klasor, save_filename=ad, file_types=tur)
        if not r:
            return None
        return r if isinstance(r, str) else r[0]

    def _klasor_sec(self):
        """Klasör seçme penceresi; vazgeçilirse None."""
        if self._pencere is None:
            raise Hata("Klasör penceresi yalnızca uygulama penceresinde açılır.")
        import webview
        r = self._pencere.create_file_dialog(webview.FOLDER_DIALOG)
        if not r:
            return None
        return r if isinstance(r, str) else r[0]

    # ================================================================ sayfalar
    def _s_buay(self, y, m, sec):
        db = self._db
        s = calc.month_summary(db, y, m)
        pb = calc.person_balances(db, y, m)
        today = date.today()
        gunler: dict[str, list] = {}
        for g in calc.gunluk_kalemler(db, y, m):
            gunler.setdefault(g["gun"], []).append({
                "kimlik": f"{g['hedef']}:{g['id']}", "ad": g["ad"], "tutar": g["tutar"], "sayilan": calc.benim_payim(g), "tur": g["tur"],
                "kisi": g["kisi"], "atanir": g["atanir"], "kimin": paylar(g["paylar"], g["tutar"]) if g["sayilan"] else "", "etiket": g["etiket"],
                "renk": g["renk"], "kart": g["kart"]})
        bu_ay = (y, m) == (today.year, today.month)
        haric = [f"{ad} {fmt_tl(t)}" for ad, t in (("kişiler adına", s.kisiler_adina), ("kişilere verilen", s.kisilere_net)) if t]
        nakit = self._nakit()
        return {
            "nakit": [nakit[0], nakit[-1]],
            "ozet": [["Gelir", s.gelir, "aylık gelir + gelen para", ""],
                     ["Harcama", s.harcama, "senin payın, taksitler dahil", ""],
                     ["Ödeme", s.odeme, "senin payın: fatura, kredi vb.", ""],
                     ["Kalan", s.kalan, "ayrıca " + ", ".join(haric) if haric else "gelir − harcama − ödeme",
                      "iyi" if s.kalan >= 0 else "kotu"]],
            "bu_ay": bu_ay, "ay_adi": month_label(y, m), "basla": self._basla(),
            "uyarilar": tahmin.odeme_uyarilari(db, today) + takip.uyarilar(db, y, m, today),
            "etiketler": [list(r) for r in calc.tag_breakdown(db, y, m)],
            "gunler": gunler, "kisi_sec": self._kisi_sec("Ben"),
            "kisiler": _t(["Kişi", "Bu ay", "Toplam borç"],
                          [["Ben", s.harcama + s.odeme, tahmin.benim_borcum(db, today)["toplam"]]] + [[b.name, b.bu_ay, b.toplam] for b in pb],
                          [BEN] + [b.person_id for b in pb], para=(1, 2)),
            "ekstreler": _t(["Kart", "Dönem borcu", "Ödenen", "Kalan", "Asgari", "Son ödeme", "Kalan gün"],
                            [[f"**** {c.card}", c.statement_total or 0, c.paid_since, c.statement_left, c.statement_min or 0, c.due_date,
                              "ödendi" if not c.statement_left else _kalan_gun(c.due_date, today)]
                             for c in calc.card_statuses(db) if c.statement_total is not None],
                            para=(1, 2, 3, 4), tarih=(5,)),
            "taksitler": _t(["Tarih", "Açıklama", "Taksit", "Tutar"],
                            [[_iso(d.due), d.description, f"{d.no}/{d.count}", d.amount] for d in s.dues],
                            para=(3,), tarih=(0,)),
        }

    def _basla(self) -> dict | None:
        """İlk kurulum adımları (Bu Ay'ın üstündeki kart): biten adım True. Hepsi bitince ya da kart gizlenince None."""
        db = self._db
        if db.get_setting("basla_gizli") == "1":
            return None
        adres = db.get_setting("gmail_adres")
        adimlar = {"gmail": bool(adres and self._gizli.get(adres)),
                   "profil": bool(db.get_setting("kullanici_adi") and int(db.get_setting("aylik_gelir", "0") or 0)),
                   "mail": bool(db.get_setting("son_mail_cekme"))}
        return None if all(adimlar.values()) else adimlar

    def _nakit(self) -> list[list]:
        """Bugünün parası: banka ve nakit (elle yazılan hesaplar dahil), açık hesap, kart borcu, toplam borcum."""
        db = self._db
        hesap = calc.bank_accounts(db)
        bilgi = f"banka bildirimi {_tr(max(b.date for b in hesap))}" if hesap else "günlük hesap bildirimi gelince dolar"
        banka, elle = sum(max(0, b.balance) for b in hesap), analiz.elle_nakit(db)
        if elle:
            bilgi = f"elle yazılan {fmt_tl(elle)}" + (f" + {bilgi}" if hesap else "")
        limit = sum(a["limit_kurus"] for a in db.advances()) if hesap else 0
        acik = calc.overdraft(db)
        kart = sum(c.debt or 0 for c in calc.card_statuses(db))
        return [["Nakitim", banka + elle, bilgi, ""],
                ["Açık hesaptan harcanan", acik, f"{fmt_tl(max(0, limit - acik))} daha kullanılabilir" if limit else "", "kotu" if acik else ""],
                ["Kart borçları", kart, "bütün kredi kartları", ""],
                ["Toplam borcum", tahmin.benim_borcum(db)["toplam"], "kişilerin payları düşülmüş", ""]]

    def _kimin(self, d) -> str:
        sp = self._db.splits(PAY_TAKSIT if d.kind == "taksit" else PAY_KREDI, d.ref_id)
        if sp:
            return ", ".join(s["person_name"] for s in sp) + " (bölünmüş)"
        return d.person_name or ""

    def _s_borclar(self, y, m, sec):
        db = self._db
        st = calc.debt_statuses(db)
        plan = calc.forward_plan(db, y, m, 12)
        people = db.people()
        heads = ["Ay", "Taksitler", "Krediler", "Toplam"] + [p["name"] for p in people] + ["Ben"]
        rows = [[month_label(mp.year, mp.month), mp.taksit, mp.kredi, mp.total]
                + [mp.by_person.get(p["id"], 0) for p in people] + [mp.ben] for mp in plan]
        ids = list(range(len(rows)))
        if rows:
            rows.append(["12 ay toplam"] + [sum(r[i] for r in rows) for i in range(1, len(heads))])
            ids.append(None)
        sira = sec.get("ay")
        sira = sira if isinstance(sira, int) and 0 <= sira < len(plan) else 0
        ay_baslik, ay_ozet, ay_dues = "Ayın ödemeleri", "", []
        if plan:
            mp = plan[sira]
            ay_baslik = f"{month_label(mp.year, mp.month)} ödemeleri"
            ay_dues = mp.dues
            names = {p["id"]: p["name"] for p in db.people(include_inactive=True)}
            parts = [f"{names.get(pid, '?')} {fmt_tl(a)}" for pid, a in mp.by_person.items() if a]
            ay_ozet = (f"Toplam {fmt_tl(mp.total)}" + (" · " + " · ".join(parts) if parts else "")
                       + f" · Ben {fmt_tl(mp.ben)}")
        return {
            "sec": {"ay": sira}, "kutular": [*reversed(self._nakit()[1:]), *tahmin.gostergeler(db)], "azalma": tahmin.borc_azalma(db),
            "borclar": _t(["Tür", "Açıklama", "Kişi", "Toplam", "Aylık", "Ödenen", "Kalan", "Sonraki", "Bitiş"],
                          [["Taksit" if d.kind == "taksit" else "Kredi", d.description, self._kimin(d), d.total,
                            d.monthly, f"{d.paid_count}/{d.count}", d.remaining_amount,
                            _iso(d.next_due) or "bitti", _iso(d.end_date)] for d in st],
                          [f"{d.kind}:{d.ref_id}" for d in st], para=(3, 4, 6), tarih=(7, 8)),
            "plan": _t(heads, rows, ids, para=range(1, len(heads))),
            "ay_baslik": ay_baslik, "ay_ozet": ay_ozet,
            "ay": _t(["Tarih", "Tür", "Açıklama", "Taksit", "Tutar", "Kimin"],
                     [[_iso(d.due), "Taksit" if d.kind == "taksit" else "Kredi", d.description,
                       f"{d.no}/{d.count}", d.amount, paylar(d.shares, d.amount)] for d in ay_dues],
                     [f"{d.kind}:{d.ref_id}" for d in ay_dues], para=(4,), tarih=(0,)),
            "tarihler": _t(["Alışveriş", "İşlem", "Taksit günü", "Hesap kesim", "Son ödeme", "Toplam tutar", "Bu ay", "Gelecek yükümlülük"],
                           tahmin.taksit_tarihleri(db, y, m), para=(5, 6, 7), tarih=(1, 2, 3, 4)),
        }

    def _s_kartlar(self, y, m, sec):
        db = self._db
        statuses = {c.card: c for c in calc.card_statuses(db)}
        no = sec.get("kart") if sec.get("kart") in statuses else next(iter(statuses), None)
        rng = int(sec.get("aralik") or 0)
        bos = lambda v: "" if v is None else v      # noqa: E731
        out = {
            "sec": {"kart": no, "aralik": rng}, "araliklar": ARALIKLAR,
            "kartlar": _t(["Kart", "Ad", "Limit", "Güncel borç", "Kullanılabilir", "Ekstre borcu", "Ekstreye ödenen",
                           "Ekstreden kalan", "Son ödeme"],
                          [[f"**** {c.card}", c.name or ("Paracard" if c.card_type == "paracard" else ""),
                            bos(c.limit), bos(c.debt), bos(c.available), bos(c.statement_total),
                            c.paid_since if c.statement_total else "", c.statement_left if c.statement_total else "",
                            c.due_date] for c in statuses.values()],
                          list(statuses), para=(2, 3, 4, 5, 6, 7), tarih=(8,)),
            "kart_borcu": sum(c.debt or 0 for c in statuses.values()),
            "baslik": "İşlemler", "toplam": "",
            "not": "Henüz kart yok. Ekstre mailleri gelince kartlar kendiliğinden eklenir; '+ Kart' ile elle de "
                   "ekleyebilirsin.",
            "islemler": _t(["Tarih", "Açıklama", "Tür", "Tutar", "Kimin", "Etiket"], []),
            "taksitler": _t(["Açıklama", "Toplam", "Aylık", "Ödenen", "Kalan", "Bitiş", "Kimin (aylık)"], []),
            "ekstreler": _t(["Kart", "Hesap kesim", "Son ödeme", "Dönem borcu", "Asgari"],
                            [[f"**** {r['card']}", r["cut_date"], r["due_date"], r["total_kurus"] or 0,
                              r["min_kurus"] or 0] for r in db.statements()], para=(3, 4), tarih=(1, 2)),
        }
        if no is None:
            return out
        c = statuses[no]
        out["baslik"] = f"**** {no} işlemleri"
        if c.available is not None:
            out["not"] = (f"**** {no}: bankanın {_tr(c.anchor_date)} tarihli bilgisine göre kullanılabilir limit "
                          f"{fmt_tl(c.available + c.since_spent - c.since_freed)}; sonrasında "
                          f"{fmt_tl(c.since_spent)} harcama/taksitli alışveriş düşüldü, {fmt_tl(c.since_freed)} "
                          f"iade/ödeme eklendi → tahmini kalan {fmt_tl(c.available)}. Bankadakiyle aynı değilse "
                          "'Kartı düzenle'den güncel kullanılabilir limiti yaz."
                          + (f" Limiti {', '.join('**** ' + x for x in c.shared)} ile ortak: limit bir kez sayılır, borç "
                             "kartlara kendi kayıtlarına göre dağıtılır." if c.shared else ""))
        else:
            out["not"] = (f"**** {no} için limit bilgisi yok. 'Kartı düzenle / limit gir' ile kart limitini ve "
                          "bankada gördüğün kullanılabilir limiti yaz; ekstre gelince de kendiliğinden dolar.")
        start = end = None
        if rng == 0:
            start, end = month_bounds(y, m)
        elif rng == 1:
            st = next((s for s in db.statements(card_type=None) if s["card"] == no), None)
            start = st["cut_date"] if st else None
        txs = [t for t in db.transactions(start, end) if t["card"] == no and
               not (start and rng == 1 and t["date"] <= start)]
        splits = db.all_splits(PAY_ISLEM)
        rows, total = [], 0
        for t in txs:
            sh = calc.tx_share_amounts(t, splits.get(t["id"]))
            rows.append([t["date"], t["description"], TURLER.get(t["kind"], t["kind"]), t["amount_kurus"],
                         paylar(sh, t["amount_kurus"]), t["tag_name"] or ""])
            total += {HARCAMA: 1, IADE: -1}.get(t["kind"], 0) * t["amount_kurus"]
        # Seçili aya düşen taksitler de harcamadır; kimliksiz satır (bölme/atama alttaki taksit tablosundan).
        dues = [d for d in calc.dues_in_month(db, y, m) if d.kind == "taksit" and d.card == no] if rng == 0 else []
        for d in dues:
            rows.append([_iso(d.due), d.description, f"Taksit {d.no}/{d.count}", d.amount,
                         paylar(d.shares, d.amount), d.tag_name or ""])
            total += d.amount
        ids = [t["id"] for t in txs] + [None] * len(dues)
        order = sorted(range(len(rows)), key=lambda i: rows[i][0], reverse=True)     # tarihe göre iç içe
        out["islemler"] = _t(out["islemler"]["b"], [rows[i] for i in order], [ids[i] for i in order],
                             para=(3,), tarih=(0,))
        out["toplam"] = (f"{len(rows)} kayıt · harcama toplamı {fmt_tl(total)}"
                         + (f" ({len(dues)} taksit dahil)" if dues else ""))
        psplits = db.all_splits(PAY_TAKSIT)
        debt = {d.ref_id: d for d in calc.debt_statuses(db) if d.kind == "taksit"}
        prow, pids = [], []
        for pl in db.plans():
            if pl["card"] != no:
                continue
            d = debt.get(pl["id"])
            sh = calc.plan_share_amounts(pl, psplits.get(pl["id"]), 0)
            prow.append([pl["description"], pl["total_kurus"], pl["monthly_kurus"],
                         f"{d.paid_count}/{d.count}" if d else "", d.remaining_amount if d else 0,
                         _iso(d.end_date) if d else "", paylar(sh, pl["monthly_kurus"])])
            pids.append(pl["id"])
        out["taksitler"] = _t(out["taksitler"]["b"], prow, pids, para=(1, 2, 4), tarih=(5,))
        return out

    def _s_krediler(self, y, m, sec):
        db = self._db
        debt = {d.ref_id: d for d in calc.debt_statuses(db, date.today()) if d.kind == "kredi"}
        splits = db.all_splits(PAY_KREDI)
        loans = db.loans()
        rows, total_left, monthly = [], 0, 0
        for ln in loans:
            d = debt[ln["id"]]
            sh = calc.loan_share_amounts(ln, splits.get(ln["id"]))
            rows.append([ln["bank"], ln["description"], ln["principal_kurus"] or "", ln["monthly_kurus"],
                         f"{d.paid_count}/{d.count}", d.remaining_amount, _iso(d.next_due) or "bitti",
                         _iso(d.end_date), paylar(sh, ln["monthly_kurus"])])
            total_left += d.remaining_amount
            monthly += ln["monthly_kurus"] if d.next_due else 0
        ids = [ln["id"] for ln in loans]
        cur = sec.get("kredi") if sec.get("kredi") in ids else (ids[0] if ids else None)
        ln = next((x for x in loans if x["id"] == cur), None)
        plan_baslik, plan = "", []
        if ln:
            plan = calc.loan_schedule(db, ln)
            plan_baslik = (f"{ln['bank']} - {ln['description']}: ödenen "
                           f"{fmt_tl(sum(r.amount for r in plan if r.paid))}, kalan "
                           f"{fmt_tl(sum(r.amount for r in plan if not r.paid))}")
        advs = calc.advance_statuses(db)
        aids = [a.acc_id for a in advs]
        maliyet = [[f"{x['bank']} - {x['description']}", d["kalan_taksit"], d["kalan_odeme"],
                    f"%{takip.yuzde(round(d['oran'] * 100, 2))}" if d["oran"] else "bilinmiyor" if d["faizli"] else "%0",
                    *(["bilinmiyor"] * 2 if d["faizli"] else [d["anapara"], d["kalan_odeme"] - d["anapara"]])]
                   for x in loans if (d := tahmin.kredi_durumu(x))["kalan_taksit"]]
        acc = sec.get("avans") if sec.get("avans") in aids else (aids[0] if aids else None)
        mv = db.advance_moves(acc) if acc is not None else []
        return {
            "sec": {"kredi": cur, "avans": acc},
            "maliyet": _t(["Kredi", "Kalan taksit", "Kalan ödeme", "Aylık maliyet", "Kalan anapara", "Bugün kapatırsan kalan faiz"],
                          maliyet, para=(2, 4, 5)),
            "kredi_sec": [[x["id"], f"{x['bank']} - {x['description']}"] for x in loans if tahmin.kredi_durumu(x)["kalan_taksit"]],
            "avans_oto": any(a.auto for a in advs),
            "krediler": _t(["Banka", "Açıklama", "Çekilen", "Aylık", "Ödenen", "Kalan borç", "Sonraki", "Bitiş",
                            "Kimin (aylık)"], rows, ids, para=(2, 3, 5), tarih=(6, 7)),
            "toplam": (f"Toplam kalan kredi borcu {fmt_tl(total_left)} · aylık {fmt_tl(monthly)}"
                       if ids else "Henüz kredi yok. '+ Kredi' ile ekle."),
            "plan_baslik": plan_baslik,
            "plan": _t(["No", "Tarih", "Tutar", "Durum", "Kimin"],
                       [[r.no, _iso(r.due), r.amount, "ödendi" if r.paid else "bekliyor",
                         paylar(r.shares, r.amount)] for r in plan], para=(2,), tarih=(1,)),
            "avanslar": _t(["Ad", "Banka", "Limit", "Borç", "Kalan", "Tahmini aylık faiz"],
                           [[a.name + (" (otomatik)" if a.auto else ""), a.bank, a.limit, a.debt, a.remaining,
                             "" if a.est_interest is None else a.est_interest] for a in advs],
                           aids, para=(2, 3, 4, 5)),
            "avans_hareketler": _t(["Tarih", "Tür", "Tutar", "Not"],
                                   [[x["date"], "Kullandım" if x["kind"] == AVANS_KULLANIM else "Ödedim",
                                     x["amount_kurus"], x["note"] or ""] for x in mv],
                                   [x["id"] for x in mv], para=(2,), tarih=(0,)),
        }

    def _s_kisiler(self, y, m, sec):
        db = self._db
        entries = calc.person_entries(db)
        sonraki = month_bounds(y + m // 12, m % 12 + 1)
        nxt: dict[int, int] = {}
        for e in entries:
            if sonraki[0] <= e.date <= sonraki[1]:
                nxt[e.person_id] = nxt.get(e.person_id, 0) + e.amount
        future = calc.person_future_debt(db, y, m)
        arsiv = bool(sec.get("arsiv"))
        people = db.people(include_inactive=arsiv)
        bal = {b.person_id: b for b in calc.person_balances(db, y, m, include_inactive=True)}
        ids = [p["id"] for p in people]
        pid = sec.get("kisi") if sec.get("kisi") in [BEN, *ids] else (ids[0] if ids else BEN)
        person = next((p for p in people if p["id"] == pid), None)
        donem = int(sec.get("donem") or 0)
        start, end = month_bounds(y, m) if donem == 0 else sonraki if donem == 1 else ("", "9999")
        rows = sorted((e for e in entries if e.person_id == pid and start <= e.date <= end),
                      key=lambda e: e.date, reverse=True)
        # kendi satırım: ay özetindeki harcama ve ödemelerin kişilere yazılmayan kısmı
        sy, sm = y + m // 12, m % 12 + 1
        benim = {(a, b): sum(map(calc.benim_payim, calc.gunluk_kalemler(db, a, b))) for a, b in ((y, m), (sy, sm))}
        st = calc.debt_statuses(db)
        ay_sayisi = max([1, *((d.end_date.year - sy) * 12 + d.end_date.month - sm + 1 for d in st)])
        gelecek = sum(p.ben for p in calc.forward_plan(db, sy, sm, ay_sayisi))
        ben = ["Ben", benim[y, m], "", "", benim[y, m], benim[sy, sm], gelecek, tahmin.benim_borcum(db)["toplam"]]
        if pid == BEN:
            aylar = [(y, m)] if donem == 0 else [(sy, sm)] if donem == 1 else sorted(
                {(int(g[:4]), int(g[5:7])) for g in [t["date"] for t in db.transactions()]} | {(y, m)})
            rows = [calc.PersonEntry(0, g["gun"], g["tur"], g["ad"], calc.benim_payim(g))
                    for a, b in aylar for g in calc.gunluk_kalemler(db, a, b) if calc.benim_payim(g)]
            rows.sort(key=lambda e: e.date, reverse=True)
        baslik = "Ben · harcama ve ödemelerim"
        ozet = f"{DONEMLER[donem]}: {len(rows)} kalem, kişilerin payları düşülmüş toplam {fmt_tl(sum(e.amount for e in rows))}"
        if person:
            spent = sum(e.amount for e in rows if e.kind not in ("verdim", "aldim"))
            given = sum(e.amount for e in rows if e.kind == "verdim")
            paid = -sum(e.amount for e in rows if e.kind == "aldim")
            baslik = f"{person['name']} · ödeme ve harcamalar"
            ozet = (f"{DONEMLER[donem]}: harcama {fmt_tl(spent)} + verdim {fmt_tl(given)} − "
                    f"ödedi {fmt_tl(paid)} = {fmt_tl(spent + given - paid)}")
        return {
            "sec": {"kisi": pid, "donem": donem, "arsiv": arsiv}, "donemler": DONEMLER,
            "alacak": sum(b.toplam for b in bal.values() if b.toplam > 0),
            "arsivde": bool(person) and not person["active"],
            "kisiler": _t(["Kişi", "Harcama", "Verdim", "Ödedi", "Bu ay net", "Gelecek ay", "İleriye dönük",
                           "Toplam borç"],
                          [[p["name"] + ("" if p["active"] else " (arşiv)"), bal[p["id"]].kart, bal[p["id"]].verdim,
                            bal[p["id"]].aldim, bal[p["id"]].bu_ay, nxt.get(p["id"], 0), future.get(p["id"], 0),
                            bal[p["id"]].toplam] for p in people] + [ben], ids + [BEN], para=range(1, 8)),
            "baslik": baslik, "ozet": ozet,
            # yalnızca elle girilen para hareketlerinin kimliği var; harcama/taksit satırları silinemez
            "hareketler": _t(["Tarih", "Tür", "Açıklama", "Tutar"],
                             [[e.date, KISI_TUR.get(e.kind, e.kind), e.description, e.amount] for e in rows],
                             [e.move_id for e in rows], para=(3,), tarih=(0,)),
        }

    def _s_kayitlar(self, y, m, sec):
        db = self._db
        ara = str(sec.get("ara") or "")
        tag, pid, kind = _sayi(sec.get("etiket")), _sayi(sec.get("kisi")), sec.get("tur") or None
        sadece_ay = sec.get("sadece_ay", True)
        start, end = month_bounds(y, m) if sadece_ay else (None, None)
        txs = db.transactions(start, end, search=ara or None, tag_id=tag, person_id=pid, kind=kind)
        rows = [[t["date"], t["description"], TURLER.get(t["kind"], t["kind"]), t["amount_kurus"],
                 t["tag_name"] or "", t["person_name"] or "", t["card"] or "", t["source"]] for t in txs]
        dues = []
        if sadece_ay:      # seçili aya düşen taksit/kredi kalemleri; ekrandaki süzgeçlere uyanlar
            tag_name = next((t["name"] for t in db.tags() if t["id"] == tag), None)
            dues = [d for d in calc.dues_in_month(db, y, m)
                    if _norm(ara) in _norm(d.description)
                    and (tag is None or d.tag_name == tag_name)
                    and (pid is None or any(p == pid and a for p, _n, a in d.shares))
                    and kind in (None, HARCAMA if d.kind == "taksit" else ODEME)]
        rows += [[_iso(d.due), d.description, f"{'Taksit' if d.kind == 'taksit' else 'Kredi'} {d.no}/{d.count}",
                  d.amount, d.tag_name or "", ", ".join(n for _p, n, a in d.shares if a), d.card or "", "plan"]
                 for d in dues]
        # Taksit/kredi satırlarının kimliği yok: düzenleme Borçlar'dan yapılır, buradaki düğmeler onları atlar.
        ids = [t["id"] for t in txs] + [None] * len(dues)
        order = sorted(range(len(rows)), key=lambda i: rows[i][0], reverse=True)
        # türler tek toplamda birleşmez: iade gideri azaltır, kart borcu ödemesi zaten sayılmış harcamanın parasıdır
        kisiyle, top = calc.kisi_transferleri(db), {"gider": sum(d.amount for d in dues)}
        benim, splits = sum(d.my_share for d in dues), db.all_splits(PAY_ISLEM)
        for t in txs:
            if sadece_ay and t["plan_id"] is not None:
                continue                                    # taksiti dues'ta sayıldı
            ad = ({"verdim": "kişilere verilen", "aldim": "kişilerden gelen"}.get(kisiyle[t["id"]]) if t["id"] in kisiyle
                  else {HARCAMA: "gider", ODEME: "gider", IADE: "gider", KART_ODEMESI: "kart borcu ödemesi", GELIR: "gelen para"}.get(t["kind"], "hesaplar arası"))
            if ad:
                isaret = -1 if t["kind"] == IADE else 1
                top[ad] = top.get(ad, 0) + isaret * t["amount_kurus"]
                if ad == "gider":
                    benim += isaret * (t["amount_kurus"] - sum(a for _p, _n, a in calc.tx_share_amounts(t, splits.get(t["id"]))))
        return {
            "sec": {"ara": ara, "etiket": tag or "", "kisi": pid or "", "tur": kind or "", "sadece_ay": sadece_ay},
            "etiketler": self._etiket_sec("Tüm etiketler"),
            "kisiler": [["", "Tüm kişiler"]] + [[p["id"], p["name"]] for p in db.people(True)],
            "turler": [["", "Tüm türler"]] + [[k, v] for k, v in TURLER.items()],
            "kayitlar": _t(["Tarih", "Açıklama", "Tür", "Tutar", "Etiket", "Kişi", "Kart", "Kaynak"],
                           [rows[i] for i in order], [ids[i] for i in order], para=(3,), tarih=(0,)),
            "toplam": (" · ".join([f"{len(rows)} kayıt", *(f"{ad} {fmt_tl(t)}" + (" (iadeler düşülmüş)" if ad == "gider" and any(x["kind"] == IADE for x in txs) else "")
                                                         + (f", senin payın {fmt_tl(benim)}" if ad == "gider" and benim != t else "")
                                                       for ad, t in top.items() if t)])
                       + (f" · {len(dues)} tanesi bu aya düşen taksit/kredi" if dues else "")),
        }

    def _s_kontrol(self, y, m, sec):
        db = self._db
        rv, ia = db.review_mails(), takip.iadeler(db)
        mail = next((x for x in rv if x["id"] == sec.get("mail")), rv[0] if rv else None)
        gelen = db.transactions(*month_bounds(y, m), kind=IADE)
        return {
            "sec": {"mail": mail["id"] if mail else None},
            "mailler": _t(["Tarih", "Konu"], [[x["date"], x["subject"]] for x in rv], [x["id"] for x in rv], tarih=(0,)),
            "mail_metni": mail["body"] if mail else "",
            "supheliler": takip.supheliler(db, y, m), "iptaller": takip.iptal_suphesi(db),
            "iadeler": _t(["Alışveriş", "Beklenen", "Gelen", "Eksik", "İade isteği", "Karta yansıma", "Durum"],
                          [[i["ad"], i["tutar"], i["gelen"], i["eksik"], i["tarih"], i["yansima"], i["durum"]] for i in ia],
                          list(range(len(ia))), para=(1, 2, 3), tarih=(4,)),
            "gelen_iade": {"toplam": sum(t["amount_kurus"] for t in gelen),
                           "tablo": _t(["Tarih", "Açıklama", "Kart", "Tutar"],
                                       [[t["date"], t["description"], t["card"] or "", t["amount_kurus"]] for t in gelen], para=(3,), tarih=(0,))},
        }

    def _s_etiketler(self, y, m, sec):
        db = self._db
        amounts = {n: a for n, _c, a in calc.tag_breakdown(db, y, m)}
        tags, rules = db.tags(), db.rules()
        return {
            "etiketler": _t(["Etiket", "Tür", "Bu ay"],
                            [[t["name"], ETIKET_TUR.get(t["kind"], t["kind"]), amounts.get(t["name"], 0)]
                             for t in tags], [t["id"] for t in tags], para=(2,)),
            "renkler": [t["color"] for t in tags],
            "kurallar": _t(["İçeriyorsa", "Etiket"], [[r["pattern"], r["tag_name"]] for r in rules],
                           [r["id"] for r in rules]),
            "oneriler": analiz.kategori_onerileri(db), "ogren": db.get_setting("otomatik_ogren", "1") == "1",
        }

    def _s_analiz(self, y, m, sec):
        db = self._db
        s, kar = analiz.saglik_puani(db, y, m), analiz.harcama_karsilastirma(db, y, m)
        return {
            "yorumlar": takip.yorumlar(db, y, m),
            "saglik": {"puan": s["puan"], "mesaj": s["mesaj"],
                       "tablo": _t(["Ölçüt", "Puan", "Açıklama"], [[p[0], f"{p[2]} / {p[1]}", p[3]] for p in s["parcalar"]])},
            "maas": analiz.maas_yeterliligi(db, y, m),
            "karsilastirma": _t(["Etiket", "Bu ay", *kar["aylar"], "Ortalama", "Değişim"],
                                [[*r[:-1], "" if r[-1] is None else f"%{r[-1]:+d}"] for r in kar["satirlar"]],
                                para=range(1, len(kar["aylar"]) + 3)),
            "ay_suruyor": (y, m) == (date.today().year, date.today().month),
        }

    def _s_varliklar(self, y, m, sec):
        db = self._db
        ns, hd, va, hs = tahmin.net_servet(db), analiz.hedefler(db, y, m), analiz.varliklar(db), analiz.hesap_ozeti(db)
        return {
            "servet": {"net": ns["net"], "varlik": ns["varlik"], "borc": ns["borc"], "faizli": ns["faizli"],
                       "tablo": _t(["Kalem", "Tutar"], ns["satirlar"], para=(1,))},
            "hedefler": {"beklenen": hd["beklenen"],
                         "tablo": _t(["Hedef", "Tutar", "Biriken", "Vade", "Aylık gereken", "Durum"],
                                     [[h["ad"], h["tutar"], h["biriken"], h["tarih"], h["gereken"],
                                       "Vadesi geçti" if h["gecti"] else "Yetiyor" if h["yeter"] else "Yetmiyor"] for h in hd["satirlar"]],
                                     list(range(len(hd["satirlar"]))), para=(1, 2, 4), tarih=(3,))},
            "varliklar": {"kurlar": va["kurlar"], "kur_zamani": db.get_setting("kur_zamani", ""), "toplam": va["toplam"],
                          "tablo": _t(["Varlık", "Miktar", "Kur", "TL karşılığı"],
                                      [[r["ad"], r["miktar"], r["kur"], r["tl"]] for r in va["satirlar"]],
                                      list(range(len(va["satirlar"]))), para=(2, 3))},
            "hesaplar": {"toplam": hs["toplam"],
                         "tablo": _t(["Hesap", "Tür", "Bakiye", "Not"], hs["satirlar"], hs["kimlik"], para=(2,))},
        }

    def _s_kesinti(self, y, m, sec):
        kes = analiz.kesintiler(self._db, y)
        return {"otomatik_excel": self._db.get_setting("otomatik_excel", "1") == "1",
                "yil": y, "toplam": kes["toplam"], "brut": kes["brut"], "net": kes["net"], "maas": kes["maas"], "aylik": _t(["Ay", "Toplam"], kes["aylik"], para=(1,)),
                "satirlar": _t(["Tarih", "Açıklama", "Tür", "Tutar"], kes["satirlar"], para=(3,), tarih=(0,))}

    def _s_grafikler(self, y, m, sec):
        return {"hazir": grafikler.hazir(self._db, y, m), "turler": list(grafikler.TURLER_HEPSI.items()),
                "benim": self._db.get_json("grafikler", [])}

    def _s_plan(self, y, m, sec):
        db = self._db
        na, bek = tahmin.nakit_akisi(db), db.get_json("beklenenler", [])
        return {
            "akis": {"baslangic": na["baslangic"], "hesap_var": na["hesap_var"], "gecmis_ay": na["gecmis_ay"],
                     "gelir": int(db.get_setting("aylik_gelir", "0") or 0), "gun": tahmin._maas_gunu(db),
                     "seri": [[s["ay"], s["bakiye"]] for s in na["satirlar"]],
                     "tablo": _t(["Ay", "Gelir", "Kişilerden", "Taksit ve kredi", "Abonelik", "Tahmini harcama", "Ay farkı", "Elde kalan"],
                                 [[s[a] for a in ("ay", "gelir", "kisiler", "taksit_kredi", "abonelik", "harcama", "net", "bakiye")]
                                  for s in na["satirlar"]], list(range(len(na["satirlar"]))), para=range(1, 8))},
            "beklenenler": _t(["Gelir", "Tutar", "Tarih", "Durum"],
                              [[b["ad"], b["tutar"], b["tarih"], "geldi" if geldi else ""] for b, geldi in zip(bek, tahmin.gelen_beklenenler(db))],
                              list(range(len(bek))), para=(1,), tarih=(2,)),
        }

    def _s_takvim(self, y, m, sec):
        db = self._db
        tk = tahmin.takvim(db, y, m)
        return {
            "takvim": {"giris": tk["giris"], "cikis": tk["cikis"],
                       "tablo": _t(["Tarih", "Tür", "Açıklama", "Tutar", "Not"],
                                   [[*o[:4], "" if o[4] else "karta yazılır"] for o in tk["olaylar"]],
                                   [o[5] and f"{o[5]}:{i}" for i, o in enumerate(tk["olaylar"])], para=(3,), tarih=(0,))},
            "nakit_dagilim": tahmin.nakit_dagilimi(db, y, m),
        }

    def _s_butce(self, y, m, sec):
        db = self._db
        bt, ab = takip.butceler(db, y, m), takip.abonelikler(db)
        durum = lambda a: ("kullanılmıyor" if not a["kullanim"] else "ödeme görünmüyor" if a["gorunmuyor"]      # noqa: E731
                           else f"%{takip.yuzde(a['artis'])} zam" if a["artis"] >= takip.ZAM_SINIRI else "")
        return {
            "butceler": bt,
            "butce_tablo": _t(["Etiket", "Aylık sınır", "Kullanılan", "Kalan", "Durum"],
                              [[b["ad"], b["tutar"], b["kullanilan"], b["kalan"], f"%{b['yuzde']} {b['durum']}"] for b in bt],
                              list(range(len(bt))), para=(1, 2, 3)),
            "abonelikler": {"yillik": sum(a["yillik"] for a in ab),
                            "tablo": _t(["Abonelik", "Tutar", "Önceki", "Dönem", "Sonraki ödeme", "Yıllık", "Durum"],
                                        [[a["ad"], a["guncel"], a["eski"], "Yıllık" if a["dongu"] == "yil" else "Aylık",
                                          _iso(a["sonraki"]), a["yillik"], durum(a)] for a in ab],
                                        list(range(len(ab))), para=(1, 2, 5), tarih=(4,)),
                            "oneriler": takip.abonelik_onerileri(db)},
        }

    def _s_tema(self, y, m, sec):
        return {}                 # sayfa verisini kendi yöntemleriyle alır (temalar, tema_onizle ...): yenilenince taslak kaybolmasın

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

    # ================================================================ formlar
    def _f_islem(self, k, ek):
        db = self._db
        tx = db.get_transaction(k) if k else None
        mail = self._mail(ek.get("mail")) if ek.get("mail") else None
        g = lambda a, v="": tx[a] if tx else v      # noqa: E731
        return {"baslik": "İşlemi düzenle" if tx else "Yeni işlem", "alanlar": [
            _a("date", "Tarih", g("date", (mail and mail["date"]) or ek.get("gun") or date.today().isoformat()), "tarih"),
            _a("description", "Açıklama", g("description", (mail and mail["subject"]) or "")),
            _a("amount", "Tutar (₺)", _yazi(g("amount_kurus", 0)), ipucu="ör. 1.250,50"),
            _a("kind", "Tür", g("kind", HARCAMA), "secim", secenekler=[[a, b] for a, b in TURLER.items()]),
            _a("tag", "Etiket", g("tag_id"), "secim", secenekler=self._etiket_sec()),
            _a("person", "Kimin harcaması", g("person_id"), "secim", secenekler=self._kisi_sec()),
            _a("note", "Not", g("note"))]}

    def _k_islem(self, k, d, ek):
        db = self._db
        desc = _metin(d, "description", "Açıklama yaz.")
        fields = dict(date=d["date"], description=desc, amount_kurus=_tutar(d, "amount"), kind=d["kind"],
                      tag_id=_sayi(d.get("tag")), person_id=_sayi(d.get("person")),
                      note=str(d.get("note") or "").strip() or None)
        if k:
            db.update_transaction(k, **fields)
            return self._ogren()
        mail = self._mail(ek.get("mail")) if ek.get("mail") else None
        db.add_transaction(fields.pop("date"), fields.pop("description"), fields.pop("amount_kurus"),
                           fields.pop("kind"), source="mail" if mail else "elle",
                           mail_id=mail["mail_id"] if mail else None, auto_tag=fields["tag_id"] is None, **fields)
        if mail:
            db.set_review_status(mail["id"], "islendi")
        return self._ogren()

    def _ogren(self):
        """Elle etiketlemeden sonra: hep aynı etiketi alan işletmeler kurala dönüşür."""
        yeni = analiz.ogren(self._db)
        return {"mesaj": "Öğrenildi, sonrakiler kendiliğinden etiketlenecek:\n" + "\n".join(yeni)} if yeni else None

    def _mail(self, review_id):
        m = next((x for x in self._db.review_mails() if x["id"] == review_id), None)
        if m is None:
            raise Hata("Bu mail artık listede yok.")
        return m

    def _f_hareket(self, k, ek):
        self._kisi_gerek()
        return {"baslik": "Para verdim" if ek.get("tur") == VERDIM else "Geri aldım", "alanlar": [
            _a("person", "Kişi", ek.get("kisi"), "secim", secenekler=self._kisi_sec(bos=None)),
            _a("amount", "Tutar (₺)", ipucu="ör. 2.000"),
            _a("date", "Tarih", date.today().isoformat(), "tarih"),
            _a("method", "Yöntem", "nakit", "secim", secenekler=[[x, x] for x in ("nakit", "havale/EFT", "diğer")]),
            _a("note", "Not")]}

    def _k_hareket(self, k, d, ek):
        self._db.add_person_move(int(d["person"]), d["date"], _tutar(d, "amount"),
                                 VERDIM if ek.get("tur") == VERDIM else ALDIM, d["method"],
                                 str(d.get("note") or "").strip())

    def _f_taksit(self, k, ek):
        pl = next((p for p in self._db.plans() if p["id"] == k), None)
        g = lambda a, v="": pl[a] if pl else v      # noqa: E731
        kartlar = [[c["card"], f"**** {c['card']} {c['name'] or ''}".strip()] for c in self._db.cards() if c["card_type"] == "kredi"]
        if g("card") and g("card") not in dict(kartlar):            # listeden çıkarılmış kart: düzenleyince bağı kopmasın
            kartlar.append([g("card"), f"**** {g('card')}"])
        return {"baslik": "Taksiti düzenle" if pl else "Yeni taksitli alışveriş", "alanlar": [
            _a("description", "Açıklama", g("description")),
            _a("total", "Toplam tutar (₺)", _yazi(g("total_kurus", 0))),
            _a("count", "Taksit sayısı", g("count", 3), "sayi", enaz=1, encok=60),
            _a("card", "Kart", g("card"), "secim", secenekler=[["", "— Kredi kartı değil —"], *kartlar]),
            _a("purchase", "Alışveriş günü", g("purchase_date") or g("first_date", date.today().isoformat()), "tarih"),
            _a("first", "İlk taksit tarihi", g("first_date", date.today().isoformat()), "tarih"),
            _a("tag", "Etiket", g("tag_id"), "secim", secenekler=self._etiket_sec()),
            _a("person", "Kimin", g("person_id"), "secim", secenekler=self._kisi_sec())],
            "not": "Kartla aldıysan kartı seç: borç karta yazılır, iki kez sayılmaz."}

    def _k_taksit(self, k, d, ek):
        db = self._db
        desc, total, n = _metin(d, "description", "Açıklama yaz."), _tutar(d, "total"), max(1, int(d["count"]))
        tag, person, kart = _sayi(d.get("tag")), _sayi(d.get("person")), str(d.get("card") or "") or None
        alis = self._tarih(d, "purchase") if d.get("purchase") else None
        if kart and not db.card(kart):
            raise Hata("Kart seç.")
        if k:
            db.update_plan(k, description=desc, total_kurus=total, count=n, monthly_kurus=round(total / n),
                           first_date=d["first"], tag_id=tag, person_id=person, card=kart, purchase_date=alis)
        else:
            db.add_plan(desc, total, n, d["first"], person_id=person, tag_id=tag, card=kart, purchase_date=alis)

    def _f_kredi(self, k, ek):
        ln = next((x for x in self._db.loans() if x["id"] == k), None)
        g = lambda a, v="": ln[a] if ln else v      # noqa: E731
        return {"baslik": "Krediyi düzenle" if ln else "Yeni kredi", "alanlar": [
            _a("bank", "Banka", g("bank", "Garanti BBVA")),
            _a("description", "Açıklama", g("description"), ipucu="ör. İhtiyaç kredisi"),
            _a("monthly", "Aylık taksit (₺)", _yazi(g("monthly_kurus", 0))),
            _a("count", "Vade (ay)", g("term_count", 12), "sayi", enaz=1, encok=240),
            _a("first", "İlk ödeme tarihi", g("first_date", date.today().isoformat()), "tarih"),
            _a("principal", "Çekilen tutar (₺)", _yazi(g("principal_kurus", 0)), ipucu="isteğe bağlı")]}

    def _k_kredi(self, k, d, ek):
        db = self._db
        desc, monthly = _metin(d, "description", "Açıklama yaz."), _tutar(d, "monthly")
        pr = _tutar(d, "principal", zorunlu=False) or 0
        n, bank = max(1, int(d["count"])), str(d.get("bank") or "").strip() or "Banka"
        if k:
            db.update_loan(k, description=desc, monthly_kurus=monthly, term_count=n, first_date=d["first"],
                           principal_kurus=pr, bank=bank)
        else:
            db.add_loan(desc, monthly, n, d["first"], pr, bank)
        return self._kredi_ayir()

    def _kredi_ayir(self):
        n = calc.kredi_kayitlarini_ayir(self._db)
        return {"mesaj": f"{n} eski kredi taksiti kaydı 'Hesaplar arası' yapıldı; taksitler kredinin ödeme planından sayılıyor."} if n else None

    def _f_etiket(self, k, ek):
        t = next((x for x in self._db.tags() if x["id"] == k), None)
        return {"baslik": "Etiketi düzenle" if t else "Yeni etiket", "alanlar": [
            _a("name", "Ad", t["name"] if t else ""),
            _a("color", "Renk", t["color"] if t else "#8b5cf6", "renk"),
            _a("kind", "Tür", t["kind"] if t else "her_ikisi", "secim",
               secenekler=[[a, b] for a, b in ETIKET_TUR.items()])]}

    def _k_etiket(self, k, d, ek):
        name = _metin(d, "name", "Etiket adı yaz.")
        try:
            if k:
                self._db.update_tag(k, name, d["color"], d["kind"])
            else:
                self._db.add_tag(name, d["color"], d["kind"])
        except Exception:
            raise Hata("Bu isimde bir etiket zaten var.") from None

    def _f_kural(self, k, ek):
        return {"baslik": "Otomatik etiket kuralı", "alanlar": [
            _a("pattern", "Açıklama içeriyorsa", ipucu="Açıklamada geçen kelime, ör. MIGROS"),
            _a("tag", "Bu etiketi ver", "", "secim", secenekler=self._etiket_sec(bos=None))]}

    def _k_kural(self, k, d, ek):
        self._db.add_rule(_metin(d, "pattern", "Bir kelime yaz."), int(d["tag"]))
        n = self._db.apply_rules_to_untagged()
        return {"mesaj": f"{n} etiketsiz kayıt bu kurala göre etiketlendi."} if n else None

    def _f_kisi(self, k, ek):
        p = next((x for x in self._db.people(include_inactive=True) if x["id"] == k), None)
        return {"baslik": "Kişiyi düzenle" if p else "Yeni kişi", "alanlar": [
            _a("name", "Ad", p["name"] if p else ""),
            _a("color", "Renk", p["color"] if p else "#22c55e", "renk")]}

    def _k_kisi(self, k, d, ek):
        name = _metin(d, "name", "Ad yaz.")
        if k:
            self._db.rename_person(k, name, d["color"])
        else:
            self._db.add_person(name, d["color"])

    # ---------- analiz: elle girilen listeler ayarlarda JSON, kimlik = listedeki sıra
    def _kalem(self, tur, k) -> dict:
        liste = self._db.get_json(analiz.LISTELER[tur], [])
        return liste[int(k)] if k not in (None, "") and 0 <= int(k) < len(liste) else {}

    def _kalem_yaz(self, tur, k, kayit):
        liste = self._db.get_json(analiz.LISTELER[tur], [])
        if k not in (None, "") and 0 <= int(k) < len(liste):
            liste[int(k)] = kayit
        else:
            liste.append(kayit)
        self._db.set_json(analiz.LISTELER[tur], liste)

    def _f_hedef(self, k, ek):
        h = self._kalem("hedef", k)
        return {"baslik": "Hedefi düzenle" if h else "Yeni hedef", "alanlar": [
            _a("ad", "Hedef", h.get("ad"), ipucu="ör. Tatil"),
            _a("tutar", "Hedef tutar (₺)", _yazi(h.get("tutar")), ipucu="ör. 50.000"),
            _a("biriken", "Şu ana kadar biriken (₺)", _yazi(h.get("biriken"))),
            _a("tarih", "Vade", h.get("tarih") or date.today().isoformat(), "tarih")]}

    def _k_hedef(self, k, d, ek):
        ad, tutar = _metin(d, "ad", "Hedefe bir ad yaz."), _tutar(d, "tutar")
        try:
            vade = date.fromisoformat(str(d.get("tarih") or "")).isoformat()
        except ValueError:
            raise Hata("Vade tarihini seç.") from None
        self._kalem_yaz("hedef", k, {"ad": ad, "tutar": tutar, "tarih": vade,
                                     "biriken": _tutar(d, "biriken", zorunlu=False, sifir=True) or 0})

    def _f_varlik(self, k, ek):
        v = self._kalem("varlik", k)
        return {"baslik": "Varlığı düzenle" if v else "Yeni varlık", "alanlar": [
            _a("tur", "Tür", v.get("tur", "USD"), "secim", secenekler=[[a, b] for a, b in analiz.BIRIMLER.items()]),
            _a("miktar", "Miktar (döviz birimi / gram)", _yazi(v.get("miktar")), ipucu="ör. 250,50")]}

    def _k_varlik(self, k, d, ek):
        if d.get("tur") not in analiz.BIRIMLER:
            raise Hata("Varlık türünü seç.")
        self._kalem_yaz("varlik", k, {"tur": d["tur"], "miktar": _tutar(d, "miktar")})

    def _f_kurlar(self, k, ek):
        oto = self._db.get_setting("acilista_kur", "1") == "1"
        return {"baslik": "Güncel kurlar", "not": "Uygulama her açılışta kurları internetten yeniler ve buradakilerin üstüne yazar. "
                "Kendi kurların kalsın istersen Sistem'den kapat." if oto else "Otomatik kur kapalı; buraya yazdığın kurlar kullanılır.", "alanlar": [
            _a(c, f"{ad} (₺)", _yazi(kur)) for c, ad, kur in analiz.varliklar(self._db)["kurlar"]]}

    def _k_kurlar(self, k, d, ek):
        kurlar = {c: _tutar(d, c, zorunlu=False, sifir=True) or 0 for c in analiz.BIRIMLER}
        self._db.set_json("kurlar", kurlar)
        self._db.set_setting("kur_zamani", "")

    def _f_brut(self, k, ek):
        return {"baslik": "Brüt maaş", "not": "Net maaş Sistem'deki aylık gelirdir. Aradaki fark maaş kesintisi sayılır.",
                "alanlar": [_a("brut", "Aylık brüt maaş (₺)", _yazi(int(self._db.get_setting("brut_gelir", "0") or 0)))]}

    def _k_brut(self, k, d, ek):
        brut = _tutar(d, "brut", zorunlu=False, sifir=True) or 0
        if brut and brut < int(self._db.get_setting("aylik_gelir", "0") or 0):
            raise Hata("Brüt maaş, Sistem'deki net gelirden küçük olamaz.")
        self._db.set_setting("brut_gelir", brut)

    def _f_hesap(self, k, ek):
        h, oto = self._kalem("hesap", k), calc.bank_accounts(self._db)
        ayni = analiz.elle_hesaplar(self._db)[int(k)]["ayni"] if h else False
        soru = [_a("ayni", f"Garanti **** {oto[0].account} ile aynı hesap mı?", "evet" if ayni else "hayir", "secim",
                   secenekler=[["hayir", "Hayır, başka bir hesap"], ["evet", "Evet, ikinci kez sayma"]])] if oto else []
        return {"baslik": "Hesabı düzenle" if h else "Yeni hesap", "alanlar": [
            _a("ad", "Hesap adı", h.get("ad"), ipucu="ör. Ziraat vadesiz"),
            _a("tur", "Tür", h.get("tur", "Banka"), "secim", secenekler=[[t, t] for t in HESAP_TUR]),
            _a("bakiye", "Güncel bakiye (₺)", _yazi(h.get("bakiye"))), *soru]}

    def _k_hesap(self, k, d, ek):
        self._kalem_yaz("hesap", k, {"ad": _metin(d, "ad", "Hesap adı yaz."),
                                     "tur": d["tur"] if d.get("tur") in HESAP_TUR else "Banka",
                                     "bakiye": _tutar(d, "bakiye", zorunlu=False, sifir=True) or 0,
                                     **({"ayni": d["ayni"] == "evet"} if d.get("ayni") else {})})

    def _k_grafik(self, k, d, ek):
        """Kullanıcının kendi grafiği. Pencereyi sayfa çizer (sayfalar.js: grafikDuzenle); satirlar: [[ad, tutar yazısı, renk]]."""
        ad, tur, satirlar = _metin(d, "ad", "Grafiğe bir ad yaz.")[:80], d.get("tur"), []
        if tur not in grafikler.TURLER_HEPSI:
            raise Hata("Grafik türünü seç.")
        for isim, tutar, renk in d.get("satirlar") or []:
            isim, tutar = str(isim).strip()[:60], str(tutar).strip()
            if not isim and not tutar:
                continue                                    # boş bırakılan satır
            if not isim:
                raise Hata(f"{tutar} tutarının adını yaz.")
            try:
                kurus = parse_tl(tutar)
            except (ValueError, OverflowError):
                raise Hata(f"{isim}: tutarı sayı olarak yaz (ör. 1.250,50).") from None
            if kurus < 0 and tur in ("pasta", "halka"):
                raise Hata(f"{isim}: pastada eksi tutar olmaz. Sütun ya da çizgi seç.")
            satirlar.append([isim, kurus, renk if re.fullmatch(r"#[0-9a-fA-F]{6}", str(renk)) else ""])
        if not any(s[1] for s in satirlar):
            raise Hata("En az bir satıra ad ve tutar yaz.")
        self._kalem_yaz("grafik", k, {"ad": ad, "tur": tur, "satirlar": satirlar[:60]})

    # ---------- plan ve takip
    def _tarih(self, d, ad="tarih") -> str:
        try:
            return date.fromisoformat(str(d.get(ad) or "")).isoformat()
        except ValueError:
            raise Hata("Tarihi seç.") from None

    def _f_maas(self, k, ek):
        db = self._db
        return {"baslik": "Maaş", "not": "Yeni gelir seçtiğin aydan itibaren geçerli olur; önceki aylar eski gelirle kalır. "
                "Eskiyi de düzeltmek için daha eski bir tarih seç.", "alanlar": [
            _a("gelir", "Aylık net gelir (₺)", _yazi(int(db.get_setting("aylik_gelir", "0") or 0))),
            _a("gun", "Maaş günü", tahmin._maas_gunu(db), "sayi", enaz=1, encok=31),
            _a("tarih", "Hangi aydan itibaren?", date.today().replace(day=1).isoformat(), "tarih"),
            _a("sonra", "O aydan sonra yazılmış gelirler", "koru", "secim",
               secenekler=[["koru", "Dursun (zamlar korunur)"], ["degistir", "Hepsi bu gelir olsun"]])]}

    def _k_maas(self, k, d, ek):
        bas = date.fromisoformat(self._tarih(d)) if d.get("tarih") else date.today()
        if bas > date.today():
            raise Hata("İleri bir tarih seçilemez; geliri, değiştiği ay gelince yaz.")
        calc.gelir_yaz(self._db, _tutar(d, "gelir", zorunlu=False, sifir=True) or 0, bas, d.get("sonra") == "koru")
        self._db.set_setting("maas_gunu", max(1, min(31, _sayi(d.get("gun")) or 1)))

    def _f_beklenen(self, k, ek):
        b = self._kalem("beklenen", k)
        return {"baslik": "Beklenen geliri düzenle" if b else "Beklenen gelir", "not": "Maaş dışında bir kez gelecek para: ikramiye, satış, iade.",
                "alanlar": [_a("ad", "Açıklama", b.get("ad"), ipucu="ör. İkramiye"), _a("tutar", "Tutar (₺)", _yazi(b.get("tutar"))),
                            _a("tarih", "Tarih", b.get("tarih") or date.today().isoformat(), "tarih")]}

    def _k_beklenen(self, k, d, ek):
        self._kalem_yaz("beklenen", k, {"ad": _metin(d, "ad", "Açıklama yaz."), "tutar": _tutar(d, "tutar"), "tarih": self._tarih(d)})

    def _f_butce(self, k, ek):
        b = self._kalem("butce", k)
        return {"baslik": "Bütçeyi düzenle" if b else "Yeni bütçe", "not": "Yalnızca senin payın sayılır. Sınırın %80'ine gelince Bu Ay ekranında uyarı çıkar.", "alanlar": [
            _a("etiket", "Etiket", b.get("etiket"), "secim", secenekler=self._etiket_sec(bos=None)),
            _a("tutar", "Aylık sınır (₺)", _yazi(b.get("tutar")), ipucu="ör. 5.000")]}

    def _k_butce(self, k, d, ek):
        etiket = _sayi(d.get("etiket"))
        if etiket is None:
            raise Hata("Etiket seç.")
        if any(b["etiket"] == etiket and i != _sayi(k) for i, b in enumerate(self._db.get_json("butceler", []))):
            raise Hata("Bu etiketin bütçesi zaten var; onu düzenle.")
        self._kalem_yaz("butce", k, {"etiket": etiket, "tutar": _tutar(d, "tutar")})

    def _f_abonelik(self, k, ek):
        a = self._kalem("abonelik", k) or {"ad": str(ek.get("kalip") or "").title(), **ek}
        return {"baslik": "Aboneliği düzenle" if k not in (None, "") else "Yeni abonelik",
                "not": "Banka kayıtlarında bu kelime geçen ödemeler aboneliğe sayılır; tutar son ödemeden güncellenir.", "alanlar": [
                    _a("ad", "Ad", a.get("ad"), ipucu="ör. Netflix"),
                    _a("kalip", "Açıklamada geçen kelime", a.get("kalip"), ipucu="boşsa ad kullanılır"),
                    _a("tutar", "Tutar (₺)", _yazi(a.get("tutar"))),
                    _a("dongu", "Dönem", a.get("dongu", "ay"), "secim", secenekler=[["ay", "Aylık"], ["yil", "Yıllık"]]),
                    _a("tarih", "Bir ödeme günü", a.get("tarih") or date.today().isoformat(), "tarih"),
                    _a("kullanim", "Kullanıyor musun?", "evet" if a.get("kullanim", True) else "hayir", "secim",
                       secenekler=[["evet", "Evet"], ["hayir", "Hayır, iptal etmeyi hatırlat"]])]}

    def _k_abonelik(self, k, d, ek):
        ad = _metin(d, "ad", "Aboneliğe bir ad yaz.")
        self._kalem_yaz("abonelik", k, {"ad": ad, "kalip": str(d.get("kalip") or "").strip() or ad, "tutar": _tutar(d, "tutar"),
                                        "dongu": "yil" if d.get("dongu") == "yil" else "ay", "tarih": self._tarih(d),
                                        "kullanim": d.get("kullanim") != "hayir"})

    def _f_iade(self, k, ek):
        i = self._kalem("iade", k)
        if ek.get("islem"):
            t = self._db.get_transaction(int(ek["islem"]))
            i = {"ad": t["description"], "kalip": analiz._kalip(t["description"]), "tutar": t["amount_kurus"]}
        return {"baslik": "Beklenen iadeyi düzenle" if k not in (None, "") else "İade bekliyorum",
                "not": "Aynı işletmeden iade kaydı gelince kendiliğinden eşleşir; eksik gelirse uyarı çıkar.", "alanlar": [
                    _a("ad", "Alışveriş", i.get("ad")),
                    _a("kalip", "Açıklamada geçen kelime", i.get("kalip"), ipucu="boşsa alışveriş adı kullanılır"),
                    _a("tutar", "Beklenen iade (₺)", _yazi(i.get("tutar"))),
                    _a("tarih", "İade istediğin gün", i.get("tarih") or date.today().isoformat(), "tarih")]}

    def _k_iade(self, k, d, ek):
        ad = _metin(d, "ad", "Alışverişi yaz.")
        self._kalem_yaz("iade", k, {"ad": ad, "kalip": str(d.get("kalip") or "").strip() or ad, "tutar": _tutar(d, "tutar"), "tarih": self._tarih(d)})

    def _f_kapat(self, k, ek):
        """Kişinin içinde bulunulan ayın sonuna kadarki borcunu tek hareketle sıfırlar; tutar değiştirilirse kısmi ödeme olur."""
        p = next(x for x in self._db.people(include_inactive=True) if x["id"] == k)
        borc = tahmin.kisi_bakiyeleri(self._db).get(k, 0)
        if not borc:
            raise Hata(f"{p['name']} ile aranızda bu ayın sonuna kadar borç yok.")
        kim = f"{p['name']} sana {fmt_tl(borc)} borçlu." if borc > 0 else f"Sen {p['name']} için {fmt_tl(-borc)} borçlusun."
        return {"baslik": "Borcu kapat", "kaydet": "Kapat", "not": kim + " Bu ayın sonuna kadar düşen paylar dahil, gelecek aylara düşecek paylar dahil değil.", "alanlar": [
            _a("amount", "Ödenen tutar (₺)", _yazi(abs(borc))), _a("date", "Tarih", date.today().isoformat(), "tarih"),
            _a("method", "Yöntem", "havale/EFT", "secim", secenekler=[[x, x] for x in ("nakit", "havale/EFT", "diğer")])]}

    def _k_kapat(self, k, d, ek):
        borc, tutar = tahmin.kisi_bakiyeleri(self._db).get(k, 0), _tutar(d, "amount")
        if tutar > abs(borc):
            raise Hata(f"Tutar borçtan büyük olamaz ({fmt_tl(abs(borc), decimals=True)}).")
        self._db.add_person_move(k, self._tarih(d, "date"), tutar, ALDIM if borc > 0 else VERDIM, d["method"], "Borç kapatma")

    def _f_ortak(self, k, ek):
        self._kisi_gerek()
        kisiler = self._db.people()
        return {"baslik": "Ortak harcama", "alanlar": [
            _a("description", "Açıklama", ipucu="ör. Akşam yemeği"), _a("amount", "Toplam tutar (₺)", ipucu="ör. 9.000"),
            _a("date", "Tarih", date.today().isoformat(), "tarih"), _a("tag", "Etiket", "", "secim", secenekler=self._etiket_sec()),
            _a("odeyen", "Kim ödedi?", "", "secim", secenekler=self._kisi_sec("Ben")),
            *[_a(f"k{p['id']}", p["name"], "hayir", "secim", secenekler=[["hayir", "Katılmadı"], ["evet", "Katıldı"]]) for p in kisiler]],
            "not": "Eşit bölünür. Farklı oran için sonra kayıtta 'Kişilere böl' kullan. Kartınla ödediğin ve mailden gelen harcamayı "
                   "buradan ekleme, iki kez sayılır; onu Borçlar → Kredi kartları'nda böl."}

    def _k_ortak(self, k, d, ek):
        """Ben ödediysem diğerlerinin payı bana borçtur. Başkası ödediyse yalnızca benim payım harcamadır ve ona borcumdur."""
        db = self._db
        ad, tutar, gun = _metin(d, "description", "Açıklama yaz."), _tutar(d, "amount"), self._tarih(d, "date")
        odeyen, tag = _sayi(d.get("odeyen")), _sayi(d.get("tag"))
        katilan = {p["id"] for p in db.people() if d.get(f"k{p['id']}") == "evet"} | ({odeyen} if odeyen else set())
        if not katilan:
            raise Hata("En az bir kişiyi 'Katıldı' yap.")
        pay = tutar // (len(katilan) + 1)
        if odeyen is None:
            i = db.add_transaction(gun, ad, tutar, HARCAMA, tag_id=tag)
            db.set_splits(PAY_ISLEM, i, {p: pay for p in katilan})
            return {"mesaj": f"Kişi başı {fmt_tl(pay, decimals=True)}. {len(katilan)} kişinin payı borcuna yazıldı."}
        db.add_transaction(gun, ad, pay, HARCAMA, tag_id=tag)
        db.add_person_move(odeyen, gun, pay, ALDIM, "diğer", f"{ad} (benim payımı ödedi)")
        return {"mesaj": f"Senin payın {fmt_tl(pay, decimals=True)}; ödeyen kişiye borcun olarak yazıldı."}

    def _f_kart(self, k, ek):
        c = self._db.card(k) if k else None
        return {"baslik": "Kartı düzenle" if c else "Yeni kart", "alanlar": [
            _a("no", "Kart (son 4 hane)", c["card"] if c else "", ipucu="son 4 hane", kilitli=bool(c)),
            _a("name", "Ad", c["name"] if c else "", ipucu="ör. Bonus, Shop&Fly"),
            _a("limit", "Kart limiti (₺)", _yazi(c["limit_kurus"]) if c else ""),
            _a("avail", "Kullanılabilir limit (₺)", ipucu="bankada gördüğün kullanılabilir limit (isteğe bağlı)"),
            _a("avail_date", "Bu bilginin tarihi", date.today().isoformat(), "tarih"),
            _a("ortak", "Limit ortak mı?", (c["shared_with"] if c else "") or "", "secim",
               secenekler=[["", "Ekstrelerden kendisi bulsun"], ["ayri", "Hayır, kendi limiti var"]]
               + [[x["card"], f"**** {x['card']} ile ortak"] for x in self._db.cards() if not c or x["card"] != c["card"]])],
            "not": "Kullanılabilir limiti yazarsan uygulama bu tarihten sonraki harcamaları düşerek güncel kalanı "
                   "hesaplar. Ekstre ya da bildirim maili geldikçe kendiliğinden güncellenir."}

    def _k_kart(self, k, d, ek):
        no = str(k or d.get("no") or "").strip()
        if not (len(no) == 4 and no.isdigit()):
            raise Hata("Kartın son 4 hanesini yaz.")
        limit = _tutar(d, "limit", zorunlu=False, sifir=True)
        avail = _tutar(d, "avail", zorunlu=False, sifir=True)
        ortak = str(d.get("ortak") or "") or None
        if not k and (eski := self._db.card(no)) and not eski["hidden"]:
            raise Hata("Bu kart zaten listede; onu seçip düzenle.")
        self._db.upsert_card(no, name=str(d.get("name") or "").strip() or None, limit_kurus=limit, hidden=0,
                             shared_with=ortak if ortak in {"ayri", *(x["card"] for x in self._db.cards())} - {no} else None)
        if avail is not None:
            self._db.upsert_card(no, avail_kurus=avail, avail_date=d["avail_date"], avail_source="elle")

    def _f_kart_odeme(self, k, ek):
        kartlar = [c for c in calc.card_statuses(self._db) if c.card_type == "kredi"]
        if not kartlar:
            raise Hata("Önce bir kredi kartı ekle.")
        c = next((c for c in kartlar if c.card == ek.get("kart")), kartlar[0])
        return {"baslik": "Kart borcu ödedim", "alanlar": [
            _a("kart", "Kart", c.card, "secim",
               secenekler=[[x.card, f"**** {x.card} {x.name}".strip() + (f" (ekstreden kalan {fmt_tl(x.statement_left)})" if x.statement_left else "")]
                           for x in kartlar]),
            _a("amount", "Ödenen tutar (₺)", _yazi(c.statement_left), ipucu="ör. 5.000"),
            _a("date", "Ödeme günü", date.today().isoformat(), "tarih")],
            "not": "Harcama sayılmaz; kartın borcu düşer, limiti açılır. Banka maili gelen ödemeler kendiliğinden yazılır, aynı ödeme "
                   "iki kez sayılmaz."}

    def _k_kart_odeme(self, k, d, ek):
        db = self._db
        no, tutar, gun = str(d.get("kart") or ""), _tutar(d, "amount"), self._tarih(d, "date")
        if no not in {c["card"] for c in db.cards()}:
            raise Hata("Kart seç.")
        if any(t["card"] == no and t["amount_kurus"] == tutar and abs((date.fromisoformat(t["date"]) - date.fromisoformat(gun)).days) <= 3
               for t in db.transactions(kind=KART_ODEMESI)):
            raise Hata("Bu karta aynı tutarda bir ödeme zaten kayıtlı (Kayıtlar ekranında görebilirsin).")
        db.add_transaction(gun, "Kart borcu ödemesi", tutar, KART_ODEMESI, card=no)
        durum = next(c for c in calc.card_statuses(db) if c.card == no)
        # bankanın limit bilgisi aynı günse ödemeyi bilmiyordur: limite eklenir
        # shortcut: banka o gün ödemeyi görmüşse borç bir sonraki limit mailine kadar düşük görünür
        for c in db.cards():
            if c["card"] in (no, *durum.shared) and c["avail_kurus"] is not None and c["avail_date"] == gun:
                db.upsert_card(c["card"], avail_kurus=min(c["avail_kurus"] + tutar, c["limit_kurus"] or 10**15))
        kalan = durum.statement_left
        return {"mesaj": f"**** {no} kartına {fmt_tl(tutar, decimals=True)} ödeme yazıldı."
                         + (f" Ekstreden kalan {fmt_tl(kalan)}." if kalan else "")}

    def _f_avans(self, k, ek):
        acc = next((a for a in self._db.advances() if a["id"] == k), None)
        alanlar = [_a("name", "Ad", acc["name"] if acc else "Açık avans"),
                   _a("bank", "Banka", acc["bank"] if acc else "Garanti BBVA"),
                   _a("limit", "Limit (₺)", _yazi(acc["limit_kurus"]) if acc else ""),
                   _a("rate", "Aylık faiz (%)", (acc["monthly_rate"] or 0) if acc else 0, "sayi",
                      enaz=0, encok=20, adim=0.01)]
        if not acc:
            alanlar.append(_a("debt", "Güncel borç (₺)", ipucu="şu anki borç, yoksa boş bırak"))
        return {"baslik": "Avans hesabını düzenle" if acc else "Yeni avans hesabı", "alanlar": alanlar}

    def _k_avans(self, k, d, ek):
        db = self._db
        name, limit = _metin(d, "name", "Ad yaz."), _tutar(d, "limit")
        rate = float(d.get("rate") or 0) or None
        bank = str(d.get("bank") or "").strip()
        if k:
            db.update_advance(k, name=name, bank=bank, limit_kurus=limit, monthly_rate=rate)
            return
        debt = _tutar(d, "debt", zorunlu=False, sifir=True)
        acc = db.add_advance(name, limit, bank or "Banka", rate)
        if debt:
            db.add_advance_move(acc, date.today().isoformat(), debt, AVANS_KULLANIM, "Başlangıç borcu")

    def _f_avans_hareket(self, k, ek):
        if ek.get("hesap") is None:
            raise Hata("Önce '+ Avans hesabı' ile hesabını tanımla.")
        return {"baslik": "Avans kullanımı" if ek.get("tur") == AVANS_KULLANIM else "Avansa ödeme", "alanlar": [
            _a("kind", "Tür", ek.get("tur") or AVANS_KULLANIM, "secim",
               secenekler=[[AVANS_KULLANIM, "Kullandım (borç artar)"], [AVANS_ODEME, "Ödedim (borç düşer)"]]),
            _a("amount", "Tutar (₺)"), _a("date", "Tarih", date.today().isoformat(), "tarih"), _a("note", "Not")]}

    def _k_avans_hareket(self, k, d, ek):
        self._db.add_advance_move(int(ek["hesap"]), d["date"], _tutar(d, "amount"), d["kind"],
                                  str(d.get("note") or "").strip() or None)

    def _bol_hedef(self, hedef, k):
        """(toplam kuruş, başlık, aylık mı) — bölünecek işlem / taksit / kredi."""
        db = self._db
        if hedef == PAY_ISLEM:
            t = db.get_transaction(k)
            return t["amount_kurus"], f"{_tr(t['date'])} {t['description']}", False
        if hedef == PAY_TAKSIT:
            pl = next(p for p in db.plans() if p["id"] == k)
            return pl["monthly_kurus"], f"{pl['description']} ({pl['count']} taksit)", True
        ln = next(x for x in db.loans() if x["id"] == k)
        return ln["monthly_kurus"], f"{ln['bank']} - {ln['description']}", True

    def _f_bol(self, k, ek):
        self._kisi_gerek()
        total, title, aylik = self._bol_hedef(ek["hedef"], k)
        current = {s["person_id"]: s["amount_kurus"] for s in self._db.splits(ek["hedef"], k)}
        return {"baslik": "Kişilere böl", "toplam": total,      # toplam: sayfa "Bana kalan"ı canlı gösterir
                "not": f"{title}\n{'Aylık tutar' if aylik else 'Tutar'}: {fmt_tl(total, True)}"
                       + ("\nYazdığın tutarlar her ay için geçerlidir." if aylik else ""),
                "alanlar": [_a(str(p["id"]), p["name"], _yazi(current.get(p["id"])), ipucu="0")
                            for p in self._db.people()]}

    def _k_bol(self, k, d, ek):
        total = self._bol_hedef(ek["hedef"], k)[0]
        vals = {int(pid): _tutar(d, pid, sifir=True) for pid in d if str(d[pid]).strip()}
        if sum(vals.values()) > total:
            raise Hata("Payların toplamı tutarı geçemez.")
        self._db.set_splits(ek["hedef"], k, vals)

    def _f_ata(self, k, ek):
        self._kisi_gerek()
        return {"baslik": "Kişiye ata", "alanlar": [
            _a("person", "Kimin?", "", "secim", secenekler=self._kisi_sec("Ben (kimseye atanmasın)"))]}

    def _k_ata(self, k, d, ek):
        return self.ata(ek["hedef"], ek["ids"], _sayi(d.get("person")))

    def _f_toplu_etiket(self, k, ek):
        return {"baslik": "Etiket ver", "alanlar": [_a("tag", "Etiket", "", "secim", secenekler=self._etiket_sec())]}

    def _k_toplu_etiket(self, k, d, ek):
        for i in ek["ids"]:
            self._db.update_transaction(i, tag_id=_sayi(d.get("tag")))
        return self._ogren()

    def _f_tasi(self, k, ek):
        self._kisi_gerek()
        return {"baslik": "Kime verdin?", "alanlar": [
            _a("person", "Kişi", "", "secim", secenekler=self._kisi_sec(bos=None))],
            "not": "Seçili havale / nakit çekim kayıtları bu kişiye 'para verdim' hareketi olarak taşınır."}

    def _k_tasi(self, k, d, ek):
        db = self._db
        rows = [db.get_transaction(i) for i in ek["ids"]]
        rows = [t for t in rows if t and calc.can_move_to_person(t["kind"], t["description"])]
        if not rows:
            raise Hata("Yalnızca giden havale ya da nakit çekim kayıtları kişiye taşınabilir.")
        para = calc.paracardlar(db)
        hesaptan = lambda t: t["card"] in para or (t["source"] == "mail" and not t["card"])      # noqa: E731
        for t in rows:
            method = "havale/EFT" if "havale" in t["description"].lower() else "nakit"
            db.add_person_move(int(d["person"]), t["date"], t["amount_kurus"], VERDIM, method, t["description"],
                               uid=f"{'tx' if hesaptan(t) else 'tx-elle'}:{t['uid']}")      # tx: banka bakiyesinden düşer (calc.bank_accounts)
            db.delete_transaction(t["id"])
        skipped = len(ek["ids"]) - len(rows)
        return {"mesaj": f"{len(rows)} kayıt kişiye 'para verdim' olarak taşındı."
                + (f" {skipped} kayıt havale/nakit çekim olmadığı için atlandı." if skipped else "")}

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

    # ================================================================ eylemler
    def kural_ekle(self, kalip, etiket):
        """Analiz'deki öneriyi kurala çevirir; sonraki harcamalar kendiliğinden etiketlenir."""
        self._db.add_rule(str(kalip), int(etiket))
        n = self._db.apply_rules_to_untagged()
        return {"mesaj": f"Kural eklendi, {n} etiketsiz kayıt da etiketlendi." if n else "Kural eklendi."}

    def yoksay(self, anahtar):
        """Öneri ya da şüpheyi bir daha göstermez."""
        takip.yoksay(self._db, str(anahtar))

    def senaryo(self, d):
        """Kaydetmeden dener: alışveriş sonraki 6 ayı nasıl değiştirir."""
        tutar, n = _tutar(d, "tutar"), max(1, min(60, _sayi(d.get("taksit")) or 1))
        r = tahmin.senaryo(self._db, tutar, n, date.fromisoformat(self._tarih(d)))
        dusuk = min(r, key=lambda s: s["sonra"])
        return {"metin": f"{d.get('ad') or 'Alışveriş'}: ayda {fmt_tl(tutar // n)}, {n} ay. "
                         + (f"{dusuk['ay']} sonunda {fmt_tl(-dusuk['sonra'])} açık görünüyor." if dusuk["sonra"] < 0
                            else f"6 ay içinde en düşük {dusuk['ay']} sonunda {fmt_tl(dusuk['sonra'])} kalıyor."),
                "tablo": _t(["Ay", "Şimdiki plan", "Bu alışveriş", "Alırsan elde kalan"],
                            [[s["ay"], s["simdi"], -s["taksit"], s["sonra"]] for s in r], para=(1, 2, 3))}

    def borc_kapat(self, d):
        ln = next((x for x in self._db.loans() if x["id"] == _sayi(d.get("kredi"))), None)
        if ln is None:
            raise Hata("Önce bir kredi seç.")
        r = tahmin.borc_kapat(ln, _tutar(d, "ek"))
        bit = "Kredi tamamen kapanır" if not r["yeni_ay"] else f"Kredi {r['erken']} ay erken biter ({r['kalan_taksit']} yerine {r['yeni_ay']} taksit)"
        return {"metin": f"{fmt_tl(r['ek'])} ara ödeme ile: {bit}. "
                         + (f"Yaklaşık {fmt_tl(r['kazanc'])} faiz ödemezsin." if r["oran"]
                            else "Çekilen tutar yazılı olmadığı için faiz kazancı hesaplanamadı; Krediler'den ekle.")}

    def rapor(self, yil, ay, tur):
        """tur: xlsx | csv | html (html: açılan sayfadan Yazdır > PDF olarak kaydet)."""
        if tur not in ("xlsx", "csv", "html"):
            raise Hata("Bilinmeyen rapor türü.")
        yol = export_dir() / f"Analiz-{int(yil):04d}-{int(ay):02d}.{tur}"
        try:
            yol.write_bytes(rapor.uret(self._db, int(yil), int(ay), tur))
        except PermissionError:
            raise Hata("Dosya şu an açık. Kapatıp tekrar dene.") from None
        try:
            os.startfile(str(yol))
        except Exception:
            pass
        return {"mesaj": f"Kaydedildi:\n{yol}", "dosya": str(yol)}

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

    def ata(self, hedef, ids, kisi=None):
        """İşlemi, taksit planını ya da krediyi tek kişiye verir; kisi boşsa 'bana al'. Bölme silinir."""
        db = self._db
        for i in ids or []:
            if hedef == PAY_ISLEM:
                db.clear_splits(PAY_ISLEM, i)
                db.update_transaction(i, person_id=kisi)
            elif hedef == PAY_KREDI:
                db.set_splits(PAY_KREDI, i, {kisi: self._bol_hedef(hedef, i)[0]} if kisi else {})
            else:
                db.clear_splits(PAY_TAKSIT, i)
                db.update_plan(i, person_id=kisi)

    def kisi_arsiv(self, pid):
        p = next(x for x in self._db.people(include_inactive=True) if x["id"] == pid)
        self._db.archive_person(pid, active=not p["active"])

    def kisi_dokum(self, kisi, yil, ay):
        """Kişiler tablosundaki "Toplam borç"un sağlaması: nakit, kart ve kredi kalemleri tek tek, altta toplam."""
        db = self._db
        bolum = lambda ad, satirlar, bas=("Tarih", "Tür", "Açıklama", "Tutar"), son=3: {      # noqa: E731
            "ad": ad, "toplam": sum(r[son] for r in satirlar), "tablo": _t(list(bas), satirlar, para=(son,), tarih=(0,) if son == 3 else ())}
        if kisi == BEN:
            b = tahmin.benim_borcum(db)
            return {"ad": "Ben", "toplam": b["toplam"],
                    "not": "Bankalara ve kişilere olan bugünkü borcun; üstünden kişilerin payları düşülür.",
                    "bolumler": [bolum("Sağlama", b["satirlar"], ("Kalem", "Tutar"), 1)],
                    "ayrinti": [bolum(ad, satir, ("Borç", "Kalan"), 1) for ad, satir in tahmin.borc_dokumu(db) if satir]}
        p = next((x for x in db.people(include_inactive=True) if x["id"] == kisi), None)
        if p is None:
            raise Hata("Bu kişi artık yok.")
        son = month_bounds(int(yil), int(ay))[1]
        hepsi = sorted((e for e in calc.person_entries(db) if e.person_id == kisi), key=lambda e: e.date, reverse=True)
        satir = lambda e: [e.date, KISI_TUR[e.kind], e.description, e.amount]      # noqa: E731
        bugune = [e for e in hepsi if e.date <= son]
        gruplar = [("Nakit: verdiğin para ve adına ödediklerin", lambda e: e.grup == "nakit" and e.kind != "aldim"),
                   ("Kredi payları", lambda e: e.grup == "kredi"), ("Kart: harcama ve taksit payları", lambda e: e.grup == "kart"),
                   ("Geri ödedikleri", lambda e: e.kind == "aldim")]
        gelecek = [satir(e) for e in reversed(hepsi) if e.date > son]
        return {"ad": p["name"], "toplam": sum(e.amount for e in bugune), "not": f"{month_label(int(yil), int(ay))} sonuna kadar.",
                "bolumler": [bolum(ad, [satir(e) for e in bugune if uyar(e)]) for ad, uyar in gruplar],
                "ayrinti": [bolum("Sonraki aylara düşecek paylar (toplama dahil değil)", gelecek)] if gelecek else []}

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

    def kurallari_uygula(self):
        return {"mesaj": f"{self._db.apply_rules_to_untagged()} kayıt etiketlendi."}

    def mail_yoksay(self, review_id):
        self._db.set_review_status(review_id, "yoksayildi")

    def hesapla(self, d):
        return {"metin": hesapla_metin(d)}

    def paylas(self, kisi=None, ids=None):
        db = self._db
        ad = db.get_setting("kullanici_adi") or "Ben"
        if kisi is not None:
            person = next(p for p in db.people(include_inactive=True) if p["id"] == kisi)
            if not db.get_setting("kullanici_adi"):
                raise Hata("Önce Sistem'den adını yaz; karşı taraf borcu bu adla görür.")
            data = share_file.build_share(db, ad, person_id=kisi)
            dosya = f"{person['name']}-paylasim.fstudio"
        else:
            data = share_file.build_share(db, ad, tx_ids=[i for i in ids or [] if i is not None])
            dosya = "paylasim.fstudio"
        if not data["items"] and not data["moves"]:
            raise Hata("Paylaşılacak kayıt yok.")
        path = self._dosya(True, dosya, FSTUDIO)
        if not path:
            return {}
        return {"mesaj": f"Kaydedildi: {share_file.write_share(data, path)}\nBu dosyayı WhatsApp vb. ile gönder; "
                         "karşı taraf Kayıtlar > İçe aktar ile açar."}

    def ice_aktar(self):
        path = self._dosya(False, tur=FSTUDIO)
        if not path:
            return {}
        try:
            added, dup = share_file.import_share(self._db, share_file.read_share(path))
        except Exception as e:
            raise Hata(f"Dosya okunamadı: {e}") from None
        return {"mesaj": f"{added} kayıt eklendi" + (f", {dup} kayıt zaten vardı." if dup else ".")}

    # ---------- başka bankanın Excel / CSV dökümü: dosya seç -> pencerede sütunları denetle (banka_onizle) -> aktar
    def banka_dosyasi_sec(self):
        yol = self._dosya(False, tur=BANKA_DOSYASI)
        if not yol:
            return {}
        try:
            self._banka = (Path(yol).name, banka_dosyasi.oku(yol))
        except (OSError, ValueError) as e:
            raise Hata(str(e) if isinstance(e, ValueError) else f"Dosya okunamadı: {e.strerror or e}") from None
        return {"secildi": True}

    def _banka_satir(self) -> list:
        if not self._banka:
            raise Hata("Önce banka dosyasını seç.")
        return self._banka[1]

    def _f_banka(self, k, ek):
        """Aynı başlıklı dosya daha önce aktarıldıysa sütunlar o seferki gibi gelir."""
        satirlar = self._banka_satir()
        bas = banka_dosyasi.basliklar(satirlar)
        d = {"banka": "", "kart": "", **banka_dosyasi.tahmin(satirlar), **self._db.get_json("banka_dosyalari", {}).get("|".join(bas), {})}
        sutun = [[i, b] for i, b in enumerate(bas)]
        return {"baslik": f"Banka dosyası aktar: {self._banka[0]}", "kaydet": "Aktar", "alanlar": [
            _a("banka", "Banka", d["banka"], ipucu="ör. Yapı Kredi"),
            _a("tur", "Dosyada ne var?", d["tur"], "secim", secenekler=[[a, b] for a, b in banka_dosyasi.TURLER.items()]),
            _a("kart", "Kartın son 4 hanesi", d["kart"], ipucu="yalnızca kredi kartı dökümünde"),
            _a("tarih", "Tarih sütunu", d["tarih"], "secim", secenekler=sutun),
            _a("aciklama", "Açıklama sütunu", d["aciklama"], "secim", secenekler=sutun),
            _a("tutar", "Tutar (ya da çıkan para) sütunu", d["tutar"], "secim", secenekler=sutun),
            _a("giren", "Giren para sütunu", d["giren"], "secim", secenekler=[["", "— Ayrı sütun yok —"], *sutun])]}

    def _banka_oku(self, d) -> tuple[dict, list[dict], int]:
        """Penceredeki seçimler -> (seçimler, kayıtlar, okunamayan satır)."""
        satirlar, en = self._banka_satir(), len(self._banka_satir()[0])
        try:
            sec = {a: int(d[a]) for a in ("tarih", "aciklama", "tutar")}
            sec["giren"] = int(d["giren"]) if d.get("giren") not in ("", None) else ""
        except (KeyError, ValueError):
            raise Hata("Sütunları seç.") from None
        if not all(0 <= i < en for i in sec.values() if i != "") or d.get("tur") not in banka_dosyasi.TURLER:
            raise Hata("Sütunları seç.")
        if len(set(sec.values())) < 4:
            raise Hata("Her alan için ayrı bir sütun seç.")
        sec |= {"tur": d["tur"], "banka": str(d.get("banka") or "").strip(), "kart": ""}
        if "GARANTI" in _norm(sec["banka"]):
            raise Hata("Garanti BBVA kayıtları mailden geliyor; dosyadan da aktarırsan çift olur.")
        if sec["tur"] != banka_dosyasi.HESAP:
            sec["kart"] = str(d.get("kart") or "").strip()
            if not re.fullmatch(r"[0-9]{4}", sec["kart"]):
                raise Hata("Kartın son 4 hanesini yaz.")
        return sec, *banka_dosyasi.onizle(self._db, satirlar, sec)

    def banka_onizle(self, d):
        _, kayitlar, okunamayan = self._banka_oku(d)
        yeni = [k for k in kayitlar if k["durum"] == banka_dosyasi.YENI]
        cikan, giren = (sum(abs(k["miktar"]) for k in yeni if (k["miktar"] < 0) == eksi) for eksi in (True, False))
        return {"yeni": len(yeni), "ozet": f"{len(yeni)} yeni kayıt: çıkan {fmt_tl(cikan)}, giren {fmt_tl(giren)}."
                + (f" {len(kayitlar) - len(yeni)} kayıt atlanacak." if len(kayitlar) > len(yeni) else "")
                + (f" {okunamayan} satır okunamadı." if okunamayan else ""),
                "tablo": _t(["Tarih", "Açıklama", "Tür", "Tutar", "Durum"],
                            [[k["tarih"], k["ad"], TURLER[k["tur"]], k["miktar"], k["durum"]] for k in kayitlar], para=(3,), tarih=(0,))}

    def _k_banka(self, k, d, ek):
        """Sütun seçimi, sonraki dosya için başlıklarıyla birlikte hatırlanır. Aktarma, silme gibi kısa süre geri alınabilir."""
        db = self._db
        sec, kayitlar, _ = self._banka_oku(d)
        if not sec["banka"]:
            raise Hata("Bankanın adını yaz.")
        if not any(x["durum"] == banka_dosyasi.YENI for x in kayitlar):
            raise Hata("Aktarılacak yeni kayıt yok.")
        kopya = db.kopya()
        n = banka_dosyasi.yaz(db, kayitlar)
        bilinen = db.get_json("banka_dosyalari", {})
        db.set_json("banka_dosyalari", {**bilinen, "|".join(banka_dosyasi.basliklar(self._banka[1])): sec})
        self._banka = None
        self._geri = (kopya, db._surum(), time.monotonic())
        return {"geri": f"{n} kayıt eklendi."}

    def excel(self, yil, ay):
        path = export_dir() / f"FinansStudio-{int(yil):04d}-{int(ay):02d}.xlsx"
        try:
            excel_export.export_month(self._db, int(yil), int(ay), path)
        except PermissionError:
            raise Hata("Dosya şu an Excel'de açık. Kapatıp tekrar dene.") from None
        try:
            os.startfile(str(path))       # Windows'ta dosyayı açar
        except Exception:
            pass
        return {"mesaj": f"Kaydedildi:\n{path}"}

    # ---------- ayarlar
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

    # ---------- Tema sayfası (arayuz/tema.js; RGB Studio'nun Tema sayfasıyla aynı)
    def temalar(self):
        kutu = lambda ad, t, benim: {"ad": ad, "t": tema.theme_full(t), "benim": benim}      # noqa: E731
        sirali = lambda d: sorted(d, key=yazitipi.sirala_anahtari)      # noqa: E731
        benim = self._temalarim()
        return {"secili": self._tema_adi(), "anahtarlar": [list(k) for k in tema.THEME_KEYS if k[0] != "heading"],
                "temalar": [kutu(ad, tema.BUILTIN_THEMES[ad], False) for ad in sirali(tema.BUILTIN_THEMES)]
                + [kutu(ad, benim[ad], True) for ad in sirali(benim)],
                "fontlar": yazitipi.liste(), "font_dosyalari": yazitipi.eklenenler(), "we": bool(renk_uyumu.we_klasoru() or duvar.klasorler())}

    def renk_uyumu(self):
        """Tema > Renk uyumu: vurgu renkleri masaüstündeki Wallpaper Engine duvar kağıdına uyar (theme/renk_uyumu.py)."""
        kaynak = self._db.get_setting("renk_kaynak") or ""
        return {"kaynak": kaynak, "we": bool(renk_uyumu.we_klasoru()), "renk": bool(kaynak and renk_uyumu.masaustu_rengi()),
                "gorunum": self._gorunum()}

    def renk_kaynak(self, k):
        if k not in ("", "duvar"):
            raise Hata("Bilinmeyen renk kaynağı.")
        self._db.set_setting("renk_kaynak", k)
        return self.renk_uyumu()

    def tema_uygula(self, ad):
        self._db.set_setting("tema", ad)
        return self._gorunum()

    def tema_onizle(self, taslak):
        """Kaydetmeden görünüm (kaydırıcı sürüklenirken); taslak yoksa kayıtlı görünüm."""
        return self._gorunum(taslak)

    def tema_kaydet(self, eski, ad, renkler):
        """Kendi temasını yazar (eski None: yeni tema) ve uygular."""
        ad, benim = str(ad or "").strip()[:40], self._temalarim()
        if not ad:
            raise Hata("Temaya bir ad ver.")
        if ad in tema.BUILTIN_THEMES or ad in tema.ALIASES or (ad in benim and ad != eski):
            raise Hata("Bu adla bir tema zaten var, başka bir ad seç.")
        gallery.save_theme(ad, renkler)
        if eski and eski != ad and eski in benim:
            gallery.delete_theme(eski)
        return self.tema_uygula(ad)

    def tema_sil(self, ad):
        if ad in self._temalarim():
            gallery.delete_theme(ad)
        return self.tema_uygula(self._tema_adi())

    def tema_kod(self, ad):
        return tema.theme_to_code(ad, self._tema_renk(ad))

    def tema_ice(self, metin):
        """Paylaşım kodundan / dosya içeriğinden tema ekler: {"ad"}."""
        try:
            temel, renkler = tema.theme_from_text(metin)
        except ValueError as e:
            raise Hata(f"Tema eklenemedi: {e}") from None
        dolu = {*tema.BUILTIN_THEMES, *tema.ALIASES, *self._temalarim()}
        ad, n = temel, 2
        while ad in dolu:
            ad, n = f"{temel} {n}", n + 1
        gallery.save_theme(ad, renkler)
        return {"ad": ad}

    def tema_dosyadan(self):
        path = self._dosya(False, tur=("Tema (*.json)",))
        if not path:
            return None
        try:
            return self.tema_ice(Path(path).read_text(encoding="utf-8")[:200000])
        except (OSError, UnicodeDecodeError) as e:
            raise Hata(f"Dosya okunamadı: {e}") from None

    def tema_dosyaya(self, ad):
        path = self._dosya(True, ("".join(c for c in ad if c.isalnum() or c in " -_").strip() or "tema") + ".rgbtema.json", ("Tema (*.json)",))
        if not path:
            return None
        veri = {"rgb_studio_tema": 1, "name": ad, "colors": self._tema_renk(ad)}
        try:
            Path(path).write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as e:
            raise Hata(f"Tema kaydedilemedi: {e}") from None
        return {"yol": path}

    def font_ekle(self):
        path = self._dosya(False, tur=("Yazı tipi (*.ttf;*.otf;*.woff;*.woff2)",))
        if not path:
            return None
        try:
            return {"ad": yazitipi.ekle(path)}
        except (OSError, ValueError) as e:
            raise Hata(f"Yazı tipi eklenemedi: {e}") from None

    def duvar_kagitlari(self):
        """Wallpaper Engine kütüphanesi (Tema > Arka plan > Wallpaper Engine penceresi)."""
        return sorted((self._duvar(k, d) for k, d in duvar.liste().items()), key=lambda d: yazitipi.sirala_anahtari(d["ad"]))

    def duvar_yolu(self):
        return {"yol": "\n".join(duvar.klasorler()), "ozel": bool(duvar.OZEL)}

    def duvar_yolu_sec(self, varsayilan):
        """Wallpaper Engine klasörünü kullanıcı seçer (varsayilan: yeniden Steam'den bulunur)."""
        yol = ""
        if not varsayilan:
            secilen = self._klasor_sec()
            if not secilen:
                return None
            yol = duvar.coz(secilen)
            if not yol:
                raise Hata("Bu klasörde Wallpaper Engine duvar kağıdı bulunamadı.")
        duvar.OZEL = yol
        self._db.set_setting("we_path", yol)
        duvar.liste()
        return {"gorunum": self._gorunum()}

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

    def _yedekle(self, koru=None):
        """Yedek alır, seçildiyse ikinci klasöre de kopyalar -> (yol, kopya hatası). Kopya hatası asıl işi durdurmaz."""
        yol = self._db.backup(backup_dir(), koru=koru)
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
        if Path(yol).resolve() == backup_dir().resolve():
            raise Hata("Yedekler zaten bu klasöre alınıyor. Başka bir disk, USB ya da bulut klasörü seç.")
        try:
            hedef = self._db.backup_copy(self._db.backup(backup_dir()), Path(yol))
        except OSError as e:
            raise Hata(f"Bu klasöre yazılamadı: {e.strerror or e}") from None
        self._db.set_setting("yedek_klasoru", yol)
        return {"mesaj": f"Yedekler artık buraya da kopyalanacak. İlk kopya:\n{hedef}"}

    def yedek_klasoru_birak(self):
        self._db.set_setting("yedek_klasoru", "")
        return {"mesaj": "Yedekler artık ikinci klasöre kopyalanmayacak. Oradaki yedekler silinmedi."}

    def geri_yukle(self):
        path = self._dosya(False, tur=("Yedek (*.db;*.kasa)",), klasor=str(backup_dir()))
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

    # ---------- açılış parolası: veri dosyası ve yedekler aynı parolayla şifrelenir (data/kasa.py)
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
            raise Hata(f"{e} Yedekler: {backup_dir()}") from None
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
        klasorler = [backup_dir(), export_dir(), *([Path(ikinci)] if ikinci else [])]      # Belgeler: kaldırmanın son yedeği
        eski = db.path.with_suffix(".db")
        return ([eski] if eski.exists() else []) + [p for k in klasorler for p in db.yedekler(k) if p.suffix == ".db"]

    def sifresiz_sil(self):
        """Onay sayfada, dosyalar adıyla gösterilerek alınır. Önce şifreli yedek alınır: eldeki tek yedekler gitmesin."""
        silinecek = self._sifresizler()
        if not silinecek:
            return {}
        self._db.backup(backup_dir())
        kalan = []
        for p in silinecek:
            try:
                p.unlink(missing_ok=True)
            except OSError as e:
                kalan.append(f"{p}: {e.strerror or e}")
        if kalan:
            raise Hata("Silinemeyenler var:\n" + "\n".join(kalan))
        return {"mesaj": f"{len(silinecek)} şifresiz kopya silindi, yerine şifreli bir yedek alındı."}

    # ---------- ağ işleri (kilidi kendileri alır: ağ beklerken arayüz donmasın)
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


def _kaydet_hata():
    try:
        with (data_dir() / "hata.log").open("a", encoding="utf-8") as f:
            f.write(traceback.format_exc() + "\n")
    except Exception:
        pass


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

KILITSIZ = {"mail_cek", "mail_ilerleme", "kur_cek", "guncelleme_bak", "guncelle"}
for _ad, _f in list(vars(Kopru).items()):
    if callable(_f) and not _ad.startswith("_") and _ad not in KILITSIZ:
        setattr(Kopru, _ad, _kilitli(_f))


def _parola_ister(f):
    @functools.wraps(f)
    def sarili(self, *a, **k):
        return f(self, *a, **k) if self._kapali is None else {"hata": "Önce açılış parolasını gir."}
    return sarili


for _ad, _f in list(vars(Kopru).items()):
    if callable(_f) and not _ad.startswith("_") and _ad not in KAPALIYKEN_ACIK:
        setattr(Kopru, _ad, _parola_ister(_f))
