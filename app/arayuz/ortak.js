// RGB Studio ve Finans Studio'nun ortak davranışları: "?" açıklamaları, başlığından kapanan paneller, arama (Ctrl+K).
// İki projede birebir aynıdır: burada değiştir, ötekine kopyala. kopru.js'ten önce yüklenir; el() ve py() oradadır.
"use strict";

// Özelliği anlatan yazı: Sistem'deki seçime göre yazı, "?" ya da gizli (ortak.css: body[data-ipucu]).
// Hata, durum ve alan etiketi buraya girmez: onlar aciklama() ile yazılır ve hep görünür. HTML'de: class="aciklama not".
const ipucu = yazi => el("p", "aciklama not", yazi);

// "?" yazının üstündeki en yakın başlığa eklenir, ayrı satır kaplamaz; aynı başlığın yazıları tek "?"de toplanır.
const BASLIK = "h2, h3, .baslik-alt, label.onay";
function soruBagla(yazi) {
  yazi.dataset.bagli = "1";
  let yer = null;
  for (let o = yazi; o && !yer && o.id !== "sayfa"; o = o.parentElement) {
    for (let k = o.previousElementSibling; k && !yer; k = k.previousElementSibling) if (k.matches(BASLIK)) yer = k;
  }
  let b = yer?.querySelector(":scope > .soru");
  if (!b) {
    b = el("button", "soru", "?");
    b.type = "button"; b.yazilar = [];
    b.addEventListener("pointerenter", () => soruAc(b));
    b.addEventListener("focus", () => { if (b.matches(":focus-visible")) soruAc(b); });      // yalnızca klavyeyle: pencereye dönünce kendiliğinden açılmasın
    b.addEventListener("pointerleave", soruKapat);
    b.addEventListener("blur", soruKapat);
    b.addEventListener("click", e => { e.preventDefault(); soruAc(b); });      // kutucuğun içindeyse onu değiştirmesin
    b.addEventListener("keydown", e => { if (e.key === "Escape" && soruAcik) { e.preventDefault(); e.stopPropagation(); soruKapat(); } });
    if (!yer) yazi.before(b);
    else if (yer.querySelector(":scope > .sag")) yer.querySelector(":scope > .sag").before(b);
    else yer.append(b);
  }
  b.yazilar.push(yazi);
  b.setAttribute("aria-label", "Açıklama: " + soruMetni(b));
}
const soruMetni = b => b.yazilar.filter(y => y.isConnected).map(y => y.dataset.soru || y.textContent).join("\n\n");
let soruAcik = null;
function soruAc(b) {
  const k = document.getElementById("soru-kutu");
  soruKapat();
  k.textContent = soruMetni(b);
  k.showPopover();
  soruAcik = b;
  const r = b.getBoundingClientRect(), alt = r.bottom + 6;
  k.style.left = Math.max(8, Math.min(r.left, innerWidth - k.offsetWidth - 8)) + "px";
  k.style.top = Math.max(8, alt + k.offsetHeight > innerHeight - 8 ? r.top - k.offsetHeight - 6 : alt) + "px";
}
function soruKapat() {
  if (soruAcik) document.getElementById("soru-kutu").hidePopover();
  soruAcik = null;
}
addEventListener("scroll", soruKapat, true);

// ---- Düğme animasyonları ----
// Büyüyen düğme yanındakinin üstüne çıkmasın: en çok 6 piksel büyür (ortak.css: --pay-en, --pay-boy).
document.addEventListener("pointerover", e => {
  const b = e.target.closest?.(".dugme");
  if (!b || b.contains(e.relatedTarget)) return;
  b.style.setProperty("--pay-en", 6 / b.offsetWidth); b.style.setProperty("--pay-boy", 6 / b.offsetHeight);
});

// ---- Kapanan paneller ----
// Başlığa tıklayınca panelin içi gizlenir; "sayfa:panel" olarak programın ayarında saklanır (Python: katla, durum()["katli"]).
// Panelin adı data-ad, yoksa başlığının yazısıdır. Kapanmayanlar: Tema, Işıklar, özet kutuları ve hep-acik sınıflı (uyarı) paneller.
const katli = new Set();
const baslikYazi = h => [...(h.querySelector(".bas-yazi") || h).childNodes].find(n => n.nodeType === Node.TEXT_NODE)?.textContent.trim() || "";
function katBagla(h) {
  const k = h.parentElement, ad = k.dataset.ad || baslikYazi(h), anahtar = document.getElementById("sayfa").dataset.sayfa + ":" + ad;
  if (!ad || k.closest(".tema-sayfa, .isiklar, .ozet, .hep-acik")) return;
  const b = el("button", "kat");
  const yaz = () => { const kapali = katli.has(anahtar); k.classList.toggle("katli", kapali); b.setAttribute("aria-expanded", !kapali); };
  b.type = "button";
  b.setAttribute("aria-label", "Paneli aç ya da kapat: " + ad);
  h.prepend(b);
  h.addEventListener("click", e => {
    if (e.target.closest("button:not(.kat), a, input, select, label") || !b.getClientRects().length) return;      // oku olmayan panelde kapanacak bir şey yok
    if (!katli.delete(anahtar)) katli.add(anahtar);
    yaz();
    py("katla", anahtar, katli.has(anahtar)).catch(() => {});
  });
  yaz();
}

// Sayfaya sonradan eklenen açıklama ve panelleri hazırlar; sayfayı baştan çizen program kendisi de çağırabilir.
function ortakHazirla() {
  if (soruAcik && !soruAcik.isConnected) soruKapat();
  document.querySelectorAll(".not:not([data-bagli])").forEach(soruBagla);
  document.querySelectorAll("#sayfa .kart > h2:not(:has(> .kat))").forEach(katBagla);
}
new MutationObserver(ortakHazirla).observe(document.body, { childList: true, subtree: true });

// ---- Arama: menüdeki "Ara" düğmesi ve Ctrl+K ----
// sayfalar(): [[kimlik, ad]]; paneller(): [[sayfa, panel, eş anlamlılar]] (panel "": sayfanın kendisi); git(sayfa) sayfayı açar.
const sade = s => s.toLocaleLowerCase("tr").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replaceAll("ı", "i");
function aramaKur(sayfalar, paneller, git) {
  const ac = () => {
    if (document.querySelector("dialog[open]")) return;
    const adlar = new Map(sayfalar()), liste = paneller().filter(([s]) => adlar.has(s));
    const kelime = s => liste.find(p => p[0] === s && !p[1])?.[2] || "";
    const yerler = [...[...adlar].map(([s, ad]) => [s, "", ad, "", kelime(s)]), ...liste.filter(p => p[1]).map(([s, ad, es]) => [s, ad, ad, adlar.get(s), es])]
      .map(y => [...y, sade(y[2]), sade(y.slice(2).join(" "))]);
    const d = el("dialog", "pencere arama"), g = el("input"), sonuc = el("div", "arama-liste");
    let bulunan = [], sira = 0;
    const sec = i => {
      sira = i;
      [...sonuc.children].forEach((o, j) => { o.classList.toggle("secili", i === j); o.setAttribute("aria-selected", i === j); });
      sonuc.children[i]?.scrollIntoView({ block: "nearest" });
      g.setAttribute("aria-activedescendant", bulunan.length ? "arama-" + i : "");
    };
    const git_ = ([s, panel]) => { d.close(); panelAc(s, panel, git); };
    const suz = () => {
      const a = sade(g.value.trim()), sozler = a.split(/\s+/);
      const puan = y => y[5].startsWith(a) ? 0 : y[5].includes(a) ? 1 : 2;
      bulunan = a ? yerler.filter(y => sozler.every(s => y[6].includes(s))).sort((x, y) => puan(x) - puan(y)).slice(0, 10) : yerler.filter(y => !y[1]);
      sonuc.replaceChildren(...bulunan.map((y, i) => {
        const o = el("div", "arama-oge");
        o.id = "arama-" + i;
        o.setAttribute("role", "option");
        o.append(el("span", null, y[2]), el("span", "yer", y[3]));
        o.addEventListener("click", () => git_(y));
        return o;
      }));
      if (!bulunan.length) sonuc.append(el("p", "aciklama", "Bu adda sayfa ya da ayar yok."));
      sec(0);
    };
    g.type = "search"; g.placeholder = "Sayfa ya da ayar ara…"; g.autocomplete = "off";
    for (const [k, v] of [["role", "combobox"], ["aria-label", "Sayfa ya da ayar ara"], ["aria-expanded", "true"], ["aria-controls", "arama-liste"]]) g.setAttribute(k, v);
    sonuc.id = "arama-liste"; sonuc.setAttribute("role", "listbox");
    g.addEventListener("input", suz);
    g.addEventListener("keydown", e => {
      if (e.key === "Enter" && bulunan[sira]) { e.preventDefault(); git_(bulunan[sira]); }
      else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && bulunan.length) { e.preventDefault(); sec((sira + (e.key === "ArrowDown" ? 1 : -1) + bulunan.length) % bulunan.length); }
    });
    d.addEventListener("click", e => { if (e.target === d) d.close(); });      // dışına tıklayınca
    d.addEventListener("close", () => d.remove());
    d.append(g, sonuc);
    document.body.append(d);
    suz();
    d.showModal();
  };
  const b = el("button"), ikon = el("span", "ikon");
  ikon.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13M15.5 15.5 20 20"/></svg>';
  b.id = "menu-ara"; b.type = "button"; b.title = "Sayfa ya da ayar ara (Ctrl+K)";
  b.setAttribute("aria-label", b.title);
  b.append(ikon, el("span", "ad", "Ara"), el("kbd", "ad", "Ctrl K"));
  b.addEventListener("click", ac);
  document.getElementById("menu-liste").before(b);
  addEventListener("keydown", e => { if (e.ctrlKey && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "k") { e.preventDefault(); ac(); } });
}
// Sayfayı açar, paneli bulur (içi Python'dan sonra gelebilir: 2 sn beklenir), kapalıysa açar ve kısaca vurgular.
async function panelAc(sayfa, panel, git) {
  const kok = document.getElementById("sayfa");
  if (kok.dataset.sayfa !== sayfa || !panel) await git(sayfa);      // açık sayfa yeniden çizilmez: Tema'daki taslak durur
  for (let i = 0; panel && i < 40 && kok.dataset.sayfa === sayfa; i++) {
    const k = [...kok.querySelectorAll(".kart > h2, .kart .baslik-alt")].find(h => baslikYazi(h) === panel)?.closest(".kart");
    if (k) {
      k.dispatchEvent(new Event("ac", { bubbles: true }));      // gizli sekmedeyse sayfası onu açar
      if (k.classList.contains("katli")) k.querySelector(":scope > h2 > .kat").click();
      k.scrollIntoView({ block: "start" });
      k.classList.add("vurgula");
      setTimeout(() => k.classList.remove("vurgula"), 1600);
      return;
    }
    await new Promise(r => setTimeout(r, 50));
  }
}
