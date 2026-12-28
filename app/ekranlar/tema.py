"""Tema ekranı (arayuz/tema.js; RGB Studio'nun Tema sayfasıyla aynı) ve sayfanın görünümü.
Hazır temalar theme/tema.py'de, kullanıcınınkiler ortak galeride (theme/gallery.py) durur."""

import json
from pathlib import Path

from app.ekranlar.ortak import Hata, Ortak
from app.theme import duvar, gallery, renk_uyumu, tema, yazitipi


class Tema(Ortak):
    def _temalarim(self) -> dict:
        try:
            return {ad: t for ad, t in gallery.list_themes().items() if ad not in tema.BUILTIN_THEMES and ad not in tema.ALIASES}
        except OSError:
            return {}

    def _tema_adi(self) -> str:
        db = self._db
        ad = db.get_setting("tema", "Karanlık")
        ad = tema.ALIASES.get(ad, ad)
        if ad in tema.BUILTIN_THEMES or ad in self._temalarim():
            return ad
        eski = db.get_json("ozel_tema", {})
        if ad == "Özel" and eski:                       # 0.4 ve öncesinin özel teması: galeriye bir kez taşınır
            gallery.save_theme(ad, tema.eski_ozel(eski))
            return ad
        return "Karanlık"

    def _tema_renk(self, ad) -> dict:
        return tema.theme_full(tema.BUILTIN_THEMES.get(ad) or self._temalarim().get(ad))

    def _gorunum(self, taslak=None) -> dict:
        """Temanın sayfaya yazılacak hâli (kopru.js: gorunumYaz): kullanılan tema ya da düzenlenen taslak."""
        t = tema.theme_full(taslak) if taslak else self._tema_renk(self._tema_adi())
        if not taslak and self._db.get_setting("renk_kaynak") == "duvar":
            t = renk_uyumu.uyarla(t, renk_uyumu.masaustu_rengi())
        d = {"tema": tema.css(t), **{k: t[k] for k, _ in tema.UI_CHOICES},
             "font": t["font"], "font_dosya": yazitipi.eklenenler().get(t["font"])}
        if t["arkaplan"] == "we":
            we = (duvar.son() if taslak else duvar.liste()).get(t["duvar"])
            if we:
                d["duvar"] = self._duvar(t["duvar"], we)
            else:
                d["arkaplan"] = "duz"            # duvar kağıdı bu bilgisayarda yok (silinmiş ya da tema paylaşılmış)
        return d

    def _duvar(self, kimlik, d):
        return {"id": kimlik, "ad": d["ad"], "tur": d["tur"], "onizleme": d["onizleme"] and duvar.adres(kimlik, "onizleme"),
                "dosya": d["dosya"] and duvar.adres(kimlik, "dosya"), "gorsel": d["paket"] and duvar.adres(kimlik, "gorsel")}

    def _s_tema(self, y, m, sec):
        return {}                 # sayfa verisini kendi yöntemleriyle alır (temalar, tema_onizle ...): yenilenince taslak kaybolmasın

    def temalar(self):
        kutu = lambda ad, t, benim: {"ad": ad, "t": tema.theme_full(t), "benim": benim}      # noqa: E731
        sirali = lambda d: sorted(d, key=yazitipi.sirala_anahtari)      # noqa: E731
        benim = self._temalarim()
        return {"secili": self._tema_adi(), "anahtarlar": [list(k) for k in tema.THEME_KEYS if k[0] != "heading"],
                "temalar": [kutu(ad, tema.BUILTIN_THEMES[ad], False) for ad in sirali(tema.BUILTIN_THEMES)]
                + [kutu(ad, benim[ad], True) for ad in sirali(benim)],
                "fontlar": yazitipi.liste(), "font_dosyalari": yazitipi.eklenenler(), "we": bool(renk_uyumu.we_klasoru() or duvar.klasorler())}

    def renk_uyumu(self):
        """Tema > Renk uyumu: vurgu renkleri masaüstündeki Wallpaper Engine duvar kağıdına uyar (theme/renk_uyumu.py)."""
        kaynak = self._db.get_setting("renk_kaynak") or ""
        return {"kaynak": kaynak, "we": bool(renk_uyumu.we_klasoru()), "renk": bool(kaynak and renk_uyumu.masaustu_rengi()),
                "gorunum": self._gorunum()}

    def renk_kaynak(self, k):
        if k not in ("", "duvar"):
            raise Hata("Bilinmeyen renk kaynağı.")
        self._db.set_setting("renk_kaynak", k)
        return self.renk_uyumu()

    def tema_uygula(self, ad):
        self._db.set_setting("tema", ad)
        return self._gorunum()

    def tema_onizle(self, taslak):
        """Kaydetmeden görünüm (kaydırıcı sürüklenirken); taslak yoksa kayıtlı görünüm."""
        return self._gorunum(taslak)

    def tema_kaydet(self, eski, ad, renkler):
        """Kendi temasını yazar (eski None: yeni tema) ve uygular."""
        ad, benim = str(ad or "").strip()[:40], self._temalarim()
        if not ad:
            raise Hata("Temaya bir ad ver.")
        if ad in tema.BUILTIN_THEMES or ad in tema.ALIASES or (ad in benim and ad != eski):
            raise Hata("Bu adla bir tema zaten var, başka bir ad seç.")
        gallery.save_theme(ad, renkler)
        if eski and eski != ad and eski in benim:
            gallery.delete_theme(eski)
        return self.tema_uygula(ad)

    def tema_sil(self, ad):
        if ad in self._temalarim():
            gallery.delete_theme(ad)
        return self.tema_uygula(self._tema_adi())

    def tema_kod(self, ad):
        return tema.theme_to_code(ad, self._tema_renk(ad))

    def tema_ice(self, metin):
        """Paylaşım kodundan / dosya içeriğinden tema ekler: {"ad"}."""
        try:
            temel, renkler = tema.theme_from_text(metin)
        except ValueError as e:
            raise Hata(f"Tema eklenemedi: {e}") from None
        dolu = {*tema.BUILTIN_THEMES, *tema.ALIASES, *self._temalarim()}
        ad, n = temel, 2
        while ad in dolu:
            ad, n = f"{temel} {n}", n + 1
        gallery.save_theme(ad, renkler)
        return {"ad": ad}

    def tema_dosyadan(self):
        path = self._dosya(False, tur=("Tema (*.json)",))
        if not path:
            return None
        try:
            return self.tema_ice(Path(path).read_text(encoding="utf-8")[:200000])
        except (OSError, UnicodeDecodeError) as e:
            raise Hata(f"Dosya okunamadı: {e}") from None

    def tema_dosyaya(self, ad):
        path = self._dosya(True, ("".join(c for c in ad if c.isalnum() or c in " -_").strip() or "tema") + ".rgbtema.json", ("Tema (*.json)",))
        if not path:
            return None
        veri = {"rgb_studio_tema": 1, "name": ad, "colors": self._tema_renk(ad)}
        try:
            Path(path).write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as e:
            raise Hata(f"Tema kaydedilemedi: {e}") from None
        return {"yol": path}

    def font_ekle(self):
        path = self._dosya(False, tur=("Yazı tipi (*.ttf;*.otf;*.woff;*.woff2)",))
        if not path:
            return None
        try:
            return {"ad": yazitipi.ekle(path)}
        except (OSError, ValueError) as e:
            raise Hata(f"Yazı tipi eklenemedi: {e}") from None

    def duvar_kagitlari(self):
        """Wallpaper Engine kütüphanesi (Tema > Arka plan > Wallpaper Engine penceresi)."""
        return sorted((self._duvar(k, d) for k, d in duvar.liste().items()), key=lambda d: yazitipi.sirala_anahtari(d["ad"]))

    def duvar_yolu(self):
        return {"yol": "\n".join(duvar.klasorler()), "ozel": bool(duvar.OZEL)}

    def duvar_yolu_sec(self, varsayilan):
        """Wallpaper Engine klasörünü kullanıcı seçer (varsayilan: yeniden Steam'den bulunur)."""
        yol = ""
        if not varsayilan:
            secilen = self._klasor_sec()
            if not secilen:
                return None
            yol = duvar.coz(secilen)
            if not yol:
                raise Hata("Bu klasörde Wallpaper Engine duvar kağıdı bulunamadı.")
        duvar.OZEL = yol
        self._db.set_setting("we_path", yol)
        duvar.liste()
        return {"gorunum": self._gorunum()}
