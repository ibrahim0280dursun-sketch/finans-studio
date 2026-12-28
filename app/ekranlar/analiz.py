"""Analiz ekranı (Özet, Grafikler, Rapor): brüt maaş, kullanıcının grafikleri, rapor ve Excel dosyası."""

import os
import re
from datetime import date

from app import paths
from app.data import analiz, grafikler, takip
from app.data.money import parse_tl
from app.ekranlar.ortak import Hata, Ortak, _a, _metin, _t, _tutar, _yazi
from app.share import excel_export, rapor


class Analiz(Ortak):
    def _s_analiz(self, y, m, sec):
        db = self._db
        s, kar = analiz.saglik_puani(db, y, m), analiz.harcama_karsilastirma(db, y, m)
        return {
            "yorumlar": takip.yorumlar(db, y, m),
            "saglik": {"puan": s["puan"], "mesaj": s["mesaj"],
                       "tablo": _t(["Ölçüt", "Puan", "Açıklama"], [[p[0], f"{p[2]} / {p[1]}", p[3]] for p in s["parcalar"]])},
            "maas": analiz.maas_yeterliligi(db, y, m),
            "karsilastirma": _t(["Etiket", "Bu ay", *kar["aylar"], "Ortalama", "Değişim"],
                                [[*r[:-1], "" if r[-1] is None else f"%{r[-1]:+d}"] for r in kar["satirlar"]],
                                para=range(1, len(kar["aylar"]) + 3)),
            "ay_suruyor": (y, m) == (date.today().year, date.today().month),
        }

    def _s_kesinti(self, y, m, sec):
        kes = analiz.kesintiler(self._db, y)
        return {"otomatik_excel": self._db.get_setting("otomatik_excel", "1") == "1",
                "yil": y, "toplam": kes["toplam"], "brut": kes["brut"], "net": kes["net"], "maas": kes["maas"], "aylik": _t(["Ay", "Toplam"], kes["aylik"], para=(1,)),
                "satirlar": _t(["Tarih", "Açıklama", "Tür", "Tutar"], kes["satirlar"], para=(3,), tarih=(0,))}

    def _s_grafikler(self, y, m, sec):
        return {"hazir": grafikler.hazir(self._db, y, m), "turler": list(grafikler.TURLER_HEPSI.items()),
                "benim": self._db.get_json("grafikler", [])}

    def _f_brut(self, k, ek):
        return {"baslik": "Brüt maaş", "not": "Net maaş Sistem'deki aylık gelirdir. Aradaki fark maaş kesintisi sayılır.",
                "alanlar": [_a("brut", "Aylık brüt maaş (₺)", _yazi(int(self._db.get_setting("brut_gelir", "0") or 0)))]}

    def _k_brut(self, k, d, ek):
        brut = _tutar(d, "brut", zorunlu=False, sifir=True) or 0
        if brut and brut < int(self._db.get_setting("aylik_gelir", "0") or 0):
            raise Hata("Brüt maaş, Sistem'deki net gelirden küçük olamaz.")
        self._db.set_setting("brut_gelir", brut)

    def _k_grafik(self, k, d, ek):
        """Kullanıcının kendi grafiği. Pencereyi sayfa çizer (sayfalar.js: grafikDuzenle); satirlar: [[ad, tutar yazısı, renk]]."""
        ad, tur, satirlar = _metin(d, "ad", "Grafiğe bir ad yaz.")[:80], d.get("tur"), []
        if tur not in grafikler.TURLER_HEPSI:
            raise Hata("Grafik türünü seç.")
        for isim, tutar, renk in d.get("satirlar") or []:
            isim, tutar = str(isim).strip()[:60], str(tutar).strip()
            if not isim and not tutar:
                continue                                    # boş bırakılan satır
            if not isim:
                raise Hata(f"{tutar} tutarının adını yaz.")
            try:
                kurus = parse_tl(tutar)
            except (ValueError, OverflowError):
                raise Hata(f"{isim}: tutarı sayı olarak yaz (ör. 1.250,50).") from None
            if kurus < 0 and tur in ("pasta", "halka"):
                raise Hata(f"{isim}: pastada eksi tutar olmaz. Sütun ya da çizgi seç.")
            satirlar.append([isim, kurus, renk if re.fullmatch(r"#[0-9a-fA-F]{6}", str(renk)) else ""])
        if not any(s[1] for s in satirlar):
            raise Hata("En az bir satıra ad ve tutar yaz.")
        self._kalem_yaz("grafik", k, {"ad": ad, "tur": tur, "satirlar": satirlar[:60]})

    def rapor(self, yil, ay, tur):
        """tur: xlsx | csv | html (html: açılan sayfadan Yazdır > PDF olarak kaydet)."""
        if tur not in ("xlsx", "csv", "html"):
            raise Hata("Bilinmeyen rapor türü.")
        yol = paths.export_dir() / f"Analiz-{int(yil):04d}-{int(ay):02d}.{tur}"
        try:
            yol.write_bytes(rapor.uret(self._db, int(yil), int(ay), tur))
        except PermissionError:
            raise Hata("Dosya şu an açık. Kapatıp tekrar dene.") from None
        try:
            os.startfile(str(yol))
        except Exception:
            pass
        return {"mesaj": f"Kaydedildi:\n{yol}", "dosya": str(yol)}

    def excel(self, yil, ay):
        path = paths.export_dir() / f"FinansStudio-{int(yil):04d}-{int(ay):02d}.xlsx"
        try:
            excel_export.export_month(self._db, int(yil), int(ay), path)
        except PermissionError:
            raise Hata("Dosya şu an Excel'de açık. Kapatıp tekrar dene.") from None
        try:
            os.startfile(str(path))       # Windows'ta dosyayı açar
        except Exception:
            pass
        return {"mesaj": f"Kaydedildi:\n{path}"}
