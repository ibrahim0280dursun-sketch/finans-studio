"""Ekranların ortak parçaları: hata türü, tablo ve form alanı biçimi, girilen değeri okuma, kişi / etiket seçenekleri."""

import traceback
from datetime import date

from app.data import analiz, calc, tahmin
from app.data.money import fmt_tl, parse_tl
from app.paths import data_dir

BEN = "ben"        # Kişiler tablosunda kullanıcının kendi satırı
IPUCU = ("yazi", "soru", "gizli")        # açıklamaların görünümü (ortak.css: body[data-ipucu])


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


def _kaydet_hata():
    try:
        with (data_dir() / "hata.log").open("a", encoding="utf-8") as f:
            f.write(traceback.format_exc() + "\n")
    except Exception:
        pass


class Ortak:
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

    # Elle girilen listeler ayarlarda JSON durur, kimlik = listedeki sıra (analiz.LISTELER)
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

    def _tarih(self, d, ad="tarih") -> str:
        try:
            return date.fromisoformat(str(d.get(ad) or "")).isoformat()
        except ValueError:
            raise Hata("Tarihi seç.") from None
