"""Kullanım kılavuzunu (app/kilavuz.pdf) üretir: örnek veriyle açılan arayüzün her panelini fotoğraflayıp açıklamasıyla yazar.

    python tools/kilavuz.py        (Microsoft Edge gerekir; gerçek veriye dokunmaz)

Kılavuz her sürümde yenilenmez, yalnızca istenince. Açıklaması yazılmamış panel varsa durur: yeni panel METIN'e eklenmeli.
"""

import base64
import html
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
from datetime import date
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arayuz_dene as dene  # noqa: E402

from app import VERSION  # noqa: E402
from app.data.db import Database  # noqa: E402
from app.data.money import month_label  # noqa: E402
from app.kopru import Kopru  # noqa: E402
from app.paths import db_path  # noqa: E402

EDGE = next((p for k in (r"C:\Program Files (x86)", r"C:\Program Files")
             if (p := Path(k) / "Microsoft/Edge/Application/msedge.exe").exists()), None)
EN = 1240        # sayfa görüntüsünün genişliği (px)

# sayfa: (başlık, sayfanın ne işe yaradığı, {panel: açıklama}); panel adı arayüzdeki data-ad değeridir.
METIN = {
    "buay": ("Bu Ay", "Açılış ekranı: seçili ayın parası, harcaması, borcu. Ay, üstteki oklarla değişir; 'Bugün' içinde bulunulan aya döner.", {
        "ozet": "<b>Nakitim</b>: bankanın bildirdiği bakiye, ondan sonraki hareketler ve elle yazdığın hesaplar. <b>Toplam borcum</b>: kart, "
            "kredi ve açık hesap borcu eksi kişilerin sana olan borcu ve payları. Harcama ve ödeme yalnızca senin payındır: <b>Kalan = "
            "Gelir − Harcama − Ödeme</b>. Kişiler adına ödediğin ve kişilere verdiğin para altında ayrıca yazar. Kart borcu ödemesi "
            "harcama sayılmaz, çünkü o harcama zaten sayılmıştır.",
        "Başlayalım": "İlk kurulumun üç adımı: Gmail, ad ve gelir, mailleri çekme. Bitince ya da gizleyince kaybolur.",
        "Dikkat": "Bütçe aşımı, zamlanan abonelik, eksik gelen iade, alışılmadık ya da iki kez gelmiş olabilecek kayıt. Uyarı yoksa panel "
            "görünmez.",
        "Takvim: gün gün harcama": "Her kutu bir gündür; köşesindeki sayı o gün senin payına düşen harcama ve ödemedir. Kayda tıklarsan yalnızca o kayıt, kutunun"
            " boş yerine tıklarsan günün bütün kayıtları açılır. Açılan pencerede kayıt bir <b>kişiye atanır</b>, <b>kişilere bölünür</b>,"
            " <b>düzenlenir</b> ya da silinir; aynı güne elle işlem eklenir. Soluk kayıtlar (kart ödemesi, gelen para, kişilerle havale) "
            "toplama girmez.",
        "Harcamalar nereye gitti?": "Ayın harcama ve ödemeleri etiketlere göre pasta olarak. En büyük beş etiket ayrı dilimdir, gerisi 'Diğer'de toplanır.",
        "Kişiler bu ay": "İlk satır <b>Ben</b>: ayın harcama ve ödemelerinden kişilere yazılmayan kısım ve toplam borcun. Diğer satırlarda kişinin bu "
            "ay oluşan borcu ve toplam borcu. <b>Sağlama</b> düğmesi toplamın hangi kalemlerden oluştuğunu açar. 'Para verdim' ve 'Geri "
            "aldım' elden para içindir; havaleler mailden gelir.",
        "Kart ekstreleri (ödenecek)": "Her kartın son ekstresi, ona yapılan ödemeler ve kalan. Ödeme banka mailinden ya da '+ Borç ödedim' ile girer.",
        "Bu ay düşen taksit ve krediler": "Seçili ayda vadesi gelen taksit ve kredi taksitleri."}),
    "kayitlar": ("Kayıtlar", "Bütün işlemler.", {
        "liste": "Arama, etiket, kişi, tür ve ay süzgeci. Seçilen kayıtlara toplu etiket verilir, kişiye atanır, silinir ya da paylaşılır. "
            "'Kişiye verdim yap' bir havaleyi ya da nakit çekimi kişinin borcuna çevirir."}),
    "kontrol": ("Kayıtlar: Kontrol et", "Okunamayan mailler, şüpheli kayıtlar ve iadeler.", {
        "İncelenecek mailler": "Uygulamanın okuyamadığı banka mailleri: işleme çevir ya da yoksay.",
        "Kontrol edilecek kayıtlar": "Aynı gün aynı tutarda iki kayıt ya da alışılmışın çok üstünde bir tutar. 'Sorun yok' dersen bir daha sorulmaz.",
        "İade ve iptal": "Beklediğin iade yazılır; aynı işletmeden iade gelince eşleşir, eksik gelirse uyarır."}),
    "etiketler": ("Kayıtlar: Etiketler ve kurallar", "Harcama türleri ve otomatik kurallar.", {
        "Etiketler": "Etiketin adı, rengi, türü ve bu ayki tutarı.",
        "Otomatik etiket kuralları": "Açıklamada kelime geçerse etiket kendiliğinden verilir (ör. MIGROS → Market). Kural eski etiketsiz kayıtlara da "
            "uygulanabilir. Üç harfe kadar olan kelimeler tek başına geçmelidir.",
        "Otomatik kategori öğrenme": "Aynı işletmeyi iki kez aynı etiketle işaretlersen kural kendiliğinden eklenir."}),
    "kisiler": ("Kişiler", "Kimin sana ne kadar borcu var, neden.", {
        "liste": "Harcama (kartından harcadığı ve payları), verdiğin para, ödediği, gelecek ay ve sonrası, toplam borç. En altta <b>Ben</b> "
            "satırı. <b>Sağlama</b>: toplam borcun nakit, kredi ve kart kalemlerini tek tek açar ve toplar. Adı tam uyan kişiye yapılan "
            "havale kendiliğinden onun hesabına yazılır. 'Ortak harcama' tutarı eşit böler, 'Borcu kapat' kalan borcu tek hareketle "
            "sıfırlar, 'Paylaş' kişiye gönderilecek .fstudio dosyası hazırlar.",
        "hareketler": "Seçili kişinin kalemleri: seçili ay, gelecek ay ya da tümü. Elle girilen para hareketi buradan silinir."}),
    "borclar": ("Borçlar", "Bütün taksitli alışveriş ve krediler tek yerde.", {
        "ozet": "Toplam borcun ve parçaları: kartlar, açık hesap, kalan taksit ve kredi, bugünden sonraki ödemeler.",
        "liste": "Süren ve biten borçlar: toplam, aylık, ödenen, kalan, bitiş. Ekstrelerdeki taksitler kendiliğinden eklenir. Çift tıklayınca "
            "düzenlenir.",
        "Önümüzdeki 12 ay": "Her ayın taksit ve kredi yükü, kişi sütunlarında kime ne düştüğü. Aya tıklayınca aşağıda kalemleri açılır.",
        "Hesaplayıcı (bilinmeyen tarih / tutar)": "Aylıktan toplamı, toplamdan aylığı, son ya da sonraki taksitten ilk taksit tarihini bulur.",
        "ay odemeleri": "Seçilen ayda ödenecekler. 'Kişilere böl' aylık tutarı kişilere paylaştırır; kalan senindir.",
        "Taksitlerde tarih ve tutarlar": "Her taksitin işlem, taksit, hesap kesim ve son ödeme günü ayrı ayrı.",
        "Borcun azalışı": "Ay sonlarında kalan taksit ve kredi ödemesi."}),
    "kartlar": ("Borçlar: Kredi kartları", "Kartların borcu, limiti ve işlemleri. Kartlar ekstre geldikçe kendiliğinden eklenir.", {
        "liste": "",
        "Kartlarım": "<b>+ Kart</b> elle kart ekler; <b>Kartı çıkar</b> listeden kaldırır, işlemleri silmez. <b>+ Borç ödedim</b> kart ödemesini "
            "elle yazar: harcama sayılmaz, borç düşer. Aynı ödemenin banka maili gelirse ikinci kez yazılmaz. <b>Güncel borç</b>, bankanın"
            " son limit bilgisinden sonraki harcama ve ödemelerle hesaplanır. Aynı limiti paylaşan kartlar ekstrelerinden tanınır, limit "
            "bir kez sayılır; kart formundan değiştirilebilir.",
        "islemler": "Seçili kartın kayıtları. Satır seçip (Ctrl ya da Shift ile birkaç tane) kişiye ata, kişilere böl ya da kendine al.",
        "Bu karttaki taksitler": "Karttaki taksit planları ve kimin olduğu. Plan bir kişiye atanırsa sonraki taksitler de onun borcuna yazılır.",
        "Kart ekstreleri geçmişi": "Gelen bütün ekstreler."}),
    "krediler": ("Borçlar: Krediler ve açık hesap", "Banka kredileri ve açık (ek) hesap.", {
        "liste": "Her kredinin aylık tutarı, ödenen ve kalan taksitleri. 'Kişilere böl' ile taksit paylaştırılır.",
        "Ödeme planı": "Seçili kredinin bütün taksitleri; ödenen ve bekleyen.",
        "Borç kapatma": "Krediye ara ödeme yapılırsa kaç ay erken biteceği ve yaklaşık faiz kazancı. Kesin tutarı banka söyler. Altında her kredinin "
            "kalan anaparası; çekilen tutar yazılmadıysa 'bilinmiyor' yazar.",
        "Açık avans hesabı": "Bakiye maili geliyorsa borç kendiliğinden okunur ve 'otomatik' yazar; yalnızca limit ve faiz oranını gir. Maili gelmeyen "
            "hesapta '+ Kullandım' ve '+ Ödedim' kullanılır."}),
    "plan": ("Plan", "Önümüzdeki ayların tahmini.", {
        "Nakit akışı tahmini": "Eldeki para ve kart borcundan başlar; her ay maaş, kişilerden gelecek paylar, taksit, kredi, abonelik ve ortalama harcama "
            "hesaba katılır. Aylık gelirini 'Maaş ve maaş günü' ile yaz.",
        "Senaryo: bunu alırsam?": "Bir alışverişin sonraki 6 aya etkisini gösterir. Hiçbir şey kaydedilmez.",
        "Beklenen gelirler": "Maaş dışında bir kez gelecek para (ikramiye, satış). Tahmine ve takvime girer."}),
    "takvim": ("Plan: Takvim", "Paranın girdiği ve çıktığı günler. Kartla harcanan para, kartın son ödeme gününde çıkar.", {
        "Finansal takvim": "Ayın para hareketleri. Yeşil giriş, kırmızı çıkış, soluk olanlar karta yazılan ama parası o gün çıkmayan kalemlerdir. "
            "Ekstrenin ödenen kısmı düşülür, son ödeme gününde yalnızca kalan görünür. Güne tıklayınca ayrıntı açılır.",
        "Takvimdeki hareketlerin listesi": "Takvimdeki kayıtların tablo hali.",
        "Nakit nereye gitti?": "Hesabından ve cebinden çıkan para: kart ödemesi, havale, nakit çekim, kişilere verilen, fatura, kredi taksidi. Kredi kartıyla"
            " yapılan harcama burada değil, kart ödemesi olarak görünür."}),
    "butce": ("Plan: Bütçe ve abonelikler", "Aylık sınırlar ve düzenli ödemeler.", {
        "Kategori bütçeleri": "Etikete aylık sınır konur. %80'ine gelince ve aşılınca Bu Ay ekranında uyarı çıkar.",
        "Abonelikler ve düzenli ödemeler": "Tutarı son ödemeden güncellenir; zam ve görünmeyen ödeme yazılır. Her ay gelen ödemeler abonelik olarak önerilir."}),
    "varliklar": ("Varlıklar", "Neyin var, neyin borç, neye biriktiriyorsun.", {
        "Net servet": "Banka, nakit, döviz, altın ve alacaklar eksi kart, kredi, açık hesap ve diğer borçlar.",
        "Hesaplar": "Banka hesabın, kartlar ve açık hesap kendiliğinden gelir. Maili gelmeyen hesap ve cüzdandaki nakit elle eklenir.",
        "Döviz ve altın": "Miktar elle girilir. Kurlar her açılışta internetten gelir; Sistem'den kapatılırsa elle girilir.",
        "Hedef birikim": "Hedef tutar ve vade yazılır; ayda ne kadar ayırman gerektiği ve maaşın yetip yetmediği hesaplanır."}),
    "analiz": ("Analiz", "Ayın yorumu ve karşılaştırmalar; yalnızca senin payın sayılır.", {
        "Bu ay ne oldu?": "Ayın öne çıkan değişiklikleri, cümle olarak.",
        "Finansal sağlık puanı": "Birikim, borç yükü, bütçe gibi ölçütlerden 100 üzerinden puan ve nedeni.",
        "Maaş yeterliliği": "Maaşın taksit, kredi, fatura ve ortalama harcamayı karşılayıp karşılamadığı.",
        "Harcama karşılaştırması": "Etiket etiket bu ay ile önceki ayların farkı."}),
    "kesinti": ("Analiz: Rapor", "Dışa aktarma; vergi, faiz ve komisyon.", {
        "Rapor": "Analizi Excel, CSV ya da yazdırılabilir sayfa olarak verir.",
        "Excel": "Seçili ayı Excel'e aktarır; istersen her ay başında önceki ay kendiliğinden aktarılır.",
        "Vergi ve kesintiler": "Brüt ve net maaş farkı ile kayıtlarda geçen vergi, faiz ve komisyonlar."}),
    "tema": ("Tema", "Uygulamanın görünümü. Temalar RGB Studio ile aynı biçimdedir; kodları iki programda da açılır.", {
        "Temalar": "Hazır temalar ve kendi temaların. Tıklanan hemen uygulanır. Yeni tema, kopyala, içe ve dışa aktar buradadır. Wallpaper Engine"
            " klasörü Steam'den bulunur ya da elle seçilir.",
        "Seçili tema": "Renkler (görünürlükleriyle), yazı tipi, köşeler, düğme animasyonları, kaydırıcı biçimleri, arka plan (düz, aurora, spektrum, "
            "Wallpaper Engine). Değişiklik ekranda hemen görünür; <b>Kaydet</b> kalıcı yapar, <b>Vazgeç</b> geri alır. Hazır tema "
            "değişmez, kaydedince kopyası oluşur."}),
    "ayarlar": ("Sistem", "Bağlantı, yedek ve güncelleme.", {
        "Gmail bağlantısı (sadece okur, hiçbir maili değiştirmez)": "Gmail adresi ve 16 haneli uygulama şifresi. Şifre Windows Kimlik Bilgisi Yöneticisi'nde durur. 'Baştan çek' son günlerin "
            "maillerini yeniden okur; kayıtlar çift olmaz.",
        "Genel": "Adın (kendi hesapların arasındaki havaleyi tanımak için de kullanılır) ve aylık gelirin. Maaş o ay bankadan kayıt olarak "
            "geldiyse gelir iki kez sayılmaz. 'Görünüm: açıklamalar' anlatım yazılarını yazı, soru işareti ya da gizli yapar.",
        "Kullanım kılavuzu": "Bu belgeyi bilgisayarına kaydeder.",
        "Kısayol": "Programın kısayolunu masaüstüne koyar; varsa üstüne yazar.",
        "Güncelleme ve yedek": "Yeni sürüm açılışta sorulur. Güncellemeden ve geri yüklemeden önce yedek alınır; "
            "ikinci bir klasör seçersen her yedek oraya da kopyalanır. 'Programı kaldır' verilerini sormadan "
            "silmez."}),
}
EK = [("Kayda ya da güne tıklayınca", "buay", "document.querySelectorAll('.takvim .gun:not(.disi)')[%d].click()" % (date.today().day - 1),
       "Takvim penceresi: kişi kutusundan seçim hemen kaydedilir."),
      ("Sağlama penceresi", "kisiler", "await dokumAc(1)", "Kişinin toplam borcu, kalem kalem."),
      ("Kart borcu ödemesi", "kartlar", "await formAc('kart_odeme', null, { kart: '1234' })", "Tutar, ekstreden kalanla dolu gelir.")]
GENEL = [
    ("Maillerden kendiliğinden gelenler", "Uygulama açılınca (ya da 'Mailleri çek' ile) Garanti BBVA mailleri okunur: kart harcaması bildirimi, kart ekstresi, "
     "para transferi, günlük hesap hareketleri ve gün sonu bakiyesi. Kart ödemesi harcama sayılmaz, doğrudan kartın borcundan düşer. Gmail'de hiçbir şey değiştirilmez."),
    ("Elle gerekenler", "Kişileri eklemek, bir harcamanın kime ait olduğunu seçmek, elden verilen para, açık hesabın limiti ve maili gelmeyen hesaplar."),
    ("Sol menü", "☰ menüyü yalnızca simgelere daraltır; seçim hatırlanır."),
    ("Panelleri uzatma", "Her panelin alt kenarındaki tutamaç aşağı ya da yukarı sürüklenir. Yan yana duran paneller birlikte uzar. Tutamaca çift tıklamak ilk boyuna döndürür."),
    ("Panelleri kapatma", "Panelin başlığına tıklayınca içi gizlenir, yeniden tıklayınca açılır; seçim hatırlanır. Dikkat ve Başlayalım panelleri kapanmaz."),
    ("Arama", "Menüdeki 'Ara' ya da Ctrl+K: sayfa ya da ayar adı yazılır, seçilince oraya gidilir."),
    ("Silmeyi geri alma", "Silmeden sonra sağ altta 8 saniye 'Geri al' durur. Bu sırada başka bir şey kaydedilirse kalkar."),
    ("Tablolar", "Başlığa tıklamak sıralar. Başlığın sağ kenarı sürüklenince sütun daralır ya da genişler; son sütun kalan yeri doldurur. Kenara çift tıklamak ilk haline döndürür."),
]
BETIK = """<script>addEventListener("load", async () => {
  const p = new URLSearchParams(location.search), bekle = ms => new Promise(r => setTimeout(r, ms));
  if (!p.has("kilavuz")) return;
  for (let i = 0; i < 100 && !document.querySelector("#sayfa h1"); i++) await bekle(50);
  await git(p.get("kilavuz")); await bekle(1200);
  const st = document.createElement("style");      // pencere boyundan bağımsız, iki çekimde de aynı yerleşim
  st.textContent = `html, body { width: ${p.get("en")}px !important; height: ${p.get("boy")}px !important; overflow: hidden !important; }
    dialog { position: fixed !important; inset: 30px auto auto 30px !important; margin: 0 !important; max-height: 820px !important; }`;
  document.head.append(st); await bekle(600);
  document.querySelectorAll(".uzat, #bildirimler").forEach(x => x.remove());
  $("durum").replaceChildren();
  if (p.has("is")) { await eval("(async () => {" + p.get("is") + "})()"); await bekle(300); }
  const kutu = e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map(Math.round); };
  const ust = k => {                     // panelin hemen üstündeki düğme satırı da görüntüye girsin
    const o = k.previousElementSibling, r = kutu(k);
    if (o && !o.matches("h1, .sekmeler, .kart, .ozet, .yan")) { const y = kutu(o)[1]; r[3] += r[1] - y; r[1] = y; }
    return r;
  };
  const d = document.querySelector("dialog"), liste = [];
  if (d) liste.push(["pencere", ...kutu(d)]);
  else {
    const oz = document.querySelector(".ozet");
    if (oz) liste.push(["ozet", ...kutu(oz)]);
    for (const k of document.querySelectorAll("#sayfa .kart")) if (!k.closest(".ozet")) liste.push([k.dataset.ad || k.querySelector("h2").textContent, ...ust(k)]);
  }
  const o = document.createElement("pre"); o.id = "olcu";
  o.textContent = JSON.stringify({ boy: $("sayfa").scrollHeight + 70, liste }); o.hidden = true; document.body.append(o);
}); </script></body>"""


class Istek(dene.Istek):
    def do_GET(self):
        if not self.path.startswith("/index.html"):
            return super().do_GET()
        govde = (dene.KOK / "app/arayuz/index.html").read_text(encoding="utf-8").replace("</body>", BETIK).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(govde)

    def log_message(self, *a):
        pass


def edge(gecici, *arg):
    # --inprivate --enable-automation: yoksa Edge kullanıcının parolalarını ve geçmişini yeni profile kopyalar
    return subprocess.run([str(EDGE), "--headless=new", "--inprivate", "--enable-automation", "--disable-extensions",
                           "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                           f"--user-data-dir={gecici / 'edge'}", "--virtual-time-budget=9000", *arg],
                          capture_output=True, timeout=120, env={**os.environ, "TEMP": str(gecici), "TMP": str(gecici)})


def foto(gecici, adres, ad, sayfa, is_=""):
    from urllib.parse import quote
    boy = 900
    adres = f"{adres}?dev&kilavuz={sayfa}&en={EN}" + (f"&is={quote(is_)}" if is_ else "")
    for _ in range(1 if is_ else 2):        # ilk ölçüde sayfanın boyu öğrenilir, ikincide paneller o boyda ölçülür
        url = f"{adres}&boy={boy}"
        dom = edge(gecici, f"--window-size={EN + 60},{boy + 200}", "--dump-dom", url).stdout.decode("utf-8", "replace")
        olcu = json.loads(html.unescape(re.search(r'<pre id="olcu"[^>]*>(.*?)</pre>', dom, re.S)[1]))
        boy = 900 if is_ else max(700, olcu["boy"])
    png = gecici / f"{ad}.png"
    edge(gecici, f"--window-size={EN + 60},{boy + 200}", f"--screenshot={png}", f"{adres}&boy={boy}")
    veri = png.read_bytes()
    en, yuk = struct.unpack(">II", veri[16:24])     # PNG başlığındaki gerçek boyut
    return base64.b64encode(veri).decode(), (en, yuk), olcu["liste"]


def kes(img, boy, kutu, en_mm=178):
    """Sayfa görüntüsünden bir panel: (x, y, genişlik, yükseklik)."""
    x, y, w, h = kutu
    oran = min(en_mm / w, .165, 215 / h) if w < EN * .7 else min(en_mm / w, 200 / h)
    return (f'<div class="foto" style="width:{w * oran:.1f}mm;height:{h * oran:.1f}mm"><img class="i-{img}" '
            f'style="width:{boy[0] * oran:.1f}mm;height:{boy[1] * oran:.1f}mm;left:{-x * oran:.1f}mm;top:{-y * oran:.1f}mm"></div>')


def main(gecici):
    if EDGE is None:
        raise SystemExit("Microsoft Edge bulunamadı.")
    db = Database(db_path())
    dene.ornek_veri(db)
    k = Istek.api = Kopru(db)
    k.tema_uygula("Aydınlık")
    sunucu = ThreadingHTTPServer(("127.0.0.1", 0), partial(Istek, directory=str(dene.KOK / "app" / "arayuz")))
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    adres = f"http://127.0.0.1:{sunucu.server_address[1]}/index.html"
    resimler, govde, eksik = {}, [], []
    for no, (sayfa, (baslik, ne, paneller)) in enumerate(METIN.items(), 1):
        resimler[sayfa], boy, liste = foto(gecici, adres, sayfa, sayfa)
        govde.append(f'<section class="sayfa"><h1 id="{sayfa}">{no}. {baslik}</h1><p class="ne">{ne}</p>')
        for ad, *kutu in liste:
            metin = paneller.get(ad)
            if metin is None:
                eksik.append(f"{sayfa}: {ad}")
                continue
            etiket = {"ozet": "Özet kutuları", "liste": "Ana liste", "ay odemeleri": "Seçili ayın ödemeleri", "islemler": "Kart işlemleri",
                      "hareketler": "Kişinin hareketleri"}.get(ad, ad)
            dar = " dar" if kutu[2] < EN * .7 else ""
            govde.append(f'<div class="panel{dar}"><h2>{etiket}</h2><div>{kes(sayfa, boy, kutu)}<p>{metin}</p></div></div>')
        for i, (ad, hangi, is_, metin) in enumerate(EK):
            if hangi == sayfa:
                resimler[f"ek{i}"], boy, [(_a, *kutu)] = foto(gecici, adres, f"ek{i}", sayfa, is_)
                govde.append(f'<div class="panel dar"><h2>{ad}</h2><div>{kes(f"ek{i}", boy, kutu, 120)}<p>{metin}</p></div></div>')
        govde.append("</section>")
        print(baslik, len(liste), "panel")
    if eksik:
        raise SystemExit("METIN'de açıklaması olmayan paneller:\n" + "\n".join(eksik))
    icindekiler = "".join(f'<li><a href="#{s}">{m[0]}</a><span>{m[1]}</span></li>' for s, m in METIN.items())
    genel = "".join(f"<h2>{a}</h2><p>{m}</p>" for a, m in GENEL)
    bugun = date.today()
    sayfa_html = f"""<!doctype html><html lang="tr"><meta charset="utf-8"><title>Finans Studio Kılavuzu</title><style>
@page {{ size: A4; margin: 16mm; }}
body {{ font: 10.5pt/1.5 "Segoe UI", sans-serif; color: #1b1f2e; margin: 0; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
.kapak h1 {{ font-size: 30pt; margin: 30mm 0 2mm; line-height: 1.15; }} .kapak p {{ color: #555d73; margin: 0 0 8mm; }}
ol {{ padding-left: 7mm; }} li {{ margin: 1.5mm 0; }} li a {{ color: #4a2fd0; font-weight: 600; text-decoration: none; margin-right: 3mm; }} li span {{ color: #555d73; }}
.sayfa, .genel {{ break-before: page; }}
h1 {{ font-size: 19pt; margin: 0 0 2mm; }} h2 {{ font-size: 12pt; margin: 6mm 0 2mm; break-after: avoid; }} p {{ margin: 2mm 0; }}
.ne {{ color: #555d73; font-size: 11.5pt; }}
.panel {{ break-inside: avoid; }} .dar > div {{ display: flex; gap: 5mm; }} .dar .foto {{ flex: none; }} .dar p {{ margin: 0; }}
.foto {{ position: relative; overflow: hidden; border: 1px solid #c9cfdc; border-radius: 2mm; }}
.foto img {{ position: absolute; max-width: none; }}
{"".join(f".i-{a} {{ content: url(data:image/png;base64,{v}); }}" for a, v in resimler.items())}
</style><section class="kapak"><h1>Finans Studio<br>Kullanım Kılavuzu</h1><p>Sürüm {VERSION} · {month_label(bugun.year, bugun.month)}.
Görüntülerdeki bütün isim, kart ve tutarlar örnektir.</p><h2>Sayfalar</h2><ol>{icindekiler}</ol></section>
<section class="genel"><h1>Temel bilgiler</h1>{genel}</section>{"".join(govde)}</html>"""
    kaynak = gecici / "kilavuz.html"
    kaynak.write_text(sayfa_html, encoding="utf-8")
    hedef = dene.KOK / "app" / "kilavuz.pdf"
    edge(gecici, "--no-pdf-header-footer", f"--print-to-pdf={hedef}", kaynak.as_uri())
    print(hedef, hedef.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="finans_kilavuz_", ignore_cleanup_errors=True) as k:
        main(Path(k))
