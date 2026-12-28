"""Borçlar ekranı (Genel, Kredi kartları, Krediler ve açık hesap): taksit, kart, kredi, avans hesabı."""

from datetime import date

from app.data import calc, tahmin, takip
from app.data.db import (AVANS_KULLANIM, AVANS_ODEME, HARCAMA, IADE, KART_ODEMESI, PAY_ISLEM, PAY_KREDI, PAY_TAKSIT,
                         TURLER)
from app.data.money import fmt_tl, month_bounds, month_label, parse_tl
from app.ekranlar.ortak import Hata, Ortak, paylar, _a, _iso, _metin, _sayi, _t, _tr, _tutar, _yazi

ARALIKLAR = ["Seçili ay", "Son ekstreden beri", "Tümü"]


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


class Borclar(Ortak):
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

    def borc_kapat(self, d):
        ln = next((x for x in self._db.loans() if x["id"] == _sayi(d.get("kredi"))), None)
        if ln is None:
            raise Hata("Önce bir kredi seç.")
        r = tahmin.borc_kapat(ln, _tutar(d, "ek"))
        bit = "Kredi tamamen kapanır" if not r["yeni_ay"] else f"Kredi {r['erken']} ay erken biter ({r['kalan_taksit']} yerine {r['yeni_ay']} taksit)"
        return {"metin": f"{fmt_tl(r['ek'])} ara ödeme ile: {bit}. "
                         + (f"Yaklaşık {fmt_tl(r['kazanc'])} faiz ödemezsin." if r["oran"]
                            else "Çekilen tutar yazılı olmadığı için faiz kazancı hesaplanamadı; Krediler'den ekle.")}

    def hesapla(self, d):
        return {"metin": hesapla_metin(d)}
