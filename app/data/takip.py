"""Bütçeler, abonelikler (Plan), iadeler, şüpheli kayıtlar (Kayıtlar → Kontrol et) ve bunlardan çıkan uyarı / yorum metinleri.

Elle girilenler ayarlar tablosunda JSON listedir (analiz.LISTELER). Hepsi yerel kurallarla hesaplanır, ağa çıkılmaz.
"Sorun yok" denenler 'yoksayilan' ayarında anahtarla durur (ör. "kopya:12").
"""

from datetime import date, timedelta
from statistics import median

from app.data import analiz, calc
from app.data.analiz import GENEL, _kalip
from app.data.db import HARCAMA, IADE, ODEME, PAY_ISLEM, TURLER, Database, _norm
from app.data.money import add_months, fmt_tl, month_bounds, month_label

GUNLER = ("pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar")
ZAM_SINIRI = 10          # yüzde: bundan küçük fiyat farkı bildirilmez
ERKEN_ODEME = 7          # abonelik gününden en çok bu kadar gün önceki ödeme o günün ödemesidir
IADE_GUN = 14            # bu kadar gün sonra gelmeyen iade "gecikti" sayılır


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _giderler(db: Database) -> list:
    """Harcama ve ödemeler, eskiden yeniye (taksitler kendi planından sayılır)."""
    return sorted((t for t in db.transactions() if t["kind"] in (HARCAMA, ODEME) and t["plan_id"] is None),
                  key=lambda t: (t["date"], t["id"]))


def _gecer(kalip: str, aciklama: str) -> bool:
    return bool(kalip) and _norm(kalip) in _norm(aciklama)


def yuzde(x: float) -> str:
    """37.8 -> '37,8'"""
    return f"{x:g}".replace(".", ",")


def yoksayilan(db: Database) -> set[str]:
    return set(db.get_json("yoksayilan", []))


def yoksay(db: Database, anahtar: str):
    db.set_json("yoksayilan", sorted(yoksayilan(db) | {anahtar}))


# Kategori bütçeleri -----------------------------------------------------------

def butceler(db: Database, y: int, m: int) -> list[dict]:
    """Etiket başına aylık sınır ve seçili ayda kullanılan (kişilerin payı hariç). Silinmiş etiketin satırı da durur: kimlik = listedeki sıra."""
    adlar = {t["id"]: t["name"] for t in db.tags()}
    harcanan = calc.etiket_payim(db, y, m)
    out = []
    for b in db.get_json("butceler", []):
        ad = adlar.get(b["etiket"])
        kullanilan = max(0, harcanan.get(ad, 0))
        oran = round(kullanilan * 100 / b["tutar"])
        out.append({"ad": ad or "(silinmiş etiket)", "tutar": b["tutar"], "kullanilan": kullanilan,
                    "kalan": b["tutar"] - kullanilan, "yuzde": oran,
                    "durum": "aşıldı" if kullanilan > b["tutar"] else "sınıra yakın" if oran >= 80 else "uygun"})
    return out


# Abonelikler ve fiyat değişimi ------------------------------------------------

def odeme_gunleri(ab: dict, bas: date, bit: date) -> list[date]:
    """Aboneliğin [bas, bit] arasındaki ödeme günleri. İlk günden sayılır: ayın 31'i kısa ayda kaymaz."""
    adim, ilk, out = 12 if ab["dongu"] == "yil" else 1, _d(ab["tarih"]), []
    i = 0
    while (g := add_months(ilk, i)) <= bit:
        if g >= bas:
            out.append(g)
        i += adim
    return out


def abonelikler(db: Database, today: date | None = None) -> list[dict]:
    """Güncel tutar son ödemeden okunur; önceki ödemeden farkı fiyat değişimidir."""
    today = today or date.today()
    gider, paylar, out = _giderler(db), db.all_splits(PAY_ISLEM), []
    for ab in db.get_json("abonelikler", []):
        es = [t for t in gider if _gecer(ab["kalip"], t["description"])]
        guncel = es[-1]["amount_kurus"] if es else ab["tutar"]
        kisi_payi = sum(a for _p, _n, a in calc.tx_share_amounts(es[-1], paylar.get(es[-1]["id"]))) if es else 0
        eski = es[-2]["amount_kurus"] if len(es) > 1 else ab["tutar"]
        ay = 12 if ab["dongu"] == "yil" else 1
        odendi = _d(es[-1]["date"]) + timedelta(days=ERKEN_ODEME) if es else date.min
        out.append({**ab, "guncel": guncel, "kisi_payi": kisi_payi, "eski": eski, "yillik": guncel * 12 // ay,
                    "artis": round((guncel - eski) * 1000 / eski) / 10 if eski else 0,
                    "sonraki": next(g for g in odeme_gunleri(ab, today, add_months(max(today, odendi, _d(ab["tarih"])), 2 * ay)) if g > odendi),
                    "kart": es[-1]["card"] if es else None,
                    "gorunmuyor": bool(es) and (today - _d(es[-1]["date"])).days > 30 * ay + 15})
    return out


def abonelik_onerileri(db: Database, today: date | None = None) -> list[dict]:
    """Son 4 ayın en az 3'ünde, ayda tam bir kez ve yakın tutarla gelen ödemeler."""
    today = today or date.today()
    bas = add_months(today.replace(day=1), -3).isoformat()
    gruplar: dict[str, list] = {}
    for t in _giderler(db):
        kalip = _kalip(t["description"])
        if t["date"] >= bas and kalip and kalip.split()[0] not in GENEL:
            gruplar.setdefault(kalip, []).append(t)
    kayitli, yok, out = [a["kalip"] for a in db.get_json("abonelikler", [])], yoksayilan(db), []
    for kalip, ts in gruplar.items():
        tutarlar = [t["amount_kurus"] for t in ts]
        if (len(ts) < 3 or len({t["date"][:7] for t in ts}) != len(ts) or max(tutarlar) > min(tutarlar) * 1.5
                or f"abonelik:{kalip}" in yok or any(_gecer(k, kalip) or _gecer(kalip, k) for k in kayitli)):
            continue
        out.append({"kalip": kalip, "tutar": tutarlar[-1], "adet": len(ts),
                    "tarih": add_months(_d(ts[-1]["date"]), 1).isoformat()})
    return out


# İade ve iptal ----------------------------------------------------------------

def iadeler(db: Database, today: date | None = None) -> list[dict]:
    """Beklenen iadeleri gelen iade kayıtlarıyla eşler; bir kayıt yalnızca bir beklentiye sayılır."""
    today = today or date.today()
    gelen = sorted((t for t in db.transactions() if t["kind"] == IADE), key=lambda t: t["date"])
    kullanilan, out = set(), []
    for b in db.get_json("iadeler", []):
        es, toplam = [], 0
        for t in gelen:
            if toplam < b["tutar"] and t["id"] not in kullanilan and t["date"] >= b["tarih"] and _gecer(b["kalip"], t["description"]):
                es.append(t)
                kullanilan.add(t["id"])
                toplam += t["amount_kurus"]
        gecikti = (today - _d(b["tarih"])).days > IADE_GUN
        durum = ("tamamlandı" if toplam >= b["tutar"] else "eksik iade" if toplam else "gecikti" if gecikti else "bekliyor")
        out.append({**b, "gelen": toplam, "eksik": max(0, b["tutar"] - toplam), "durum": durum,
                    "yansima": ", ".join(f"{_d(t['date']):%d.%m.%Y}" + (f" (**** {t['card']})" if t["card"] else "") for t in es)})
    return out


def iptal_suphesi(db: Database, today: date | None = None) -> list[dict]:
    """İadesi gelmiş ama taksiti süren alışverişler: iptal edildiyse plan Borçlar'dan silinmeli."""
    today, yok, out = today or date.today(), yoksayilan(db), []
    iade = [(t["date"], _kalip(t["description"]).split()[:1]) for t in db.transactions() if t["kind"] == IADE]
    kalan = {d.ref_id: d.remaining_amount for d in calc.debt_statuses(db, today) if d.kind == "taksit"}
    for pl in db.plans():
        ilk = _kalip(pl["description"]).split()[:1]
        if ilk and kalan[pl["id"]] and f"plan:{pl['id']}" not in yok and any(k == ilk and g >= pl["first_date"] for g, k in iade):
            out.append({"id": pl["id"], "ad": pl["description"], "kalan": kalan[pl["id"]]})
    return out


# Şüpheli kayıtlar -------------------------------------------------------------

def supheliler(db: Database, y: int, m: int) -> list[dict]:
    """Aynı işletmenin alışılmış tutarının çok üstündekiler ve aynı gün, aynı yer, aynı tutarla iki kez görünenler.
    Aynı mailin iki kez gelmesini mail kimliği zaten engeller; burası farklı yoldan gelen kopyalar içindir. Kendiliğinden
    silinmez: aynı gün iki eşit alışveriş gerçek olabilir."""
    bas, bit = month_bounds(y, m)
    yok, gecmis, gorulen, out = yoksayilan(db), {}, set(), []
    for t in _giderler(db):
        kalip, tutar = _kalip(t["description"]) or _norm(t["description"]), t["amount_kurus"]
        onceki = gecmis.setdefault(kalip, [])
        iz = (t["date"], tutar, t["kind"], kalip)
        if bas <= t["date"] <= bit:
            satir = {"id": t["id"], "tarih": t["date"], "ad": t["description"], "tutar": tutar}
            orta = round(median(onceki)) if len(onceki) >= 3 else None
            if iz in gorulen and f"kopya:{t['id']}" not in yok:
                out.append({**satir, "tur": "kopya", "neden": "Aynı gün, aynı yer, aynı tutar ikinci kez"})
            elif orta and tutar >= 3 * orta and tutar - orta >= 20000 and f"anomali:{t['id']}" not in yok:
                out.append({**satir, "tur": "anomali", "neden": f"Burada genelde {fmt_tl(orta)} civarı harcıyorsun"})
        gorulen.add(iz)
        onceki.append(tutar)
    return out


# Uyarılar ve yorumlar ---------------------------------------------------------

def uyarilar(db: Database, y: int, m: int, today: date | None = None) -> list[tuple]:
    """Bu Ay ekranının üstünde görünen cümleler: (cümle, açılacak sayfa, sayfadaki liste, satırın kimliği)."""
    today, out = today or date.today(), []

    def ekle(metin):
        out.append((metin, *hedef))
    for i, b in enumerate(butceler(db, y, m)):
        hedef = ("butce", "butce", i)
        if b["durum"] == "aşıldı":
            ekle(f"{b['ad']} bütçesi {fmt_tl(-b['kalan'])} aşıldı.")
        elif b["durum"] == "sınıra yakın":
            ekle(f"{b['ad']} bütçesinin %{b['yuzde']} kadarı kullanıldı, {fmt_tl(b['kalan'])} kaldı.")
    for i, a in enumerate(abonelikler(db, today)):
        hedef = ("butce", "abonelik", i)
        if a["artis"] >= ZAM_SINIRI:
            ekle(f"{a['ad']} {fmt_tl(a['eski'])} iken {fmt_tl(a['guncel'])} oldu (+%{yuzde(a['artis'])}).")
        if not a["kullanim"]:
            ekle(f"{a['ad']} kullanılmıyor. İptal edersen yılda {fmt_tl(a['yillik'])} kalır; sonraki ödeme {a['sonraki']:%d.%m.%Y}.")
        elif a["gorunmuyor"]:
            ekle(f"{a['ad']} ödemesi bir süredir görünmüyor. İptal ettiysen listeden sil.")
        elif today <= a["sonraki"] <= today + timedelta(days=3):
            ekle(f"{a['ad']} {a['sonraki']:%d.%m.%Y} günü yenileniyor: {fmt_tl(a['guncel'])}.")
    for i, b in enumerate(iadeler(db, today)):
        hedef = ("kontrol", "iade", i)
        if b["durum"] in ("gecikti", "eksik iade"):
            ekle(f"{b['ad']} iadesi {'eksik' if b['gelen'] else 'gelmedi'}: {fmt_tl(b['eksik'])} bekleniyor.")
    for p in iptal_suphesi(db, today):
        hedef = ("kontrol", "iptal", p["id"])
        ekle(f"{p['ad']} için iade gelmiş ama {fmt_tl(p['kalan'])} taksiti sürüyor.")
    for s in supheliler(db, y, m):
        hedef = ("kontrol", "supheli", s["id"])
        ekle(f"{s['ad']} {fmt_tl(s['tutar'])}: {s['neden'][0].lower() + s['neden'][1:]}.")
    return out


def haftanin_gunleri(db: Database, y: int, m: int) -> tuple[list[int], int]:
    """Seçili ayla biten üç ayda haftanın günlerine göre benim harcamam (iadeler düşülür) ve kayıt sayısı. Taksit, kredi ve
    fatura girmez: günlerini alışveriş alışkanlığı belirlemez."""
    gunluk, adet = [0] * 7, 0
    for i in range(3):
        for k in calc.gunluk_kalemler(db, *analiz._onceki(y, m, i)):
            if k["hedef"] == PAY_ISLEM and k["tur"] in (TURLER[HARCAMA], TURLER[IADE]) and (pay := calc.benim_payim(k)):
                gunluk[_d(k["gun"]).weekday()] += pay
                adet += 1
    return gunluk, adet


def yorumlar(db: Database, y: int, m: int, today: date | None = None) -> list[str]:
    """Rakamların kısa cümleleri. Süren ay, geçen ayın aynı gününe kadar olan kısmıyla karşılaştırılır."""
    today, out = today or date.today(), []
    suruyor = (y, m) == (today.year, today.month)
    gun = today.day if suruyor else 31
    bu, gecen = calc.etiket_payim(db, y, m, gun), calc.etiket_payim(db, *analiz._onceki(y, m, 1), gun)
    # süren ayda hiç görünmeyen etiket (ör. kira) azalmış değil, henüz ödenmemiş olabilir
    farklar = [(bu.get(ad, 0) - eski, ad, eski) for ad, eski in gecen.items()
               if eski > 0 and ad != "Etiketsiz" and not (suruyor and not bu.get(ad))]
    for fark, ad, eski in sorted(farklar, key=lambda f: -abs(f[0]))[:3]:
        if abs(fark) >= 50000 and abs(fark) * 5 >= eski:                # en az 500 ₺ ve %20
            out.append(f"{ad} harcaman geçen ay{'ın aynı gününe' if suruyor else 'a'} göre %{round(abs(fark) * 100 / eski)} "
                       f"{'arttı' if fark > 0 else 'azaldı'} ({fmt_tl(eski)} → {fmt_tl(bu.get(ad, 0))}).")
    uc_ay: dict[str, int] = {}
    for i in range(3):
        for ad, a in calc.etiket_payim(db, *analiz._onceki(y, m, i)).items():
            if ad != "Etiketsiz":
                uc_ay[ad] = uc_ay.get(ad, 0) + a
    if uc_ay:
        ad = max(uc_ay, key=uc_ay.get)
        out.append(f"Son üç ayda en çok {ad} için harcadın: {fmt_tl(uc_ay[ad])}.")
    mk = analiz.maas_yeterliligi(db, y, m)
    if mk["gelir"] > 0 and mk["taksit_kredi"]:
        out.append(f"Maaşının %{round(mk['taksit_kredi'] * 100 / mk['gelir'])} kadarı kredi ve taksitlere gidiyor.")
    gunluk, adet = haftanin_gunleri(db, y, m)
    if adet >= 10:
        out.append(f"Son üç ayda en fazla harcama yaptığın gün {GUNLER[gunluk.index(max(gunluk))]}.")
    if not out:
        out.append(f"{month_label(y, m)} için yorum yapacak kadar kayıt yok.")
    return out
