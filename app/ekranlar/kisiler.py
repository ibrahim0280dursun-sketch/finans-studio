"""Kişiler ekranı; ayrıca bir kaydı kişiye atama, bölme ve taşıma (her ekrandan çağrılır)."""

from datetime import date

from app.data import calc, tahmin
from app.data.db import ALDIM, HARCAMA, PAY_ISLEM, PAY_KREDI, PAY_TAKSIT, VERDIM
from app.data.money import fmt_tl, month_bounds, month_label
from app.ekranlar.ortak import BEN, Hata, Ortak, _a, _metin, _sayi, _t, _tr, _tutar, _yazi

KISI_TUR = {"harcama": "Harcama", "odeme": "Ödeme payı", "iade": "İade", "taksit": "Taksit", "kredi": "Kredi payı",
            "verdim": "Para verdim", "aldim": "Ödeme (geri aldım)"}
DONEMLER = ["Seçili ay", "Gelecek ay", "Tümü"]


class Kisiler(Ortak):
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
