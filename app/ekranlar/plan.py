"""Plan ekranı (Nakit akışı, Takvim, Bütçe ve abonelikler): maaş, beklenen gelir, senaryo."""

from datetime import date

from app.data import calc, tahmin, takip
from app.data.money import fmt_tl
from app.ekranlar.ortak import Hata, Ortak, _a, _iso, _metin, _sayi, _t, _tutar, _yazi


class Plan(Ortak):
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
