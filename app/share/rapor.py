"""Analiz raporu: aynı bölümler Excel (her bölüm bir sayfa), CSV ve PDF için yazdırılabilir HTML olarak."""

import csv
import html
from io import BytesIO, StringIO

from app.data import analiz, tahmin, takip
from app.data.db import Database
from app.data.money import fmt_tl, month_label
from app.share.excel_export import TL_FMT, _header, _widths

STIL = ("body{font:14px 'Segoe UI',sans-serif;margin:24px;color:#111;background:#fff}h2{margin:22px 0 6px;font-size:16px}"
        "table{border-collapse:collapse;width:100%}td,th{border:1px solid #bbb;padding:4px 8px;text-align:left}"
        "td.para{text-align:right;white-space:nowrap}tr{break-inside:avoid}")


def bolumler(db: Database, y: int, m: int) -> list[tuple[str, list[str], list[list]]]:
    """[(başlık, sütunlar, satırlar)]. int = kuruş; gerisi metin."""
    o, s, mk = analiz.ay_ozeti(db, y, m), analiz.saglik_puani(db, y, m), analiz.maas_yeterliligi(db, y, m)
    kar, va = analiz.harcama_karsilastirma(db, y, m), analiz.varliklar(db)
    hs, kes = analiz.hesap_ozeti(db), analiz.kesintiler(db, y)
    ns = tahmin.net_servet(db)
    return [
        ("Özet", ["Kalem", "Tutar"],
         [["Gelir", o["gelir"]], ["Harcama", o["degisken"]], ["Fatura ve ödeme", o["fatura"]],
          ["Taksit ve kredi", o["taksit_kredi"]], ["Kalan (yalnızca senin payın)", o["kalan"]]]),
        ("Sağlık puanı", ["Ölçüt", "Puan", "Açıklama"],
         [[p[0], f"{p[2]} / {p[1]}", p[3]] for p in s["parcalar"]]
         + [["Toplam", "-" if s["puan"] is None else f"{s['puan']} / 100", s["mesaj"]]]),
        ("Maaş yeterliliği", ["Kalem", "Tutar"],
         [["Aylık gelir", mk["gelir"]], ["Taksit ve kredi", mk["taksit_kredi"]], ["Ortalama fatura", mk["fatura"]],
          ["Ortalama harcama", mk["degisken"]], ["Beklenen kalan", mk["kalan"]], ["Durum", mk["durum"]]]),
        ("Karşılaştırma", ["Etiket", "Bu ay", *kar["aylar"], "Ortalama", "Değişim"],
         [[*r[:-1], "-" if r[-1] is None else f"%{r[-1]:+d}"] for r in kar["satirlar"]]),
        ("Hedefler", ["Hedef", "Tutar", "Biriken", "Vade", "Aylık gereken"],
         [[h["ad"], h["tutar"], h["biriken"], h["tarih"], h["gereken"]] for h in analiz.hedefler(db, y, m)["satirlar"]]),
        ("Döviz ve altın", ["Varlık", "Miktar", "Kur", "TL karşılığı"],
         [[r["ad"], r["miktar"], r["kur"], r["tl"]] for r in va["satirlar"]] + [["Toplam", "", "", va["toplam"]]]),
        ("Hesaplar", ["Hesap", "Tür", "Bakiye"], [r[:3] for r in hs["satirlar"]] + [["Net", "", hs["toplam"]]]),
        (f"Kesintiler {y}", ["Tarih", "Açıklama", "Tür", "Tutar"],
         [["", "Maaş kesintisi (aylık, brüt - net)", "MAAŞ", kes["maas"]], *kes["satirlar"]]),
        ("Yorumlar", ["Yorum"], [[x] for x in takip.yorumlar(db, y, m)]),
        ("Net servet", ["Kalem", "Tutar"], [*ns["satirlar"], ["Net", ns["net"]]]),
        ("Nakit akışı", ["Ay", "Gelir", "Kişilerden", "Taksit ve kredi", "Abonelik", "Tahmini harcama", "Elde kalan"],
         [[s[a] for a in ("ay", "gelir", "kisiler", "taksit_kredi", "abonelik", "harcama", "bakiye")] for s in tahmin.nakit_akisi(db)["satirlar"]]),
        ("Bütçeler", ["Etiket", "Aylık sınır", "Kullanılan", "Durum"],
         [[b["ad"], b["tutar"], b["kullanilan"], b["durum"]] for b in takip.butceler(db, y, m)]),
        ("Abonelikler", ["Abonelik", "Tutar", "Yıllık", "Sonraki ödeme"],
         [[a["ad"], a["guncel"], a["yillik"], a["sonraki"].isoformat()] for a in takip.abonelikler(db)]),
    ]


def _duz(v):
    """Banka açıklaması '=' gibi bir işaretle başlarsa tablo programı onu formül sanmasın."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "@") else v


def uret(db: Database, y: int, m: int, tur: str) -> bytes:
    """tur: xlsx | csv | html"""
    bol = bolumler(db, y, m)
    if tur == "xlsx":
        from openpyxl import Workbook       # açılışta değil, rapor istenince yüklenir
        wb = Workbook()
        wb.remove(wb.active)
        for baslik, sutunlar, satirlar in bol:
            ws = wb.create_sheet(baslik)
            _header(ws, 1, sutunlar)
            _widths(ws, [34] + [18] * (len(sutunlar) - 1))
            for i, satir in enumerate(satirlar, 2):
                for j, v in enumerate(satir, 1):
                    h = ws.cell(i, j, v / 100 if isinstance(v, int) else _duz(v))
                    if isinstance(v, int):
                        h.number_format = TL_FMT
        dosya = BytesIO()
        wb.save(dosya)
        return dosya.getvalue()
    if tur == "csv":       # Türkçe Excel: ayırıcı ';', ondalık ','
        dosya = StringIO()
        w = csv.writer(dosya, delimiter=";")
        for baslik, sutunlar, satirlar in bol:
            w.writerow([baslik])
            w.writerow(sutunlar)
            w.writerows([f"{v / 100:.2f}".replace(".", ",") if isinstance(v, int) else _duz(v) for v in r] for r in satirlar)
            w.writerow([])
        return dosya.getvalue().encode("utf-8-sig")
    e = html.escape
    govde = "".join(
        f"<h2>{e(b)}</h2><table><tr>" + "".join(f"<th>{e(x)}</th>" for x in h) + "</tr>"
        + "".join("<tr>" + "".join(f'<td class="para">{fmt_tl(v, decimals=True)}</td>' if isinstance(v, int)
                                   else f"<td>{e(str(v))}</td>" for v in r) + "</tr>" for r in s) + "</table>"
        for b, h, s in bol)
    ad = f"Finans raporu {month_label(y, m)}"
    return (f'<!DOCTYPE html><html lang="tr"><meta charset="utf-8"><title>{ad}</title><style>{STIL}</style>'
            f"<h1>{ad}</h1>{govde}</html>").encode("utf-8")
