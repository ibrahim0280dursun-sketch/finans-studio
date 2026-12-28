"""Varlıklar ekranı: hesaplar, döviz ve altın, hedef birikim."""

from datetime import date

from app import kur
from app.data import analiz, calc, tahmin
from app.ekranlar.ortak import Hata, Ortak, _a, _metin, _t, _tutar, _yazi

HESAP_TUR = ("Banka", "Nakit", "Diğer alacak", "Diğer borç")


class Varliklar(Ortak):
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
