"""Grafikler ekranı: kayıtlardan çizilen hazır pasta ve grafikler. Elle girilenler ayarlardaki 'grafikler' listesindedir.

Satır: [ad, kuruş, renk ya da ""]. "Harcamalar kimin?" dışında harcamalar yalnızca benim payımdır. Hesaplar öteki ekranların fonksiyonlarından gelir; burada yalnızca gruplanır.
"""

import calendar
from datetime import date

from app.data import analiz, calc, tahmin, takip
from app.data.db import HARCAMA, IADE, PAY_ISLEM, TURLER, Database
from app.data.money import month_label

DAGILIM = {"pasta": "Pasta", "halka": "Halka", "cubuk": "Yatay çubuk", "sutun": "Sütun"}      # bir bütünün parçaları
SERI = {"sutun": "Sütun", "cizgi": "Çizgi", "cubuk": "Yatay çubuk"}                            # sırası olan veri (ay, gün)
TURLER_HEPSI = {**DAGILIM, **SERI}


def _grupla(ciftler) -> list[list]:
    top: dict[str, int] = {}
    for ad, tutar in ciftler:
        top[ad] = top.get(ad, 0) + tutar
    return sorted(([a, t, ""] for a, t in top.items() if t > 0), key=lambda s: -s[1])


def _gelir_dagilimi(db: Database, y: int, m: int) -> list[list]:
    s = calc.month_summary(db, y, m)
    taksit, kredi = (sum(d.my_share for d in s.dues if d.kind == k) for k in ("taksit", "kredi"))
    return _grupla([("Harcama", s.harcama - taksit), ("Taksitler", taksit), ("Krediler", kredi),
                    ("Fatura ve ödemeler", s.odeme - kredi), ("Elde kalan", s.kalan)])


def _birikerek(kalemler: list[dict], y: int, m: int, today: date) -> list[list]:
    """Ay içinde gün gün toplam harcama ve ödeme; süren ayda bugüne kadar."""
    son = today.day if (y, m) == (today.year, today.month) else calendar.monthrange(y, m)[1]
    out, toplam = [], 0
    for g in range(1, son + 1):
        toplam += sum(calc.benim_payim(k) for k in kalemler if k["gun"] == f"{y:04d}-{m:02d}-{g:02d}")
        out.append([f"{g} {month_label(y, m).split()[0]}", toplam, ""])
    return out


def hazir(db: Database, y: int, m: int, today: date | None = None) -> list[dict]:
    """[{"kimlik", "ad", "tur", "turler", "not", "satirlar"}]"""
    today, ay = today or date.today(), month_label(y, m)
    kalemler = calc.gunluk_kalemler(db, y, m)
    kartlar = {c["card"]: f"{c['name']} ({c['card']})" if c["name"] else f"**** {c['card']}" for c in db.cards()}
    alisveris = [k for k in kalemler if k["hedef"] == PAY_ISLEM and k["tur"] in (TURLER[HARCAMA], TURLER[IADE])]
    varlik = [s for s in tahmin.net_servet(db, today)["satirlar"] if s[1] > 0]
    pasta = [
        ("etiket", "Harcama ve ödemeler, etikete göre", f"{ay}. Etiketsiz kayıtlar ayrı dilimdir.",
         [[ad, t, renk] for ad, renk, t in calc.tag_breakdown(db, y, m)]),
        ("gelir", "Gelir nereye gitti?", f"{ay}. Gelir yetmediyse 'Elde kalan' dilimi olmaz.", _gelir_dagilimi(db, y, m)),
        ("kisi", "Harcamalar kimin?", f"{ay}. Senin payın ve kişilere yazılan paylar; kişilerin payı öteki grafiklere girmez.",
         _grupla([("Ben", calc.benim_payim(k)) for k in kalemler] + [(ad, t) for k in kalemler for _p, ad, t in k["paylar"]])),
        ("kart", "Hangi karttan çıktı?", f"{ay}. Kartsız: havale, nakit, fatura ve krediler.",
         _grupla((kartlar.get(k["kart"], f"**** {k['kart']}") if k["kart"] else "Kartsız", calc.benim_payim(k)) for k in kalemler)),
        ("isyeri", "En çok harcanan yerler", f"{ay}. Taksit ve krediler hariç.",
         _grupla((analiz._kalip(k["ad"]) or k["ad"], calc.benim_payim(k)) for k in alisveris)[:12]),
        ("borc", "Borçların dağılımı", "Bugünkü durum; kişilerin payları düşülmeden.",
         _grupla((ad, t) for _g, satirlar in tahmin.borc_dokumu(db, today) for ad, t in satirlar)),
        ("varlik", "Varlıkların dağılımı", "Bugünkü durum; alacaklar dahil.", _grupla(varlik)),
        ("abonelik", "Abonelikler, bir yılda", "Plan ekranındaki aboneliklerin yıllık tutarı.",
         _grupla((a["ad"], a["yillik"]) for a in takip.abonelikler(db, today))),
    ]
    seri = [
        ("trend", "Harcama ve ödemeler, son 12 ay", "sutun", f"{ay} ile biten 12 ay.", [[a, t, ""] for a, t in tahmin.harcama_trendi(db, y, m)]),
        ("biriken", "Ay içinde biriken harcama", "cizgi", f"{ay}. Her gün, o güne kadarki toplamdır.", _birikerek(kalemler, y, m, today)),
        ("hafta", "Haftanın hangi günü?", "sutun", f"{ay} ile biten üç ay. Taksit, kredi ve faturalar hariç.",
         [[g.capitalize(), t, ""] for g, t in zip(takip.GUNLER, takip.haftanin_gunleri(db, y, m)[0])]),
        ("azalma", "Kalan taksit ve kredi ödemesi", "cizgi", "Bugünden sonraki 12 ayın sonunda kalan.", [[a, t, ""] for a, t in tahmin.borc_azalma(db, today)]),
    ]
    return ([{"kimlik": k, "ad": ad, "tur": "cubuk" if k == "isyeri" else "pasta", "turler": list(DAGILIM.items()), "not": n, "satirlar": s} for k, ad, n, s in pasta]
            + [{"kimlik": k, "ad": ad, "tur": tur, "turler": list(SERI.items()), "not": n, "satirlar": s} for k, ad, tur, n, s in seri])
