"""HTML arayüzün Python tarafı (pywebview js_api): sayfadaki JavaScript'in çağırdığı yöntemler.

Üç genel kapı var, gerisi tek tek eylemler:
  sayfa(ad, yıl, ay, seçim)        -> o ekranın bütün verisi (`_s_<ad>`)
  form(ad, kimlik, ek)             -> pencerede gösterilecek alanlar (`_f_<ad>`)
  kaydet(ad, kimlik, değerler, ek) -> doğrular ve yazar (`_k_<ad>`)
Yalnızca JSON değer alır / döndürür; hata `{"hata": metin}` olarak döner. Alt çizgisiz her yöntem sayfaya açıktır.
pywebview her çağrıyı ayrı iş parçacığında yapar: bütün yöntemler tek kilitle sıraya girer (SQLite bağlantısı tek).
"""

import functools
import json
import os
import threading
import traceback
from datetime import date
from pathlib import Path

from app import VERSION, updater
from app.data import analiz, calc, tahmin, takip
from app.data.db import (ALDIM, AVANS_KULLANIM, AVANS_ODEME, HARCAMA, IADE, ODEME, PAY_ISLEM, PAY_KREDI,
                         PAY_TAKSIT, TURLER, VERDIM, Database, _norm)
from app.data.money import fmt_tl, month_bounds, month_label, parse_tl
from app.mail import imap_client
from app.mail.sync import import_mails
from app.paths import backup_dir, data_dir, export_dir
from app.secrets_store import Secrets
from app.share import excel_export, rapor, share_file
from app.theme import gallery
from app.theme.themes import ALIASES, BUTTON_DEFAULTS, CUSTOM, PALETTE_KEYS, THEMES, palette, theme_names

SAYFALAR = (("buay", "Bu Ay"), ("plan", "Plan"), ("takip", "Takip"), ("analiz", "Analiz"), ("borclar", "Borçlar"), ("kartlar", "Kredi kartları"), ("krediler", "Krediler"),
            ("kisiler", "Kişiler"), ("kayitlar", "Kayıtlar"), ("etiketler", "Etiketler"), ("ayarlar", "Ayarlar"))
# tema rengi -> arayuz/stil.css değişkeni (RGB Studio ile aynı adlar)
CSS_VARS = {"bg": "--zemin", "card": "--kart", "surface": "--yuzey", "line": "--cizgi", "accent": "--vurgu",
            "text": "--yazi", "danger": "--tehlike", "success": "--onay"}
ETIKET_TUR = {"her_ikisi": "Harcama ve ödeme", "harcama": "Harcama", "odeme": "Ödeme"}
KISI_TUR = {"harcama": "Harcama", "iade": "İade", "taksit": "Taksit", "kredi": "Kredi payı",
            "verdim": "Para verdim", "aldim": "Ödeme (geri aldım)"}
DONEMLER = ["Seçili ay", "Gelecek ay", "Tümü"]
ARALIKLAR = ["Seçili ay", "Son ekstreden beri", "Tümü"]
DUGME_AYAR = (("hover", "Düğme: üzerine gelince açılma (%)", 0, 60), ("press", "Düğme: tıklayınca koyulaşma (%)", 0, 60),
              ("outline", "Düğme çerçevesi (px)", 0, 6), ("radius", "Köşe yuvarlaklığı (px)", 0, 16))
HESAP_TUR = ("Banka", "Nakit", "Diğer alacak", "Diğer borç")
FSTUDIO = ("Finans Studio paylaşım (*.fstudio)",)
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
    """[(kişi_id, ad, kuruş)] -> 'Beyti 6.000 ₺ · Mirac 6.000 ₺ · Ben 5.500 ₺'."""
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
    def __init__(self, db: Database, secrets: Secrets | None = None):
        self._db = db
        self._gizli = secrets or Secrets()
        self._kilit = threading.RLock()
        self._cekiyor = threading.Lock()
        self._pencere = None          # pywebview penceresi (dosya seçme pencereleri için; main.py yazar)

    # ================================================================ kabuk
    def durum(self):
        db = self._db
        return {"surum": VERSION, "tema": self._tema(), "sayfalar": [list(s) for s in SAYFALAR],
                "bugun": date.today().isoformat(), "sutunlar": self._sutunlar(),
                "acilista_cek": db.get_setting("acilista_cek", "1") == "1" and bool(db.get_setting("gmail_adres"))}

    def _sutunlar(self) -> dict:
        try:
            return json.loads(self._db.get_setting("sutunlar", "") or "{}")
        except ValueError:
            return {}

    def sutun(self, tablo, genislikler):
        """Bir tablonun sütun genişliklerini hatırlar; None: ilk haline döner."""
        s = self._sutunlar()
        if genislikler:
            s[str(tablo)] = [max(40, min(2000, int(g))) for g in genislikler][:40]
        else:
            s.pop(str(tablo), None)
        self._db.set_setting("sutunlar", json.dumps(s))

    def acilis(self):
        """Açılış işleri: geçen ayın Excel'i (ayar açıksa, ayda bir kez)."""
        try:
            p = excel_export.maybe_auto_export(self._db, export_dir())
            return {"mesaj": f"Geçen ayın Excel'i kaydedildi: {p}"} if p else {}
        except Exception as e:
            return {"mesaj": f"Otomatik Excel aktarılamadı: {e}"}

    def sayfa(self, ad, yil, ay, sec=None):
        if ad not in dict(SAYFALAR):
            raise Hata(f"Bilinmeyen sayfa: {ad}")
        return getattr(self, "_s_" + ad)(int(yil), int(ay), sec or {})

    def form(self, ad, kimlik=None, ek=None):
        return self._kapi("_f_", ad)(kimlik, ek or {})

    def kaydet(self, ad, kimlik, d, ek=None):
        return self._kapi("_k_", ad)(kimlik, d or {}, ek or {}) or {}

    def _kapi(self, on, ad):
        f = getattr(self, on + str(ad), None)
        if f is None:
            raise Hata(f"Bilinmeyen form: {ad}")
        return f

    def _galeri(self) -> dict:
        try:
            gallery.seed_gallery()
            return gallery.list_themes()
        except OSError:
            return {}

    def _palet(self) -> dict:
        db = self._db
        name = db.get_setting("tema", "Karanlık")
        return palette(name, db.get_json("ozel_tema", {}) if name == CUSTOM else None, self._galeri())

    def _tema(self) -> dict:
        p = self._palet()
        c = gallery.from_app_palette(p)
        css = {v: c[k] for k, v in CSS_VARS.items()}
        css["--gecis"] = f"{c['anim_ms']}ms"
        css["--ustune"] = str(1 + c["hover"] / 100)
        css["--basinca"] = str(1 - c["press"] / 100)
        css["--dugme-cerceve"] = f"{max(min(1, c['outline']), c['outline'] - 2)}px"   # HTML'de çerçeve daha ince durur
        css["--kose-kucuk"] = f"{int(p.get('radius', BUTTON_DEFAULTS['radius']))}px"
        return css

    def _kisi_sec(self, bos="— Kimse (benim) —"):
        return ([["", bos]] if bos else []) + [[p["id"], p["name"]] for p in self._db.people()]

    def _etiket_sec(self, bos="— Etiket yok —"):
        return ([["", bos]] if bos else []) + [[t["id"], t["name"]] for t in self._db.tags()]

    def _kisi_gerek(self):
        if not self._db.people():
            raise Hata("Önce Kişiler sekmesinden kişi ekle (ör. Beyto).")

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

    # ================================================================ sayfalar
    def _s_buay(self, y, m, sec):
        db = self._db
        s = calc.month_summary(db, y, m)
        pb = calc.person_balances(db, y, m)
        today = date.today()
        start, end = month_bounds(y, m)
        return {
            "ozet": [["Gelir", s.gelir, "aylık gelir + gelen para", ""],
                     ["Harcama", s.harcama, "taksitler dahil", ""],
                     ["Ödeme", s.odeme, "fatura, kredi vb.", ""],
                     ["Kalan", s.kalan, f"kişilere net {fmt_tl(s.kisilere_net)}" if s.kisilere_net else "",
                      "iyi" if s.kalan >= 0 else "kotu"]],
            "gosterge": tahmin.gostergeler(db, today), "uyarilar": takip.uyarilar(db, y, m, today),
            "trend": tahmin.harcama_trendi(db, y, m),
            "akis": [[s["ay"], s["bakiye"]] for s in tahmin.nakit_akisi(db, today)["satirlar"]],
            "etiketler": [list(r) for r in calc.tag_breakdown(db, y, m)],
            "kisiler": _t(["Kişi", "Bu ay", "Toplam borç"], [[b.name, b.bu_ay, b.toplam] for b in pb], para=(1, 2)),
            "ekstreler": _t(["Kart", "Dönem borcu", "Asgari", "Son ödeme", "Kalan gün"],
                            [[f"**** {r['card']}", r["total_kurus"] or 0, r["min_kurus"] or 0, r["due_date"],
                              _kalan_gun(r["due_date"], today)] for r in db.latest_statements()],
                            para=(1, 2), tarih=(3,)),
            "taksitler": _t(["Tarih", "Açıklama", "Taksit", "Tutar"],
                            [[_iso(d.due), d.description, f"{d.no}/{d.count}", d.amount] for d in s.dues],
                            para=(3,), tarih=(0,)),
            "son": _t(["Tarih", "Açıklama", "Etiket", "Tutar"],
                      [[t["date"], t["description"], t["tag_name"] or "", t["amount_kurus"]]
                       for t in db.transactions(start, end)[:15]], para=(3,), tarih=(0,)),
        }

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
            "sec": {"ay": sira},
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
            "ekstreler": _t(["Kart", "Hesap kesim", "Son ödeme", "Dönem borcu", "Asgari"],
                            [[f"**** {r['card']}", r["cut_date"], r["due_date"], r["total_kurus"] or 0,
                              r["min_kurus"] or 0] for r in db.statements()], para=(3, 4), tarih=(1, 2)),
        }

    def _s_kartlar(self, y, m, sec):
        db = self._db
        statuses = {c.card: c for c in calc.card_statuses(db)}
        no = sec.get("kart") if sec.get("kart") in statuses else next(iter(statuses), None)
        rng = int(sec.get("aralik") or 0)
        bos = lambda v: "" if v is None else v      # noqa: E731
        out = {
            "sec": {"kart": no, "aralik": rng}, "araliklar": ARALIKLAR,
            "kartlar": _t(["Kart", "Ad", "Limit", "Kullanılan", "Kullanılabilir", "Bankanın son bilgisi",
                           "Son ekstre borcu", "Son ödeme"],
                          [[f"**** {c.card}", c.name or ("Paracard" if c.card_type == "paracard" else ""),
                            bos(c.limit), bos(c.used), bos(c.available),
                            f"{_tr(c.anchor_date)} ({c.anchor_source})" if c.anchor_date else "yok",
                            bos(c.statement_total), c.due_date] for c in statuses.values()],
                          list(statuses), para=(2, 3, 4, 6), tarih=(7,)),
            "baslik": "İşlemler", "toplam": "",
            "not": "Henüz kart yok. Ekstre mailleri gelince kartlar kendiliğinden eklenir; '+ Kart' ile elle de "
                   "ekleyebilirsin.",
            "islemler": _t(["Tarih", "Açıklama", "Tür", "Tutar", "Kimin", "Etiket"], []),
            "taksitler": _t(["Açıklama", "Toplam", "Aylık", "Ödenen", "Kalan", "Bitiş", "Kimin (aylık)"], []),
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
                          "'Kartı düzenle'den güncel kullanılabilir limiti yaz.")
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
        acc = sec.get("avans") if sec.get("avans") in aids else (aids[0] if aids else None)
        mv = db.advance_moves(acc) if acc is not None else []
        return {
            "sec": {"kredi": cur, "avans": acc},
            "krediler": _t(["Banka", "Açıklama", "Çekilen", "Aylık", "Ödenen", "Kalan borç", "Sonraki", "Bitiş",
                            "Kimin (aylık)"], rows, ids, para=(2, 3, 5), tarih=(6, 7)),
            "toplam": (f"Toplam kalan kredi borcu {fmt_tl(total_left)} · aylık {fmt_tl(monthly)}"
                       if ids else "Henüz kredi yok. '+ Kredi' ile ekle."),
            "plan_baslik": plan_baslik,
            "plan": _t(["No", "Tarih", "Tutar", "Durum", "Kimin"],
                       [[r.no, _iso(r.due), r.amount, "ödendi" if r.paid else "bekliyor",
                         paylar(r.shares, r.amount)] for r in plan], para=(2,), tarih=(1,)),
            "avanslar": _t(["Ad", "Banka", "Limit", "Borç", "Kalan", "Tahmini aylık faiz"],
                           [[a.name, a.bank, a.limit, a.debt, a.remaining,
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
        pid = sec.get("kisi") if sec.get("kisi") in ids else (ids[0] if ids else None)
        person = next((p for p in people if p["id"] == pid), None)
        donem = int(sec.get("donem") or 0)
        start, end = month_bounds(y, m) if donem == 0 else sonraki if donem == 1 else ("", "9999")
        rows = sorted((e for e in entries if e.person_id == pid and start <= e.date <= end),
                      key=lambda e: e.date, reverse=True)
        baslik, ozet = "Henüz kişi yok", "'+ Kişi' ile ekle. İsimler istediğin zaman değiştirilebilir."
        if person:
            spent = sum(e.amount for e in rows if e.kind not in ("verdim", "aldim"))
            given = sum(e.amount for e in rows if e.kind == "verdim")
            paid = -sum(e.amount for e in rows if e.kind == "aldim")
            baslik = f"{person['name']} · ödeme ve harcamalar"
            ozet = (f"{DONEMLER[donem]}: harcama {fmt_tl(spent)} + verdim {fmt_tl(given)} − "
                    f"ödedi {fmt_tl(paid)} = {fmt_tl(spent + given - paid)}")
        return {
            "sec": {"kisi": pid, "donem": donem, "arsiv": arsiv}, "donemler": DONEMLER,
            "arsivde": bool(person) and not person["active"],
            "kisiler": _t(["Kişi", "Harcama", "Verdim", "Ödedi", "Bu ay net", "Gelecek ay", "İleriye dönük",
                           "Toplam borç"],
                          [[p["name"] + ("" if p["active"] else " (arşiv)"), bal[p["id"]].kart, bal[p["id"]].verdim,
                            bal[p["id"]].aldim, bal[p["id"]].bu_ay, nxt.get(p["id"], 0), future.get(p["id"], 0),
                            bal[p["id"]].toplam] for p in people], ids, para=range(1, 8)),
            "baslik": baslik, "ozet": ozet,
            # yalnızca elle girilen para hareketlerinin kimliği var; harcama/taksit satırları silinemez
            "hareketler": _t(["Tarih", "Tür", "Açıklama", "Tutar"],
                             [[e.date, KISI_TUR[e.kind], e.description, e.amount] for e in rows],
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
        total = sum(t["amount_kurus"] for t in txs) + sum(d.amount for d in dues)
        rv = db.review_mails()
        mail = next((x for x in rv if x["id"] == sec.get("mail")), rv[0] if rv else None)
        return {
            "sec": {"ara": ara, "etiket": tag or "", "kisi": pid or "", "tur": kind or "", "sadece_ay": sadece_ay,
                    "mail": mail["id"] if mail else None, "sekme": int(sec.get("sekme") or 0)},
            "etiketler": self._etiket_sec("Tüm etiketler"),
            "kisiler": [["", "Tüm kişiler"]] + [[p["id"], p["name"]] for p in db.people(True)],
            "turler": [["", "Tüm türler"]] + [[k, v] for k, v in TURLER.items()],
            "kayitlar": _t(["Tarih", "Açıklama", "Tür", "Tutar", "Etiket", "Kişi", "Kart", "Kaynak"],
                           [rows[i] for i in order], [ids[i] for i in order], para=(3,), tarih=(0,)),
            "toplam": (f"{len(rows)} kayıt · toplam {fmt_tl(total)}"
                       + (f" · {len(dues)} tanesi bu aya düşen taksit/kredi" if dues else "")),
            "mailler": _t(["Tarih", "Konu"], [[x["date"], x["subject"]] for x in rv], [x["id"] for x in rv],
                          tarih=(0,)),
            "mail_metni": mail["body"] if mail else "",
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
        }

    def _s_analiz(self, y, m, sec):
        db = self._db
        s, hd = analiz.saglik_puani(db, y, m), analiz.hedefler(db, y, m)
        kar = analiz.harcama_karsilastirma(db, y, m)
        va, hs, kes = analiz.varliklar(db), analiz.hesap_ozeti(db), analiz.kesintiler(db, y)
        ns = tahmin.net_servet(db)
        return {
            "yorumlar": takip.yorumlar(db, y, m),
            "servet": {"net": ns["net"], "varlik": ns["varlik"], "borc": ns["borc"],
                       "tablo": _t(["Kalem", "Tutar"], ns["satirlar"], para=(1,))},
            "saglik": {"puan": s["puan"], "mesaj": s["mesaj"],
                       "tablo": _t(["Ölçüt", "Puan", "Açıklama"], [[p[0], f"{p[2]} / {p[1]}", p[3]] for p in s["parcalar"]])},
            "maas": analiz.maas_yeterliligi(db, y, m),
            "karsilastirma": _t(["Etiket", "Bu ay", *kar["aylar"], "Ortalama", "Değişim"],
                                [[*r[:-1], "" if r[-1] is None else f"%{r[-1]:+d}"] for r in kar["satirlar"]],
                                para=range(1, len(kar["aylar"]) + 3)),
            "ay_suruyor": (y, m) == (date.today().year, date.today().month),
            "oneriler": analiz.kategori_onerileri(db), "ogren": db.get_setting("otomatik_ogren", "1") == "1",
            "hedefler": {"beklenen": hd["beklenen"],
                         "tablo": _t(["Hedef", "Tutar", "Biriken", "Vade", "Aylık gereken", "Durum"],
                                     [[h["ad"], h["tutar"], h["biriken"], h["tarih"], h["gereken"],
                                       "Yetiyor" if h["yeter"] else "Yetmiyor"] for h in hd["satirlar"]],
                                     list(range(len(hd["satirlar"]))), para=(1, 2, 4), tarih=(3,))},
            "varliklar": {"kurlar": va["kurlar"], "toplam": va["toplam"],
                          "tablo": _t(["Varlık", "Miktar", "Kur", "TL karşılığı"],
                                      [[r["ad"], r["miktar"], r["kur"], r["tl"]] for r in va["satirlar"]],
                                      list(range(len(va["satirlar"]))), para=(2, 3))},
            "hesaplar": {"toplam": hs["toplam"],
                         "tablo": _t(["Hesap", "Tür", "Bakiye", "Not"], hs["satirlar"], hs["kimlik"], para=(2,))},
            "kesinti": {"toplam": kes["toplam"], "brut": kes["brut"], "net": kes["net"], "maas": kes["maas"], "aylik": _t(["Ay", "Toplam"], kes["aylik"], para=(1,)),
                        "satirlar": _t(["Tarih", "Açıklama", "Tür", "Tutar"], kes["satirlar"], para=(3,), tarih=(0,))},
        }

    def _s_plan(self, y, m, sec):
        db = self._db
        na, tk = tahmin.nakit_akisi(db), tahmin.takvim(db, y, m)
        loans = db.loans()
        kr = []
        for ln in loans:
            d = tahmin.kredi_durumu(ln)
            kr.append([f"{ln['bank']} - {ln['description']}", d["kalan_taksit"], d["kalan_odeme"],
                       f"%{takip.yuzde(round(d['oran'] * 100, 2))}" if d["oran"] else "bilinmiyor", d["anapara"], d["kalan_odeme"] - d["anapara"]])
        bek = db.get_json("beklenenler", [])
        return {
            "akis": {"baslangic": na["baslangic"], "hesap_var": na["hesap_var"], "gecmis_ay": na["gecmis_ay"],
                     "gelir": int(db.get_setting("aylik_gelir", "0") or 0), "gun": tahmin._maas_gunu(db),
                     "seri": [[s["ay"], s["bakiye"]] for s in na["satirlar"]],
                     "tablo": _t(["Ay", "Gelir", "Kişilerden", "Taksit ve kredi", "Abonelik", "Tahmini harcama", "Ay farkı", "Elde kalan"],
                                 [[s[a] for a in ("ay", "gelir", "kisiler", "taksit_kredi", "abonelik", "harcama", "net", "bakiye")]
                                  for s in na["satirlar"]], para=range(1, 8))},
            "beklenenler": _t(["Gelir", "Tutar", "Tarih"], [[b["ad"], b["tutar"], b["tarih"]] for b in bek],
                              list(range(len(bek))), para=(1,), tarih=(2,)),
            "takvim": {"gunluk": tk["gunluk"], "giris": tk["giris"], "cikis": tk["cikis"],
                       "tablo": _t(["Tarih", "Tür", "Açıklama", "Tutar", "Not"],
                                   [[*o[:4], "" if o[4] else "karta yazılır"] for o in tk["olaylar"]], para=(3,), tarih=(0,))},
            "tarihler": _t(["Alışveriş", "İşlem", "Taksit günü", "Hesap kesim", "Son ödeme", "Toplam tutar", "Bu ay", "Gelecek yükümlülük"],
                           tahmin.taksit_tarihleri(db, y, m), para=(5, 6, 7), tarih=(1, 2, 3, 4)),
            "krediler": _t(["Kredi", "Kalan taksit", "Kalan ödeme", "Aylık maliyet", "Kalan anapara", "Bugün kapatırsan kalan faiz"],
                           kr, para=(2, 4, 5)),
            "kredi_sec": [[ln["id"], r[0]] for ln, r in zip(loans, kr) if r[1]],
            "azalma": tahmin.borc_azalma(db),
        }

    def _s_takip(self, y, m, sec):
        db = self._db
        bt, ab, ia = takip.butceler(db, y, m), takip.abonelikler(db), takip.iadeler(db)
        bas, bit = month_bounds(y, m)
        gelen = [t for t in db.transactions(bas, bit) if t["kind"] == IADE]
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
            "iadeler": _t(["Alışveriş", "Beklenen", "Gelen", "Eksik", "İade isteği", "Karta yansıma", "Durum"],
                          [[i["ad"], i["tutar"], i["gelen"], i["eksik"], i["tarih"], i["yansima"], i["durum"]] for i in ia],
                          list(range(len(ia))), para=(1, 2, 3), tarih=(4,)),
            "gelen_iade": {"toplam": sum(t["amount_kurus"] for t in gelen),
                           "tablo": _t(["Tarih", "Açıklama", "Kart", "Tutar"],
                                       [[t["date"], t["description"], t["card"] or "", t["amount_kurus"]] for t in gelen], para=(3,), tarih=(0,))},
            "iptaller": takip.iptal_suphesi(db), "supheliler": takip.supheliler(db, y, m),
        }

    def _s_ayarlar(self, y, m, sec):
        db = self._db
        addr = db.get_setting("gmail_adres", "")
        tema = ALIASES.get(db.get_setting("tema", "Karanlık"), db.get_setting("tema", "Karanlık"))
        temalar = theme_names(self._galeri()) + [CUSTOM]
        return {
            "gmail": addr, "sifre_var": bool(addr and self._gizli.get(addr)),
            "gun": int(db.get_setting("ilk_cekme_gun", "90")),
            "acilista_cek": db.get_setting("acilista_cek", "1") == "1",
            "ad": db.get_setting("kullanici_adi", ""),
            "gelir": _yazi(int(db.get_setting("aylik_gelir", "0") or 0)),
            "temalar": temalar, "tema": tema if tema in temalar else "Karanlık",
            "otomatik_excel": db.get_setting("otomatik_excel", "1") == "1",
            "depo": db.get_setting("github_repo", updater.DEFAULT_REPO), "surum": VERSION,
        }

    # ================================================================ formlar
    def _f_islem(self, k, ek):
        db = self._db
        tx = db.get_transaction(k) if k else None
        mail = self._mail(ek.get("mail")) if ek.get("mail") else None
        g = lambda a, v="": tx[a] if tx else v      # noqa: E731
        return {"baslik": "İşlemi düzenle" if tx else "Yeni işlem", "alanlar": [
            _a("date", "Tarih", g("date", (mail and mail["date"]) or date.today().isoformat()), "tarih"),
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
        return {"baslik": "Taksiti düzenle" if pl else "Yeni taksitli alışveriş", "alanlar": [
            _a("description", "Açıklama", g("description")),
            _a("total", "Toplam tutar (₺)", _yazi(g("total_kurus", 0))),
            _a("count", "Taksit sayısı", g("count", 3), "sayi", enaz=1, encok=60),
            _a("first", "İlk taksit tarihi", g("first_date", date.today().isoformat()), "tarih"),
            _a("tag", "Etiket", g("tag_id"), "secim", secenekler=self._etiket_sec()),
            _a("person", "Kimin", g("person_id"), "secim", secenekler=self._kisi_sec())]}

    def _k_taksit(self, k, d, ek):
        db = self._db
        desc, total, n = _metin(d, "description", "Açıklama yaz."), _tutar(d, "total"), max(1, int(d["count"]))
        tag, person = _sayi(d.get("tag")), _sayi(d.get("person"))
        if k:
            db.update_plan(k, description=desc, total_kurus=total, count=n, monthly_kurus=round(total / n),
                           first_date=d["first"], tag_id=tag, person_id=person)
        else:
            db.add_plan(desc, total, n, d["first"], person_id=person, tag_id=tag)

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
        return {"baslik": "Güncel kurlar", "not": "Kurlar elle girilir; uygulama kur için internete çıkmaz.", "alanlar": [
            _a(c, f"{ad} (₺)", _yazi(kur)) for c, ad, kur in analiz.varliklar(self._db)["kurlar"]]}

    def _k_kurlar(self, k, d, ek):
        kurlar = {c: _tutar(d, c, zorunlu=False, sifir=True) or 0 for c in analiz.BIRIMLER}
        self._db.set_json("kurlar", kurlar)

    def _f_brut(self, k, ek):
        return {"baslik": "Brüt maaş", "not": "Net maaş Ayarlar'daki aylık gelirdir. Aradaki fark maaş kesintisi sayılır.",
                "alanlar": [_a("brut", "Aylık brüt maaş (₺)", _yazi(int(self._db.get_setting("brut_gelir", "0") or 0)))]}

    def _k_brut(self, k, d, ek):
        brut = _tutar(d, "brut", zorunlu=False, sifir=True) or 0
        if brut and brut < int(self._db.get_setting("aylik_gelir", "0") or 0):
            raise Hata("Brüt maaş, Ayarlar'daki net gelirden küçük olamaz.")
        self._db.set_setting("brut_gelir", brut)

    def _f_hesap(self, k, ek):
        h = self._kalem("hesap", k)
        return {"baslik": "Hesabı düzenle" if h else "Yeni hesap", "alanlar": [
            _a("ad", "Hesap adı", h.get("ad"), ipucu="ör. Garanti vadesiz"),
            _a("tur", "Tür", h.get("tur", "Banka"), "secim", secenekler=[[t, t] for t in HESAP_TUR]),
            _a("bakiye", "Güncel bakiye (₺)", _yazi(h.get("bakiye")))]}

    def _k_hesap(self, k, d, ek):
        self._kalem_yaz("hesap", k, {"ad": _metin(d, "ad", "Hesap adı yaz."),
                                     "tur": d["tur"] if d.get("tur") in HESAP_TUR else "Banka",
                                     "bakiye": _tutar(d, "bakiye", zorunlu=False, sifir=True) or 0})

    # ---------- plan ve takip
    def _tarih(self, d, ad="tarih") -> str:
        try:
            return date.fromisoformat(str(d.get(ad) or "")).isoformat()
        except ValueError:
            raise Hata("Tarihi seç.") from None

    def _f_maas(self, k, ek):
        db = self._db
        return {"baslik": "Maaş", "alanlar": [
            _a("gelir", "Aylık net gelir (₺)", _yazi(int(db.get_setting("aylik_gelir", "0") or 0))),
            _a("gun", "Maaş günü", tahmin._maas_gunu(db), "sayi", enaz=1, encok=31)]}

    def _k_maas(self, k, d, ek):
        self._db.set_setting("aylik_gelir", _tutar(d, "gelir", zorunlu=False, sifir=True) or 0)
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
        return {"baslik": "Bütçeyi düzenle" if b else "Yeni bütçe", "not": "Sınırın %80'ine gelince Bu Ay ekranında uyarı çıkar.", "alanlar": [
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
        """Kişinin bugüne kadarki borcunu tek hareketle sıfırlar; tutar değiştirilirse kısmi ödeme olur."""
        p = next(x for x in self._db.people(include_inactive=True) if x["id"] == k)
        borc = tahmin.kisi_bakiyeleri(self._db).get(k, 0)
        if not borc:
            raise Hata(f"{p['name']} ile aranızda bugüne kadar borç yok.")
        kim = f"{p['name']} sana {fmt_tl(borc)} borçlu." if borc > 0 else f"Sen {p['name']} için {fmt_tl(-borc)} borçlusun."
        return {"baslik": "Borcu kapat", "kaydet": "Kapat", "not": kim + " Gelecek aylara düşecek paylar dahil değil.", "alanlar": [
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
                   "buradan ekleme, iki kez sayılır; onu Kredi kartları ekranında böl."}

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
            _a("avail_date", "Bu bilginin tarihi", date.today().isoformat(), "tarih")],
            "not": "Kullanılabilir limiti yazarsan uygulama bu tarihten sonraki harcamaları düşerek güncel kalanı "
                   "hesaplar. Ekstre ya da bildirim maili geldikçe kendiliğinden güncellenir."}

    def _k_kart(self, k, d, ek):
        no = str(k or d.get("no") or "").strip()
        if not (len(no) == 4 and no.isdigit()):
            raise Hata("Kartın son 4 hanesini yaz.")
        limit = _tutar(d, "limit", zorunlu=False, sifir=True)
        avail = _tutar(d, "avail", zorunlu=False, sifir=True)
        self._db.upsert_card(no, name=str(d.get("name") or "").strip() or None, limit_kurus=limit)
        if avail is not None:
            self._db.upsert_card(no, avail_kurus=avail, avail_date=d["avail_date"], avail_source="elle")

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
        for t in rows:
            method = "havale/EFT" if "havale" in t["description"].lower() else "nakit"
            db.add_person_move(int(d["person"]), t["date"], t["amount_kurus"], VERDIM, method, t["description"],
                               uid=f"tx:{t['uid']}")
            db.delete_transaction(t["id"])
        skipped = len(ek["ids"]) - len(rows)
        return {"mesaj": f"{len(rows)} kayıt kişiye 'para verdim' olarak taşındı."
                + (f" {skipped} kayıt havale/nakit çekim olmadığı için atlandı." if skipped else "")}

    def _f_gmail(self, k, ek):
        db = self._db
        return {"baslik": "Gmail bağlantısı", "kaydet": "Kaydet ve bağlantıyı test et", "alanlar": [
            _a("adres", "Gmail adresi", db.get_setting("gmail_adres", ""), ipucu="ornek@gmail.com"),
            _a("sifre", "Uygulama şifresi", "", "sifre", ipucu="16 haneli uygulama şifresi (kaydedildiyse boş bırak)"),
            _a("gun", "İlk çekmede geriye (gün)", int(db.get_setting("ilk_cekme_gun", "90")), "sayi",
               enaz=7, encok=730)],
            "not": "Uygulama şifresi nasıl alınır: Google Hesabı → Güvenlik → 2 Adımlı Doğrulama'yı aç → "
                   "'Uygulama şifreleri' → isim olarak 'Finans Studio' yaz → çıkan 16 haneli şifreyi buraya "
                   "yapıştır. Şifre Windows Kimlik Bilgisi Yöneticisi'nde saklanır. Uygulama yalnızca okur, "
                   "hiçbir maili değiştirmez."}

    def _k_gmail(self, k, d, ek):
        db = self._db
        addr = _metin(d, "adres", "Gmail adresini yaz.")
        db.set_setting("gmail_adres", addr)
        db.set_setting("ilk_cekme_gun", max(7, int(d.get("gun") or 90)))
        pw = str(d.get("sifre") or "").strip()
        if pw:
            try:
                self._gizli.set(addr, pw)
            except Exception as e:
                raise Hata(f"Şifre güvenli şekilde kaydedilemedi: {e}") from None
        else:
            pw = self._gizli.get(addr)
            if not pw:
                raise Hata("Uygulama şifresini yaz.")
        try:
            imap_client.test_login(addr, pw)
        except imap_client.MailError as e:
            raise Hata(str(e)) from None
        return {"mesaj": "Bağlantı başarılı. Şifre güvenli şekilde kaydedildi."}

    def _f_ozel_tema(self, k, ek):
        cur = self._palet()
        return {"baslik": "Özel tema", "alanlar":
                [_a(key, title, cur.get(key, "#000000"), "renk") for key, title in PALETTE_KEYS.items()]
                + [_a(key, title, int(cur.get(key, BUTTON_DEFAULTS[key])), "sayi", enaz=lo, encok=hi)
                   for key, title, lo, hi in DUGME_AYAR]}

    def _k_ozel_tema(self, k, d, ek):
        p = {key: d[key] for key in PALETTE_KEYS}
        p.update({key: max(lo, min(hi, int(d[key]))) for key, _t2, lo, hi in DUGME_AYAR})
        self._db.set_json("ozel_tema", p)
        self._db.set_setting("tema", CUSTOM)

    def _f_tema_kaydet(self, k, ek):
        cur = self._db.get_setting("tema", "Karanlık")
        return {"baslik": "Galeriye kaydet", "alanlar": [_a("name", "Temanın adı", "" if cur == CUSTOM else cur)],
                "not": "Tema galerisi RGB Studio ile ortaktır. Aynı adlı galeri teması varsa üzerine yazılır."}

    def _k_tema_kaydet(self, k, d, ek):
        name = _metin(d, "name", "Temaya bir ad yaz.")
        if name in THEMES or name == CUSTOM:
            raise Hata("Bu ad hazır bir temaya ait. Başka bir ad yaz.")
        try:
            path = gallery.save_theme(name, gallery.from_app_palette(self._palet()))
        except OSError as e:
            raise Hata(f"Tema kaydedilemedi: {e}") from None
        self._db.set_setting("tema", name)
        return {"mesaj": f"Tema galeriye kaydedildi:\n{path}"}

    def _f_tema_ekle(self, k, ek):
        return {"baslik": "Tema ekle", "alanlar": [_a("kod", "Tema kodu", "", "uzun")],
                "not": "Tema kodunu yapıştır. Boş bırakıp kaydedersen tema dosyası (.json) seçersin."}

    def _k_tema_ekle(self, k, d, ek):
        text = str(d.get("kod") or "")
        if not text.strip():
            path = self._dosya(False, tur=("Tema (*.json)",))
            if not path:
                raise Hata("Dosya seçilmedi.")
            try:
                text = Path(path).read_text(encoding="utf-8")
            except OSError as e:
                raise Hata(f"Dosya okunamadı: {e}") from None
        try:
            name, cols = gallery.theme_from_text(text)
        except ValueError as e:
            raise Hata(str(e)) from None
        if name in THEMES or name == CUSTOM:
            name += " (paylaşılan)"
        gallery.save_theme(name, cols)
        self._db.set_setting("tema", name)
        return {"mesaj": f"'{name}' galeriye eklendi ve seçildi."}

    # ================================================================ eylemler
    def kural_ekle(self, kalip, etiket):
        """Analiz'deki öneriyi kurala çevirir; sonraki harcamalar kendiliğinden etiketlenir."""
        self._db.add_rule(str(kalip), int(etiket))
        n = self._db.apply_rules_to_untagged()
        return {"mesaj": f"Kural eklendi, {n} etiketsiz kayıt da etiketlendi." if n else "Kural eklendi."}

    def yoksay(self, anahtar):
        """Takip ekranındaki öneri ya da şüpheyi bir daha göstermez."""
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
        """Onay sayfada sorulur. Borçlar tablosunun kimlikleri 'taksit:3' / 'kredi:4' biçimindedir."""
        db = self._db
        if tur in analiz.LISTELER:
            silinecek = {int(i) for i in ids or [] if i is not None}
            liste = db.get_json(analiz.LISTELER[tur], [])
            db.set_json(analiz.LISTELER[tur], [x for i, x in enumerate(liste) if i not in silinecek])
            return
        sil = {"islem": db.delete_transaction, "taksit": db.delete_plan, "kredi": db.delete_loan,
               "hareket": db.delete_person_move, "etiket": db.delete_tag, "kural": db.delete_rule,
               "avans": db.delete_advance, "avans_hareket": db.delete_advance_move}
        for i in ids or []:
            if i is None:
                continue
            t, i = str(i).split(":") if tur == "borc" else (tur, i)
            sil[t](int(i))

    def ata(self, hedef, ids, kisi=None):
        """İşlemi (islem) ya da taksit planını (taksit) tek kişiye verir; kisi boşsa 'bana al'. Bölme silinir."""
        db = self._db
        for i in ids or []:
            if hedef == PAY_ISLEM:
                db.clear_splits(PAY_ISLEM, i)
                db.update_transaction(i, person_id=kisi)
            else:
                db.clear_splits(PAY_TAKSIT, i)
                db.update_plan(i, person_id=kisi)

    def kisi_arsiv(self, pid):
        p = next(x for x in self._db.people(include_inactive=True) if x["id"] == pid)
        self._db.archive_person(pid, active=not p["active"])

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
        elif anahtar in ("acilista_cek", "otomatik_excel", "otomatik_ogren"):
            deger = "1" if deger else "0"
        elif anahtar not in SERBEST_AYAR:
            raise Hata(f"Bilinmeyen ayar: {anahtar}")
        db.set_setting(anahtar, str(deger).strip())

    def tema_sec(self, ad):
        self._db.set_setting("tema", ad)
        return {"tema": self._tema()}

    def tema(self):
        return {"tema": self._tema()}

    def tema_kodu(self):
        return {"kod": gallery.theme_to_code(self._db.get_setting("tema", "Karanlık"),
                                             gallery.from_app_palette(self._palet()))}

    def tema_sil(self):
        name = self._db.get_setting("tema", "Karanlık")
        if name not in self._galeri() or name in THEMES:
            raise Hata("Yalnızca galeriden gelen temalar silinebilir. Önce listeden o temayı seç.")
        gallery.delete_theme(name)
        self._db.set_setting("tema", "Karanlık")

    def galeri_ac(self):
        os.startfile(str(gallery.gallery_dir()))

    def bastan_cek(self):
        """Okunamayan mailleri silip son N günü yeniden çekmeye hazırlar; ardından sayfa mail_cek çağırır."""
        db = self._db
        db.conn.execute("DELETE FROM review_mails WHERE status='bekliyor'")
        db.conn.execute("DELETE FROM settings WHERE key='son_mail_cekme'")
        db.conn.commit()

    def kaldir(self):
        """Kaldir.bat'ı ayrı pencerede açar; o, bu uygulamayı kapatıp adım adım sorar (onay sayfada alınır)."""
        import subprocess
        subprocess.Popen(["cmd", "/c", "start", "", str(updater.APP_DIR / "Kaldir.bat")], cwd=str(updater.APP_DIR))

    def yedekle(self):
        return {"mesaj": f"Yedek alındı:\n{self._db.backup(backup_dir())}"}

    def geri_yukle(self):
        path = self._dosya(False, tur=("Yedek (*.db)",), klasor=str(backup_dir()))
        if not path:
            return {}
        self._db.backup(backup_dir())
        self._db.restore(Path(path))
        return {"mesaj": "Yedek geri yüklendi. Önceki veriler de yedeklendi."}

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
                    return {"eksik": True, "hata": "Önce Ayarlar'dan Gmail adresini ve uygulama şifresini kaydet."}
                since = imap_client.default_since(db.get_setting("son_mail_cekme"),
                                                  int(db.get_setting("ilk_cekme_gun", "90")))
                known = db.known_mail_ids()
            mails = imap_client.fetch_bank_mails(addr, pw, since, known)
            with self._kilit:
                return {"mesaj": import_mails(db, mails).message()}
        except imap_client.MailError as e:
            return {"hata": str(e)}
        except Exception as e:
            _kaydet_hata()
            return {"hata": f"Beklenmeyen hata: {e}"}
        finally:
            self._cekiyor.release()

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
                self._db.backup(backup_dir())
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


KILITSIZ = {"mail_cek", "guncelleme_bak", "guncelle"}
for _ad, _f in list(vars(Kopru).items()):
    if callable(_f) and not _ad.startswith("_") and _ad not in KILITSIZ:
        setattr(Kopru, _ad, _kilitli(_f))
