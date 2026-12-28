"""Kayıtlar ekranı (Tüm kayıtlar, Kontrol et, Etiketler ve kurallar): işlem, etiket, iade; .fstudio paylaşımı ve banka dökümü aktarma."""

import re
import time
from datetime import date
from pathlib import Path

from app.data import analiz, calc, takip
from app.data.db import GELIR, HARCAMA, IADE, KART_ODEMESI, ODEME, PAY_ISLEM, TURLER, _norm
from app.data.money import fmt_tl, month_bounds
from app.ekranlar.ortak import Hata, Ortak, _a, _iso, _metin, _sayi, _t, _tutar, _yazi
from app.share import banka_dosyasi, share_file

ETIKET_TUR = {"her_ikisi": "Harcama ve ödeme", "harcama": "Harcama", "odeme": "Ödeme"}
FSTUDIO = ("Finans Studio paylaşım (*.fstudio)",)
BANKA_DOSYASI = ("Banka dökümü (*.xlsx;*.csv;*.txt;*.xls)",)


class Kayitlar(Ortak):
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

    def _f_toplu_etiket(self, k, ek):
        return {"baslik": "Etiket ver", "alanlar": [_a("tag", "Etiket", "", "secim", secenekler=self._etiket_sec())]}

    def _k_toplu_etiket(self, k, d, ek):
        for i in ek["ids"]:
            self._db.update_transaction(i, tag_id=_sayi(d.get("tag")))
        return self._ogren()

    def kural_ekle(self, kalip, etiket):
        """Analiz'deki öneriyi kurala çevirir; sonraki harcamalar kendiliğinden etiketlenir."""
        self._db.add_rule(str(kalip), int(etiket))
        n = self._db.apply_rules_to_untagged()
        return {"mesaj": f"Kural eklendi, {n} etiketsiz kayıt da etiketlendi." if n else "Kural eklendi."}

    def yoksay(self, anahtar):
        """Öneri ya da şüpheyi bir daha göstermez."""
        takip.yoksay(self._db, str(anahtar))

    def kurallari_uygula(self):
        return {"mesaj": f"{self._db.apply_rules_to_untagged()} kayıt etiketlendi."}

    def mail_yoksay(self, review_id):
        self._db.set_review_status(review_id, "yoksayildi")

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
