// Kabuk: Python ile konuşma, menü, ay seçici ve ortak parçalar (tablo, form penceresi, onay, bildirim).
// Python tarafı: app/kopru.py. Ekranların içi: sayfalar.js (SAYFA.<ad> = (veri, seçim) => [öğeler]).
"use strict";

const DEV = location.search.includes("dev");     // tools/arayuz_dene.py: pencere yerine tarayıcıda dener
const AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
const SAYFA = {};           // sayfalar.js doldurur
const secim = {};           // sayfa -> seçim / süzgeç durumu (Python'a gider, düzeltilmiş hali geri gelir)
const siralar = {};         // "sayfa:tablo" -> [sütun, ters mi]
const genislik = {};        // "sayfa:tablo" -> sütun genişlikleri (px); veritabanında saklanır
const isaretler = {};       // "sayfa:tablo" -> seçili satır kimlikleri
let D = null, acik = "buay", yil = 0, ay = 0, sayac = 0;
const $ = id => document.getElementById(id);

// Python'daki Kopru yöntemini çağırır: await py("sil", "islem", [3]). {"hata": ...} dönerse Error atar.
async function py(ad, ...args) {
  const r = DEV ? await (await fetch("/api/" + ad, { method: "POST", body: JSON.stringify(args) })).json()
                : await window.pywebview.api[ad](...args);
  if (r && r.hata) throw Object.assign(new Error(r.hata), { cevap: r });
  return r;
}

// Bir eylemi yapar, sonucu bildirir, sayfayı yeniler. Hata bildirim olarak görünür.
async function yap(ad, ...args) {
  try {
    const r = await py(ad, ...args);
    if (r && r.mesaj) bildir(r.mesaj);
    if (r && r.tema) temaUygula(r.tema);
    await yenile();
    return r;
  } catch (e) { bildir(e.message, "kotu"); }
}

// Öğe oluşturur. Yazı her zaman düz metin olarak yazılır (mail konusu, açıklama HTML sayılmaz).
function el(etiket, sinif, yazi) {
  const e = document.createElement(etiket);
  if (sinif) e.className = sinif;
  if (yazi != null) e.textContent = yazi;
  return e;
}
function dugme(yazi, sinif, tikla) {
  const b = el("button", "dugme " + (sinif || ""), yazi);
  b.type = "button";
  b.addEventListener("click", tikla);
  return b;
}
function dizi(...ogeler) { const d = el("div", "dizi"); d.append(...ogeler); return d; }
function kart(baslik, ...ogeler) {
  const k = el("section", "kart");
  if (baslik) k.append(el("h2", null, baslik));
  k.append(...ogeler);
  return k;
}
function yan(sinif, ...ogeler) { const d = el("div", "yan " + (sinif || "")); d.append(...ogeler); return d; }

function para(k) {
  if (k === "" || k == null) return "";
  const lira = Math.floor(Math.abs(k) / 100), kr = Math.abs(k) % 100;
  return (k < 0 ? "-" : "") + lira.toLocaleString("tr-TR") + (kr ? "," + String(kr).padStart(2, "0") : "") + " ₺";
}
function tarih(s) {
  const m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(s || "");
  return m ? `${m[3]}.${m[2]}.${m[1]}` : (s || "");
}
// "1.234,56" / "1234,56" / "1.234" -> kuruş (app/data/money.py parse_tl ile aynı kural); okunamazsa NaN
function tlOku(s) {
  s = String(s).trim().replace(/[₺\s]|TL/g, "");
  if (!s) return 0;
  if (s.includes(",")) s = s.replaceAll(".", "").replace(",", ".");
  else if (/^\d{1,3}(\.\d{3})+$/.test(s)) s = s.replaceAll(".", "");
  return /^\d+(\.\d+)?$/.test(s) ? Math.round(parseFloat(s) * 100) : NaN;
}
function kiyas(a, b) {
  const ba = a === "" || a == null, bb = b === "" || b == null;
  if (ba || bb) return ba - bb;       // boşlar sonda
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b), "tr", { numeric: true });
}

// Tablo. v: Python'daki _t(...) çıktısı. o.ad: tablonun adı (sıralama ve seçim bununla hatırlanır).
// o.sec: ana tablo: tıklanan satırın kimliği seçim[o.sec] olur ve sayfa yenilenir (tek seçim).
// Yoksa çoklu seçim (Ctrl / Shift). o.cift(kimlik): çift tıklama / Enter. o.renk: satır başına renkli nokta.
// Sütun genişliği: başlığın sağ kenarı sürüklenir, hatırlanır; kenara çift tıklama ilk haline döndürür.
// Dönen öğede .secili() seçili kimlikleri verir. Kimliği olmayan satır (ör. plan taksiti) seçilemez.
function tablo(v, o = {}) {
  const anahtar = acik + ":" + o.ad, S = secim[acik];
  const kimlik = i => (v.k ? v.k[i] : null);
  const var_ = new Set(v.s.map((_, i) => kimlik(i)));
  const secili = isaretler[anahtar] = new Set([...(isaretler[anahtar] || [])].filter(k => var_.has(k)));
  const kutu = el("div", "tablo-kutu"), t = el("table", "tablo"), bas = el("tr"), govde = el("tbody");
  const sira = v.s.map((_, i) => i), st = siralar[anahtar];
  if (st) sira.sort((a, b) => kiyas(v.s[a][st[0]], v.s[b][st[0]]) * (st[1] ? -1 : 1));
  v.b.forEach((b, c) => {
    const th = el("th", v.para.includes(c) ? "sag" : "", b + (st && st[0] === c ? (st[1] ? " ▼" : " ▲") : ""));
    th.scope = "col";
    th.addEventListener("click", () => {      // sırayla: artan, azalan, ilk sıra
      siralar[anahtar] = !st || st[0] !== c ? [c, false] : st[1] ? null : [c, true];
      yenile();
    });
    const tut = el("span", "tutamak");
    tut.addEventListener("click", e => e.stopPropagation());      // sıralamayı tetiklemesin
    tut.addEventListener("dblclick", e => {
      e.stopPropagation();
      delete genislik[anahtar];
      py("sutun", anahtar, null).catch(() => {});
      yenile();
    });
    tut.addEventListener("pointerdown", e => {
      e.preventDefault();
      tut.setPointerCapture(e.pointerId);
      const w = [...bas.children].map(x => x.offsetWidth), x0 = e.clientX, w0 = w[c];
      tut.onpointermove = m => { w[c] = Math.max(40, w0 + m.clientX - x0); enVer(w); };
      tut.onpointerup = () => {
        tut.onpointermove = tut.onpointerup = null;
        genislik[anahtar] = w;
        py("sutun", anahtar, w).catch(() => {});
      };
    });
    th.append(tut);
    bas.append(th);
  });
  const enVer = w => {
    t.classList.add("sabit-en");
    t.style.width = w.reduce((a, b) => a + b, 0) + "px";
    [...bas.children].forEach((th, c) => { th.style.width = w[c] + "px"; });
  };
  const g = genislik[anahtar];
  if (g && g.length === v.b.length) enVer(g);      // sütun sayısı değiştiyse (ör. kişi eklendi) eskisi uygulanmaz
  let son = null;
  const boya = () => govde.querySelectorAll("tr").forEach(tr => tr.classList.toggle("secili",
    o.sec ? S[o.sec] === tr.kimlik && tr.kimlik != null : secili.has(tr.kimlik)));
  for (const i of sira) {
    const tr = el("tr"), k = kimlik(i);
    tr.kimlik = k;
    v.s[i].forEach((h, c) => {
      const td = el("td", v.para.includes(c) ? "sag" : "",
        v.para.includes(c) && typeof h === "number" ? para(h) : v.tarih.includes(c) ? tarih(h) : h);
      if (c === 0 && o.renk) { const n = el("span", "nokta"); n.style.background = o.renk[i]; td.prepend(n); }
      tr.append(td);
    });
    if (k == null) tr.className = "sabit";
    else {
      tr.tabIndex = 0;
      tr.addEventListener("click", e => {
        if (o.sec) { S[o.sec] = k; return yenile(); }
        const satirlar = [...govde.querySelectorAll("tr[tabindex]")];
        if (e.shiftKey && son != null) {
          const [a, b] = [satirlar.findIndex(x => x.kimlik === son), satirlar.indexOf(tr)].sort((x, y) => x - y);
          secili.clear();
          satirlar.slice(Math.max(0, a), b + 1).forEach(x => secili.add(x.kimlik));
        } else if (e.ctrlKey) secili.has(k) ? secili.delete(k) : secili.add(k);
        else { secili.clear(); secili.add(k); }
        if (!e.shiftKey) son = k;
        boya();
      });
      tr.addEventListener("dblclick", () => o.cift && o.cift(k));
      tr.addEventListener("keydown", e => {
        if (e.key === "Enter" && o.cift) o.cift(k);
        else if (e.key === " ") { e.preventDefault(); tr.click(); }
      });
    }
    govde.append(tr);
  }
  if (!v.s.length) { const td = el("td", "bos", o.bos || "Kayıt yok"); td.colSpan = v.b.length; govde.append(el("tr")); govde.lastChild.append(td); }
  t.append(el("thead"), govde);
  t.firstChild.append(bas);
  kutu.append(t);
  boya();
  kutu.secili = () => [...secili];
  return kutu;
}

// Seçili satırlar; hiçbiri seçili değilse uyarır ve null döner.
function seciliSatirlar(t, uyari) {
  const ids = t.secili();
  if (ids.length) return ids;
  bildir(uyari || "Önce listeden bir satır seç.", "kotu");
  return null;
}

// Açılır liste. liste: [[değer, yazı]] ya da ["yazı"] (değer = sıra numarası).
function secimKutusu(liste, deger, degis, etiket) {
  const s = el("select");
  if (etiket) s.setAttribute("aria-label", etiket);
  liste.forEach((o, i) => {
    const op = el("option", null, Array.isArray(o) ? o[1] : o);
    op.value = Array.isArray(o) ? o[0] : i;
    s.append(op);
  });
  s.value = deger ?? "";
  s.addEventListener("change", () => degis(s.value));
  return s;
}
function onayKutusu(yazi, acikMi, degis) {
  const l = el("label", "onay"), i = el("input");
  i.type = "checkbox";
  i.checked = !!acikMi;
  i.addEventListener("change", () => degis(i.checked));
  l.append(i, el("span", null, yazi));
  return l;
}
// Etiketli giriş satırı. a: {ad, etiket, deger, tur, secenekler, ipucu, enaz, encok, adim, kilitli}
function alan(a) {
  const l = el("label", "alan");
  let i;
  if (a.tur === "secim") {
    i = el("select");
    for (const [d, y] of a.secenekler) { const op = el("option", null, y); op.value = d; i.append(op); }
  } else if (a.tur === "uzun") i = el("textarea");
  else {
    i = el("input");
    i.type = { sayi: "number", tarih: "date", renk: "color", sifre: "password" }[a.tur] || "text";
    if (a.enaz != null) i.min = a.enaz;
    if (a.encok != null) i.max = a.encok;
    if (a.adim != null) i.step = a.adim;
    if (a.ipucu) i.placeholder = a.ipucu;
  }
  i.value = a.deger ?? "";
  if (a.tur === "secim" && i.selectedIndex < 0) i.selectedIndex = 0;
  i.disabled = !!a.kilitli;
  l.append(el("span", null, a.etiket), i);
  l.giris = i;
  return l;
}

function pencere(baslik) {
  const d = el("dialog", "pencere");
  d.append(el("h3", null, baslik));
  d.addEventListener("close", () => d.remove());
  document.body.append(d);
  return d;
}

// Form penceresi: alanları Python verir (form), kaydı Python yapar (kaydet). Hata pencerenin içinde görünür.
async function formAc(ad, kimlik = null, ek = {}) {
  let f;
  try { f = await py("form", ad, kimlik, ek); } catch (e) { return bildir(e.message, "kotu"); }
  const d = pencere(f.baslik), form = el("form"), girisler = {}, hata = el("p", "hata kotu");
  hata.setAttribute("role", "alert");
  if (f.not) form.append(el("p", "aciklama metin", f.not));
  for (const a of f.alanlar) { const l = alan(a); girisler[a.ad] = l.giris; form.append(l); }
  if (f.toplam != null) {       // kişilere bölme: bana kalanı yazarken göster
    const kalan = el("p", "buyuk");
    const hesap = () => {
      const t = Object.values(girisler).reduce((s, i) => s + tlOku(i.value), 0);
      kalan.textContent = Number.isNaN(t) ? "Bana kalan: — (tutarları sayı olarak yaz)"
        : "Bana kalan: " + para(f.toplam - t) + (t > f.toplam ? "  ⚠ paylar tutarı aşıyor" : "");
    };
    const yaz = deger => { Object.values(girisler).forEach(i => { i.value = deger; }); hesap(); };
    const pay = Math.floor(f.toplam / (f.alanlar.length + 1));
    form.addEventListener("input", hesap);
    form.append(kalan, dizi(
      dugme("Herkese eşit böl (ben dahil)", "kucuk", () => yaz(para(pay).replace(" ₺", ""))),
      dugme("Temizle", "kucuk", () => yaz(""))));
    hesap();
  }
  const kaydet = el("button", "dugme ana", f.kaydet || "Kaydet"), alt = el("div", "alt");
  alt.append(dugme("Vazgeç", "", () => d.close()), kaydet);
  form.append(hata, alt);
  form.addEventListener("submit", async e => {
    e.preventDefault();
    const degerler = Object.fromEntries(Object.entries(girisler).map(([k, i]) => [k, i.value]));
    kaydet.disabled = true;
    try {
      const r = await py("kaydet", ad, kimlik, degerler, ek);
      d.close();
      if (r.mesaj) bildir(r.mesaj);
      if (acik === "ayarlar") temaUygula((await py("tema")).tema);
      await yenile();
    } catch (err) { hata.textContent = err.message; kaydet.disabled = false; }
  });
  d.append(form);
  d.showModal();
}

// Onay penceresi; "evet" denirse true.
function onay(metin, evet = "Evet", tehlikeli = false) {
  return new Promise(coz => {
    const d = pencere("Emin misin?"), alt = el("div", "alt");
    let cevap = false;
    alt.append(dugme("Vazgeç", "", () => d.close()),
      dugme(evet, tehlikeli ? "tehlike" : "ana", () => { cevap = true; d.close(); }));
    d.append(el("p", "metin", metin), alt);
    d.addEventListener("close", () => coz(cevap));
    d.showModal();
  });
}
async function silSor(tur, ids, metin) {
  if (ids && ids.length && await onay(metin, "Sil", true)) await yap("sil", tur, ids);
}

// Kopyalanacak metni gösterir (tema kodu).
function metinGoster(baslik, metin) {
  const d = pencere(baslik), t = el("textarea"), alt = el("div", "alt");
  t.value = metin;
  t.readOnly = true;
  alt.append(dugme("Kopyala", "ana", () => { t.select(); document.execCommand("copy"); bildir("Panoya kopyalandı."); }),
    dugme("Kapat", "", () => d.close()));
  d.append(t, alt);
  d.showModal();
  t.select();
}

function bildir(metin, tur) {
  const kutu = $("bildirimler"), b = el("button", "bildirim " + (tur || ""), metin);
  b.title = "Kapatmak için tıkla";
  b.addEventListener("click", () => b.remove());
  kutu.append(b);
  kutu.hidePopover();      // yeniden göster: açık pencerenin (dialog) üstüne çıksın
  kutu.showPopover();
  setTimeout(() => b.remove(), tur === "kotu" ? 12000 : 7000);
}
function durumYaz(metin, sinif) { const d = $("durum"); d.textContent = metin || ""; d.className = "durum " + (sinif || ""); }

function temaUygula(tema) {
  for (const [k, v] of Object.entries(tema)) document.documentElement.style.setProperty(k, v);
  const [r, g, b] = [1, 3, 5].map(i => parseInt(tema["--zemin"].slice(i, i + 2), 16));
  document.documentElement.style.colorScheme = (0.299 * r + 0.587 * g + 0.114 * b) / 255 > 0.55 ? "light" : "dark";
}

// Açık sayfayı Python'dan yeniden okuyup çizer; kaydırma yeri ve yazılan kutu korunur.
async function yenile() {
  const no = ++sayac, S = secim[acik] ??= {};
  let v;
  try { v = await py("sayfa", acik, yil, ay, S); } catch (e) { return bildir(e.message, "kotu"); }
  if (no !== sayac) return;         // bu arada yeni bir istek çıktı
  Object.assign(S, v.sec || {});
  const kok = $("sayfa"), y = kok.scrollTop, odak = document.activeElement, yer = odak && odak.selectionStart;
  kok.replaceChildren(el("h1", null, D.sayfalar.find(s => s[0] === acik)[1]), ...SAYFA[acik](v, S));
  kok.scrollTop = y;
  const yeni = odak && odak.id && $(odak.id);
  if (yeni) { yeni.focus(); if (yer != null && yeni.setSelectionRange) yeni.setSelectionRange(yer, yer); }
}

function git(ad) {
  acik = ad;
  document.querySelectorAll(".menu-oge").forEach(b => {
    b.classList.toggle("secili", b.dataset.sayfa === ad);
    b.setAttribute("aria-current", b.dataset.sayfa === ad ? "page" : "false");
  });
  $("sayfa").scrollTop = 0;
  return yenile();
}
function ayDegis(n) {
  const m = ay - 1 + n;
  yil += Math.floor(m / 12);
  ay = ((m % 12) + 12) % 12 + 1;
  $("ay").textContent = `${AYLAR[ay - 1]} ${yil}`;
  return yenile();
}
function bugun() { [yil, ay] = D.bugun.split("-").map(Number); return ayDegis(0); }

async function mailCek(sessiz) {
  const b = $("cek");
  b.disabled = true;
  b.textContent = "Çekiliyor…";
  try {
    const r = await py("mail_cek");
    durumYaz(r.mesaj, "ok");
    if (!sessiz) bildir(r.mesaj);
    await yenile();
  } catch (e) {
    durumYaz(e.message, "bad");
    if (!sessiz) { bildir(e.message, "kotu"); if (e.cevap && e.cevap.eksik) git("ayarlar"); }
  } finally { b.disabled = false; b.textContent = "↻ Mailleri çek"; }
}

async function guncellemeBak(sessiz) {
  let r;
  try { r = await py("guncelleme_bak"); } catch (e) { if (!sessiz) bildir(e.message, "kotu"); return; }
  if (!r.yeni) { if (!sessiz) bildir(r.mesaj); return; }
  if (!await onay(`Yeni sürüm var: ${r.surum} (sende ${D.surum}).` + (r.notlar ? `\n\n${r.notlar}` : "")
    + "\n\nVerilerin yedeklenip güncelleme kurulsun mu? Uygulama kendiliğinden yeniden açılır.", "Güncelle")) return;
  durumYaz(`${r.surum} indiriliyor ve kuruluyor…`);
  try { await py("guncelle", r.surum); } catch (e) { durumYaz(""); bildir(e.message, "kotu"); }
}

async function basla() {
  D = await py("durum");
  temaUygula(D.tema);
  Object.assign(genislik, D.sutunlar);
  $("surum").textContent = "Sürüm " + D.surum;
  for (const [id, ad] of D.sayfalar) {
    const b = el("button", "menu-oge", ad);
    b.dataset.sayfa = id;
    b.addEventListener("click", () => git(id));
    $("menu-liste").append(b);
  }
  $("geri").addEventListener("click", () => ayDegis(-1));
  $("ileri").addEventListener("click", () => ayDegis(1));
  $("bugun").addEventListener("click", bugun);
  $("excel").addEventListener("click", () => yap("excel", yil, ay));
  $("cek").addEventListener("click", () => mailCek(false));
  [yil, ay] = D.bugun.split("-").map(Number);
  $("ay").textContent = `${AYLAR[ay - 1]} ${yil}`;
  await git("buay");
  const a = await py("acilis");
  if (a.mesaj) durumYaz(a.mesaj);
  if (D.acilista_cek) mailCek(true);
  guncellemeBak(true);
}
