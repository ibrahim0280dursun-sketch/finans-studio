# Finans Studio — Tasarım Dokümanı

*Tarih: 2026-12-07 · Durum: Taslak, onay bekliyor*
*Not: "Finans Studio" geçici bir isim (RGB Studio ile uyumlu olsun diye). İstediğin zaman değiştirilir.*

---

## 1. Amaç ve neden

İbrahim parasını takip etmekte zorlanıyor. Daha önce yaptığı Excel'ler (MONEY.xlsx ve taksit takip dosyası) çok fazla elle giriş ve ayar istediği için sürdürülemedi. Bu uygulamanın amacı, banka harcama ve ödeme bilgisini **kendiliğinden** toplamak ve tek bakışta şu soruları cevaplamak:

1. **Bu ay durumum ne?** Ne harcadım, ne ödedim, ne kaldı?
2. **İleriye dönük ne borcum var?** Hangi ay hangi taksit ve kredi ödemesi düşüyor, ne zaman bitiyor?
3. **Kim bana ne kadar borçlu?** Ortak kullanılan kartlardan kim ne harcadı?

Uygulama Excel mantığıyla çalışıyor (satırlar, toplamlar, otomatik hesaplar). Ama elle uğraştırmayan, RGB Studio gibi temalı bir masaüstü programı olarak sunuluyor.

## 2. Hedefler

- Garanti BBVA'dan Gmail'e gelen harcama ve ödeme maillerini **uygulamanın kendisinin** okuması. Arada yapay zekâ ajanı yok.
- Ana ekranda aylık özet ve etiket bazlı dağılım.
- Taksit ve kredilerin ileriye dönük takvimi.
- Kişi bazında borç takibi. Kişi listesi tamamen kullanıcıya ait (ekle, sil, yeniden adlandır).
- Harcama ve ödemelere etiket verebilmek ve etiket bazında toplamları görmek.
- Aydınlık, karanlık ve özel temalar.
- Herkesin kendi bilgisayarında, kendi mailiyle kullanabilmesi.
- GitHub üzerinden sürüm güncellemesi.
- Seçilen kayıtları başka bir kullanıcıyla paylaşabilmek.

## 3. Hedef olmayanlar (v1'de yok)

- Telefon uygulaması ya da web sürümü.
- Bulut senkronizasyonu veya ortak sunucu. Herkesin verisi kendi bilgisayarında kalır.
- Garanti dışındaki bankalar (Yapı Kredi, Papara). Mimari bunlara hazır olur, ama ilk sürümde yalnızca Garanti var.
- Bankaya doğrudan bağlanmak (internet bankacılığı ya da açık bankacılık API'si). Araştırma notu (2026-12-07): Garanti BBVA API Store'a (developers.garantibbva.com.tr) bireysel geliştirici ücretsiz kayıt olabiliyor ve sahte verili test ortamında deneyebiliyor. Ancak gerçek hesap hareketleri için "Elektronik Hesap Özeti" başvurusu gerekiyor. 2023 tarihli bir kaynağa göre bu hizmet aylık ücretliydi (~194 ₺; güncel fiyat teyit edilmeli). Ayrıca vadesiz hesap hareketlerini kapsıyor, kredi kartı harcamalarını değil. Açık bankacılık (BKM GEÇİT) ise TCMB lisanslı kurumlara açık, bireye değil. Sonuç: v1'de mail okuma ana kaynak. API ileride isteğe bağlı bir "hesap hareketleri" eklentisi olarak düşünülebilir.
- Yatırım ve portföy takibi.

## 4. Başarısızlık sayılacaklar (çalışsa bile)

- Excel'deki gibi her ay elle düzeltme ve ayar gerektirmesi.
- Banka maillerini silmesi, taşıması ya da okundu yapması. Uygulama Gmail'de **hiçbir şeyi değiştirmez**, sadece okur. Bu, ayrıca planlanan Gmail ajanıyla da çakışmamak için gerekli.
- Kalabalık ve karmaşık bir arayüz. Hedef sade bir görünüm.
- Şifrelerin düz metin olarak diskte durması.

## 5. Kısıtlar

- **Platform:** Windows masaüstü.
- **Dil:** Python (kullanıcının tercihi, RGB Studio ile aynı).
- **Maliyet:** Sıfır. Ücretli servis kullanılmaz.
- **Gmail erişimi:** IMAP + Google "uygulama şifresi". Google Cloud projesi gerekmez. Gmail hesabında 2 adımlı doğrulamanın açık olması gerekir.
- **Gizlilik:** Finansal veri bilgisayardan dışarı çıkmaz. Tek istisna, kullanıcının bilerek dışa aktardığı paylaşım dosyaları.

## 6. Yaklaşımlar

| Yaklaşım | Artı | Eksi |
|---|---|---|
| **A) Python + PySide6 masaüstü** ✅ | Bilinen dil; RGB Studio ile tema ve güncelleme kodu ortak; tek kurulum dosyası | Arayüz web kadar esnek değil; kurulum ~60-80 MB |
| B) Electron/Tauri (HTML/CSS) | En modern görünüm, hazır otomatik güncelleme | Yeni dil (JS/TS), RGB Studio ile kod paylaşımı yok |
| C) Python sunucusu + tarayıcı arayüzü | En hızlı yapılır | "Uygulama" hissi zayıf, kurulum ve güncelleme zahmetli |

**Seçilen: A.** İbrahim Python ile devam etmeyi seçti. Arkadaşları RGB Studio'yu zaten bu şekilde kuruyor.

## 7. Kullanıcının verdiği kararlar

- Ana ekran: **aylık durum**, ve aynı ekranda **kişilerin aylık borçları** ile hızlı "para verdim" ekleme.
- Ayrı sekmelerde: **ileriye dönük borçlar ve krediler**.
- **Kim ne kadar borçlu** takibi olacak, kişiler düzenlenebilir olacak.
- Mailleri **uygulama kendisi** okuyacak (ajan değil).
- Herkes **kendi bilgisayarında, kendi mailiyle** kullanacak.
- **Sürüm güncelleme** olacak.
- **İçerik paylaşımı** olacak (ödemeleri başkasına gönderebilmek).
- Temalar: aydınlık, karanlık, özel.
- Etiketler serbest seçilecek ve etiket bazında toplam görülecek.

## 8. Ekranlar

> **Güncel düzen için belgenin sonundaki "Ek (2026-12-21): tek tanım ve 8 ekran" bölümüne bak.** Aşağıdakiler panellerin ilk tarifidir; panellerin yeri değişti.

```
┌──────────────────────────────────────────────────────────┐
│ Finans Studio            [◀ Aralık 2026 ▶]   [↻ Mailleri Çek] │
├──────────┬───────────────────────────────────────────────┤
│ Bu Ay    │  Gelir      Harcama     Ödeme      Kalan      │
│ Borçlar  │  45.000 ₺   18.400 ₺    12.000 ₺   14.600 ₺   │
│ Kişiler  │                                               │
│ Kayıtlar │  Etiketlere göre        │ Son hareketler      │
│ Etiketler│  Market   ████ 4.200 ₺  │ 05.12 Migros  850 ₺ │
│ Ayarlar  │  Yakıt    ███  3.100 ₺  │ 04.12 Shell 1.200 ₺ │
│          │  Fatura   ██   2.000 ₺  │ ...                 │
└──────────┴───────────────────────────────────────────────┘
```

1. **Bu Ay (ana ekran):** Ay seçici, dört özet kartı (Gelir, Harcama, Ödeme, Kalan), etiket dağılımı (çubuk ya da halka grafik), bu aya düşen taksitler ve son hareketler. Ayrıca **"Kişiler bu ay" kartı:** Her kişinin bu ayki borcu ve toplam net borcu. Kartın üstünde hızlı ekleme butonları var: **"+ Para verdim"** (ör. Beyto'ya 2.000 ₺ nakit ya da havale → borcu artar) ve **"+ Geri aldım"** (borcu düşer). Kişi, tutar ve not seçilir; tek tıkla kaydedilir.

```
┌ Kişiler bu ay ─────────────── [+ Para verdim] [+ Geri aldım] ┐
│ Beyto   bu ay 3.200 ₺   toplam 5.200 ₺                       │
│ Miraç   bu ay   900 ₺   toplam   900 ₺                       │
│ Sefa    bu ay     0 ₺   toplam 1.500 ₺                       │
└──────────────────────────────────────────────────────────────┘
```
1b. **Analiz (v0.4.0):** Sağlık puanı (tasarruf 40 + borç yükü 30 + nakit akışı 30), maaş yeterliliği (o ayın taksit ve kredisi + geçmiş dolu ayların ortalama fatura ve harcaması), etiket bazında önceki aylarla karşılaştırma, hedef birikim, döviz ve altın, hesaplar, vergi ve kesintiler, kategori öğrenme, Excel / CSV / yazdırılabilir rapor. Giderlerde yalnızca kullanıcının payı sayılır (bütçeler de öyle). Dolar, euro ve gram altın kuru her açılışta finans.truncgil.com'dan çekilir (alış fiyatı; Sistem'den kapatılabilir, o zaman elle girilir). Banka / nakit bakiyeleri elle girilir. Aynı işletme iki kez aynı etiketi alınca kural kendiliğinden eklenir (kapatılabilir). Listeler `settings` tablosunda JSON durur; yeni tablo yok.
1c. **Grafikler (2026-12-21):** Kayıtlardan sekiz dağılım (pasta / halka / yatay çubuk / sütun) ve dört seri (sütun / çizgi / yatay çubuk). Kullanıcı kendi pastasını ya da grafiğini satır satır elle girer, hazır olanı kopyalayıp düzenler. Elle girilen veri yalnızca grafiktir; kayıtlara ve toplamlara karışmaz. `settings` tablosunda JSON durur.
1c. **Plan (v0.4.0):** İleriye dönük her şey tek ekranda.
   - *Nakit akışı tahmini (6 ay):* banka ve nakit − birikmiş kart borcu ile başlar; maaş (maaş günü ayarı), beklenen gelirler, kişilerin payı eklenir; taksit, kredi, abonelik ve geçmiş dolu 3 ayın ortalama harcaması düşülür. Abonelikler ortalamaya ikinci kez girmez. İçinde bulunulan ayın yalnızca kalan günleri sayılır.
   - *Finansal takvim:* maaş, beklenen gelir, kredi, abonelik, kart son ödeme. **İki tarih ayrıdır:** harcama ayı (taksitin düştüğü ay; Bu Ay, bütçe ve tahmin buna bakar) ve para çıkış günü (kartın son ödemesi; takvim buna bakar). Hesap kesim ve son ödeme günü kartın son ekstresinden bulunur. Toplam alışveriş tutarı hiçbir yerde tek seferde gider sayılmaz; bu ay çıkan ile gelecek yükümlülük ayrı sütundur.
   - *Senaryo:* bir alışverişin 6 aya etkisi; kaydetmez. *Borç kapatma:* ara ödeme krediyi kaç ay kısaltır. Aylık maliyet oranı çekilen tutar, taksit ve vadeden bulunur, sorulmaz; sonuç tahminidir.
1d. **Takip (v0.4.0):** Kategori bütçeleri (%80'de uyarı), abonelikler (tutar son ödemeden okunur, %10 ve üstü zam bildirilir, ayda bir kez gelen ödemeler önerilir), beklenen iadeler (gelen iadeyle eşleşir, eksik ya da 14 günü geçen bildirilir), iadesi gelip taksiti süren alışverişler, alışılmadık tutarlar ve mükerrer olabilecek kayıtlar. Şüpheli kayıt kendiliğinden silinmez: aynı gün iki eşit alışveriş gerçek olabilir.
   - Bu ekranların uyarıları Bu Ay'daki "Dikkat" kartında görünür. Bu Ay'a ayrıca gelecek ödemeler, kalan taksit, kredi anaparası, kişilerden alacak ve iki grafik; Analiz'e yorum cümleleri ve net servet; Kişiler'e ortak harcama (eşit bölme, başkası ödediyse borç) ve "Borcu kapat" eklendi.
   - *Ödeme ve nakit uyarıları (24.12.2026):* "Dikkat" kartının başında durur. Son ödeme gününe 5 gün ya da daha az kalan ve günü geçen, ödenmemiş ekstreler yazılır; bakiye biliniyorsa banka ve nakitte ne kadar eksik olduğu da eklenir (para önce günü yakın olana sayılır). Günü 30 günden fazla geçmiş ekstre uyarmaz: yenisi gelmiş olmalıdır, yoksa kapanan kart sonsuza dek uyarırdı. 6 aylık tahminde eksiye düşülen ilk ay bildirilir; bakiye ya da aylık gelir yazılmamışsa tahmin yanıltır, uyarı çıkmaz. Yeni ayar ve sayfa yok. Seçilen yol açılıştaki mevcut kart ve sayfalar; Windows bildirimi (uygulama kapalıyken) daha büyük iş olduğu için ayrı bırakıldı.
   - **Yapay zekâ asistanı yok:** yorumlar programın içindeki kurallarla üretilir; veri dışarı çıkmaz ve ücretli servis kullanılmaz.
   - Uygulama, aboneliğin gerçekten kullanılıp kullanılmadığını bilemez; bunu kullanıcı işaretler.
2. **Borçlar:** Taksitler ve krediler. Her kalem için toplam, kalan, aylık tutar ve bitiş tarihi. Altında önümüzdeki 12 ayın aylık yük tablosu (Excel benzeri). Ayrıca "bilinmeyen tarih ya da tutar" hesaplayıcısı: taksit sayısı ve aylık tutardan toplamı ya da ilk tarihi bulur.
2b. **Kredi kartları** (Borçlar ile Kişiler arasında): Her kartın limiti, kullanılan ve kullanılabilir limiti, son ekstre borcu. Kullanılabilir limit, bankanın son bildirdiği değerden (ekstre PDF'indeki "kullanılabilir limitiniz", bildirim mailindeki limit ya da elle girilen değer) sonraki harcamalar düşülerek hesaplanır; taksitli alışverişin tamamı limitten düşer, iade ve kart ödemesi geri ekler. Böylece uygulama ile banka karşılaştırılabilir. Altta seçili kartın işlemleri ve taksitleri; her biri bir kişiye atanabilir ya da kişilere bölünebilir.
2c. **Krediler:** Her kredinin aylık taksiti, ödenen/kalan taksit sayısı, kalan borcu, ödeme planı ve kime ne kadar düştüğü. Aynı ekranda **açık avans hesabı** (ek hesap/KMH): limit, borç, kalan ve tahmini aylık faiz; "Kullandım / Ödedim" hareketleriyle borç güncellenir.
3. **Kişiler:** Tek kutu. Üstte kişi tablosu (ekle, düzenle, arşivle): her kişi için seçili ayın harcaması (kart + o aya düşen taksit/kredi payı), verdim, ödedi, bu ay net, **gelecek ay**, ileriye dönük ve toplam borç. Altta seçili kişinin ödeme ve harcama dökümü; dönem seçilir (seçili ay / gelecek ay / tümü). Buradan "Paylaş" butonu.

   **Tablolar (tüm ekranlar):** Sütun kenarından çekilerek genişlik, alt kenardaki tutamaçtan çekilerek yükseklik ayarlanır; ikisi de `tablo_duzeni` ayarında saklanır (başlığa sağ tık: genişlikleri sıfırla). Sıralama genişlikleri değiştirmez. Seçili aya düşen taksit/kredi kalemleri Kayıtlar ("Sadece seçili ay") ve Kredi kartları ("Seçili ay") listelerinde de satır olarak görünür.
4. **Kayıtlar:** Tüm hareketlerin tablo görünümü. Filtre, sıralama, arama, toplu etiketleme. Elle kayıt ekleme ve düzenleme de burada.
5. **Etiketler:** Etiket listesi (isim, renk, tür: harcama/ödeme/her ikisi). Otomatik etiket kuralları ("açıklama MIGROS içeriyorsa → Market").
6. **Tema:** tema seçimi ve özel tema düzenleyici. **Sistem** (eski adı Ayarlar): Gmail bağlantısı, aylık gelir, güncelleme kontrolü, yedekleme (açılışta son yedek 7 günden eskiyse kendiliğinden; isteğe bağlı ikinci klasöre kopyayla) ve içe/dışa aktarma.

## 9. Veri modeli (SQLite, bilgisayarda tek dosya)

- **islem (transaction):** id, tarih, açıklama, tutar, tür (harcama / ödeme / iade / gelir), kart (son 4 hane), kaynak (mail / elle / içe aktarma), mail_id (aynı mail iki kez işlenmesin diye), etiket_id, kişi_id (boş olabilir), taksit_plan_id (boş olabilir), not.
- **taksit_plan:** id, açıklama, toplam tutar, taksit sayısı, aylık tutar, ilk taksit tarihi, kart. Taksitler bu plandan ileriye doğru hesaplanır.
- **kredi:** id, banka, açıklama, ana para, aylık taksit, vade sayısı, ilk ödeme tarihi, ödenen taksit sayısı.
- **kart (cards):** son 4 hane, ad, tür, limit, bankanın bildirdiği kullanılabilir limit ve tarihi, kaynağı (ekstre / mail / elle).
- **pay (splits):** hedef (işlem / taksit / kredi), hedef_id, kişi_id, tutar. Bir kaydın tutar bazında kişilere bölünmesi. Taksit ve kredide tutar **aylıktır**. Kalan kısım kullanıcının kendisine aittir. Pay varsa kaydın tek kişiye atanması (kişi_id) kaldırılır; ikisi aynı anda geçerli olmaz. Örnek: 17.500 ₺ kredi taksiti → Beyti 6.000, Mirac 6.000, ben 5.500.
- **avans hesabı:** ad, banka, limit, aylık faiz; **avans hareketi:** tarih, tutar, tür (kullanım / ödeme). Borç = kullanımlar − ödemeler.
- **kişi:** id, ad, renk, aktif mi. Silinen kişinin geçmiş kayıtları kaybolmaz, kişi "arşivlenir".
- **kişi_hareketi:** id, kişi_id, tarih, tutar, tür (para verdim → borç artar / geri aldım → borç düşer), yöntem (nakit / havale / diğer), not. Bir kişinin net borcu = ona atanan kart harcamaları + "para verdim" kayıtları − "geri aldım" kayıtları.
- **etiket:** id, ad, renk, tür.
- **etiket_kuralı:** id, aranan metin, etiket_id, öncelik.
- **ayar:** anahtar/değer (tema, gelir, son mail çekme zamanı vb.).

## 10. Mail okuma

- IMAP ile `imap.gmail.com` adresine bağlanılır, **salt okunur** modda (`readonly=True`). Mailler okundu yapılmaz, taşınmaz, silinmez.
- Yalnızca Garanti BBVA'nın gönderen adreslerinden gelen ve son çekmeden sonraki mailler aranır.
- Her mail tipi için ayrı bir **ayrıştırıcı (parser)** yazılır: kart harcama bildirimi, taksitli harcama, ekstre bildirimi, ödeme/tahsilat bildirimi, kredi taksit bildirimi. Ayrıştırıcılar `parsers/garanti/` altında modüler durur. Başka banka eklemek, yeni bir klasör eklemek kadar kolay olur.
- **Anlık işlem ve günlük bilgilendirme mailleri (2026-12-07):** İbrahim Garanti'de her harcamada ve günlük mail gelecek şekilde tanım yaptı. Anlık harcama maili tek işlem olarak kaydedilir (taksitliyse taksit planı). Aynı harcama ay sonunda ekstrede de geldiği için ekstre satırı; aynı kart, aynı tür, aynı tutar ve ±3 gün içindeki mail kaydıyla eşleşirse yeniden eklenmez (mail kaydı ve kişi/pay ayarları korunur). Taksitler de kart, taksit sayısı, toplam ve alışveriş tarihiyle eşleştirilir. Günlük özet mailleri işlem olarak sayılmaz; içindeki kullanılabilir limit varsa kart limitini günceller, yoksa "İncelenecek" listesine düşer. Kredi taksiti tahsilat maili, kredi Krediler'de tanımlıysa ayrıca gider olarak eklenmez. Gerçek örnekler gelince ayrıştırıcı bunlara göre sıkılaştırılacak.
- Tanınmayan banka maili "İncelenecek" listesine düşer. Kullanıcı elle işleyebilir, böylece hiçbir şey sessizce kaybolmaz.
- `mail_id` ile tekrar kontrolü yapılır, aynı mail iki kez kayıt olmaz. Önce yalnızca kimlik başlıkları okunur; bilinen mailler ekleriyle birlikte yeniden indirilmez. Yanıt vermeyen bağlantı 30 sn'de kesilir.
- Çekme işlemi uygulama açılınca ve "Mailleri Çek" butonuyla yapılır. Arka planda zamanlanmış çekme v1'de yok.
- Uygulama şifresi Windows Kimlik Bilgisi Yöneticisi'nde (`keyring`) saklanır, diske düz yazılmaz.

## 11. Paylaşım

- Kişiler sekmesinden ya da Kayıtlar'da seçim yapılarak **"Paylaş"** denir.
- İki çıktı alınır:
  - **`.fstudio` dosyası:** Seçili kayıtların JSON paketi. Karşı taraf kendi uygulamasında "İçe aktar" der. Kayıtlar "paylaşılan" olarak işaretlenir, tekrar içe aktarılırsa çift kayıt oluşmaz. Kişiye gönderilen dosya onun bu ayın sonuna kadarki borcunun bütün kalemlerini (bölünen harcama, taksit ve kredi payı, para hareketi) taşır; karşı tarafta gönderene borç olarak yazılır.
  - **PDF ya da görsel özet:** Uygulaması olmayan biri için okunabilir döküm (kişi, dönem, kalemler, toplam borç).
- Gönderme işi kullanıcıya ait (WhatsApp vb.). Uygulama kimseye otomatik bir şey göndermez.

## 11b. Excel'e aktarma

- Veri uygulamanın içinde SQLite'ta durur. Excel ana depo yapılmadı, çünkü açık bir Excel dosyası Windows'ta kilitlenir ve uygulamanın yazmasını engeller. Ayrıca tekrar eden kayıtları önlemek Excel'de zordur.
- Analiz > Rapor'da **"Excel'e aktar"** butonu var. Sade sayfalar üretilir: Bu Ay, Borçlar (12 aylık takvim), Kişiler, Kayıtlar, Etiketler.
- İsteğe bağlı **aylık otomatik aktarım:** Yeni ay başlayınca bir önceki ayın Excel'i `Belgeler\FinansStudio\` klasörüne kendiliğinden kaydedilir (açılışta mailler çekildikten sonra).

## 11c. v0.1 kapsamı (ilk sürüm)

v0.1'de olanlar: 6 ekran, mail çekme ve Garanti ayrıştırıcı, etiket kuralları, kişiler ve para verdim/geri aldım, taksit ve kredi takvimi, hesaplayıcı, temalar (özel tema dahil), Excel'e aktarma, `.fstudio` paylaşım dosyası (dışa ve içe aktarma), güncelleme (yeni sürüm varsa onayla indirip kendini kurar ve yeniden başlar; RGB Studio ile aynı yöntem).
Sonraki sürümlere kalanlar: PDF özet, gerçek mail örnekleriyle ayrıştırıcının iyileştirilmesi.

## 12. Temalar

- Hazır temalar: Aydınlık, Karanlık. Bir de RGB Studio'nun mor teması ("RGB Studio"): renkleri ve düğme görünümü (dolu vurgu düğmesi, açık renkli çerçeve, üzerine gelince açılma, tıklayınca koyulaşma) RGB Studio ile aynı.
- Özel tema: Kullanıcı ana renk, arka plan ve vurgu rengini seçer, tema bir JSON dosyası olarak kaydedilir.
- Tema motoru (QSS üretimi), RGB Studio ile ortak kullanılabilecek şekilde ayrı bir modül olarak yazılır.
- **Ortak tema galerisi:** Temalar uygulamadan bağımsız bir klasörde durur (Windows'ta `%APPDATA%\StudioTemalari\`, her tema bir `.json` dosyası). Finans Studio, RGB Studio ve ileride yazılacak uygulamalar aynı klasörü okur; bir uygulamada kaydedilen tema ötekinde de seçilebilir. Dosya biçimi RGB Studio'nun tema biçimidir (8 renk: bg, card, surface, line, accent, text, danger, success + düğme ayarları hover, press, outline, anim_ms). Temalar `RGBSTUDIO-TEMA:` ile başlayan tek satırlık kodla da paylaşılabilir.
- **Düğme türleri (her uygulamada aynı):** ana düğme (vurgu rengi), ikincil düğme (yüzey rengi), sil / vazgeç (danger), kaydet / onayla (success).
- **Tablolar:** Her tabloda sütun başlığına tıklayınca sıralanır. 1. tık: yazıda A→Z, sayı ve tarihte büyükten küçüğe; 2. tık: tersi; 3. tık: ilk sıraya döner. Türkçe harf sırası (ç, ğ, ı, ö, ş, ü) dikkate alınır.

## 13. Sürüm güncelleme

- Kod GitHub'da durur (ibrahim0280dursun-sketch hesabı). Sürümler GitHub Releases olarak yayınlanır.
- Uygulama açılışta en son sürümü kontrol eder. Yeni sürüm varsa "Güncelle" seçeneği sunar, kurulum dosyasını indirip çalıştırır.
- Paketleme PyInstaller ile yapılır. Kullanıcı verisi (veritabanı, temalar) `%APPDATA%\FinansStudio\` altında durur, güncelleme veriyi silmez.
- Her güncellemeden önce veritabanının otomatik yedeği alınır.

## 14. Proje yapısı (öneri)

```
finans-studio/
  app/
    main.py
    ui/          # ekranlar (PySide6)
    theme/       # tema motoru (RGB Studio ile ortak)
    data/        # SQLite, modeller, hesaplamalar
    mail/        # IMAP istemcisi
    parsers/garanti/
    share/       # içe/dışa aktarma, PDF
    updater/
  tests/
    fixtures/mails/   # anonimleştirilmiş örnek Garanti mailleri
  docs/
  CLAUDE.md
```

## 15. Yapımcıya bırakılanlar

- Tam ekran yerleşimi, grafik kütüphanesi seçimi (PySide6 QtCharts ya da pyqtgraph).
- Ayrıştırıcıların düzenli ifadeleri (regex). Bunlar gerçek mail örneklerine göre yazılacak.
- PDF üretim kütüphanesi.
- Kurulum dosyası aracı (Inno Setup ya da sadece tek .exe).

## 16. Benim verdiğim kararlar (kontrol et)

Bunları ben önerdim, sen açıkça söylemedin. Yanlışsa düzeltelim:

1. **IMAP + uygulama şifresi** (Gmail API yerine): Daha basit kurulum, yine ücretsiz.
2. **Aylık gelir elle girilir:** "Kalan" hesabı için gerekli. Maaş mailden gelmiyor. Gelir değişince seçilen aydan itibaren geçerli olur, önceki aylar eski gelirle kalır.
2b. **Silinen kayıt geri gelmez:** Mailden gelen işlem ya da taksit planı silinince maili "silindi" diye işaretlenir. Aynı alışveriş ay sonu ekstresinde ayrı satır olarak gelirse yeniden eklenir.
2c. **Bildirimle gelen banka hesabı** elle de yazılmışsa bir kez sayılır (formda sorulur; seçilmediyse adında Garanti geçen aynı sayılır).
3. **Krediler büyük ölçüde elle tanımlanır,** mailler yalnızca ödeme yapıldığını işaretler.
4. **v1 sadece Garanti:** Yapı Kredi ve Papara sonra eklenir.
5. **Otomatik etiket kuralları:** "Migros = Market" bir kez söylenir, sonra hep uygulanır.
6. **Silinen kişi arşivlenir,** geçmiş borç kayıtları korunur.
7. **Paylaşım dosyası + PDF özet** ikilisi.
8. **Mail çekme açılışta ve butonla** yapılır, arka plan zamanlayıcı yok.
9. **İlk iş:** Gerçek Garanti maillerinden anonimleştirilmiş örnekler toplanır, ayrıştırıcılar bunlarla test edilir.

---

## Ek (2026-12-08, v0.3.0): HTML arayüz, zip'siz güncelleme, RGB Studio kurulum düzeni

İbrahim'in isteğiyle üç karar değişti; bu ek, yukarıdaki ilgili bölümlerin yerine geçer.

- **Arayüz:** PySide6 kaldırıldı. Arayüz HTML/CSS/JS; RGB Studio'daki gibi pywebview (WebView2) penceresinde açılır ve onun görsel dilini kullanır (cam kartlar, aynı CSS değişken adları, ortak tema galerisi). Veri, hesap, mail ve ayrıştırıcı kodu değişmedi. Ekranlar ve özellikler aynı; tablo sütun genişliklerinin saklanması bırakıldı (HTML tablo kendisi sığdırır).
- **Güncelleme:** Release'e zip konmaz. Uygulama yeni sürümün dosya listesini okur, yalnızca değişen dosyaları doğrudan depodan indirir ve doğrular.
- **Kurulum / kaldırma:** RGB Studio düzeni (`Kurulum.bat` + `kurulum.py`, `Kaldir.bat` + `kaldirma.py`, `kurulum_kaydi.json`). Fark: paketler bilgisayardaki Python'a değil program klasöründeki `.venv`'e kurulur; RGB Studio'daki adı ve simgesi değiştirilmiş exe hazırlanmaz.

## Ek (2026-12-14, v0.5.0): otomasyon, takvim, Tema sayfası, kılavuz

İbrahim'in isteğiyle; yukarıdaki ilgili bölümlerin yerine geçer.

- **Otomasyon:** Günlük hesap hareketleri ve bakiye mailleri okunur. Dekont numarası tekildir. Kart ödemesi harcama sayılmaz. Kendi hesapları arasındaki para yeni `aktarim` türüdür ve hiçbir toplama girmez. Adı uyan kişiye havale o kişiye yazılır; maskeli ya da eksik adda yalnızca net eşleşme kabul edilir.
- **Nakit ve açık hesap:** Bankanın gün sonu bakiyesi + sonraki kayıtlar. Eksi bakiye açık hesap borcudur ve elle hareket istemez; limiti kullanıcı yazar.
- **Borç:** Kartın borcu ekstre toplamı değil güncel borçtur; ekstreye yapılan ödeme düşülür. Limiti ortak kartlarda limit bir kez sayılır. "Toplam borcum" = kart + kredi anaparası + açık hesap − kişilerin payı ve borcu. Kişide ve kullanıcıda toplam, "Sağlama" penceresindeki kalemlerin toplamına eşittir (testte kontrol edilir).
- **Kredi kartları:** Elle kart ekleme / çıkarma (işlemler silinmez) ve elle borç ödemesi. Aynı ödemenin ±3 gün içindeki maili ikinci kez yazılmaz.
- **Bu Ay:** Gün gün harcama takvimi (kayda tıkla: kişiye ata, böl, düzenle, sil), harcama ve nakit pastaları, kişiler listesinde "Ben".
- **Tema:** Ayrı sayfa; RGB Studio'nun Tema sayfasıyla aynı. Temalar ortak klasörde ve aynı kod biçiminde.
- **Panel düzeni:** Sol menü daralır. Her panel alt kenarından uzatılır ve hatırlanır; aynı satırdaki paneller eş boydadır. Son sütun kalan yeri doldurur.
- **Kılavuz:** `app/kilavuz.pdf`, `tools/kilavuz.py` ile üretilir. Her sürümde değil, yalnızca İbrahim isteyince yenilenir.

## Ek (2026-12-21): çift ve eksik sayımlar

- Elle eklenen taksitte kart ve alışveriş günü seçilir. Alışveriş, bankanın limit bilgisinden sonraysa limitten düşer; aynı taksit ekstrede gelince yeniden eklenmez.
- Limiti bilinmeyen kartın borcu her ekranda aynıdır (ekstre + sonraki kayıtlar) ve vadesi geçince silinmez.
- Adında "maaş" yazmayan maaş tutarından (±%10) ve yazılmışsa maaş gününden (±7 gün) tanınır. Gününden önce yatan maaş ve beklenen gelir (±10 gün) tahminde yeniden sayılmaz.
- Kredi eklenince ona ait eski taksit ödemesi kayıtları silinmez, 'Hesaplar arası' yapılır.
- Paracard harcaması hesaptan hemen çıkar; hesap maili ile Paracard özeti aynı işlemi bir kez yazar.
- Geçmiş bir ayın geliri düzeltilirken sonraki değişikliklerin durup durmayacağı formda sorulur (varsayılan: durur).

## Ek (2026-12-21): tek tanım ve 8 ekran

**Tanımlar** (her ekranda aynı):
- Harcama, Ödeme, etiket toplamları, grafikler ve **Kalan** yalnızca kullanıcının payıdır. Kişiler adına ödenen ve kişilere verilen para onların borcudur; Kalan'dan düşülmez, altında ayrıca yazar. Kayıtlar listesinin "gider" toplamı kayıtların tam tutarıdır, yanında "senin payın" yazar.
- **Nakitim**, banka bildirimine elle yazılan banka / nakit hesaplarını da ekler.
- **Kişinin borcu** her yerde ayın sonuna kadardır ("Borcu kapat" ve net servet dahil).
- **Maaş yeterliliği ve sağlık puanı** o ay yatan maaşı kullanır; yatmadıysa ayardakini.
- Kişiyle elden para alışverişi finansal takvimde de görünür. Paylaşılan aboneliğin kişi payı tahminde "Kişilerden" sütununa girer.
- Çekilen tutarı yazılmamış kredide anapara gösterilmez ("bilinmiyor"); borcu faiziyle sayılır ve bu yazılır.
- Üç harfe kadar olan etiket kuralı yalnızca tek başına geçen kelimeye uyar (ŞOK, SOKAK değildir). Kesintilerde havale alıcısının adına bakılmaz.

**Ekranlar** (önce her gün bakılanlar): Bu Ay · Kayıtlar (Tüm kayıtlar, Kontrol et, Etiketler ve kurallar) · Kişiler · Borçlar (Genel, Kredi kartları, Krediler ve açık hesap) · Plan (Nakit akışı, Takvim, Bütçe ve abonelikler) · Varlıklar · Analiz (Özet, Grafikler, Rapor) · Tema · Sistem (2026-12-22: eski "Ayarlar" ekranı ikiye ayrıldı).

## Ek (2026-12-22): kurulum ve kaldırma güvenliği, ilk açılış

- **Kaldırma** klasörü topluca silmez; yalnızca programın bilinen adlarını siler, klasör ancak boş kalırsa gider. Veriler silinmeden önce son yedek önerilir; yedek alınamazsa silinmez. `--evet` varsayılan yanıtları kullanır (veriler kalır), verileri silmek için `--verileri-sil` gerekir.
- **Kurulum** paketlerin desteklediği Python aralığını şart koşar; uygun olan yoksa sabit, denenmiş sürümü kurar (en yenisini değil).
- **İlk açılış:** Bu Ay'da "Başlayalım" kartı (Gmail, ad ve gelir, ilk çekme, yedekten geri yükleme). Bitince ya da gizlenince kaybolur.
- **WebView2** yoksa kurulum winget ile kurar; olmazsa adresini yazar ve programı açmadan biter. Başka programlar da kullandığı için kaldırmada silinmez.
- **Yüklü uygulamalar:** Program, Windows'un listesine kullanıcı düzeyinde (HKCU) yazılır; kaldırma düğmesi `Kaldir.bat`'ı, sessiz kaldırma `Kaldir.bat --evet`'i çalıştırır. Uygulama açılışta kaydı tazeler; böylece eski kurulumlar da listeye girer ve sürüm güncel kalır.

## Ek (2026-12-25): ilk izlenim

- **Örnek veriyle gez:** "Başlayalım" kartından açılır. Bütün ekranlar bellekteki uydurma veriyi gösterir; üstteki bantla çıkılır ve örnekte yapılanlar atılır. Mail, yedek, Excel, paylaşım ve güncelleme bu sırada kapalıdır, gerçek veriye dokunulmaz.
- **Banka sınırı açıkça yazılır:** yalnızca Garanti BBVA mailleri okunur (kart, Gmail penceresi, Sistem).
- Geçen ayda kayıt, taksit ya da kredi yoksa otomatik Excel yazılmaz.

## Ek (2026-12-26): Gmail rehberi ve başka bankalar

- **Gmail rehberi:** Bağlantı penceresi üç adımdır (2 Adımlı Doğrulama, uygulama şifresi, adres ve şifre); ilk ikisinin düğmesi Google sayfasını açar. Hata, dönülecek adımı söyler. Adres ve şifre ancak Google girişi kabul edince yazılır.
- **Banka dosyası aktar (Kayıtlar):** Başka bankanın .xlsx ya da .csv dökümü. Sütunlar tahmin edilir, pencerede önizlemeyle düzeltilir, aynı başlıklı sonraki dosyada hatırlanır. Aktarma kısa süre geri alınabilir.
- **Seçilen yol:** Her banka için mail ayrıştırıcısı yerine dosya; elimizde örnek mail yok, dosya her bankada çalışır.
- **Çift kayıt:** Aktarılan ve silinen satır yeniden yazılmaz. Elle yazılmış aynı kayıt (±1 gün, kartta ±3) atlanır ve nedeni önizlemede görünür. Kart ödemesi hem hesap hem kart dökümünde varsa bir kez yazılır. Garanti dosyası kabul edilmez: kayıtları mailden gelir.
- **Sınırlar:** PDF ve eski .xls okunmaz. Karttaki taksitli alışveriş tek satır yazılır. Öteki bankanın bakiyesi Nakitim'e girmez; Varlıklar'a elle yazılır.

## Ek (2026-12-26): açılış parolası ve şifreli veri

- **Amaç:** Bilgisayarın başına geçen ya da veri dosyasını / yedeği ele geçiren biri kayıtları görmesin. İsteğe bağlıdır, varsayılan kapalı.
- **Tek parola** (en az 10 karakter) açılışı, veri dosyasını ve bütün yedekleri korur. Bu bilgisayardaki yedekler de şifrelenir: yanlarında şifresiz kopya dururken veri dosyasını şifrelemenin anlamı kalmaz.
- **Şifremi unuttum:** Parola konurken ve her değiştirilişinde 24 karakterlik yeni bir kurtarma kodu bir kez gösterilir; kilit ekranında kodla yeni parola belirlenir. İkisi de kaybolursa veri açılamaz.
- **Kilit Python'dadır:** Parola girilene kadar hiçbir ekran verisi dönmez, mail çekilmez. Üçüncü yanlıştan sonra bekleme 5 sn'den 300 sn'ye uzar.
- **Seçilen yol:** Veritabanı bellekte, her kayıtta bütün dosya AES-256-GCM ile yazılır. SQLCipher yerine: her Python sürümüne hazır paketi yok; veri küçük (yüzlerce KB). Yalnızca kilit ekranı yerine: dosya kopyalanınca korumaz.
- **Geçiş:** Şifreli dosya diskten okunup hem parolayla hem kodla açılmadan şifresiz veri dosyası silinmez. Eski şifresiz yedekler onayla silinir, öncesinde şifreli yedek alınır.
- **Kapsam dışı:** boşta kilitlenme, Windows Hello, Excel ve paylaşım dosyalarının şifrelenmesi. Kilit ekranı kullanıcının temasını değil varsayılanı gösterir (tema ayarı da şifreli).
