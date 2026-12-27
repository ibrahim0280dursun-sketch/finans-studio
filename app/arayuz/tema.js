// Tema sayfası ve temayı ekrana yazan parçalar. RGB Studio'nun arayuz/sayfalar/tema.js ve kopru.js dosyalarından alındı.
// Solda temalar, sağda seçili temanın bütün görünümü (renkler, yazı tipi, köşeler, animasyonlar, arka plan).
// Değişiklikler taslaktır: ekranda hemen görünür, "Kaydet"e basınca yazılır, "Vazgeç" kayıtlı hâline döner.
// Hazır tema değişmez, kaydedince kendi kopyası oluşur.
// Python: Kopru.temalar, tema_onizle / _kaydet / _uygula / _sil / _ice ..., font_ekle, duvar_kagitlari
"use strict";

// Yan yana seçenek düğmeleri. liste: ["a", "b"] ya da [{k, ad}]; seçili olan vurgulu.
// Düğmeler satırı eşit paylaşır (ortak.css: .dizi.esit); 6'dan çoksa dörderli satırlara bölünür.
function secenekler(liste, secili, tikla, sinif) {
  const d = el("div", "dizi esit");
  d.style.setProperty("--n", liste.length <= 6 ? liste.length : 4);
  for (const o of liste) {
    const k = o.k ?? o;
    d.append(dugme(o.ad ?? o, (sinif || "") + (k === secili ? " secili" : ""), () => tikla(k)));
  }
  return d;
}

// Kaydırıcı satırı. yaz(değer) sağdaki yazıyı verir; degis sürüklerken, bitti bırakınca çağrılır.
function kaydirici(etiket, enAz, enCok, deger, yaz, degis, bitti) {
  const s = el("div", "kaydirici"), i = el("input"), d = el("span", "deger", yaz(deger));
  i.type = "range"; i.min = enAz; i.max = enCok; i.value = deger;
  dolu(i);
  i.addEventListener("input", () => { dolu(i); d.textContent = yaz(+i.value); degis && degis(+i.value); });
  i.addEventListener("change", () => bitti && bitti(+i.value));
  if (etiket) s.append(el("label", null, etiket));
  s.append(i, d);
  s.giris = i; s.yazi = d;
  return s;
}

// Kaydırıcının dolu kısmı (ortak.css: --dolu)
function dolu(i) {
  const oran = (i.value - i.min) / ((i.max - i.min) || 1);
  i.style.setProperty("--dolu", oran * 100 + "%"); i.style.setProperty("--oran", oran);
}

const hexRgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) || 0);
// elle yazılan hex kodu → "#rrggbb" ya da görünürlüğüyle "#rrggbbaa": "#" olmasa da olur, "f80" = "#ff8800"; eksik ya da yanlışsa null
function hexOku(yazi) {
  const m = /^#?([\da-f]{3,4}|[\da-f]{6}|[\da-f]{8})$/i.exec(yazi.trim());
  return m && "#" + (m[1].length < 6 ? m[1].replace(/./g, "$&$&") : m[1]).toLowerCase();
}
const rgbHex = c => "#" + c.map(x => Math.round(x).toString(16).padStart(2, "0")).join("");
function rgbHsv([r, g, b]) {
  const mx = Math.max(r, g, b), d = mx - Math.min(r, g, b);
  const h = !d ? 0 : mx === r ? ((g - b) / d + 6) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [h * 60, mx ? d / mx : 0, mx / 255];
}
function hsvRgb(h, s, v) {
  const f = n => { const k = (n + h / 60) % 6; return 255 * (v - v * s * Math.max(0, Math.min(k, 4 - k, 1))); };
  return [f(5), f(3), f(1)];
}

// Renk seçici penceresi: doygunluk / parlaklık alanı, ton çubuğu, R G B, hex kodu; seçilen "#rrggbb", vazgeçilirse null.
// baslik verilirse (tema renkleri) şeffaflık da seçilir: tam görünür değilse "#rrggbbaa" döner.
function renkSec(ilk, baslik) {
  const p = pencereAc(baslik || "Renk seç"), kare = el("div", "rs-kare"), nokta = el("i"), ton = el("input", "rs-ton"), alt = el("div", "dizi rs-alt"), onizle = el("span", "damali rs-onizle"), boya = onizle.appendChild(el("i"));
  const kutular = ["R", "G", "B"].map(a => { const i = el("input"); i.type = "number"; i.min = 0; i.max = 255; i.title = a; return i; });
  const hexSatir = el("div", "kaydirici"), hex = el("input");
  let [h, s, v] = rgbHsv(hexRgb(ilk)), gorunur = ilk.length === 9 ? Math.round(parseInt(ilk.slice(7), 16) / 2.55) : 100;
  const sonuc = () => rgbHex(hsvRgb(h, s, v)) + (gorunur < 100 ? Math.round(gorunur * 2.55).toString(16).padStart(2, "0") : "");
  const yaz = () => {
    const c = hsvRgb(h, s, v);
    kare.style.setProperty("--ton", `hsl(${h} 100% 50%)`);
    nokta.style.left = s * 100 + "%"; nokta.style.top = (1 - v) * 100 + "%";
    boya.style.background = sonuc();
    ton.value = h;
    kutular.forEach((k, i) => { if (document.activeElement !== k) k.value = Math.round(c[i]); });
    if (document.activeElement !== hex) hex.value = sonuc();
  };
  const al = c => { const t = h; [h, s, v] = rgbHsv(c); if (!s) h = t; yaz(); };      // gri renkte ton yerinde kalır
  const sur = e => {
    const r = kare.getBoundingClientRect(), oran = (x, n) => Math.max(0, Math.min(1, x / n));
    s = oran(e.clientX - r.left, r.width); v = 1 - oran(e.clientY - r.top, r.height);
    yaz();
  };
  kare.addEventListener("pointerdown", e => { kare.setPointerCapture(e.pointerId); sur(e); });
  kare.addEventListener("pointermove", e => { if (e.buttons & 1) sur(e); });
  ton.type = "range"; ton.min = 0; ton.max = 360;
  ton.addEventListener("input", () => { h = +ton.value; yaz(); });
  for (const k of kutular) k.addEventListener("input", () => al(kutular.map(x => Math.max(0, Math.min(255, +x.value || 0)))));
  const gorunurluk = baslik && kaydirici("Görünürlük", 0, 100, gorunur, x => "%" + x, x => { gorunur = x; yaz(); });
  hex.type = "text"; hex.title = "Hex kodu"; hex.spellcheck = false; hex.style.flex = 1;
  hex.addEventListener("input", () => {
    const c = hexOku(hex.value);
    if (!c || c.length > 7 && !gorunurluk) return;
    al(hexRgb(c));
    if (gorunurluk) { gorunurluk.giris.value = c.length > 7 ? parseInt(c.slice(7), 16) / 2.55 : 100; gorunurluk.giris.dispatchEvent(new Event("input")); }
  });
  hex.addEventListener("blur", yaz);      // yarım kalan kod seçili renge döner
  hexSatir.append(el("label", null, "Hex kodu"), hex);
  kare.append(nokta);
  alt.append(onizle, ...kutular.flatMap((k, i) => [el("span", "bilgi", "RGB"[i]), k]));
  alt.append(Object.assign(dugme("💧", "kucuk", async () => {
    try { al(hexRgb((await new EyeDropper().open()).sRGBHex)); } catch (e) { /* Esc: vazgeçildi */ }
  }), { title: "Ekrandan renk al (tıkla: seç, Esc: vazgeç)" }));
  p.govde.append(kare, ton, alt, hexSatir);
  if (gorunurluk) p.govde.append(gorunurluk);
  p.alt.append(dugme("Vazgeç", "tehlike", () => p.kapat(null)), dugme(baslik ? "Onayla" : "Tamam", "onay", () => p.kapat(sonuc())));
  yaz();
  return p.bitti;
}

// p = pencereAc("Başlık"); p.govde ve p.alt doldurulur; p.kapat(sonuç); await p.bitti (Esc: null).
function pencereAc(baslik, genis) {
  const d = el("dialog", "pencere" + (genis ? " genis" : ""));
  const govde = el("div", "govde"), alt = el("div", "alt");
  d.append(el("h3", null, baslik), govde, alt);
  document.body.append(d);
  let coz;
  const bitti = new Promise(r => { coz = r; });
  const kapat = s => { if (!d.isConnected) return; d.close(); d.remove(); coz(s); };
  d.addEventListener("cancel", e => { e.preventDefault(); kapat(null); });
  d.showModal();
  return { d, govde, alt, kapat, bitti };
}

// Temanın görünümü (Python: Kopru._gorunum): CSS değerleri, animasyon türleri, yazı tipi dosyası, arka plan.
function gorunumYaz(g) {
  temaYaz(g.tema);
  const [r, gr, b] = hexRgb(g.tema["--zemin"]);      // tarih seçici, kaydırma çubuğu gibi tarayıcının kendi parçaları
  document.documentElement.style.colorScheme = (0.299 * r + 0.587 * gr + 0.114 * b) / 255 > 0.55 ? "light" : "dark";
  for (const k of ["ustune", "basinca", "cubuk", "surgu"]) document.body.dataset[k] = g[k];      // görünümleri ortak.css sonunda: body[data-ustune=...] ...
  if (g.font_dosya) fontYukle(g.font, g.font_dosya);
  arkaplanYaz(g.arkaplan, g.duvar);
}

function temaYaz(tema) {
  for (const [ad, deger] of Object.entries(tema)) document.documentElement.style.setProperty(ad, deger);
}

// Programa eklenmiş yazı tipi dosyasını sayfaya tanıtır (bozuk dosyada Segoe UI kalır).
const yukluFontlar = new Set();
function fontYukle(ad, adres) {
  if (yukluFontlar.has(ad)) return;
  yukluFontlar.add(ad);
  const f = new FontFace(ad, `url("${adres}")`);
  document.fonts.add(f);
  f.load().catch(() => {});
}

// Hareketli arka plan (Tema sayfası): görünümü ortak.css sonunda, body[data-arkaplan=...]
// "we": Wallpaper Engine'den seçilen duvar kağıdı (Python: _duvar); video oynar; scene'in ana görseli gelene kadar
// (ya da çıkarılamıyorsa hep) bulanık önizleme resmi durur.
function arkaplanYaz(ad, duvar) {
  document.body.dataset.arkaplan = ad;
  const eski = document.getElementById("we-arka"), adres = ad === "we" && duvar ? duvar.dosya || duvar.onizleme : "";
  if (eski && eski.dataset.adres === adres) return;            // aynı duvar kağıdı: video baştan başlamasın
  eski?.remove();
  if (!adres) return;
  const e = el(duvar.dosya ? "video" : "img");
  e.id = "we-arka";
  if (duvar.dosya) { e.poster = duvar.onizleme || ""; e.muted = e.loop = e.playsInline = true; e.autoplay = !matchMedia("(prefers-reduced-motion: reduce)").matches; }
  else e.alt = "";
  e.dataset.adres = e.src = adres;
  document.body.prepend(e);
  if (duvar.dosya || !duvar.gorsel) return;
  const net = el("img");
  net.id = "we-arka"; net.className = "net"; net.alt = ""; net.dataset.adres = adres;
  net.onload = () => e.replaceWith(net);             // bu arada başka arka plan seçildiyse e sayfada değildir, bir şey olmaz
  net.src = duvar.gorsel;
}

// Tıklama animasyonu: :active kısa tıklamada yarım kalacağı için animasyon biten kadar sınıfla oynar.
document.addEventListener("pointerdown", e => {
  const b = e.target.closest?.(".dugme");
  if (!b) return;
  const r = b.getBoundingClientRect();
  b.style.setProperty("--tx", e.clientX - r.left + "px"); b.style.setProperty("--ty", e.clientY - r.top + "px");
  b.classList.remove("basildi"); void b.offsetWidth;      // art arda tıklamada baştan başlasın
  b.classList.add("basildi");
});
document.addEventListener("animationend", e => e.target.classList.remove("basildi"));

const temaSayfa = (() => {
  // Bu sayfada Python hatası atılmaz, {hata} olarak döner (hataVarsa gösterir)
  const py = async (...a) => { try { return await window.py(...a); } catch (e) { return { hata: e.message }; } };
  const hataVarsa = r => { if (r && r.hata) { bildir(r.hata, "kotu"); return true; } return false; };
  const USTUNE = { yuksel: "Yüksel", buyu: "Büyü", isilda: "Işılda", supur: "Süpür", dol: "Dol", cerceve: "Çerçeve", nabiz: "Nabız", salla: "Salla", egil: "Eğil", yok: "Yok" };
  const BASINCA = { kucul: "Küçül", bas: "Bas", sisir: "Şişir", cevir: "Çevir", halka: "Halka", dalga: "Dalga", yaylan: "Yaylan", titre: "Titre", flas: "Flaş", yok: "Yok" };
  const arka = () => ({ duz: "Düz", aurora: "Aurora", spektrum: "Spektrum", ...(v.we ? { we: "Wallpaper Engine…" } : {}) });
  let kok = null, v = null;                   // v: Python'daki liste (temalar, secili, fontlar)
  let ad = "", benim = false, t = null;       // düzenlenen tema; t: bütün ayarları (tema.theme_full)
  const SURGU = { klasik: "Klasik", neon: "Neon", hap: "Hap", ince: "İnce", cam: "Cam", cizgili: "Çizgili" };
  let liste, uyumKutu, uyumNot, adGirisi, not, kaydetDugme, vazgecDugme, kirli = false;

  const aciklama = (yazi, sinif) => el("p", "aciklama " + (sinif || ""), yazi);
  function kart(baslik, ...icerik) {
    const k = el("section", "kart");
    k.append(el("h2", null, baslik), ...icerik);
    return k;
  }
  function renkKare(renk) {
    const k = el("span", "damali"), i = k.appendChild(el("i"));
    i.style.background = renk;
    return k;
  }
  function bosAd(istenen) {
    const temel = istenen.slice(0, 34);
    let a = temel;
    for (let n = 2; v.temalar.some(x => x.ad === a); n++) a = `${temel} ${n}`;
    return a;
  }

  // ---- kaydetme: sırayla (hızlı iki tıklama iki kopya çıkarmasın) ----
  let sira = Promise.resolve();
  const sirala = is => (sira = sira.then(is).catch(h => console.error(h)));
  async function yaz(yeniAd, tema, eski) {
    const r = await py("tema_kaydet", eski, yeniAd, tema);
    if (hataVarsa(r)) return false;
    gorunumYaz(r);
    v = await py("temalar");
    return true;
  }
  // Dönüş: kaydedildi mi (ad başka temada varsa kaydedilmez, taslak durur)
  async function kaydet() {
    let oldu = false;
    await sirala(async () => { oldu = !kirli || await yaz(benim ? adGirisi.value.trim() || ad : bosAd(ad + " (benim)"), t, benim ? ad : null); });
    if (oldu) ciz();
    return oldu;
  }
  async function vazgec() {
    kirli = false;                              // ciz() kayıtlı değerleri geri yükler
    ciz();
    gorunumYaz(await py("tema_onizle", null));      // kayıtlı görünüm; renk uyumu açıksa onunla birlikte
  }
  function kirlet(k = true) {
    kirli = k;
    kaydetDugme.disabled = vazgecDugme.disabled = !k;
    not.textContent = k ? "Kaydedilmemiş değişiklik var: solda Kaydet ya da Vazgeç."
      : benim ? "Değişiklikler ekranda hemen görünür; kalıcı olması için Kaydet'e bas." : "Bu hazır bir tema. Değiştirip kaydedersen kendi kopyan oluşur.";
  }
  const degis = (k, deger) => { t[k] = deger; kirlet(); return onizle(); };

  // Taslak varken başka temaya / sayfaya geçiliyor: kaydet, at ya da kal. Dönüş: devam edilsin mi.
  async function ayril() {
    if (!kirli || !kok || !kok.isConnected) return true;
    const p = pencereAc("Kaydedilmemiş değişiklik");
    p.govde.append(el("p", "metin", `"${ad}" temasında kaydetmediğin değişiklikler var.`));
    p.alt.append(dugme("Burada kal", "", () => p.kapat(null)), dugme("Değişiklikleri at", "tehlike", () => p.kapat("at")), dugme("Kaydet", "onay", () => p.kapat("kaydet")));
    const r = await p.bitti;
    if (r === "kaydet") return kaydet();
    if (r === "at") await vazgec();
    return r === "at";
  }

  // sürüklerken de gösterilir; cevap gelmeden yeni istek gönderilmez, son değer kaçmaz
  let soruluyor = false, bekleyen = false;
  async function onizle() {
    if (soruluyor) { bekleyen = true; return; }
    soruluyor = true;
    do { bekleyen = false; gorunumYaz(await py("tema_onizle", t)); } while (bekleyen);
    soruluyor = false;
  }
  const ayar = (etiket, k, enAz, enCok, goster) =>
    kaydirici(etiket, enAz, enCok, t[k], goster, x => degis(k, x));

  // seçenek düğmeleri yeniden çizilmez (tıklama animasyonu yarıda kesilmesin), yalnızca seçili olan değişir
  function secim(secenek, k, tikla) {
    const anahtarlar = Object.keys(secenek);
    const d = secenekler(anahtarlar.map(x => ({ k: x, ad: secenek[x] })), t[k], x => tikla(x));
    if (anahtarlar.length > 6) d.style.setProperty("--n", 5);
    d.goster = () => [...d.children].forEach((b, i) => b.classList.toggle("secili", anahtarlar[i] === t[k]));
    return d;
  }

  // ---- sol: renk uyumu (Python: renk_uyumu, renk_kaynak). Taslaktan ayrıdır, hemen uygulanır ----
  function uyumCiz(u) {
    const d = [];
    if (u.we || u.kaynak) {
      d.push(el("div", "baslik-alt", "Renk uyumu"),
        ipucu("Duvar kağıdı: programın vurgu renkleri, masaüstündeki Wallpaper Engine duvar kağıdına uyar. Temaların değişmez, kapatınca kendi renkleri geri gelir."),
        secenekler([{ k: "", ad: "Kapalı" }, { k: "duvar", ad: "Duvar kağıdı" }], u.kaynak, async k => {
          const r = await py("renk_kaynak", k);
          if (hataVarsa(r)) return;
          if (!kirli) gorunumYaz(r.gorunum);
          uyumCiz(r);
        }));
      if (u.kaynak && !u.renk) d.push(el("p", "uyari", u.we ? "Bu duvar kağıdında belirgin bir renk yok; temanın kendi renkleri kullanılıyor." : "Wallpaper Engine bulunamadı; temanın kendi renkleri kullanılıyor."));
    }
    uyumKutu.replaceChildren(...d);
    uyumNot.hidden = !u.renk;
  }
  // shortcut: duvar kağıdı yalnızca pencereye dönünce denetlenir; pencere açıkken kendisi değişen liste kullanılırsa süreli denetim gerekir
  addEventListener("focus", async () => {
    if (!document.body.dataset.arkaplan) return;             // sayfa daha açılmadı
    const u = await py("renk_uyumu");
    if (u.hata || !u.kaynak) return;
    if (!kirli) gorunumYaz(u.gorunum);
    if (uyumKutu) uyumCiz(u);
  });

  // ---- sol: temalar ----
  function listeCiz() {
    liste.replaceChildren(...v.temalar.map(x => {
      const c = x.t, b = el("button", "tema-oge"), ust = el("div", "ust"), ornek = el("div", "ornekler"), secili = x.ad === v.secili;
      b.style.cssText = `background:${c.card.slice(0, 7)};color:${c.text};border-color:${secili ? c.accent : c.line};font-family:"${c.font}","Segoe UI",sans-serif`;
      b.title = x.ad;
      ust.append(el("b", null, x.ad), el("span", null, secili ? "✓ Kullanılıyor" : x.benim ? "" : "Hazır"));
      ornek.append(...v.anahtarlar.map(([k]) => renkKare(c[k])));
      b.append(ust, ornek);
      b.addEventListener("click", async () => { if (await ayril()) sirala(async () => { gorunumYaz(await py("tema_uygula", x.ad)); await tazele(); }); });
      return b;
    }));
  }
  const yeniTema = (isim, kaynak) => sirala(async () => { if (await yaz(bosAd(isim), kaynak, null)) ciz(); });
  // Wallpaper Engine klasörü: yol ve değiştirme düğmeleri alt alta
  async function weYolu(kutu) {
    const d = await py("duvar_yolu"), yol = el("div", "metin yol", d.yol || "Bulunamadı: Steam'de Wallpaper Engine kurulu değil.");
    const sec = async varsayilan => {
      const r = await py("duvar_yolu_sec", varsayilan);
      if (!r || hataVarsa(r)) return;
      if (kirli) return weYolu(kutu);
      gorunumYaz(r.gorunum);
      await tazele();                           // Wallpaper Engine seçeneği yeni klasörle çıkabilir
    };
    kutu.replaceChildren(el("div", "baslik-alt", "Wallpaper Engine klasörü"), yol, dugme("📁  Klasörü değiştir…", "", () => sec(false)));
    if (d.ozel) kutu.append(dugme("⟲  Kendisi bulsun", "", () => sec(true)));
  }

  async function disaAktar() {
    const kod = await py("tema_kod", ad), p = pencereAc(`“${ad}” temasını dışa aktar`, true), y = el("textarea");
    y.value = kod; y.readOnly = true;
    p.govde.append(ipucu("Paylaşım kodu. Arkadaşın Tema > İçe aktar ile ekleyebilir."), aciklama("Duvar kağıdı ve eklediğin yazı tipi dosyası koda girmez: onda yoksa düz arka plan ve Segoe UI kullanılır."), y);
    p.alt.append(dugme("Dosyaya kaydet…", "sol", async () => { const r = await py("tema_dosyaya", ad); if (!hataVarsa(r) && r) bildir("Kaydedildi: " + r.yol); }),
      dugme("Kodu kopyala", "onay", () => { y.select(); document.execCommand("copy"); }), dugme("Kapat", "", () => p.kapat(null)));
  }
  async function iceAktar() {
    if (!(await ayril())) return;
    const p = pencereAc("Tema içe aktar", true), y = el("textarea");
    y.placeholder = "Paylaşım kodunu buraya yapıştır";
    p.govde.append(y);
    const bitir = r => { if (r && !hataVarsa(r)) p.kapat(r.ad); };
    p.alt.append(dugme("Dosyadan…", "sol", async () => bitir(await py("tema_dosyadan"))), dugme("Vazgeç", "tehlike", () => p.kapat(null)),
      dugme("Ekle", "onay", async () => bitir(await py("tema_ice", y.value))));
    const eklenen = await p.bitti;
    if (eklenen) sirala(async () => { gorunumYaz(await py("tema_uygula", eklenen)); await tazele(); });
  }

  // ---- Wallpaper Engine (Steam) kütüphanesinden seçim: önizlemeli liste; tıklanan hemen arka plan olur ----
  async function duvarSec(bitince) {
    const kagitlar = await py("duvar_kagitlari"), p = pencereAc("Wallpaper Engine'den arka plan seç", true), kutular = el("div", "we-liste");
    for (const d of kagitlar) {
      const k = el("button", "we-kutu" + (t.arkaplan === "we" && t.duvar === d.id ? " secili" : "")), r = el("img");
      r.src = d.onizleme || ""; r.alt = ""; r.loading = "lazy";
      k.append(r, el("b", null, d.ad), el("span", null, d.dosya ? "Hareketli" : "Durağan resim"));
      k.addEventListener("click", () => { t.arkaplan = "we"; degis("duvar", d.id); p.kapat(true); });
      kutular.append(k);
    }
    p.govde.append(kagitlar.length ? kutular : aciklama("Wallpaper Engine bulunamadı ya da kütüphanende kullanılabilir duvar kağıdı yok."),
      ipucu("Video türündekiler hareketli oynar. Scene türündekileri yalnızca Wallpaper Engine oynatabildiği için ana görseli hareketsiz kullanılır, görseli çıkarılamayanın önizleme resmi bulanık gösterilir; web türündekiler listelenmez."));
    p.alt.append(dugme("Kapat", "", () => p.kapat(null)));
    await p.bitti;
    bitince();
  }

  // ---- sağ: seçili temanın ayarları ----
  function renkler() {
    const d = el("div", "tema-renkler");
    for (const [k, etiket] of v.anahtarlar) {
      const b = el("button", "tema-renk"), kare = renkKare(t[k]), yazi = el("span"), kod = el("small", null, t[k].toUpperCase());
      yazi.append(el("b", null, etiket), kod);
      b.append(kare, yazi);
      b.addEventListener("click", async () => {
        const yeni = await renkSec(t[k], etiket);
        if (!yeni) return;
        kare.firstChild.style.background = yeni; kod.textContent = yeni.toUpperCase();
        degis(k, yeni);
      });
      d.append(b);
    }
    return d;
  }
  function yaziTipi() {
    const d = el("div", "dizi tema-font"), s = el("select");
    s.setAttribute("aria-label", "Yazı tipi");
    const doldur = () => {
      const adlar = v.fontlar.includes(t.font) ? v.fontlar : [t.font, ...v.fontlar];
      s.replaceChildren(...adlar.map(f => {
        const o = el("option", null, v.fontlar.includes(f) ? f : f + " (bu bilgisayarda yok)");
        o.value = f; o.style.fontFamily = `"${f}"`;
        return o;
      }));
      s.value = t.font;
    };
    doldur();
    s.addEventListener("change", () => degis("font", s.value));
    d.append(s, dugme("＋  Font ekle…", "", async () => {
      const r = await py("font_ekle");
      if (!r || hataVarsa(r)) return;
      yukluFontlar.delete(r.ad);                // aynı adla yeni dosya eklendiyse yeniden yüklensin
      await degis("font", r.ad);
      doldur();
    }));
    return d;
  }
  function arkaPlan() {
    const d = el("div"), s = secim(arka(), "arkaplan", k => { if (k === "we") return duvarSec(goster); degis("arkaplan", k); goster(); });
    const gorunurluk = ayar("Duvar kağıdı görünürlüğü", "gorunurluk", 10, 100, x => "%" + x);
    const goster = () => { s.goster(); gorunurluk.hidden = t.arkaplan !== "we"; };
    goster();
    d.append(s, gorunurluk, ayar("Kartların arkasını bulandır", "bulaniklik", 0, 30, x => x + " px"));
    return d;
  }

  function ciz() {
    const secili = v.temalar.find(x => x.ad === v.secili) || v.temalar.find(x => x.ad === "Mor");
    ad = secili.ad; benim = secili.benim; t = { ...secili.t }; kirli = false;
    for (const [f, adres] of Object.entries(v.font_dosyalari)) fontYukle(f, adres);

    liste = el("div", "tema-liste");
    const dugmeler = el("div", "tema-dugmeler");
    kaydetDugme = dugme("Kaydet", "onay", kaydet);
    vazgecDugme = dugme("Vazgeç", "tehlike", vazgec);
    const we = el("div", "tema-dugmeler tek");
    dugmeler.append(kaydetDugme, vazgecDugme,
      dugme("＋  Yeni tema", "", async () => { if (await ayril()) yeniTema("Temam", v.temalar.find(x => x.ad === "Mor").t); }),
      dugme("✎  Kopyala", "", () => yeniTema(ad + " kopya", t)),
      dugme("⇩  İçe aktar", "", iceAktar), dugme("⇪  Dışa aktar", "", async () => { if (await ayril()) disaAktar(); }));
    weYolu(we);
    uyumKutu = el("div");
    uyumNot = aciklama("Vurgu ve İkinci vurgu şu an duvar kağıdından geliyor (Renk uyumu). Burada seçtiklerin renk uyumu kapanınca görünür.");
    uyumNot.hidden = true;
    py("renk_uyumu").then(u => { if (!u.hata) uyumCiz(u); });

    adGirisi = el("input");
    adGirisi.type = "text"; adGirisi.maxLength = 40; adGirisi.value = ad; adGirisi.disabled = !benim;
    adGirisi.setAttribute("aria-label", "Temanın adı");
    adGirisi.addEventListener("input", () => kirlet());
    const adSatiri = el("div", "dizi tema-ad");
    adSatiri.append(adGirisi);
    const silDugme = dugme("🗑  Sil", "tehlike", async () => {
      if (await onay(`'${ad}' teması silinsin mi?`, "Sil", true)) sirala(async () => { gorunumYaz(await py("tema_sil", ad)); await tazele(); });
    });
    if (benim) adSatiri.append(silDugme);
    not = aciklama("");
    kirlet(false);

    const kose = x => x === 0 ? "Köşeli" : x === 100 ? "Yassı" : "%" + x, yuzde = x => "%" + x;
    const ustune = secim(USTUNE, "ustune", k => { degis("ustune", k); ustune.goster(); });
    const basinca = secim(BASINCA, "basinca", k => { degis("basinca", k); basinca.goster(); });
    const cubuk = secim(SURGU, "cubuk", k => { degis("cubuk", k); cubuk.goster(); });
    const surgu = secim(SURGU, "surgu", k => { degis("surgu", k); surgu.goster(); });
    const dene = el("div", "dizi esit"), satir = el("div", "satir"), bos = () => {};
    dene.style.setProperty("--n", 5);
    dene.append(dugme("Ana düğme", "ana", bos), dugme("Düğme", "", bos), dugme("Seçili", "secili", bos), dugme("Kaydet", "onay", bos), dugme("Sil", "tehlike", bos));
    satir.append(el("span", "sira", "1"), el("span", "ad", "Örnek satır"), el("span", "hal kullanilan", "Kullanılıyor"));
    const duzen = el("div", "tema-sayfa");
    duzen.append(kart("Temalar", liste, dugmeler, uyumKutu, we), kart("Seçili tema", adSatiri, not,
      el("div", "baslik-alt", "Renkler"), uyumNot, renkler(),
      el("div", "baslik-alt", "Yazı tipi"), yaziTipi(),
      el("div", "baslik-alt", "Köşeler"),
      ayar("Düğmeler ve satırlar", "dugme_kose", 0, 100, kose), ayar("Kartlar", "kart_kose", 0, 100, kose),
      ayar("Düğme çerçevesi", "outline", 0, 6, x => x + " px"),
      el("div", "baslik-alt", "Düğme animasyonları"),
      aciklama("Üzerine gelince", "etiket"), ustune, ayar("Parlama", "hover", 0, 100, yuzde),
      aciklama("Tıklayınca", "etiket"), basinca, ayar("Koyulaşma", "press", 0, 100, yuzde),
      ayar("Animasyon süresi", "anim_ms", 0, 400, x => x ? x + " ms" : "Kapalı"),
      el("div", "baslik-alt", "Kaydırıcılar"),
      aciklama("Dikey: sayfaların kaydırma çubuğu", "etiket"), cubuk,
      aciklama("Yatay: yüzde kaydırıcıları", "etiket"), surgu,
      el("div", "baslik-alt", "Arka plan"), arkaPlan(),
      el("div", "baslik-alt", "Dene: üzerine gel, tıkla"), dene, satir));
    kok.replaceChildren(duzen);
    listeCiz();
  }
  const tazele = async () => { v = await py("temalar"); ciz(); };

  // Sayfa yenilense de (mail çekme bitince) açık taslak kaybolmasın: aynı öğe geri verilir
  return { ayril, ac() { if (!kok || !kok.isConnected) { kok = el("div"); tazele(); } return [kok]; } };
})();
