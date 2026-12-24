"""Nakit akışı tahmini, finansal takvim, senaryo (Plan), borç kapatma (Borçlar) ve net servet (Varlıklar).

İki ayrı tarih vardır, karıştırılmaz:
- harcama ayı: taksitin düştüğü ay (Bu Ay, bütçe, nakit akışı tahmini buna bakar),
- para çıkış günü: kartta, o harcamanın girdiği ekstrenin son ödeme günü (takvim buna bakar).
Taksitli alışverişin toplamı hiçbir yerde tek seferde gider sayılmaz; kalanı "gelecek yükümlülük"tür.
"""

from calendar import monthrange
from datetime import date, timedelta

from app.data import calc, takip
from app.data.analiz import _dolu_aylar, _onceki, elle_nakit, hesap_ozeti, varliklar
from app.data.db import AKTARIM, GELIR, HARCAMA, IADE, KART_ODEMESI, ODEME, PAY_ISLEM, PAY_KREDI, VERDIM, Database, _norm
from app.data.money import add_months, fmt_tl, month_bounds, month_label

ODEME_UYARI_GUN = 5      # son ödemeye bu kadar gün kalınca uyarılır
ESKI_EKSTRE_GUN = 30     # günü bundan eski ekstrenin yenisi gelmiş olmalıdır; kapanan kart sonsuza dek uyarmasın


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _gunu(y: int, m: int, gun: int) -> date:
    return date(y, m, min(gun, monthrange(y, m)[1]))


def _maas_gunu(db: Database) -> int:
    return int(db.get_setting("maas_gunu", "1") or 1)


def gelen_beklenenler(db: Database) -> list[bool]:
    """Beklenen gelirlerden hangileri banka kaydı olarak geldi (±10 gün; tutarı aynı ya da adı açıklamada geçiyor)?
    Bir kayıt tek beklentiye sayılır; maaş ve kişilerden gelen para sayılmaz."""
    gelen = [t for t in db.transactions(kind=GELIR) if t["id"] not in calc.kisi_transferleri(db) and not calc.maas_mi(db, t)]
    out = []
    for b in db.get_json("beklenenler", []):
        es = next((t for t in gelen if abs((_d(t["date"]) - _d(b["tarih"])).days) <= 10
                   and (t["amount_kurus"] == b["tutar"] or takip._gecer(b["ad"], t["description"]))), None)
        if es:
            gelen.remove(es)
        out.append(es is not None)
    return out


def _beklenenler(db: Database) -> list[dict]:
    """Elle yazılan, henüz gelmemiş gelirler. Aylık gelir yazılıysa ayrıca eklenmiş "maaş" ikinci kez sayılmaz."""
    maas = int(db.get_setting("aylik_gelir", "0") or 0)
    return [b for b, geldi in zip(db.get_json("beklenenler", []), gelen_beklenenler(db))
            if not geldi and not (maas and "MAAS" in _norm(b["ad"]))]


# Nakit akışı ------------------------------------------------------------------

def _eldeki(db: Database, today: date) -> int:
    """Banka (açık hesap eksisi dahil) ve nakit − kartlara yazılmış, henüz ödenmemiş borç. Gelecek taksitler kendi ayında
    düşer, burada sayılmaz."""
    elde = elle_nakit(db) + sum(b.balance for b in calc.bank_accounts(db))
    kalan = {d.ref_id: d.remaining_amount for d in calc.debt_statuses(db, today) if d.kind == "taksit"}
    for c in calc.card_statuses(db):
        if c.card_type != "kredi":
            continue
        if c.used is None:                              # limit bilinmiyor: ekstre ve kayıtlardan bulunan borç
            elde -= max(0, (c.debt or 0) - sum(kalan[p["id"]] for p in db.plans() if p["card"] == c.card))
        elif c.card == c.group:                         # ortak limit bir kez düşülür
            elde -= max(0, c.used - sum(kalan[p["id"]] for p in db.plans() if p["card"] in (c.card, *c.shared)))
    return elde


def _degisken(db: Database, y: int, m: int) -> int:
    """Ayın fatura ve harcaması; abonelikler (ayrı sütun) ve kişilere ait paylar hariç."""
    kaliplar = [a["kalip"] for a in db.get_json("abonelikler", [])]
    paylar, toplam = db.all_splits(PAY_ISLEM), 0
    for t in db.transactions(*month_bounds(y, m)):
        isaret = {HARCAMA: 1, ODEME: 1, IADE: -1}.get(t["kind"], 0)
        if not isaret or t["plan_id"] is not None or any(takip._gecer(k, t["description"]) for k in kaliplar):
            continue
        kisiler = sum(a for _p, _n, a in calc.tx_share_amounts(t, paylar.get(t["id"])))
        toplam += isaret * (t["amount_kurus"] - kisiler)
    return max(0, toplam)


def nakit_akisi(db: Database, today: date | None = None, aylar: int = 6, ek=()) -> dict:
    """İçinde bulunulan aydan başlar; o ayda yalnızca bugünden sonrası sayılır. ek: [(gün, kuruş)] senaryo giderleri."""
    today = today or date.today()
    gelir, gun = int(db.get_setting("aylik_gelir", "0") or 0), _maas_gunu(db)
    gecmis = _dolu_aylar(db, today.year, today.month, 3)
    bu_ay = _degisken(db, today.year, today.month)
    ort = sum(_degisken(db, *a) for a in gecmis) // len(gecmis) if gecmis else bu_ay
    beklenen, abone = _beklenenler(db), takip.abonelikler(db, today)
    bakiye = bas_bakiye = _eldeki(db, today)
    satirlar = []
    for i in range(aylar):
        ay = add_months(today.replace(day=1), i)
        son = _gunu(ay.year, ay.month, 31)
        ilk = today + timedelta(days=1) if i == 0 else ay           # bu ayın geçmiş günleri bakiyede zaten var
        icinde = lambda g: ilk <= g <= son                          # noqa: E731
        s = {"ay": month_label(ay.year, ay.month)}
        # günü geçtiği halde yatmayan maaş, geçen ayınki banka kaydıyla geldiyse hâlâ beklenir; gelmediyse bakiyeye elle yazılıyordur
        beklenir = icinde(_gunu(ay.year, ay.month, gun)) or (i == 0 and calc.maaslar(db, *_onceki(ay.year, ay.month, 1)))
        s["gelir"] = ((gelir if beklenir and not calc.maaslar(db, ay.year, ay.month) else 0)
                      + sum(b["tutar"] for b in beklenen if icinde(_d(b["tarih"]))))
        dues = [d for d in calc.dues_in_month(db, ay.year, ay.month) if icinde(d.due)]
        s["taksit_kredi"] = sum(d.amount for d in dues)
        s["kisiler"] = sum(d.amount - d.my_share for d in dues)
        kez = [sum(g >= a["sonraki"] for g in takip.odeme_gunleri(a, ilk, son)) if ilk <= son else 0 for a in abone]
        s["abonelik"] = sum(a["guncel"] * n for a, n in zip(abone, kez))
        s["kisiler"] += sum(a["kisi_payi"] * n for a, n in zip(abone, kez))
        s["harcama"] = max(0, ort - bu_ay) if i == 0 else ort
        s["ek"] = sum(t for g, t in ek if (g.year, g.month) == (ay.year, ay.month))
        s["net"] = s["gelir"] + s["kisiler"] - s["taksit_kredi"] - s["abonelik"] - s["harcama"] - s["ek"]
        bakiye += s["net"]
        s["bakiye"] = bakiye
        satirlar.append(s)
    return {"baslangic": bas_bakiye, "satirlar": satirlar, "gecmis_ay": len(gecmis),
            "hesap_var": bool(calc.bank_accounts(db)) or any(h["tur"] in ("Banka", "Nakit") for h in db.get_json("hesaplar", []))}


def odeme_uyarilari(db: Database, today: date | None = None) -> list[tuple]:
    """Bu Ay'daki "Dikkat" için yaklaşan kart ödemeleri ve nakdin eksiye düşeceği ilk ay; biçimi takip.uyarilar ile aynı."""
    today, out, borc = today or date.today(), [], 0
    akis = nakit_akisi(db, today)
    para = elle_nakit(db) + sum(b.balance for b in calc.bank_accounts(db))
    for c in sorted((c for c in calc.card_statuses(db) if c.card_type == "kredi" and c.statement_left and c.due_date),
                    key=lambda c: c.due_date):
        gun = (_d(c.due_date) - today).days
        if not -ESKI_EKSTRE_GUN <= gun <= ODEME_UYARI_GUN:
            continue
        borc += c.statement_left
        tarih, tutar = f"{_d(c.due_date):%d.%m.%Y}", fmt_tl(c.statement_left)
        metin = f"**** {c.card} ekstresinin son ödeme " + (
            f"günü geçti ({tarih}), {tutar} ödenmemiş görünüyor." if gun < 0 else
            f"günü bugün, {tutar} ödenecek." if gun == 0 else f"gününe {gun} gün var ({tarih}), {tutar} ödenecek.")
        if akis["hesap_var"] and borc > para:                       # para önce günü yakın olana sayılır
            metin += f" Banka ve nakitte {fmt_tl(min(c.statement_left, borc - para))} eksik."
        out.append((metin, "kartlar", "kartlar", c.card))
    if akis["hesap_var"] and int(db.get_setting("aylik_gelir", "0") or 0):      # ikisi yoksa tahmin yanıltır
        for i, s in enumerate(akis["satirlar"]):
            if s["bakiye"] < 0:
                out.append((f"Tahmine göre {s['ay']} sonunda elindeki para {fmt_tl(-s['bakiye'])} eksiye düşüyor.", "plan", "akis", i))
                break
    return out


def senaryo(db: Database, tutar: int, taksit: int, ilk: date, today: date | None = None) -> list[dict]:
    """Alışveriş yapılsa 6 ay nasıl değişir? Hiçbir şey kaydetmez."""
    aylik = tutar // taksit
    ek = [(add_months(ilk, i), aylik if i < taksit - 1 else tutar - aylik * (taksit - 1)) for i in range(taksit)]
    simdi, sonra = nakit_akisi(db, today)["satirlar"], nakit_akisi(db, today, ek=ek)["satirlar"]
    return [{"ay": a["ay"], "simdi": a["bakiye"], "taksit": b["ek"], "sonra": b["bakiye"]} for a, b in zip(simdi, sonra)]


# Finansal takvim --------------------------------------------------------------

def _kart_takvimi(db: Database) -> dict[str, tuple[int, int]]:
    """{kart: (kesim günü, kesimden son ödemeye gün)}; kartın son ekstresinden."""
    return {s["card"]: (_d(s["cut_date"]).day, (_d(s["due_date"]) - _d(s["cut_date"])).days)
            for s in db.latest_statements() if s["cut_date"] and s["due_date"]}


def kart_tarihleri(takvim: tuple[int, int], islem: date) -> tuple[date, date]:
    """Kart işleminin gireceği ekstrenin (hesap kesim, son ödeme) günleri."""
    gun, fark = takvim
    kesim = _gunu(islem.year, islem.month, gun)
    if islem > kesim:
        s = add_months(islem.replace(day=1), 1)
        kesim = _gunu(s.year, s.month, gun)
    return kesim, kesim + timedelta(days=fark)


def takvim(db: Database, y: int, m: int, today: date | None = None) -> dict:
    """Ayın günleri: [tarih, tür, açıklama, tutar (+ giriş, − çıkış), para bugün hareket ediyor mu].
    Kişiye elden verilen ve ondan alınan para da buradadır (aynı para mailden de geldiyse bir kez).
    Karta yazılan taksit ve abonelik bilgi satırıdır; parası kartın son ödeme gününde çıkar. Gerçekleşen kart ödemeleri,
    havaleler ve gelen para kendi gününde görünür; son ödeme gününde yalnızca ekstrenin ödenmemiş kısmı kalır."""
    today = today or date.today()
    bas, bit = date(y, m, 1), _gunu(y, m, 31)
    kartlar, para, out = _kart_takvimi(db), calc.paracardlar(db), []

    def ekle(g, tur, ad, tutar, nakit=True, kimlik=None):
        out.append([g.isoformat(), tur, ad, tutar, nakit, kimlik])
    kayitlar, kisiye = db.transactions(bas.isoformat(), bit.isoformat()), calc.kisi_transferleri(db)
    for h in db.person_moves():
        if bas.isoformat() <= h["date"] <= bit.isoformat():
            verdim = h["kind"] == VERDIM
            ekle(_d(h["date"]), "Kişiye verilen" if verdim else "Kişiden gelen", " · ".join(x for x in (h["person_name"], h["note"]) if x),
                 -h["amount_kurus"] if verdim else h["amount_kurus"])
    for t in kayitlar:
        if t["plan_id"] is not None or t["kind"] == AKTARIM or kisiye.get(t["id"]) == "cift" or (t["card"] and t["card"] not in para and t["kind"] != KART_ODEMESI):
            continue
        tur = {GELIR: "Gelen para", IADE: "İade", KART_ODEMESI: "Kart ödemesi", ODEME: "Ödeme"}.get(t["kind"], "Harcama")
        ad = t["description"] + (f" **** {t['card']}" if t["card"] else "")
        ekle(_d(t["date"]), tur, ad, t["amount_kurus"] if t["kind"] in (GELIR, IADE) else -t["amount_kurus"], kimlik=f"islem:{t['id']}")
    gelir = calc.aylik_gelir(db, y, m)
    if gelir:
        ekle(_gunu(y, m, _maas_gunu(db)), "Maaş", "Aylık gelir", gelir)
    for b in _beklenenler(db):
        if bas <= _d(b["tarih"]) <= bit:
            ekle(_d(b["tarih"]), "Beklenen gelir", b["ad"], b["tutar"])
    for d in calc.dues_in_month(db, y, m):
        ekle(d.due, "Taksit" if d.kind == "taksit" else "Kredi", f"{d.description} ({d.no}/{d.count})", -d.amount, d.card not in kartlar, f"{d.kind}:{d.ref_id}")
    for a in takip.abonelikler(db, today):
        odendi = any(takip._gecer(a["kalip"], t["description"]) for t in kayitlar if not t["card"] or t["card"] in para)
        for g in () if odendi else takip.odeme_gunleri(a, bas, bit):       # ödendiyse gerçek kaydı yukarıda
            ekle(g, "Abonelik", a["ad"], -a["guncel"], a["kart"] not in kartlar)
    ekstreli, sonraki = set(), {}
    for s in db.statements():                           # yeniden eskiye
        kesim, yeni = s["cut_date"] or "", sonraki.get(s["card"])
        sonraki[s["card"]] = kesim
        if not (s["due_date"] and bas.isoformat() <= s["due_date"] <= bit.isoformat()):
            continue
        ekstreli.add(f"**** {s['card']}")
        odenen = sum(t["amount_kurus"] for t in db.transactions(kesim, yeni, kind=KART_ODEMESI)
                     if t["card"] == s["card"] and t["date"] > kesim)
        kalan = (s["total_kurus"] or 0) - odenen
        if kalan > 0 and (not odenen or not yeni):      # sonraki ekstresi gelmiş dönem kapanmıştır
            ekle(_d(s["due_date"]), "Kart son ödeme", f"**** {s['card']}" + (f" (kalan; {fmt_tl(odenen)} ödendi)" if odenen else ""), -kalan)
    for no, tk in kartlar.items():                      # ekstresi henüz gelmemiş dönem: bilinen kayıtlardan tahmin
        if f"**** {no}" in ekstreli:
            continue
        kalemler = [(_d(t["date"]), {HARCAMA: 1, IADE: -1}.get(t["kind"], 0) * t["amount_kurus"])
                    for t in db.transactions(add_months(bas, -3).isoformat(), bit.isoformat())
                    if t["card"] == no and t["plan_id"] is None]
        for i in range(4):
            ay = add_months(bas, -i)
            kalemler += [(d.due, d.amount) for d in calc.dues_in_month(db, ay.year, ay.month) if d.card == no]
        gunler: dict[date, int] = {}
        for g, tutar in kalemler:
            son = kart_tarihleri(tk, g)[1]
            gunler[son] = gunler.get(son, 0) + tutar
        for g, tutar in gunler.items():
            if bas <= g <= bit and g >= today and tutar > 0:
                ekle(g, "Kart son ödeme", f"**** {no} (şu ana kadarki kayıtlara göre)", -tutar)
    out.sort(key=lambda o: (o[0], -o[3]))
    gunluk: dict[str, int] = {}
    for g, _t, _a, tutar, nakit, _k in out:
        if nakit and tutar < 0:
            gunluk[g] = gunluk.get(g, 0) - tutar
    return {"olaylar": out, "gunluk": gunluk, "giris": sum(o[3] for o in out if o[4] and o[3] > 0), "cikis": sum(gunluk.values())}


def taksit_tarihleri(db: Database, y: int, m: int) -> list[list]:
    """Taksitli alışverişlerde dört tarih ayrı: işlem, taksit, hesap kesim, son ödeme. Bu ay çıkan ile gelecek yükümlülük de ayrı."""
    bas, bit = month_bounds(y, m)
    kartlar, out = _kart_takvimi(db), []
    for pl in db.plans():
        taksitler = [(g, calc.plan_amount_for(pl, i)) for i, g in enumerate(calc.plan_dates(pl["first_date"], pl["count"]))]
        kalan = [(g, t) for g, t in taksitler if g.isoformat() >= bas]
        if not kalan:
            continue
        g = kalan[0][0]
        kesim, son = kart_tarihleri(kartlar[pl["card"]], g) if pl["card"] in kartlar else (None, None)
        out.append([pl["description"], pl["first_date"], g.isoformat(), kesim.isoformat() if kesim else "", son.isoformat() if son else "",
                    pl["total_kurus"], sum(t for x, t in kalan if x.isoformat() <= bit), sum(t for x, t in kalan if x.isoformat() > bit)])
    return out


# Krediler ve borç kapatma -----------------------------------------------------

def aylik_oran(anapara: int, taksit: int, n: int) -> float | None:
    """Çekilen tutar, taksit ve vadeden aylık maliyet oranı (vergiler dahil). Faiz oranı ayrıca sorulmaz."""
    if anapara <= 0 or taksit * n <= anapara:
        return None
    lo, hi = 0.0, 1.0
    for _ in range(60):
        r = (lo + hi) / 2
        if taksit * (1 - (1 + r) ** -n) / r > anapara:
            lo = r
        else:
            hi = r
    return (lo + hi) / 2


def kredi_durumu(ln, today: date | None = None) -> dict:
    today = today or date.today()
    n = sum(1 for g in calc.plan_dates(ln["first_date"], ln["term_count"]) if g > today)
    r = aylik_oran(ln["principal_kurus"] or 0, ln["monthly_kurus"], ln["term_count"])
    odeme = ln["monthly_kurus"] * n
    return {"kalan_taksit": n, "kalan_odeme": odeme, "oran": r, "faizli": bool(n) and not ln["principal_kurus"],     # çekilen tutar yazılmamış: faiz ayrılamaz
            "anapara": round(ln["monthly_kurus"] * (1 - (1 + r) ** -n) / r) if r else odeme}


def borc_kapat(ln, ek: int, today: date | None = None) -> dict:
    """ek kadar ara ödeme yapılır, taksit aynı kalırsa: kaç ay erken biter, ne kadar faiz kalır.
    shortcut: tazminat ve gün farkı faizi yok; kesin tutarı banka verir."""
    d = kredi_durumu(ln, today)
    taksit, r, borc = ln["monthly_kurus"], d["oran"] or 0.0, float(max(0, d["anapara"] - ek))
    ay, toplam = 0, 0.0
    while borc > 50 and ay < d["kalan_taksit"]:         # 50 kuruş altı yuvarlama farkıdır
        borc += borc * r
        odeme = min(taksit, borc)
        borc -= odeme
        toplam += odeme
        ay += 1
    ek = min(ek, d["anapara"])
    return {**d, "ek": ek, "yeni_ay": ay, "erken": d["kalan_taksit"] - ay, "kazanc": max(0, round(d["kalan_odeme"] - ek - toplam))}


def borc_azalma(db: Database, today: date | None = None, aylar: int = 12) -> list[list]:
    """[(ay, ay sonunda kalan taksit + kredi ödemesi)]"""
    today = today or date.today()
    kalemler = [(g, calc.plan_amount_for(p, i)) for p in db.plans() for i, g in enumerate(calc.plan_dates(p["first_date"], p["count"]))]
    kalemler += [(g, x["monthly_kurus"]) for x in db.loans() for g in calc.plan_dates(x["first_date"], x["term_count"])]
    out = []
    for i in range(aylar):
        ay = add_months(today.replace(day=1), i)
        out.append([month_label(ay.year, ay.month), sum(t for g, t in kalemler if g > _gunu(ay.year, ay.month, 31))])
    return out


# Net servet -------------------------------------------------------------------

def kisi_bakiyeleri(db: Database, today: date | None = None) -> dict[int, int]:
    """{kişi: içinde bulunulan ayın sonuna kadarki net borcu}; Kişiler'deki "Toplam borç" ile aynı. Eksi: ben ona borçluyum."""
    today, out = today or date.today(), {}
    son = month_bounds(today.year, today.month)[1]
    for e in calc.person_entries(db):
        if e.date <= son:
            out[e.person_id] = out.get(e.person_id, 0) + e.amount
    return out


def net_servet(db: Database, today: date | None = None) -> dict:
    """Varlık − borç. Borç tarafında kredi anaparası ve taksitlerin tamamı; kişilerin gelecek payları alacaktır."""
    today = today or date.today()
    kisi = kisi_bakiyeleri(db, today)
    gelecek = sum(e.amount for e in calc.person_entries(db) if e.date <= today.isoformat()) - sum(kisi.values())      # ay sonuna kadar düşecekler "alacak"ta sayıldı
    kalan = {d.ref_id: d.remaining_amount for d in calc.debt_statuses(db, today) if d.kind == "taksit"}
    for e in calc.person_entries(db):
        if e.kind == "taksit" and e.date > today.isoformat():
            gelecek += e.amount
    kredi, faizli, paylar = 0, 0, db.all_splits(PAY_KREDI)
    for ln in db.loans():
        d = kredi_durumu(ln, today)
        ana = d["anapara"]
        kredi += ana
        faizli += d["faizli"]
        pay = sum(a for _p, _n, a in calc.loan_share_amounts(ln, paylar.get(ln["id"])))
        gelecek += round(ana * pay / ln["monthly_kurus"]) if ln["monthly_kurus"] else 0
    hesap = {}
    for _ad, tur, tutar, _not in hesap_ozeti(db)["satirlar"]:
        hesap[tur] = hesap.get(tur, 0) + tutar
    borclu = {c.card for c in calc.card_statuses(db) if c.debt is not None}         # bunların borcunda taksit zaten var
    ayri_taksit = sum(kalan[p["id"]] for p in db.plans() if p["card"] not in borclu)
    acik = calc.overdraft(db) if not db.advances() else 0                          # avans hesabı varsa borç orada görünür
    satirlar = [["Banka hesapları", hesap.get("Banka", 0)], ["Nakit", hesap.get("Nakit", 0)], ["Döviz ve altın", varliklar(db)["toplam"]],
                ["Kişilerden alacak", sum(v for v in kisi.values() if v > 0)], ["Kişilerin gelecek taksit ve kredi payları", gelecek],
                ["Diğer alacak", hesap.get("Diğer alacak", 0)],
                ["Kredi kartı borçları", hesap.get("Kredi kartı", 0) + hesap.get("Banka kartı", 0)],
                ["Limiti bilinmeyen kartların ve kartsız taksitler", -ayri_taksit], ["Kalan kredi borcu", -kredi], ["Avans ve açık hesap borcu", hesap.get("Avans", 0) - acik],
                ["Kişilere borç", sum(v for v in kisi.values() if v < 0)], ["Diğer borç", hesap.get("Diğer borç", 0)]]
    satirlar = [s for s in satirlar if s[1]]
    return {"satirlar": satirlar, "varlik": sum(s[1] for s in satirlar if s[1] > 0), "borc": -sum(s[1] for s in satirlar if s[1] < 0),
            "net": sum(s[1] for s in satirlar), "faizli": faizli}       # faizli: çekilen tutarı yazılmamış, borcu faiziyle sayılan kredi


def benim_borcum(db: Database, today: date | None = None) -> dict:
    """Bankalara olan toplam borç ve bunun kişilere ait kısmı; kalanı benim borcumdur."""
    today = today or date.today()
    ad = {"Kredi kartı borçları", "Limiti bilinmeyen kartların ve kartsız taksitler", "Kalan kredi borcu",
          "Avans ve açık hesap borcu", "Kişilere borç", "Diğer borç"}
    ns = net_servet(db, today)["satirlar"]
    satirlar = [[a, -t] for a, t in ns if a in ad]
    satirlar += [[a, -t] for a, t in ns
                 if a in ("Kişilerden alacak", "Kişilerin gelecek taksit ve kredi payları")]
    return {"satirlar": satirlar, "toplam": sum(s[1] for s in satirlar)}


def borc_dokumu(db: Database, today: date | None = None) -> list[list]:
    """Benim satırımın dökümü: [(grup, [(ad, tutar)])] kart kart, kredi kredi, nakit."""
    today = today or date.today()
    kart = [[f"**** {c.card}" + (f" {c.name}" if c.name else ""), c.debt or 0]
            for c in calc.card_statuses(db) if c.card_type == "kredi"]
    kredi = [[f"{x['bank']} - {x['description']}" + (" (faiz dahil)" if d["faizli"] else ""), d["anapara"]]
             for x in db.loans() for d in [kredi_durumu(x, today)]]
    nakit = [[a.name, a.debt] for a in calc.advance_statuses(db)] or [["Açık hesap", calc.overdraft(db)]]
    return [[g, [s for s in satir if s[1]]] for g, satir in (("Kart borçları", kart), ("Kredi borçları", kredi), ("Nakit / açık hesap", nakit))]


def nakit_dagilimi(db: Database, y: int, m: int, today: date | None = None) -> list[list]:
    """Ay içinde hesaptan / cepten çıkan para nereye gitti: [(tür, tutar)]. Kredi kartıyla harcama burada yoktur; kart ödemesi vardır."""
    para = calc.paracardlar(db)
    bas, bit = month_bounds(y, m)
    bugun, kisiye, top = (today or date.today()).isoformat(), calc.kisi_transferleri(db), {}

    def ekle(ad, tutar):
        top[ad] = top.get(ad, 0) + tutar
    for t in db.transactions(bas, bit):
        if t["kind"] == KART_ODEMESI:
            ekle("Kart ödemesi", t["amount_kurus"])
        elif (t["card"] and t["card"] not in para) or t["plan_id"] is not None or t["kind"] not in (HARCAMA, ODEME) or kisiye.get(t["id"]) == "cift":
            continue
        elif t["id"] in kisiye:
            ekle("Kişilere verilen", t["amount_kurus"])
        elif calc.can_move_to_person(t["kind"], t["description"]):
            ekle("Havale / EFT" if t["kind"] == ODEME else "Nakit çekim", t["amount_kurus"])
        elif t["card"]:
            ekle("Paracard harcaması", t["amount_kurus"])
        else:
            ekle("Fatura ve ödemeler", t["amount_kurus"])
    for h in db.person_moves():
        if bas <= h["date"] <= bit and h["kind"] == VERDIM:
            ekle("Kişilere verilen", h["amount_kurus"])
    for d in calc.dues_in_month(db, y, m):
        if d.due.isoformat() <= bugun and not d.card:
            ekle("Kredi taksidi" if d.kind == "kredi" else "Fatura ve ödemeler", d.amount)
    return sorted(([a, t] for a, t in top.items() if t > 0), key=lambda s: -s[1])


def gostergeler(db: Database, today: date | None = None) -> list[list]:
    """Borçlar ekranının kutuları: [ad, tutar, alt yazı, renk]."""
    today = today or date.today()
    st = calc.debt_statuses(db, today)
    taksit, kredi = (sum(d.remaining_amount for d in st if d.kind == k) for k in ("taksit", "kredi"))
    durum = [kredi_durumu(x, today) for x in db.loans()]
    ana, faizli = sum(d["anapara"] for d in durum), sum(d["faizli"] for d in durum)
    return [["Gelecek ödemeler", taksit + kredi, "bugünden sonraki taksit ve krediler", ""], ["Kalan taksit borcu", taksit, "", ""],
            ["Kalan kredi borcu", ana, f"{faizli} kredide çekilen tutar yazılmamış, faizi dahil" if faizli
             else f"anapara; faiziyle {fmt_tl(kredi)}" if kredi != ana else "", ""]]


def harcama_trendi(db: Database, y: int, m: int, aylar: int = 12) -> list[list]:
    """[(ay, harcama + ödeme; benim payım)] eskiden yeniye."""
    out = []
    for i in range(aylar - 1, -1, -1):
        a = add_months(date(y, m, 1), -i)
        s = calc.month_summary(db, a.year, a.month)
        out.append([month_label(a.year, a.month), s.harcama + s.odeme])
    return out
