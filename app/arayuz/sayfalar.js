// Ekranlar. Her biri Python'dan gelen veriyi (app/ekranlar/: _s_<ad>) öğelere çevirir: SAYFA.<ad> = (v, S) => [öğeler].
// v: sayfanın verisi, S: sayfanın seçim / süzgeç durumu (değiştirip yenile() çağrılır). Ortak parçalar kopru.js'te.
"use strict";

const hesapGirdi = { sayi: 6, kalan: 0, mod: 0 };       // Borçlar > hesaplayıcı: yenilemede silinmesin
const borcBol = id => { const [t, i] = String(id).split(":"); return [t, +i]; };

// Seçimi değiştirip sayfayı yeniden okuyan açılır liste
const sureli = (S, anahtar, liste, etiket, sayi = true) =>
  secimKutusu(liste, S[anahtar], d => { S[anahtar] = sayi ? +d : d; yenile(); }, etiket);

const planGirdi = { taksit: 6 }, planSonuc = {};         // senaryo ve borç kapatma: yenilemede silinmesin

// --- Ortak parçalar
const lira = t => para(t) || "0 ₺", SVG = "http://www.w3.org/2000/svg";
const aciklama = yazi => el("p", "aciklama", yazi);
const buyuk = (yazi, sinif = "") => el("div", "buyuk " + sinif, yazi);
// Elle girilen liste: çift tıkla düzenle, seçip sil
const liste = (tur, veri, ekle, bos) => {
  const t = tablo(veri, { ad: tur, bos, cift: id => formAc(tur, id) });
  const sec = is => () => { const ids = seciliSatirlar(t); if (ids) is(ids); };
  return [t, dizi(dugme(ekle, "ana kucuk", () => formAc(tur)), dugme("Düzenle", "kucuk", sec(ids => formAc(tur, ids[0]))),
    dugme("Sil", "tehlike kucuk", sec(ids => silSor(tur, ids, "Seçili kayıt silinsin mi?"))))];
};
// Eksen yazısı: "Ocak 2026" -> "Oca", "12 Aralık" -> "12"; ötekiler olduğu gibi (sığmazsa üç nokta)
const eksenAdi = s => { const ilk = s.split(" ")[0]; return AYLAR.includes(ilk) ? ilk.slice(0, 3) : /^\d{1,2} \D/.test(s) ? ilk : s; };
// Tek serilik sütun (ya da cizgi: true ile çizgi) grafik. seri: [[ay, kuruş]]. Üstüne gelince / dokununca değeri üstte yazar; secili: ilk yazılan sıra.
function grafik(seri, ad, secili = seri.length - 1, cizgi = false) {
  const kutu = el("div", "grafik" + (cizgi ? " cizgi" : "")), okuma = el("p", "okuma"), alan = el("div", "alan-ciz"), eksen = el("div", "eksen");
  const ust = Math.max(0, ...seri.map(s => s[1])), alt = Math.min(0, ...seri.map(s => s[1])), boy = ust - alt || 1;
  alan.setAttribute("role", "group");
  alan.setAttribute("aria-label", ad);
  const oku = i => {
    okuma.replaceChildren(el("span", null, seri[i][0] + ": "), el("strong", null, lira(seri[i][1])));
    [...alan.children].forEach((b, j) => b.classList.toggle("secili", i === j));
  };
  seri.forEach(([ay, t], i) => {
    const b = el("button", "sutun" + (t < 0 ? " eksi" : "")), dolu = el("span");
    b.type = "button";
    b.setAttribute("aria-label", `${ay}: ${lira(t)}`);
    dolu.style.height = cizgi ? "" : Math.abs(t) / boy * 100 + "%";
    dolu.style.bottom = (cizgi || t < 0 ? t - alt : -alt) / boy * 100 + "%";
    b.append(dolu);
    for (const o of ["mouseenter", "focus", "click"]) b.addEventListener(o, () => oku(i));
    alan.append(b);
    eksen.append(el("span", null, i % Math.ceil(seri.length / 16) ? "" : eksenAdi(ay)));
  });
  alan.style.setProperty("--sifir", -alt / boy * 100 + "%");
  kutu.append(okuma, alan, eksen);
  if (cizgi) {
    const svg = document.createElementNS(SVG, "svg"), yol = document.createElementNS(SVG, "polyline"), sar = el("div", "cizgi-alan");
    svg.setAttribute("viewBox", "0 0 100 100");
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("aria-hidden", "true");
    yol.setAttribute("points", seri.map((s, i) => `${(i + .5) / seri.length * 100},${(ust - s[1]) / boy * 100}`).join(" "));
    svg.append(yol);
    alan.replaceWith(sar);
    sar.append(svg, alan);
  }
  if (seri.length) oku(Math.min(secili, seri.length - 1));
  return kutu;
}

// Deneme formu: kaydetmez, Python'dan gelen cümleyi (ve varsa tabloyu) altına yazar
function deneme(eylem, alanlar, yazi) {
  const cikti = el("div", "cikti");
  const yazdir = () => {
    const r = planSonuc[eylem];
    if (r) cikti.replaceChildren(el("p", "metin" + (r.hata ? " kotu" : ""), r.hata || r.metin), ...(r.tablo ? [tablo(r.tablo, { ad: eylem })] : []));
  };
  cikti.setAttribute("role", "status");
  yazdir();
  const girisler = alanlar.map(a => {
    const l = alan({ ...a, deger: planGirdi[a.ad] ?? a.deger });
    l.giris.id = eylem + "-" + a.ad;
    planGirdi[a.ad] = l.giris.value;
    l.giris.addEventListener("input", () => { planGirdi[a.ad] = l.giris.value; });
    return l;
  });
  return [...girisler, dugme(yazi, "ana", async () => {
    try { planSonuc[eylem] = await py(eylem, planGirdi); } catch (e) { planSonuc[eylem] = { hata: e.message }; }
    yazdir();
  }), cikti];
}

const kisaPara = t => SAYI.format(t / 100);
// Ay takvimi: her gün bir kutu; günün toplamı ve ilk kayıtları görünür. Güne ya da kayda tıklayınca ayrıntı penceresi açılır.
// gunler: { "2026-12-08": [kayıt] }; kayıt: {kimlik: "islem:3" | "taksit:1" | "kredi:2" | null, ad, tutar, sayilan, tur, renk, ...}
// toplamYaz(kayıtlar) -> günün köşesindeki yazı; kisiler verilirse penceredeki kayıtlar kişiye atanabilir.
function ayTakvimi(gunler, toplamYaz, kisiler) {
  const kutu = el("div", "takvim"), bas = (new Date(yil, ay - 1, 1).getDay() + 6) % 7, son = new Date(yil, ay, 0).getDate();
  const hucre = Math.ceil((bas + son) / 7) * 7;
  for (const g of ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]) kutu.append(el("div", "gun-adi", g));
  for (let i = 0; i < hucre; i++) {
    const g = i - bas + 1, sonSira = i >= hucre - 7 ? " son-sira" : "";
    if (g < 1 || g > son) {                        // komşu ayların günleri soluk
      const h = el("div", "gun disi" + sonSira);
      h.append(el("span", null, new Date(yil, ay - 1, g).getDate()));
      kutu.append(h);
      continue;
    }
    const iso = `${yil}-${String(ay).padStart(2, "0")}-${String(g).padStart(2, "0")}`, kayitlar = gunler[iso] || [];
    const h = el("div", "gun" + (iso === D.bugun ? " bugun" : "") + sonSira), ust = el("div", "ust"), t = kayitlar.length ? toplamYaz(kayitlar) : "";
    h.tabIndex = 0;
    h.setAttribute("role", "button");
    h.setAttribute("aria-label", `${g} ${AYLAR[ay - 1]}: ${kayitlar.length} kayıt${t ? ", toplam " + t : ""}`);
    ust.append(el("span", null, g), el("strong", null, t));
    h.append(ust);
    for (const k of kayitlar.slice(0, kayitlar.length > 3 ? 2 : 3)) {
      const b = el("button", "kayit" + (k.sayilan ? "" : " sayilmaz"), `${kisaPara(k.tutar)} ${k.ad}`);
      b.type = "button";
      b.title = `${k.ad}: ${para(k.tutar)} (${k.tur})${k.kimin ? "\n" + k.kimin : ""}`;
      if (k.renk) b.style.setProperty("--renk", k.renk);
      b.addEventListener("click", e => { e.stopPropagation(); gunPenceresi(iso, kayitlar, kisiler, k); });
      h.append(b);
    }
    if (kayitlar.length > 3) h.append(el("span", "fazla", `+${kayitlar.length - 2} kayıt daha`));
    const ac = () => gunPenceresi(iso, kayitlar, kisiler);
    h.addEventListener("click", ac);
    h.addEventListener("keydown", e => { if (e.target === h && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); ac(); } });
    kutu.append(h);
  }
  document.querySelector("dialog.gun-pencere[open]")?.tazele?.(gunler, kisiler);
  return kutu;
}
// Takvimde tıklanan günün (tek verilirse yalnızca o kaydın) penceresi: kişi atama, bölme, düzenleme.
// Atama ve kayıttan sonra açık kalır: sayfa yenilenince ayTakvimi içini tazeler.
function gunPenceresi(iso, kayitlar, kisiler, tek) {
  const d = pencere(tarih(iso));
  d.classList.add("gun-pencere");
  d.tazele = (gunler, kisiler) => {
    const y = d.scrollTop, l = (gunler[iso] || []).filter(k => !tek || (tek.kimlik ? k.kimlik === tek.kimlik : k.ad === tek.ad));
    if (tek && !l.length) return d.close();        // kaydın tarihi değişti
    d.replaceChildren(d.firstChild, ...gunIcerik(d, iso, l, kisiler));
    d.scrollTop = y;
  };
  d.append(...gunIcerik(d, iso, tek ? [tek] : kayitlar, kisiler));
  d.showModal();
}
function gunIcerik(d, iso, kayitlar, kisiler) {
  const icerik = [], alt = el("div", "alt");
  if (!kayitlar.length) icerik.push(aciklama("Bu gün kayıt yok."));
  for (const k of kayitlar) {
    const s = el("div", "gun-kayit"), [hedef, id] = (k.kimlik || "").split(":"), no = +id;
    s.append(el("b", null, k.ad), el("span", "tutar", para(k.tutar)),
      el("span", "alt-yazi", [k.tur, k.etiket, k.kart && "**** " + k.kart, k.kimin, k.not].filter(Boolean).join(" · ")));
    if (hedef) {
      const is = el("div", "dizi");
      if (kisiler && kisiler.length > 1 && k.atanir) {
        const kimin = secimKutusu(kisiler, k.kisi ?? "", async v => { if (await yap("ata", hedef, [no], v ? +v : null) === undefined) yenile(); }, "Kimin");
        kimin.id = "kimin-" + k.kimlik;            // yenile() odağı geri verir
        is.append(kimin, dugme("Kişilere böl", "kucuk", () => formAc("bol", no, { hedef })));
      }
      is.append(dugme("Düzenle", "kucuk", () => formAc(hedef, no)));
      // silerken kapanır: açık pencerenin arkasındaki "Geri al" tıklanamaz
      if (hedef === "islem") is.append(dugme("Sil", "tehlike kucuk", () => { d.close(); silSor("islem", [no], `${k.ad} (${para(k.tutar)}) kaydı silinsin mi?`); }));
      s.append(is);
    }
    icerik.push(s);
  }
  if (iso <= D.bugun) alt.append(dugme("+ Bu güne işlem ekle", "sol", () => formAc("islem", null, { gun: iso })));
  alt.append(dugme("Kapat", "ana", () => d.close()));
  return [...icerik, alt];
}

// Pasta: [[ad, tutar, renk]]. En büyük 5 dilim + "Kalan ... kalem"; renk verilmezse sıradaki renk. Ad, tutar ve yüzde yanda yazar.
// halka: ortası boş çizilir ve toplam ortaya yazılır.
const PASTA_RENK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#9887ef"];
function pasta(dilimler, ad, halka = false) {
  const art = dilimler.filter(d => d[1] > 0), top = art.reduce((t, d) => t + d[1], 0), kutu = el("div", "pasta"), liste_ = el("ul");
  if (!top) return aciklama("Bu ay gösterilecek kayıt yok.");
  const goster = art.length > 6 ? [...art.slice(0, 5), [`Kalan ${art.length - 5} kalem`, art.slice(5).reduce((t, d) => t + d[1], 0), "#596273"]] : art;
  const ns = SVG, svg = document.createElementNS(ns, "svg"), parcalar = [];
  svg.setAttribute("viewBox", "0 0 200 200");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `${ad}: ` + goster.map(d => `${d[0]} %${Math.round(d[1] / top * 100)}`).join(", "));
  let aci = -Math.PI / 2;
  goster.forEach(([isim, t, renk], i) => {
    const pay = t / top, son = aci + pay * 2 * Math.PI, r = renk || PASTA_RENK[i];
    const p = document.createElementNS(ns, pay > .9999 ? "circle" : "path"), nokta = a => `${100 + 96 * Math.cos(a)} ${100 + 96 * Math.sin(a)}`;
    if (pay > .9999) { p.setAttribute("cx", 100); p.setAttribute("cy", 100); p.setAttribute("r", 96); }
    else p.setAttribute("d", `M100 100 L${nokta(aci)} A96 96 0 ${pay > .5 ? 1 : 0} 1 ${nokta(son)} Z`);
    p.setAttribute("fill", r);
    const ipucu = document.createElementNS(ns, "title");
    ipucu.textContent = `${isim}: ${para(t)} (%${(pay * 100).toFixed(1).replace(".", ",")})`;
    p.append(ipucu);
    const s = el("li"), kare = el("i");
    kare.style.background = r;
    s.append(kare, el("span", null, isim), el("span", null, para(t)), el("span", null, "%" + (pay < .01 ? "<1" : Math.round(pay * 100))));
    for (const o of [p, s]) {
      o.addEventListener("mouseenter", () => parcalar.forEach(x => x.classList.toggle("sonuk", x !== p)));
      o.addEventListener("mouseleave", () => parcalar.forEach(x => x.classList.remove("sonuk")));
    }
    parcalar.push(p);
    svg.append(p);
    liste_.append(s);
    aci = son;
  });
  if (halka) {
    const delik = document.createElementNS(ns, "circle"), yazi = document.createElementNS(ns, "text");
    for (const [k, d] of [["cx", 100], ["cy", 100], ["r", 58], ["class", "delik"]]) delik.setAttribute(k, d);
    for (const [k, d] of [["x", 100], ["y", 100]]) yazi.setAttribute(k, d);
    yazi.textContent = kisaPara(top) + " ₺";
    svg.append(delik, yazi);
  }
  kutu.append(svg, liste_);
  return kutu;
}
// Yatay çubuklar: satirlar [[ad, kuruş, renk]]; en uzunu en büyük tutardır, eksi tutar kırmızıdır
function yatayCubuk(satirlar) {
  const enCok = Math.max(1, ...satirlar.map(s => Math.abs(s[1])));
  return satirlar.map(([ad, tutar, renk]) => {
    const s = el("div", "cubuk"), yol = el("div", "yol"), dolu = el("div", "dolu"), isim = el("span", "isim", ad);
    dolu.style.width = Math.abs(tutar) / enCok * 100 + "%";
    dolu.style.background = tutar < 0 ? "var(--tehlike)" : renk || "var(--vurgu)";
    isim.title = ad;
    yol.append(dolu);
    s.append(isim, yol, el("span", "tutar", lira(tutar)));
    return s;
  });
}

// Kişinin "Toplam borç" sağlaması: nakit, kart, kredi kalemleri ve toplam
async function dokumAc(kimlik) {
  let v;
  try { v = await py("kisi_dokum", kimlik, yil, ay); } catch (e) { return bildir(e.message, "kotu"); }
  const d = pencere(`${v.ad}: borcun sağlaması`), alt = el("div", "alt");
  d.classList.add("gun-pencere");
  const bolum = b => [el("div", "baslik-alt", `${b.ad}: ${lira(b.toplam)}`), ...(b.tablo.s.length ? [tablo(b.tablo, { ad: "dokum-" + b.ad })] : [aciklama("Kayıt yok.")])];
  d.append(aciklama(v.not), ...v.bolumler.flatMap(bolum));
  if (v.bolumler.length > 1) d.append(el("p", "metin", v.bolumler.map(b => `${b.ad.split(":")[0]} ${lira(b.toplam)}`).join("  +  ")));
  d.append(el("p", "buyuk", `Toplam borç: ${lira(v.toplam)}`), ...v.ayrinti.flatMap(bolum));
  alt.append(dugme("Kapat", "ana", () => d.close()));
  d.append(alt);
  d.showModal();
}

SAYFA.plan = v => {
  const a = v.akis, son = a.seri[a.seri.length - 1];
  return [
    kart("Nakit akışı tahmini",
      buyuk(`${son[0]} sonunda elinde tahmini ${lira(son[1])}`, son[1] < 0 ? "kotu" : ""),
      ...(a.hesap_var ? [] : [aciklama("Banka ve nakit bakiyeni yazmadığın için tahmin 0 ₺'den başlıyor."), dizi(dugme("+ Banka / nakit", "kucuk", () => formAc("hesap")))]),
      ...(a.gelir ? [] : [aciklama("Aylık gelir yazılmamış; maaş hesaba katılmadı. Aşağıdaki \"Maaş ve maaş günü\" ile yaz.")]),
      grafik(a.seri, "Ay sonunda elde kalan tahmini para"),
      tablo(a.tablo, { ad: "akis" }),
      aciklama(`Başlangıç: banka ve nakitten birikmiş kart borcu düşülünce ${lira(a.baslangic)}. Bu ayın yalnızca kalan günleri sayılır. `
        + (a.gecmis_ay ? `Harcama, kaydı olan son ${a.gecmis_ay} ayın ortalamasıdır.` : "Önceki aylarda kayıt yok; bu ayın harcaması kullanıldı.")),
      dizi(dugme("Maaş ve maaş günü", "kucuk", () => formAc("maas")), el("span", "aciklama", `Her ayın ${a.gun}. günü ${lira(a.gelir)}`))),
    yan("",
      kart("Senaryo: bunu alırsam?", aciklama("Hiçbir şey kaydedilmez, yalnızca sonraki 6 ay hesaplanır."),
        ...deneme("senaryo", [{ ad: "ad", etiket: "Ne alıyorsun?", ipucu: "ör. Telefon" }, { ad: "tutar", etiket: "Tutar (₺)", ipucu: "ör. 25.000" },
          { ad: "taksit", etiket: "Taksit sayısı", tur: "sayi", enaz: 1, encok: 60 }, { ad: "tarih", etiket: "İlk taksit", tur: "tarih", deger: D.bugun }], "Dene")),
      kart("Beklenen gelirler", ...liste("beklenen", v.beklenenler, "+ Beklenen gelir", "Beklenen gelir yok. İkramiye gibi bir kez gelecek parayı ekle; tahmine girer."))),
  ];
};

SAYFA.takvim = v => {
  const t = v.takvim, gunler = {};
  t.tablo.s.forEach(([g, tur, ad, tutar, not], i) => (gunler[g] ??= []).push({ kimlik: t.tablo.k[i], tur, ad, tutar, sayilan: !not, not,
    renk: not ? "var(--cizgi)" : tutar > 0 ? "var(--onay)" : "var(--tehlike)" }));
  const netYaz = l => { const n = l.reduce((x, k) => x + (k.sayilan ? k.tutar : 0), 0); return n ? (n > 0 ? "+" : "−") + kisaPara(Math.abs(n)) : ""; };
  return [
    kart("Finansal takvim",
      aciklama(`Bu ay para girişi ${lira(t.giris)}, çıkışı ${lira(t.cikis)}.`),
      ipucu("Kartla yapılan harcama ve taksitin parası kartın son ödeme gününde çıkar. Kutunun köşesi o günün net para hareketidir."),
      ayTakvimi(gunler, netYaz)),
    kart("Takvimdeki hareketlerin listesi", tablo(t.tablo, { ad: "takvim", bos: "Bu ay için kayıt yok" })),
    kart("Nakit nereye gitti?", pasta(v.nakit_dagilim, "Nakit çıkışı"),
      ipucu("Hesabından ve cebinden çıkan para. Kredi kartıyla harcama burada değil, kart ödemesi olarak görünür.")),
  ];
};

SAYFA.butce = v => {
  const butceler = v.butceler.map(b => {
    const s = el("div", "cubuk"), yol = el("div", "yol"), dolu = el("div", "dolu " + ({ "aşıldı": "asildi", "sınıra yakın": "yakin" }[b.durum] || "uygun"));
    dolu.style.width = Math.min(100, b.yuzde) + "%";
    yol.append(dolu);
    s.append(el("span", "isim", b.ad), yol, el("span", "tutar", `%${b.yuzde}`));
    return s;
  });
  return [
    kart("Kategori bütçeleri", ...butceler, ...liste("butce", v.butce_tablo, "+ Bütçe", "Henüz bütçe yok. Bir etikete aylık sınır koy; yaklaşınca Bu Ay'da uyarı çıkar.")),
    kart("Abonelikler ve düzenli ödemeler", aciklama(`Yıllık toplam ${lira(v.abonelikler.yillik)}.`),
      ...liste("abonelik", v.abonelikler.tablo, "+ Abonelik", "Henüz abonelik yok. Ekle; zam gelirse ya da ödeme görünmezse haber verilir."),
      ...(v.abonelikler.oneriler.length ? [aciklama("Her ay bir kez gelen ödemeler bulundu. Abonelik mi?")] : []),
      ...v.abonelikler.oneriler.map(o => dizi(el("span", "metin", `${o.kalip}: ${lira(o.tutar)}, son aylarda ${o.adet} kez`),
        dugme("Ekle", "ana kucuk", () => formAc("abonelik", null, { kalip: o.kalip, tutar: o.tutar, tarih: o.tarih })),
        dugme("Abonelik değil", "kucuk", () => yap("yoksay", "abonelik:" + o.kalip))))),
  ];
};

// Uyarının "aç" düğmesi: sayfaya gider, ilgili satırı seçer ve göstererek bulur (hedef: takip.uyarilar, tahmin.odeme_uyarilari)
const UYARI_AC = { butce: "Bütçeyi aç", abonelik: "Aboneliği aç", iade: "İadeyi aç", kartlar: "Kartı aç", akis: "Tahmini aç" };
async function uyariAc(sayfa, ad, kimlik) {
  isaretler[`${sayfa}:${ad}`] = new Set([kimlik]);
  if (ad === "kartlar") (secim[sayfa] ??= {}).kart = kimlik;      // bu tabloda seçili satır sayfanın kartıdır
  await git(sayfa);
  document.querySelector(`#sayfa [data-ad="${ad}"] tr.secili, #${ad}-${kimlik}`)?.scrollIntoView({ block: "center" });
}
const kimlikli = (id, oge) => { oge.id = id; return oge; };

SAYFA.kontrol = (v, S) => {
  const supheli = { kopya: "Mükerrer olabilir", anomali: "Alışılmadık tutar" };
  const mail = f => () => S.mail != null ? f(S.mail) : bildir("İncelenecek mail yok.", "kotu");
  return [
    kart("İncelenecek mailler",
      ipucu("Uygulamanın otomatik okuyamadığı banka mailleri. İşleme çevir ya da yoksay."),
      dizi(dugme("İşleme çevir", "ana kucuk", mail(id => formAc("islem", null, { mail: id }))),
        dugme("Yoksay", "tehlike kucuk", mail(id => yap("mail_yoksay", id)))),
      yan("", tablo(v.mailler, { ad: "mailler", sec: "mail", bos: "İncelenecek mail yok" }), el("pre", "metin", v.mail_metni))),
    kart("Kontrol edilecek kayıtlar",
      ...(v.supheliler.length ? [] : [aciklama("Bu ay şüpheli kayıt yok.")]),
      ipucu("Aynı mail iki kez gelirse zaten kaydedilmez; burada elle iki kez yazılmış ya da tutarı alışılmadık olabilecek kayıtlar çıkar."),
      ...v.supheliler.map(s => kimlikli("supheli-" + s.id, dizi(el("span", "metin", `${supheli[s.tur]}: ${tarih(s.tarih)} ${s.ad}, ${lira(s.tutar)}. ${s.neden}.`),
        dugme("Sorun yok", "kucuk", () => yap("yoksay", `${s.tur}:${s.id}`)),
        dugme("Kaydı sil", "tehlike kucuk", () => silSor("islem", [s.id], `${s.ad} (${lira(s.tutar)}) kaydı silinsin mi?`)))))),
    kart("İade ve iptal", ...liste("iade", v.iadeler, "+ İade bekliyorum", "Beklenen iade yok. Bir ürünü iade ettiysen ekle, parası gelince eşleşir."),
      ...v.iptaller.map(p => kimlikli("iptal-" + p.id, dizi(el("span", "metin", `${p.ad} için iade geldi ama ${lira(p.kalan)} taksiti sürüyor. İptal edildiyse planı sil.`),
        dugme("Planı sil", "tehlike kucuk", () => silSor("taksit", [p.id], `${p.ad} taksit planı silinsin mi?`)),
        dugme("Taksit sürüyor", "kucuk", () => yap("yoksay", "plan:" + p.id))))),
      aciklama(`Bu ay gelen iadeler: ${lira(v.gelen_iade.toplam)}`), tablo(v.gelen_iade.tablo, { ad: "gelen_iade", bos: "Bu ay iade yok" })),
  ];
};

// Özet kutuları: [[ad, tutar, alt yazı, renk]]; altı kutu iki satır olur
function kutular(liste_) {
  const ozet = el("div", "ozet");
  ozet.style.setProperty("--n", liste_.length > 4 ? 3 : liste_.length);
  for (const [ad, tutar, alt, sinif] of liste_) {
    const k = el("section", "kart");
    k.append(el("div", "ad", ad), el("div", "deger " + sinif, para(tutar) || "0 ₺"), el("div", "alt", alt));
    ozet.append(k);
  }
  return ozet;
}

async function geriYukle() {
  if (!await onay("Mevcut veriler seçeceğin yedekle değiştirilecek. Önce otomatik yedek alınır. Devam?", "Yedek seç")) return;
  const r = await yap("geri_yukle");
  if (r && r.form) formAc(r.form);        // başka parolayla şifrelenmiş yedek
}

const BANKA_SINIRI = "Mailler yalnızca Garanti BBVA'dan okunur. Başka bankanın Excel ya da CSV dökümünü Kayıtlar → Banka dosyası aktar ile ekleyebilirsin.";

// Başka bankanın dökümü: dosya seçilir, pencerede sütunlar denetlenir; altındaki önizleme her değişiklikte yenilenir
async function bankaAktar() {
  try { if (!(await py("banka_dosyasi_sec")).secildi) return; } catch (e) { return bildir(e.message, "kotu"); }
  formAc("banka", null, {}, { kur: (girisler, d) => {
    const kutu = el("div", "onizleme");
    let sira = 0;
    const ciz = async () => {
      const no = ++sira;
      girisler.kart.closest("label").hidden = girisler.tur.value === "hesap";
      let icerik;
      try {
        const r = await py("banka_onizle", Object.fromEntries(Object.entries(girisler).map(([k, i]) => [k, i.value])));
        icerik = [el("p", "metin", r.ozet), tablo(r.tablo, { ad: "onizleme", bos: "Kayıt yok" })];
      } catch (e) { icerik = [el("p", "aciklama", "Önizleme: " + e.message)]; }
      if (no === sira) kutu.replaceChildren(...icerik);         // geç gelen eski yanıt yenisinin üstüne yazmasın
    };
    d.classList.add("genis");
    kutu.setAttribute("role", "status");
    for (const i of Object.values(girisler)) i.addEventListener("change", ciz);
    ciz();
    return kutu;
  } });
}

// İlk kurulum adımları: sıradaki adımın düğmesi renkli, bitenler ✓. Hepsi bitince Python göndermez.
function baslaKarti(b) {
  const sirada = ["gmail", "profil", "mail"].find(a => !b[a]);
  const adim = (ad, no, yazi, f) => dugme((b[ad] ? "✓ " : no + ". ") + yazi, ad === sirada ? "ana" : "", f);
  const d = esit(adim("gmail", 1, "Gmail'i bağla", () => formAc("gmail")), adim("profil", 2, "Adını ve gelirini yaz", () => formAc("profil")),
    adim("mail", 3, "Mailleri çek", () => mailCek(false)),
    dugme("Yedekten geri yükle", "", geriYukle), dugme("Kullanım kılavuzu", "", () => yap("kilavuz")),
    dugme("Bu kartı gizle", "", () => yap("ayar", "basla_gizli", true)));
  d.style.setProperty("--n", 3);
  return kart({ baslik: "Başlayalım", hepAcik: true }, aciklama("Üç adımda hazırsın; bitince bu kart kaybolur. Daha önce kullandıysan yedeğini geri yükleyebilirsin."),
    aciklama(BANKA_SINIRI), d, aciklama("Önce bakmak istersen: uydurma kayıtlarla bütün ekranları gezebilirsin, kendi verine dokunulmaz."),
    esit(dugme("Örnek veriyle gez", "", () => ornekGec(true))));
}

SAYFA.buay = v => {
  // bakiye ve borçların geçmişi tutulmaz: başka aya bakarken o ayın rakamı sanılmasın
  const bugunku = v.bu_ay ? [] : [aciklama("Seçili ayın değil, bugünün durumu.")];
  return [
    ...(v.basla ? [baslaKarti(v.basla)] : []),
    ...(v.bu_ay ? [kutular([...v.nakit, ...v.ozet])]
      : [el("div", "baslik-alt", v.ay_adi), kutular(v.ozet), el("div", "baslik-alt", "Bugünkü durum (seçili aya ait değil)"), kutular(v.nakit)]),
    ...(v.uyarilar.length ? [kart({ baslik: "Dikkat", hepAcik: true }, ...v.uyarilar.map(([yazi, sayfa, ad, kimlik]) => {
      const s = el("div", "uyari-satir");
      s.append(el("p", "metin uyari", yazi), dugme(UYARI_AC[ad] || "Kaydı aç", "kucuk", () => uyariAc(sayfa, ad, kimlik)));
      return s;
    }))] : []),
    kart("Takvim: gün gün harcama",
      ipucu("Güne ya da kayda tıkla: kişiye ata, böl, düzenle. Köşedeki sayı o gün senin payına düşen harcama ve ödemedir; soluk kayıtlar bu toplama girmez."),
      ayTakvimi(v.gunler, l => { const t = l.reduce((x, k) => x + k.sayilan, 0); return t ? kisaPara(t) + " ₺" : ""; }, v.kisi_sec)),
    yan("",
      kart("Harcamalar nereye gitti?", pasta(v.etiketler.map(([ad, renk, t]) => [ad, t, renk]), "Harcamalar"),
        ipucu("Harcama ve ödemelerde senin payın. Öteki grafikler: Analiz → Grafikler.")),
      kart("Kişiler bu ay",
        dizi(dugme("+ Para verdim", "ana kucuk", () => formAc("hareket", null, { tur: "verdim" })),
          dugme("+ Geri aldım", "kucuk", () => formAc("hareket", null, { tur: "aldim" }))),
        ...(v.bu_ay ? [] : [aciklama("\"Ben\" satırının toplam borcu bugünün durumudur.")]),
        tablo(v.kisiler, { ad: "kisiler", cift: dokumAc, dugme: ["Sağlama", dokumAc] }))),
    kart("Kart ekstreleri (ödenecek)", ...bugunku, tablo(v.ekstreler, { ad: "ekstreler", bos: "Henüz ekstre gelmedi. Ekstre maili gelince burada görünür." })),
    kart("Bu ay düşen taksit ve krediler", tablo(v.taksitler, { ad: "taksitler", bos: "Bu ay düşen taksit ya da kredi yok" })),
  ];
};

SAYFA.analiz = v => {
  const { saglik: s, maas: m } = v;
  const renk = { yeterli: "iyi", yetersiz: "kotu" }[m.durum] || "";
  return [
    kart("Bu ay ne oldu?", ...v.yorumlar.map(y => el("p", "metin yorum", y))),
    yan("",
      kart("Finansal sağlık puanı", buyuk(s.puan == null ? "Hesaplanamadı" : `${s.puan} / 100`, s.puan == null ? "" : s.puan >= 70 ? "iyi" : s.puan < 40 ? "kotu" : ""),
        ...(s.mesaj ? [aciklama(s.mesaj)] : [tablo(s.tablo, { ad: "saglik" })])),
      kart("Maaş yeterliliği", buyuk(m.oran == null ? (m.gelir ? "Kayıt yok" : "Gelir yazılmamış") : `Maaş ${m.durum}: yük %${m.oran}`, renk),
        ...(m.gelir ? [] : [dizi(dugme("Aylık geliri yaz", "ana kucuk", () => formAc("maas")))]),
        aciklama(`Gelir ${lira(m.gelir)} − taksit ve kredi ${lira(m.taksit_kredi)} − fatura ${lira(m.fatura)} − harcama ${lira(m.degisken)} = ${lira(m.kalan)}`),
        aciklama(m.durum === "kayıt yok" ? "Bu ayda ve önceki üç ayda kayıt yok." : m.gecmis_ay ? `Fatura ve harcama, kaydı olan son ${m.gecmis_ay} ayın ortalamasıdır.` : "Önceki aylarda kayıt yok; bu ayın harcaması kullanıldı."),
        aciklama("Yalnızca senin payın sayılır; kişilere atanan ve bölünen kısım hariç."))),
    kart("Harcama karşılaştırması", ...(v.ay_suruyor ? [aciklama("Bu ay henüz bitmedi; değişim ay sonuna kadar yükselir.")] : []),
      tablo(v.karsilastirma, { ad: "karsilastirma", bos: "Karşılaştıracak harcama yok" })),
  ];
};

SAYFA.varliklar = v => [
  yan("",
    kart("Net servet", buyuk(lira(v.servet.net), v.servet.net < 0 ? "kotu" : ""),
      aciklama(`Varlıklar ${lira(v.servet.varlik)} − borçlar ${lira(v.servet.borc)}`),
      ...(v.servet.faizli ? [aciklama(`${v.servet.faizli} kredide çekilen tutar yazılmadığı için borç faiziyle sayıldı. Borçlar → Krediler'den yazabilirsin.`)] : []),
      tablo(v.servet.tablo, { ad: "servet", bos: "Kayıt yok" })),
    kart("Hesaplar", buyuk(lira(v.hesaplar.toplam), v.hesaplar.toplam < 0 ? "kotu" : ""),
      ipucu("Banka ve nakitten kart ve avans borcu düşülmüş hali. Kartlar kendi ekranından gelir; bakiyeler elle güncellenir."),
      ...liste("hesap", v.hesaplar.tablo, "+ Banka / nakit", "Henüz hesap yok. Bankadaki ve cebindeki parayı ekle."))),
  yan("",
    kart("Döviz ve altın", buyuk(lira(v.varliklar.toplam)),
      aciklama(v.varliklar.kurlar.map(([, ad, kur]) => `${ad}: ${kur ? lira(kur) : "kur girilmedi"}`).join(" · ")),
      aciklama(v.varliklar.kur_zamani ? `Kurlar internetten geldi: ${v.varliklar.kur_zamani.replace(/^(\d+)-(\d+)-(\d+)/, "$3.$2.$1")}` : "Kurlar elle girildi."),
      ...liste("varlik", v.varliklar.tablo, "+ Varlık", "Henüz varlık yok. Elindeki döviz ya da altının miktarını ekle."), dugme("Kurları güncelle", "kucuk", () => formAc("kurlar"))),
    kart("Hedef birikim", aciklama(`Maaştan bu ay kalması beklenen: ${lira(v.hedefler.beklenen)}.`), ipucu("Hedefler sırayla bu paradan karşılanır."),
      ...liste("hedef", v.hedefler.tablo, "+ Hedef", "Henüz hedef yok. Tutarını ve tarihini yaz; ayda ne kadar ayıracağın hesaplanır."))),
];

SAYFA.kesinti = k => {
  const rapor = (yazi, tur) => dugme(yazi, "kucuk esboy", () => yap("rapor", yil, ay, tur));
  return [
    kart("Rapor", ipucu("Analiz ekranının özeti. PDF için yazdırılabilir raporu açıp Yazdır, PDF olarak kaydet de."),
      dizi(rapor("Excel", "xlsx"), rapor("CSV", "csv"), rapor("Yazdırılabilir rapor (PDF)", "html"))),
    kart("Excel", ipucu("Ayın kayıtları, borçları ve kişi hareketleri, ayrı sayfalarda."),
      dizi(dugme(`${AYLAR[ay - 1]} ${yil} ayını Excel'e aktar`, "ana", () => yap("excel", yil, ay)),
        onayKutusu("Her ay başında önceki ayı otomatik aktar (Belgeler\\FinansStudio)", k.otomatik_excel, a => yap("ayar", "otomatik_excel", a)))),
    kart("Vergi ve kesintiler",
      aciklama(k.brut ? `Maaş: brüt ${lira(k.brut)} − net ${lira(k.net)} = ayda ${lira(k.maas)} kesinti (%${Math.round(k.maas / k.brut * 100)}).` : "Maaş kesintisini görmek için brüt maaşını yaz."),
      dizi(dugme(k.brut ? "Brüt maaşı düzenle" : "Brüt maaşı yaz", "kucuk", () => formAc("brut"))),
      aciklama(`${k.yil} yılı işlemlerinde bulunan vergi, faiz ve komisyon: ${lira(k.toplam)}`),
      yan("genis-dar", tablo(k.satirlar, { ad: "kesinti", bos: "Kesinti bulunamadı" }), tablo(k.aylik, { ad: "kesinti_ay", bos: "Kesinti bulunamadı" }))),
  ];
};

// --- Grafikler: hazırlar kayıtlardan gelir; kopyalanınca ya da sıfırdan kurulunca satırları elle düzenlenir
const dilimMi = tur => tur === "pasta" || tur === "halka";
// Türüne göre çizer. satirlar: [[ad, kuruş, renk]]; pasta büyükten küçüğe dizilir, grafikler verilen sırada kalır.
function cizim(tur, satirlar, ad) {
  if (!satirlar.some(s => s[1])) return [aciklama("Gösterilecek kayıt yok.")];
  if (dilimMi(tur)) return [pasta([...satirlar].sort((a, b) => b[1] - a[1]), ad, tur === "halka")];
  return tur === "cubuk" ? yatayCubuk(satirlar) : [grafik(satirlar, ad, satirlar.length - 1, tur === "cizgi")];
}
const eksiliOku = s => { s = s.trim(); return s.startsWith("-") ? -tlOku(s.slice(1)) : tlOku(s); };

// Kendi grafiğini kurma / düzenleme penceresi: satırlar elle girilir, altta canlı önizleme. g: {ad, tur, satirlar}; sira null: yeni
function grafikDuzenle(turler, g, sira = null) {
  const d = pencere(sira == null ? "Yeni grafik" : "Grafiği düzenle"), form = el("form"), satirlar = el("div", "grafik-satirlar");
  const ad = alan({ etiket: "Ad", deger: g.ad, ipucu: "ör. Ev bütçesi" }), tur = alan({ etiket: "Tür", tur: "secim", deger: g.tur, secenekler: turler });
  const onizleme = el("div", "onizleme"), bilgi = aciklama(""), hata = el("p", "hata kotu"), kaydet = el("button", "dugme ana", "Kaydet"), alt = el("div", "alt");
  const oku = () => [...satirlar.children].map(s => [s.isim.value.trim(), s.tutar.value, s.renk.value]);
  const ciz = () => {
    const dilim = dilimMi(tur.giris.value), s = oku().map(([a, t, r]) => [a || "Adsız", eksiliOku(t), r]).filter(x => x[1]);
    satirlar.classList.toggle("renkli", dilim || tur.giris.value === "cubuk");
    onizleme.replaceChildren(...cizim(tur.giris.value, s.filter(x => !Number.isNaN(x[1])), ad.giris.value || "Önizleme"));
    bilgi.textContent = s.some(x => Number.isNaN(x[1])) ? "Sayı olarak okunamayan tutar var; önizlemeye girmedi."
      : dilim && s.length > 6 ? "Pastada en büyük 5 dilim görünür, kalanı 'Diğer' olur. Hepsini görmek için Yatay çubuk seç."
      : dilim ? "Yüzdeler kendiliğinden hesaplanır." : "Grafik satırların sırasıyla çizilir. Eksi tutar yazabilirsin (ör. -500).";
  };
  const ekle = ([isim, tutar, renk] = ["", "", ""], odak) => {
    const s = el("div", "grafik-satir"), kullanilan = new Set(oku().map(x => x[2]));
    s.renk = el("input"); s.renk.type = "color"; s.renk.setAttribute("aria-label", "Renk");
    s.renk.value = renk || PASTA_RENK.find(r => !kullanilan.has(r)) || "#8a93a6";
    s.isim = el("input"); s.isim.value = isim; s.isim.placeholder = "Ad"; s.isim.maxLength = 60; s.isim.setAttribute("aria-label", "Ad");
    s.tutar = el("input"); s.tutar.value = tutar; s.tutar.placeholder = "Tutar (₺)"; s.tutar.inputMode = "decimal"; s.tutar.setAttribute("aria-label", "Tutar");
    const sil = dugme("Sil", "kucuk", () => { s.remove(); ciz(); });
    s.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.tagName === "INPUT") { e.preventDefault(); ekle(undefined, true); } });
    s.append(s.renk, s.isim, s.tutar, sil);
    satirlar.append(s);
    if (odak) { s.isim.focus(); ciz(); }
  };
  (g.satirlar.length ? g.satirlar.map(([a, t, r]) => [a, para(t).replace(" ₺", ""), r]) : [undefined, undefined, undefined]).forEach(s => ekle(s));
  hata.setAttribute("role", "alert");
  alt.append(dugme("Vazgeç", "", () => d.close()), kaydet);
  form.append(ad, tur, satirlar, dugme("+ Satır", "kucuk", () => ekle(undefined, true)), bilgi, onizleme, hata, alt);
  form.addEventListener("input", ciz);
  form.addEventListener("submit", async e => {
    e.preventDefault();
    kaydet.disabled = true;
    try { await py("kaydet", "grafik", sira, { ad: ad.giris.value, tur: tur.giris.value, satirlar: oku() }); } catch (x) { hata.textContent = x.message; kaydet.disabled = false; return; }
    d.close();
    bildir("Grafik kaydedildi.");
    await yenile();
  });
  d.classList.add("genis");
  d.append(form);
  ciz();
  d.showModal();
}

SAYFA.grafikler = (v, S) => {
  const ikili = l => l.flatMap((_, i) => i % 2 ? [] : [yan("", ...l.slice(i, i + 2))]);
  const turu = S.turu ??= {};
  const yeni = (yazi, tur) => dugme(yazi, "ana", () => grafikDuzenle(v.turler, { ad: "", tur, satirlar: [] }));
  const hazir = v.hazir.map(g => {
    const tur = turu[g.kimlik] || g.tur;
    return kart(g.ad, esit(secimKutusu(g.turler, tur, t => { turu[g.kimlik] = t; yenile(); }, `${g.ad}: grafik türü`),
      dugme("Kopyala ve düzenle", "kucuk", () => grafikDuzenle(v.turler, { ad: g.ad, tur, satirlar: g.satirlar.filter(s => !dilimMi(tur) || s[1] > 0) }))),
      ...cizim(tur, g.satirlar, g.ad), aciklama(g.not));
  });
  const benim = v.benim.map((g, i) => kart({ baslik: g.ad, ad: "benim:" + g.ad }, ...cizim(g.tur, g.satirlar, g.ad),
    esit(dugme("Düzenle", "kucuk", () => grafikDuzenle(v.turler, g, i)), dugme("Sil", "tehlike kucuk", () => silSor("grafik", [i], `${g.ad} grafiği silinsin mi?`)))));
  return [
    kart("Kendi grafiklerin", ipucu("Verileri sen yazarsın; banka kayıtlarını ve toplamları değiştirmez. Aşağıdaki hazır grafikleri de kopyalayıp düzenleyebilirsin."),
      esit(yeni("+ Yeni pasta", "pasta"), yeni("+ Yeni grafik", "sutun"))),
    ...ikili(benim), ...ikili(hazir),
  ];
};

SAYFA.borclar = (v, S) => {
  const duzenle = id => formAc(...borcBol(id));
  const bol = id => { const [t, i] = borcBol(id); formAc("bol", i, { hedef: t }); };
  const borclar = tablo(v.borclar, { ad: "borclar", cift: duzenle, bos: "Henüz taksit ya da kredi yok", ilk: ["+ Taksitli alışveriş", () => formAc("taksit")] });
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
    kutular(v.kutular),
    dizi(dugme("+ Taksitli alışveriş", "ana", () => formAc("taksit")), dugme("+ Kredi", "", () => formAc("kredi")),
      dugme("Düzenle", "", () => { const s = seciliSatirlar(borclar); if (s) duzenle(s[0]); }),
      dugme("Sil", "tehlike", () => { const s = seciliSatirlar(borclar); silSor("borc", s, "Seçili kayıt silinsin mi?"); })),
    kart({ baslik: "Taksitler ve krediler", ad: "liste" }, borclar),
    yan("genis-dar",
      kart("Önümüzdeki 12 ay",
        ipucu("Kişi sütunları o aya düşen taksit/kredi paylarıdır. Bir aya tıkla, o ay ödenecekleri aşağıda gör."),
        tablo(v.plan, { ad: "plan", sec: "ay" })),
      kart("Hesaplayıcı (bilinmeyen tarih / tutar)",
        giris("aylik", { etiket: "Aylık", ipucu: "aylık taksit" }), giris("toplam", { etiket: "Toplam", ipucu: "toplam tutar" }),
        giris("sayi", { etiket: "Taksit sayısı", tur: "sayi", enaz: 1, encok: 240 }),
        giris("kalan", { etiket: "Kalan taksit", tur: "sayi", enaz: 0, encok: 240 }),
        giris("tarih", { etiket: "Tarih", tur: "tarih" }),
        giris("mod", { etiket: "Bu tarih", tur: "secim", secenekler: [[0, "İLK taksit"], [1, "SON taksit"], [2, "SONRAKİ taksit"]] }),
        dugme("Hesapla", "ana", hesapla), sonuc)),
    kart({ baslik: v.ay_baslik, ad: "ay odemeleri" },
      dizi(dugme("Kişilere böl (aylık)", "ana kucuk", () => { const s = seciliSatirlar(ayT, "Önce listeden bir ödeme seç."); if (s) bol(s[0]); })),
      ayT, el("p", "aciklama", v.ay_ozet)),
    kart("Taksitlerde tarih ve tutarlar", aciklama(`${AYLAR[ay - 1]} ${yil} ayına göre.`),
      ipucu("Hesap kesim ve son ödeme günü kartın son ekstresinden bulunur. Toplam tutar tek seferde gider sayılmaz."),
      tablo(v.tarihler, { ad: "tarihler", bos: "Süren taksit yok" })),
    kart("Borcun azalışı", ipucu("Ay sonlarında kalan toplam taksit ve kredi ödemesi."), grafik(v.azalma, "Kalan borç", 0)),
  ];
};

SAYFA.kartlar = (v, S) => {
  const kartla = f => () => S.kart ? f(S.kart) : bildir("Önce bir kart ekle.", "kotu");
  const bol = (hedef, t) => { const s = seciliSatirlar(t); if (s && s.length === 1) formAc("bol", s[0], { hedef }); else if (s) bildir("Bölmek için tek bir satır seç.", "kotu"); };
  const ata = (hedef, t) => { const s = seciliSatirlar(t); if (s) formAc("ata", null, { hedef, ids: s }); };
  const bana = (hedef, t) => { const s = seciliSatirlar(t); if (s) yap("ata", hedef, s, null); };
  const islemler = tablo(v.islemler, { ad: "islemler", cift: id => formAc("bol", id, { hedef: "islem" }) });
  const taksitler = tablo(v.taksitler, { ad: "taksitler", cift: id => formAc("bol", id, { hedef: "taksit" }) });
  return [
    esit(dugme("+ Kart", "ana", () => formAc("kart")),
      dugme("Kartı düzenle / limit gir", "", kartla(no => formAc("kart", no))),
      dugme("+ Borç ödedim", "ana", () => formAc("kart_odeme", null, { kart: S.kart })),
      dugme("Kartı çıkar", "tehlike", kartla(no => silSor("kart", [no], `**** ${no} listeden çıkarılsın mı? İşlemleri ve ekstreleri silinmez; aynı numarayı yeniden eklersen geri gelir.`, "Çıkar")))),
    kart("Kartlarım", buyuk(`Toplam kart borcu ${lira(v.kart_borcu)}`), tablo(v.kartlar, { ad: "kartlar", sec: "kart", cift: id => formAc("kart", id), bos: "Henüz kart yok. Kartını ekle ya da mailleri çek; ekstresi gelen kart kendiliğinden eklenir.", ilk: ["+ Kart", () => formAc("kart")] }),
      el("p", "aciklama", v.not)),
    kart({ baslik: v.baslik, ad: "islemler" },
      dizi(dugme("Kişiye ata", "kucuk", () => ata("islem", islemler)), dugme("Kişilere böl", "ana kucuk", () => bol("islem", islemler)),
        dugme("Bana al", "kucuk", () => bana("islem", islemler)),
        dugme("Sil", "tehlike kucuk", () => silSor("islem", seciliSatirlar(islemler), "Seçili kayıt silinsin mi?")), el("span", "esnek"),
        sureli(S, "aralik", v.araliklar, "Dönem")),
      islemler, el("p", "aciklama", v.toplam)),
    kart("Bu karttaki taksitler",
      dizi(dugme("Kişiye ata", "kucuk", () => ata("taksit", taksitler)),
        dugme("Kişilere böl (aylık)", "ana kucuk", () => bol("taksit", taksitler)),
        dugme("Bana al", "kucuk", () => bana("taksit", taksitler))),
      taksitler),
    kart("Kart ekstreleri geçmişi", tablo(v.ekstreler, { ad: "ekstreler", bos: "Henüz ekstre gelmedi. Ekstre maili gelince burada görünür." })),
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
    kart({ baslik: "Krediler", ad: "liste" }, tablo(v.krediler, { ad: "krediler", sec: "kredi", cift: id => formAc("kredi", id), bos: "Henüz kredi yok", ilk: ["+ Kredi", () => formAc("kredi")] }),
      el("p", "aciklama", v.toplam)),
    kart("Ödeme planı", el("p", "aciklama", v.plan_baslik), tablo(v.plan, { ad: "plan" })),
    kart("Borç kapatma", ipucu("Ara ödeme yaparsan kredinin kaç ay erken biteceği."),
      aciklama("Tahminidir; kesin tutarı ve varsa erken kapatma ücretini banka söyler."),
      ...(v.kredi_sec.length ? deneme("borc_kapat", [{ ad: "kredi", etiket: "Kredi", tur: "secim", secenekler: v.kredi_sec },
        { ad: "ek", etiket: "Ara ödeme (₺)", ipucu: "ör. 20.000" }], "Hesapla") : [aciklama("Süren kredi yok.")]),
      tablo(v.maliyet, { ad: "maliyet", bos: "Süren kredi yok" })),
    kart("Açık avans hesabı",
      ...(v.avans_oto ? [ipucu("'Otomatik' yazan hesabın borcu bankanın günlük bakiye bildiriminden okunur; elle hareket girmen gerekmez.")] : []),
      dizi(dugme("+ Avans hesabı", "ana kucuk", () => formAc("avans")),
        dugme("Düzenle", "kucuk", () => S.avans != null && formAc("avans", S.avans)),
        dugme("+ Kullandım", "kucuk", avansH("kullanim")), dugme("+ Ödedim", "kucuk", avansH("odeme")),
        dugme("Hareketi sil", "tehlike kucuk", () => silSor("avans_hareket", seciliSatirlar(hareketler), "Seçili hareket silinsin mi?")),
        dugme("Hesabı sil", "tehlike kucuk", () => S.avans != null && silSor("avans", [S.avans], "Avans hesabı ve hareketleri silinsin mi?"))),
      yan("", tablo(v.avanslar, { ad: "avanslar", sec: "avans", bos: "Avans hesabı yok" }), hareketler)),
  ];
};

SAYFA.kisiler = (v, S) => {
  const kisi = f => () => S.kisi === "ben" ? bildir("Bu satır sensin; önce listeden bir kişi seç.", "kotu") : f(S.kisi);
  const kisiNo = S.kisi === "ben" ? null : S.kisi;
  const hareketler = tablo(v.hareketler, { ad: "hareketler" });
  const arsivle = kisi(async id => {
    if (v.arsivde || await onay("Kişi arşivlensin mi? Geçmiş kayıtları silinmez.", "Arşivle")) yap("kisi_arsiv", id);
  });
  return [
    kart({ baslik: "Kişiler", ad: "liste" }, buyuk(`Kişilerden alacağın ${lira(v.alacak)}`),
      dizi(dugme("+ Kişi", "ana", () => formAc("kisi")), dugme("Düzenle", "", kisi(id => formAc("kisi", id))),
        dugme(v.arsivde ? "Arşivden çıkar" : "Arşivle", "", arsivle),
        dugme("+ Para verdim", "ana", () => formAc("hareket", null, { tur: "verdim", kisi: kisiNo })),
        dugme("+ Geri aldım", "", () => formAc("hareket", null, { tur: "aldim", kisi: kisiNo })),
        dugme("+ Ortak harcama", "", () => formAc("ortak")), dugme("Borcu kapat", "", kisi(id => formAc("kapat", id))),
        el("span", "esnek"),
        onayKutusu("Arşivlenenleri göster", S.arsiv, a => { S.arsiv = a; yenile(); }),
        dugme("Paylaş (.fstudio)", "", kisi(id => yap("paylas", id, null)))),
      tablo(v.kisiler, { ad: "kisiler", sec: "kisi", cift: id => id === "ben" ? dokumAc(id) : formAc("kisi", id), dugme: ["Sağlama", dokumAc] }),
      ipucu("Harcama: kartımdan yaptığı harcama ile o aya düşen taksit/kredi payı. Gelecek ay: bir sonraki aya "
        + "düşecek paylar. İleriye dönük: seçili aydan sonraki tüm paylar. Toplam borç: seçili ayın sonuna kadar. Sağlama: toplam borcun nakit, kart ve kredi kalemleri.")),
    kart({ baslik: v.baslik, ad: "hareketler" },
      dizi(sureli(S, "donem", v.donemler, "Dönem"),
        dugme("Hareketi sil", "tehlike kucuk", () => silSor("hareket", seciliSatirlar(hareketler, "Önce bir para hareketi seç."), "Seçili para hareketi silinsin mi?"))),
      hareketler, el("p", "aciklama", v.ozet)),
  ];
};

SAYFA.kayitlar = (v, S) => {
  const secili = f => () => f(kayitlar.secili());
  const cubuk = el("div", "secim-cubugu"), sayi = el("span");
  const tekli = [dugme("Düzenle", "kucuk", secili(s => formAc("islem", s[0]))), dugme("İade bekliyorum", "kucuk", secili(s => formAc("iade", null, { islem: s[0] })))];
  cubuk.append(sayi, tekli[0], dugme("Etiket ver", "kucuk", secili(s => formAc("toplu_etiket", null, { ids: s }))),
    dugme("Kişiye ata", "kucuk", secili(s => formAc("ata", null, { hedef: "islem", ids: s }))),
    dugme("Kişiye verdim yap", "kucuk", secili(s => formAc("tasi", null, { ids: s }))), tekli[1],
    dugme("Paylaş", "kucuk", secili(s => yap("paylas", null, s))),
    dugme("Sil", "tehlike kucuk", secili(s => silSor("islem", s, `${s.length} kayıt silinsin mi?`))));
  const secince = ids => {
    cubuk.classList.toggle("dolu", !!ids.length);
    sayi.textContent = ids.length ? `${ids.length} kayıt seçili` : "Düzenlemek, etiketlemek ya da paylaşmak için listeden kayıt seç (Ctrl / Shift ile birden çok).";
    for (const b of cubuk.querySelectorAll(".dugme")) b.hidden = !ids.length || (tekli.includes(b) && ids.length > 1);
  };
  const kayitlar = tablo(v.kayitlar, { ad: "kayitlar", cift: id => formAc("islem", id), secince,
    bos: "Bu seçimle kayıt yok. Süzgeci değiştir, mailleri çek ya da \"+ Yeni işlem\" ile ekle." });
  const ara = el("input");
  ara.id = "ara";
  ara.placeholder = "Ara…";
  ara.setAttribute("aria-label", "Kayıtlarda ara");
  ara.value = S.ara;
  ara.style.flex = "1";
  ara.addEventListener("input", () => { S.ara = ara.value; yenile(); });
  return [kart({ baslik: "Kayıtlar", ad: "liste" },
    dizi(ara, sureli(S, "etiket", v.etiketler, "Etiket", false), sureli(S, "kisi", v.kisiler, "Kişi", false),
      sureli(S, "tur", v.turler, "Tür", false),
      onayKutusu("Sadece seçili ay", S.sadece_ay, a => { S.sadece_ay = a; yenile(); })),
    dizi(dugme("+ Yeni işlem", "ana esboy", () => formAc("islem")), el("span", "esnek"), dugme("Banka dosyası aktar", "esboy", bankaAktar), dugme("İçe aktar (.fstudio)", "esboy", () => yap("ice_aktar"))),
    cubuk, kayitlar, el("p", "aciklama", v.toplam))];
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
      ipucu("Açıklamada bu kelime geçerse etiketi kendiliğinden verilir. Büyük/küçük harf ve Türkçe karakter farkı önemsiz. "
        + "Üç harfe kadar olan kelimeler tek başına geçmelidir (ŞOK kuralı SOKAK'a uygulanmaz)."),
      dizi(dugme("+ Kural", "ana kucuk", () => formAc("kural")),
        dugme("Sil", "tehlike kucuk", () => silSor("kural", seciliSatirlar(kurallar), "Seçili kural silinsin mi?")),
        dugme("Etiketsizlere uygula", "kucuk", () => yap("kurallari_uygula"))),
      kurallar)),
    kart("Otomatik kategori öğrenme",
      onayKutusu("Aynı işletmeyi iki kez aynı etiketle işaretleyince kuralı kendin ekle", v.ogren, a => yap("ayar", "otomatik_ogren", a)),
      ...v.oneriler.map(o => dizi(el("span", "metin", `${o.kalip} → ${o.etiket} (${o.adet} kayıt)`),
        dugme("Kural ekle", "ana kucuk", () => yap("kural_ekle", o.kalip, o.tag_id)))),
      ...(v.oneriler.length ? [] : [aciklama("Bekleyen öneri yok.")]),
      ipucu("Öğrenilen kurallar yukarıdaki listede durur, oradan silebilirsin.")),
  ];
};

SAYFA.tema = () => temaSayfa.ac();

SAYFA.ayarlar = v => {
  // yazı kutusu: odaktan çıkınca kaydeder
  const yazi = (etiket, anahtar, deger, ipucu) => {
    const l = alan({ etiket, deger, ipucu });
    l.classList.add("ayar-alan");
    l.giris.addEventListener("change", () => yap("ayar", anahtar, l.giris.value));
    return l;
  };
  const isaret = (etiket, anahtar, deger) => onayKutusu(etiket, deger, a => yap("ayar", anahtar, a));
  const bicimler = esit(...[["yazi", "Yazı"], ["soru", "Soru işareti"], ["gizli", "Gizli"]].map(([b, ad]) =>
    dugme(ad, document.body.dataset.ipucu === b ? "secili" : "", () => { document.body.dataset.ipucu = b; yap("ayar", "ipucu", b); })));
  const bastan = async () => {
    if (!await onay(`Okunamayan mailler silinip son ${v.gun} günün mailleri yeniden çekilsin mi? Mevcut kayıtların çift olmaz.`, "Baştan çek")) return;
    await yap("bastan_cek");
    mailCek(false);
  };
  return [
    kart("Gmail bağlantısı (sadece okur, hiçbir maili değiştirmez)",
      el("p", v.sifre_var ? "iyi" : "aciklama", v.gmail ? `${v.gmail} · ${v.sifre_var ? "şifre kayıtlı ✓" : "şifre kayıtlı değil"} · ilk çekmede geriye ${v.gun} gün` : "Henüz bağlanmadı."),
      aciklama(BANKA_SINIRI),
      dizi(dugme("Gmail bağlantısını ayarla", "ana esboy", () => formAc("gmail")), dugme("Mailleri şimdi çek", "esboy", () => mailCek(false)),
        dugme("Baştan çek", "esboy", bastan), isaret("Uygulama açılınca mailleri çek", "acilista_cek", v.acilista_cek))),
    kart("Genel", yazi("Adın", "kullanici_adi", v.ad, "Paylaşım dosyalarında görünecek adın"),
      yazi("Aylık gelir (₺)", "aylik_gelir", v.gelir, "ör. 45.000"),
      ipucu("Aylık geliri değiştirirsen bu aydan itibaren geçerli olur, geçmiş aylar eski gelirle kalır. Başka bir ay için: Plan → Maaş ve maaş günü."),
      isaret("Uygulama açılınca döviz ve altın kurlarını internetten çek", "acilista_kur", v.acilista_kur),
      el("div", "baslik-alt", "Görünüm: açıklamalar"),
      ipucu("Özellikleri anlatan yazılar nasıl görünsün? Soru işareti: fareyle üzerine gelince açılır. Rakamlar, hata ve uyarılar her zaman görünür."),
      bicimler),
    kart("Kullanım kılavuzu", ipucu("Bütün sayfaları ve panelleri anlatan PDF."),
      dizi(dugme("Kılavuzu indir (PDF)", "ana", () => yap("kilavuz")))),
    kart("Kısayol", aciklama("Varsa eskisinin üstüne yazılır."),
      dizi(dugme("Masaüstüne kısayol oluştur", "ana", () => yap("masaustu_kisayolu")))),
    kart("Açılış parolası",
      el("p", v.sifreli ? "iyi" : "aciklama", v.sifreli ? "Açık: veri dosyası ve yedekler şifreli ✓" : "Kapalı: uygulama parolasız açılıyor, veri dosyası ve yedekler şifresiz."),
      ipucu("Tek parola açılışı, veri dosyasını ve yedekleri korur. Unutursan kurtarma koduyla yenisini belirlersin. Excel ve paylaşım dosyaları şifrelenmez."),
      dizi(...(v.sifreli ? [dugme("Parolayı değiştir", "esboy", () => formAc("parola")), dugme("Parolayı kaldır", "tehlike esboy", () => formAc("parola_kaldir"))]
        : [dugme("Parola koy", "ana esboy", () => formAc("parola"))]),
        ...(v.sifresizler.length ? [dugme("Şifresiz kopyaları sil", "tehlike esboy", async () => {
          if (await onay("Önce şifreli bir yedek alınır, sonra bu dosyalar kalıcı olarak silinir:\n\n" + v.sifresizler.join("\n"), "Sil", true)) yap("sifresiz_sil");
        })] : [])),
      ...(v.sifresizler.length ? [el("p", "kotu", `${v.sifresizler.length} eski kopya hâlâ şifresiz duruyor.`)] : [])),
    kart("Güncelleme ve yedek", yazi("GitHub deposu", "github_repo", v.depo),
      dizi(dugme("Güncellemeleri kontrol et", "esboy", () => guncellemeBak(false)), dugme("Şimdi yedekle", "esboy", () => yap("yedekle")),
        dugme("Yedekten geri yükle", "esboy", geriYukle),
        dugme("Programı kaldır", "tehlike esboy", async () => {
          if (await onay("Kaldırma penceresi açılsın mı? Orada adım adım sorulur; verilerin sen istemedikçe silinmez.", "Kaldır", true)) yap("kaldir");
        })),
      el("p", "aciklama", `Sürüm ${v.surum}`),
      ipucu("Güncelleme zip indirmez: yalnızca değişen dosyalar doğrudan depodan çekilir."),
      dizi(dugme(v.yedek2 ? "İkinci klasörü değiştir" : "İkinci yedek klasörü seç", "esboy", () => yap("yedek_klasoru_sec")),
        ...(v.yedek2 ? [dugme("İkinci klasörü bırak", "esboy", () => yap("yedek_klasoru_birak"))] : [])),
      v.yedek2 ? el("p", v.yedek2.sorun ? "kotu" : "aciklama", `İkinci yedek klasörü: ${v.yedek2.yol} · ${v.yedek2.durum}`)
        : ipucu("Son yedek 7 günden eskiyse açılışta kendiliğinden yenisi alınır. Alınan her yedek ikinci bir klasöre de kopyalanabilir. Disk bozulursa diye başka bir disk, USB ya da bulut klasörü seç.")),
  ];
};

if (DEV) basla(); else window.addEventListener("pywebviewready", basla);
