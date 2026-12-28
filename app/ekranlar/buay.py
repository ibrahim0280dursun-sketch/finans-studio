"""Bu Ay ekranı."""

from datetime import date

from app.data import calc, tahmin, takip
from app.data.money import fmt_tl, month_label
from app.ekranlar.ortak import BEN, Ortak, paylar, _iso, _t


def _kalan_gun(iso, today) -> str:
    if not iso:
        return ""
    n = (date.fromisoformat(iso) - today).days
    if n < 0:
        return "geçti"
    return "bugün" if n == 0 else f"{n} gün"


class BuAy(Ortak):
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
