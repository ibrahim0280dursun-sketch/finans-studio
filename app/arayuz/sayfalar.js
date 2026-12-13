// Ekranlar. Her biri Python'dan gelen veriyi (app/kopru.py: _s_<ad>) öğelere çevirir: SAYFA.<ad> = (v, S) => [öğeler].
// v: sayfanın verisi, S: sayfanın seçim / süzgeç durumu (değiştirip yenile() çağrılır). Ortak parçalar kopru.js'te.
"use strict";

const hesapGirdi = { sayi: 6, kalan: 0, mod: 0 };       // Borçlar > hesaplayıcı: yenilemede silinmesin
const borcBol = id => { const [t, i] = String(id).split(":"); return [t, +i]; };

// Seçimi değiştirip sayfayı yeniden okuyan açılır liste
const sureli = (S, anahtar, liste, etiket, sayi = true) =>
  secimKutusu(liste, S[anahtar], d => { S[anahtar] = sayi ? +d : d; yenile(); }, etiket);

SAYFA.buay = v => {
  const ozet = el("div", "ozet");
  for (const [ad, tutar, alt, sinif] of v.ozet) {
    const k = el("section", "kart");
    k.append(el("div", "ad", ad), el("div", "deger " + sinif, para(tutar) || "0 ₺"), el("div", "alt", alt));
    ozet.append(k);
  }
  const enCok = Math.max(1, ...v.etiketler.map(e => Math.abs(e[2])));
  const cubuklar = v.etiketler.map(([ad, renk, tutar]) => {
    const s = el("div", "cubuk"), yol = el("div", "yol"), dolu = el("div", "dolu");
    dolu.style.width = Math.abs(tutar) / enCok * 100 + "%";
    dolu.style.background = renk;
    yol.append(dolu);
    s.append(el("span", "isim", ad), yol, el("span", "tutar", para(tutar)));
    return s;
  });
  return [
    ozet,
    yan("genis-dar",
      kart("Etiketlere göre", ...(cubuklar.length ? cubuklar : [el("p", "aciklama", "Bu ay etiketli harcama yok.")])),
      kart("Kişiler bu ay",
        dizi(dugme("+ Para verdim", "ana kucuk", () => formAc("hareket", null, { tur: "verdim" })),
          dugme("+ Geri aldım", "kucuk", () => formAc("hareket", null, { tur: "aldim" }))),
        tablo(v.kisiler, { ad: "kisiler", bos: "Henüz kişi yok" }))),
    kart("Kart ekstreleri (ödenecek)", tablo(v.ekstreler, { ad: "ekstreler", bos: "Henüz ekstre gelmedi" })),
    yan("",
      kart("Bu ay düşen taksit ve krediler", tablo(v.taksitler, { ad: "taksitler" })),
      kart("Son hareketler", tablo(v.son, { ad: "son" }))),
  ];
};

SAYFA.analiz = v => {
  const { saglik: s, maas: m, kesinti: k } = v;
  const lira = t => para(t) || "0 ₺";
  const aciklama = yazi => el("p", "aciklama", yazi);
  const buyuk = (yazi, sinif = "") => el("div", "buyuk " + sinif, yazi);
  // Elle girilen liste: çift tıkla düzenle, seçip sil
  const liste = (tur, veri, ekle, bos) => {
    const t = tablo(veri, { ad: tur, bos, cift: id => formAc(tur, id) });
    const sec = is => () => { const ids = seciliSatirlar(t); if (ids) is(ids); };
    return [t, dizi(dugme(ekle, "ana kucuk", () => formAc(tur)), dugme("Düzenle", "kucuk", sec(ids => formAc(tur, ids[0]))),
      dugme("Sil", "tehlike kucuk", sec(ids => silSor(tur, ids, "Seçili kayıt silinsin mi?"))))];
  };
  const renk = { yeterli: "iyi", yetersiz: "kotu" }[m.durum] || "";
  const rapor = (yazi, tur) => dugme(yazi, "kucuk", () => yap("rapor", yil, ay, tur));
  return [
    yan("",
      kart("Finansal sağlık puanı", buyuk(s.puan == null ? "Hesaplanamadı" : `${s.puan} / 100`, s.puan == null ? "" : s.puan >= 70 ? "iyi" : s.puan < 40 ? "kotu" : ""),
        ...(s.mesaj ? [aciklama(s.mesaj)] : [tablo(s.tablo, { ad: "saglik" })])),
      kart("Maaş yeterliliği", buyuk(m.oran == null ? "Gelir yazılmamış" : `Maaş ${m.durum}: yük %${m.oran}`, renk),
        aciklama(`Gelir ${lira(m.gelir)} − taksit ve kredi ${lira(m.taksit_kredi)} − fatura ${lira(m.fatura)} − harcama ${lira(m.degisken)} = ${lira(m.kalan)}`),
        aciklama(m.gecmis_ay ? `Fatura ve harcama, kaydı olan son ${m.gecmis_ay} ayın ortalamasıdır.` : "Önceki aylarda kayıt yok; bu ayın harcaması kullanıldı."))),
    kart("Harcama karşılaştırması", ...(v.ay_suruyor ? [aciklama("Bu ay henüz bitmedi; değişim ay sonuna kadar yükselir.")] : []),
      tablo(v.karsilastirma, { ad: "karsilastirma", bos: "Karşılaştıracak harcama yok" })),
    kart("Hedef birikim", aciklama(`Maaştan bu ay kalması beklenen: ${lira(v.hedefler.beklenen)}. Hedefler sırayla bu paradan karşılanır.`),
      ...liste("hedef", v.hedefler.tablo, "+ Hedef", "Henüz hedef yok")),
    yan("",
      kart("Döviz ve altın", buyuk(lira(v.varliklar.toplam)),
        aciklama(v.varliklar.kurlar.map(([, ad, kur]) => `${ad}: ${kur ? lira(kur) : "kur girilmedi"}`).join(" · ")),
        ...liste("varlik", v.varliklar.tablo, "+ Varlık", "Henüz varlık yok"), dugme("Kurları güncelle", "kucuk", () => formAc("kurlar"))),
      kart("Hesaplar", buyuk(lira(v.hesaplar.toplam), v.hesaplar.toplam < 0 ? "kotu" : ""),
        aciklama("Banka ve nakitten kart ve avans borcu düşülmüş hali. Kartlar kendi ekranından gelir; bakiyeler elle güncellenir."),
        ...liste("hesap", v.hesaplar.tablo, "+ Banka / nakit", "Henüz hesap yok"))),
    kart("Vergi ve kesintiler",
      aciklama(k.brut ? `Maaş: brüt ${lira(k.brut)} − net ${lira(k.net)} = ayda ${lira(k.maas)} kesinti (%${Math.round(k.maas / k.brut * 100)}).` : "Maaş kesintisini görmek için brüt maaşını yaz."),
      dizi(dugme(k.brut ? "Brüt maaşı düzenle" : "Brüt maaşı yaz", "kucuk", () => formAc("brut"))),
      aciklama(`Bu yıl işlemlerde bulunan vergi, faiz ve komisyon: ${lira(k.toplam)}`),
      yan("genis-dar", tablo(k.satirlar, { ad: "kesinti", bos: "Kesinti bulunamadı" }), tablo(k.aylik, { ad: "kesinti_ay", bos: "Kesinti bulunamadı" }))),
    kart("Otomatik kategori öğrenme",
      onayKutusu("Aynı işletmeyi iki kez aynı etiketle işaretleyince kuralı kendin ekle", v.ogren, a => yap("ayar", "otomatik_ogren", a)),
      ...v.oneriler.map(o => dizi(el("span", "metin", `${o.kalip} → ${o.etiket} (${o.adet} kayıt)`),
        dugme("Kural ekle", "ana kucuk", () => yap("kural_ekle", o.kalip, o.tag_id)))),
      ...(v.oneriler.length ? [] : [aciklama("Bekleyen öneri yok. Öğrenilen kurallar Etiketler ekranında durur, oradan silebilirsin.")])),
    kart("Rapor", aciklama("PDF için yazdırılabilir raporu açıp Yazdır, PDF olarak kaydet de."),
      dizi(rapor("Excel", "xlsx"), rapor("CSV", "csv"), rapor("Yazdırılabilir rapor (PDF)", "html"))),
  ];
};

SAYFA.borclar = (v, S) => {
  const duzenle = id => formAc(...borcBol(id));
  const bol = id => { const [t, i] = borcBol(id); formAc("bol", i, { hedef: t }); };
  const borclar = tablo(v.borclar, { ad: "borclar", cift: duzenle, bos: "Taksit ya da kredi yok" });
  const ayT = tablo(v.ay, { ad: "ay", cift: bol });
  const sonuc = el("p", "metin", hesapGirdi.sonuc || "");
  const giris = (ad, a) => {
    const l = alan({ ad, deger: hesapGirdi[ad], ...a });
    l.giris.id = "hesap-" + ad;
    l.giris.addEventListener("input", () => { hesapGirdi[ad] = l.giris.value; });
    return l;
  };
  const hesapla = async () => {
    try { hesapGirdi.sonuc = (await py("hesapla", hesapGirdi)).metin; } catch (e) { hesapGirdi.sonuc = e.message; }
    sonuc.textContent = hesapGirdi.sonuc;
  };
  hesapGirdi.tarih ??= D.bugun;
  return [
    dizi(dugme("+ Taksitli alışveriş", "ana", () => formAc("taksit")), dugme("+ Kredi", "", () => formAc("kredi")),
      dugme("Düzenle", "", () => { const s = seciliSatirlar(borclar); if (s) duzenle(s[0]); }),
      dugme("Sil", "tehlike", () => { const s = seciliSatirlar(borclar); silSor("borc", s, "Seçili kayıt silinsin mi?"); })),
    kart("", borclar),
    yan("genis-dar",
      kart("Önümüzdeki 12 ay",
        el("p", "aciklama", "Kişi sütunları o aya düşen taksit/kredi paylarıdır. Bir aya tıkla, o ay ödenecekleri aşağıda gör."),
        tablo(v.plan, { ad: "plan", sec: "ay" })),
      kart("Hesaplayıcı (bilinmeyen tarih / tutar)",
        giris("aylik", { etiket: "Aylık", ipucu: "aylık taksit" }), giris("toplam", { etiket: "Toplam", ipucu: "toplam tutar" }),
        giris("sayi", { etiket: "Taksit sayısı", tur: "sayi", enaz: 1, encok: 240 }),
        giris("kalan", { etiket: "Kalan taksit", tur: "sayi", enaz: 0, encok: 240 }),
        giris("tarih", { etiket: "Tarih", tur: "tarih" }),
        giris("mod", { etiket: "Bu tarih", tur: "secim", secenekler: [[0, "İLK taksit"], [1, "SON taksit"], [2, "SONRAKİ taksit"]] }),
        dugme("Hesapla", "ana", hesapla), sonuc)),
    kart(v.ay_baslik,
      dizi(dugme("Kişilere böl (aylık)", "ana kucuk", () => { const s = seciliSatirlar(ayT, "Önce listeden bir ödeme seç."); if (s) bol(s[0]); })),
      ayT, el("p", "aciklama", v.ay_ozet)),
    kart("Kart ekstreleri geçmişi", tablo(v.ekstreler, { ad: "ekstreler" })),
  ];
};

SAYFA.kartlar = (v, S) => {
  const bol = (hedef, t) => { const s = seciliSatirlar(t); if (s && s.length === 1) formAc("bol", s[0], { hedef }); else if (s) bildir("Bölmek için tek bir satır seç.", "kotu"); };
  const ata = (hedef, t) => { const s = seciliSatirlar(t); if (s) formAc("ata", null, { hedef, ids: s }); };
  const bana = (hedef, t) => { const s = seciliSatirlar(t); if (s) yap("ata", hedef, s, null); };
  const islemler = tablo(v.islemler, { ad: "islemler", cift: id => formAc("bol", id, { hedef: "islem" }) });
  const taksitler = tablo(v.taksitler, { ad: "taksitler", cift: id => formAc("bol", id, { hedef: "taksit" }) });
  return [
    dizi(dugme("+ Kart", "ana", () => formAc("kart")),
      dugme("Kartı düzenle / limit gir", "", () => S.kart ? formAc("kart", S.kart) : bildir("Önce bir kart ekle.", "kotu"))),
    kart("", tablo(v.kartlar, { ad: "kartlar", sec: "kart", cift: id => formAc("kart", id), bos: "Henüz kart yok" }),
      el("p", "aciklama", v.not)),
    kart(v.baslik,
      dizi(dugme("Kişiye ata", "kucuk", () => ata("islem", islemler)), dugme("Kişilere böl", "ana kucuk", () => bol("islem", islemler)),
        dugme("Bana al", "kucuk", () => bana("islem", islemler)), el("span", "esnek"),
        sureli(S, "aralik", v.araliklar, "Dönem")),
      islemler, el("p", "aciklama", v.toplam)),
    kart("Bu karttaki taksitler",
      dizi(dugme("Kişiye ata", "kucuk", () => ata("taksit", taksitler)),
        dugme("Kişilere böl (aylık)", "ana kucuk", () => bol("taksit", taksitler)),
        dugme("Bana al", "kucuk", () => bana("taksit", taksitler))),
      taksitler),
  ];
};

SAYFA.krediler = (v, S) => {
  const kredi = f => () => S.kredi != null ? f(S.kredi) : bildir("Önce bir kredi ekle.", "kotu");
  const hareketler = tablo(v.avans_hareketler, { ad: "avans_hareketler" });
  const avansH = tur => () => formAc("avans_hareket", null, { hesap: S.avans, tur });
  return [
    dizi(dugme("+ Kredi", "ana", () => formAc("kredi")), dugme("Düzenle", "", kredi(id => formAc("kredi", id))),
      dugme("Kişilere böl", "", kredi(id => formAc("bol", id, { hedef: "kredi" }))),
      dugme("Sil", "tehlike", kredi(id => silSor("kredi", [id], "Seçili kredi silinsin mi?")))),
    kart("", tablo(v.krediler, { ad: "krediler", sec: "kredi", cift: id => formAc("kredi", id), bos: "Henüz kredi yok" }),
      el("p", "aciklama", v.toplam)),
    kart("Ödeme planı", el("p", "aciklama", v.plan_baslik), tablo(v.plan, { ad: "plan" })),
    kart("Açık avans hesabı",
      dizi(dugme("+ Avans hesabı", "ana kucuk", () => formAc("avans")),
        dugme("Düzenle", "kucuk", () => S.avans != null && formAc("avans", S.avans)),
        dugme("+ Kullandım", "kucuk", avansH("kullanim")), dugme("+ Ödedim", "kucuk", avansH("odeme")),
        dugme("Hareketi sil", "tehlike kucuk", () => silSor("avans_hareket", seciliSatirlar(hareketler), "Seçili hareket silinsin mi?")),
        dugme("Hesabı sil", "tehlike kucuk", () => S.avans != null && silSor("avans", [S.avans], "Avans hesabı ve hareketleri silinsin mi?"))),
      yan("", tablo(v.avanslar, { ad: "avanslar", sec: "avans", bos: "Avans hesabı yok" }), hareketler)),
  ];
};

SAYFA.kisiler = (v, S) => {
  const kisi = f => () => S.kisi != null ? f(S.kisi) : bildir("Önce bir kişi ekle.", "kotu");
  const hareketler = tablo(v.hareketler, { ad: "hareketler" });
  const arsivle = kisi(async id => {
    if (v.arsivde || await onay("Kişi arşivlensin mi? Geçmiş kayıtları silinmez.", "Arşivle")) yap("kisi_arsiv", id);
  });
  return [
    kart("",
      dizi(dugme("+ Kişi", "ana", () => formAc("kisi")), dugme("Düzenle", "", kisi(id => formAc("kisi", id))),
        dugme(v.arsivde ? "Arşivden çıkar" : "Arşivle", "", arsivle),
        dugme("+ Para verdim", "ana", () => formAc("hareket", null, { tur: "verdim", kisi: S.kisi })),
        dugme("+ Geri aldım", "", () => formAc("hareket", null, { tur: "aldim", kisi: S.kisi })),
        el("span", "esnek"),
        onayKutusu("Arşivlenenleri göster", S.arsiv, a => { S.arsiv = a; yenile(); }),
        dugme("Paylaş (.fstudio)", "", kisi(id => yap("paylas", id, null)))),
      tablo(v.kisiler, { ad: "kisiler", sec: "kisi", cift: id => formAc("kisi", id), bos: "Henüz kişi yok" }),
      el("p", "aciklama", "Harcama: kartımdan yaptığı harcama ile o aya düşen taksit/kredi payı. Gelecek ay: bir sonraki aya "
        + "düşecek paylar. İleriye dönük: seçili aydan sonraki tüm paylar.")),
    kart(v.baslik,
      dizi(sureli(S, "donem", v.donemler, "Dönem"),
        dugme("Hareketi sil", "tehlike kucuk", () => silSor("hareket", seciliSatirlar(hareketler, "Önce bir para hareketi seç."), "Seçili para hareketi silinsin mi?"))),
      hareketler, el("p", "aciklama", v.ozet)),
  ];
};

SAYFA.kayitlar = (v, S) => {
  const sekme = (i, ad) => dugme(ad, S.sekme === i ? "secili" : "", () => { S.sekme = i; yenile(); });
  const sekmeler = dizi(sekme(0, "Tüm kayıtlar"), sekme(1, "İncelenecek mailler" + (v.mailler.s.length ? ` (${v.mailler.s.length})` : "")));
  if (S.sekme === 1) {
    const mail = f => () => S.mail != null ? f(S.mail) : bildir("İncelenecek mail yok.", "kotu");
    return [sekmeler, kart("",
      el("p", "aciklama", "Uygulamanın otomatik okuyamadığı banka mailleri. İşleme çevir ya da yoksay."),
      dizi(dugme("İşleme çevir", "ana", mail(id => formAc("islem", null, { mail: id }))),
        dugme("Yoksay", "tehlike", mail(id => yap("mail_yoksay", id)))),
      yan("", tablo(v.mailler, { ad: "mailler", sec: "mail", bos: "İncelenecek mail yok" }), el("pre", "metin", v.mail_metni)))];
  }
  const kayitlar = tablo(v.kayitlar, { ad: "kayitlar", cift: id => formAc("islem", id) });
  const ara = el("input");
  ara.id = "ara";
  ara.placeholder = "Ara…";
  ara.setAttribute("aria-label", "Kayıtlarda ara");
  ara.value = S.ara;
  ara.style.flex = "1";
  ara.addEventListener("input", () => { S.ara = ara.value; yenile(); });
  const secili = (f, uyari) => () => { const s = seciliSatirlar(kayitlar, uyari); if (s) f(s); };
  return [sekmeler, kart("",
    dizi(ara, sureli(S, "etiket", v.etiketler, "Etiket", false), sureli(S, "kisi", v.kisiler, "Kişi", false),
      sureli(S, "tur", v.turler, "Tür", false),
      onayKutusu("Sadece seçili ay", S.sadece_ay, a => { S.sadece_ay = a; yenile(); })),
    dizi(dugme("+ Yeni işlem", "ana", () => formAc("islem")), dugme("Düzenle", "", secili(s => formAc("islem", s[0]))),
      dugme("Sil", "tehlike", secili(s => silSor("islem", s, `${s.length} kayıt silinsin mi?`))),
      dugme("Etiket ver", "", secili(s => formAc("toplu_etiket", null, { ids: s }))),
      dugme("Kişiye ata", "", secili(s => formAc("ata", null, { hedef: "islem", ids: s }))),
      dugme("Kişiye verdim yap", "", secili(s => formAc("tasi", null, { ids: s }), "Önce bir havale ya da nakit çekim kaydı seç.")),
      el("span", "esnek"),
      dugme("Seçilenleri paylaş", "", secili(s => yap("paylas", null, s), "Önce paylaşmak istediğin kayıtları seç (Ctrl/Shift ile çoklu).")),
      dugme("İçe aktar (.fstudio)", "", () => yap("ice_aktar"))),
    kayitlar, el("p", "aciklama", v.toplam))];
};

SAYFA.etiketler = v => {
  const etiketler = tablo(v.etiketler, { ad: "etiketler", renk: v.renkler, cift: id => formAc("etiket", id) });
  const kurallar = tablo(v.kurallar, { ad: "kurallar", bos: "Kural yok" });
  return [yan("",
    kart("Etiketler",
      dizi(dugme("+ Etiket", "ana kucuk", () => formAc("etiket")),
        dugme("Düzenle", "kucuk", () => { const s = seciliSatirlar(etiketler); if (s) formAc("etiket", s[0]); }),
        dugme("Sil", "tehlike kucuk", () => silSor("etiket", seciliSatirlar(etiketler), "Seçili etiket silinsin mi? Bu etiketli kayıtlar etiketsiz kalır."))),
      etiketler),
    kart("Otomatik etiket kuralları",
      el("p", "aciklama", "Açıklamada bu kelime geçerse etiketi kendiliğinden verilir. Büyük/küçük harf ve Türkçe karakter farkı önemsiz."),
      dizi(dugme("+ Kural", "ana kucuk", () => formAc("kural")),
        dugme("Sil", "tehlike kucuk", () => silSor("kural", seciliSatirlar(kurallar), "Seçili kural silinsin mi?")),
        dugme("Etiketsizlere uygula", "kucuk", () => yap("kurallari_uygula"))),
      kurallar))];
};

SAYFA.ayarlar = v => {
  // yazı kutusu: odaktan çıkınca kaydeder
  const yazi = (etiket, anahtar, deger, ipucu) => {
    const l = alan({ etiket, deger, ipucu });
    l.classList.add("ayar-alan");
    l.giris.addEventListener("change", () => yap("ayar", anahtar, l.giris.value));
    return l;
  };
  const isaret = (etiket, anahtar, deger) => onayKutusu(etiket, deger, a => yap("ayar", anahtar, a));
  const bastan = async () => {
    if (!await onay(`Okunamayan mailler silinip son ${v.gun} günün mailleri yeniden çekilsin mi? Mevcut kayıtların çift olmaz.`, "Baştan çek")) return;
    await yap("bastan_cek");
    mailCek(false);
  };
  const geriYukle = async () => {
    if (await onay("Mevcut veriler seçeceğin yedekle değiştirilecek. Önce otomatik yedek alınır. Devam?", "Yedek seç")) yap("geri_yukle");
  };
  const temaSil = async () => {
    if (await onay(`'${v.tema}' galeriden silinsin mi? Diğer uygulamalardan da kalkar.`, "Sil", true)) { await yap("tema_sil"); temaUygula((await py("tema")).tema); }
  };
  return [
    kart("Gmail bağlantısı (sadece okur, hiçbir maili değiştirmez)",
      el("p", v.sifre_var ? "iyi" : "aciklama", v.gmail ? `${v.gmail} · ${v.sifre_var ? "şifre kayıtlı ✓" : "şifre kayıtlı değil"} · ilk çekmede geriye ${v.gun} gün` : "Henüz bağlanmadı."),
      dizi(dugme("Gmail bağlantısını ayarla", "ana", () => formAc("gmail")), dugme("Mailleri şimdi çek", "", () => mailCek(false)),
        dugme("Baştan çek", "", bastan), isaret("Uygulama açılınca mailleri çek", "acilista_cek", v.acilista_cek))),
    kart("Genel", yazi("Adın", "kullanici_adi", v.ad, "Paylaşım dosyalarında görünecek adın"),
      yazi("Aylık gelir (₺)", "aylik_gelir", v.gelir, "ör. 45.000")),
    kart("Tema",
      dizi(secimKutusu(v.temalar.map(t => [t, t]), v.tema, t => yap("tema_sec", t), "Tema"),
        dugme("Özel temayı düzenle", "", () => formAc("ozel_tema"))),
      el("p", "aciklama", "Tema galerisi RGB Studio ve diğer uygulamalarla ortaktır: buraya kaydettiğin tema orada da seçilebilir. Arkadaşına tema kodunu gönderebilirsin."),
      dizi(dugme("Galeriye kaydet", "onay", () => formAc("tema_kaydet")),
        dugme("Tema kodunu göster", "", async () => metinGoster("Tema kodu", (await py("tema_kodu")).kod)),
        dugme("Kod / dosyadan ekle", "", () => formAc("tema_ekle")), dugme("Galeriden sil", "tehlike", temaSil),
        dugme("Galeri klasörünü aç", "", () => yap("galeri_ac")))),
    kart("Excel",
      dizi(dugme("Seçili ayı Excel'e aktar", "ana", () => yap("excel", yil, ay)),
        isaret("Her ay başında önceki ayı otomatik aktar (Belgeler\\FinansStudio)", "otomatik_excel", v.otomatik_excel))),
    kart("Güncelleme ve yedek", yazi("GitHub deposu", "github_repo", v.depo),
      dizi(dugme("Güncellemeleri kontrol et", "", () => guncellemeBak(false)), dugme("Şimdi yedekle", "", () => yap("yedekle")),
        dugme("Yedekten geri yükle", "", geriYukle),
        dugme("Programı kaldır", "tehlike", async () => {
          if (await onay("Kaldırma penceresi açılsın mı? Orada adım adım sorulur; verilerin sen istemedikçe silinmez.", "Kaldır", true)) yap("kaldir");
        })),
      el("p", "aciklama", `Sürüm ${v.surum}. Güncelleme zip indirmez: yalnızca değişen dosyalar doğrudan depodan çekilir.`)),
  ];
};

if (DEV) basla(); else window.addEventListener("pywebviewready", basla);
