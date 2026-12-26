# Finans Studio

Garanti BBVA'dan Gmail'ine gelen harcama ve ödeme maillerini kendiliğinden okuyan, aylık durumunu, taksit ve kredilerini, kişilerin sana olan borcunu gösteren temalı masaüstü uygulaması.

Sürüm: **0.7.22** · Bütün sayfa ve panellerin anlatımı: [kullanım kılavuzu (PDF)](app/kilavuz.pdf), uygulamada **Sistem → Kullanım kılavuzu**.

## Kurulum (Windows)

1. GitHub'daki **Releases** sayfasından en yeni sürümün **Source code (zip)** dosyasını indir, sağ tıklayıp **Tümünü ayıkla** ile bir klasöre çıkar (zip'in içinden çalışmaz).
2. **`Kurulum.bat`** dosyasına çift tıkla. Uygun Python (3.11 – 3.15, 64 bit) yoksa kendisi kurar, paketleri program klasöründeki `.venv` içine yükler, klasöre, Başlat menüsüne ve (sorarak) masaüstüne **"Finans Studio"** kısayolunu koyar, uygulamayı Windows'un "Yüklü uygulamalar" listesine ekler ve açar. Pencerenin kullandığı Microsoft WebView2 yoksa (Windows 11'de hazır gelir) onu da kurar; kuramazsa indirme adresini yazar. Kurulum, adı ve simgesi Finans Studio olan bir çalıştırıcı da hazırlar (`.venv/calistir/Finans Studio.exe`): görev çubuğunda ve Görev Yöneticisi'nde uygulama kendi adıyla görünür. 0.3.0'ı kurduysan ya da Python'u güncellediysen simge / çalıştırıcı için `Kurulum.bat`'ı bir kez daha çalıştır.

Tablolarda sütun genişliği, başlığın sağ kenarı sürüklenerek ayarlanır ve hatırlanır; kenara çift tıklamak ilk haline döndürür. Son sütun kalan yeri doldurur. Her panel alt kenarından uzatılır; yan yana duran paneller birlikte uzar; başlığına tıklanınca kapanır ve öyle hatırlanır. **Ctrl+K** ile sayfa ya da ayar aranır. Silinen kayıt birkaç saniye içinde **Geri al** ile döner.

Kaldırmak için klasördeki **`Kaldir.bat`** (ya da uygulamada **Sistem → Programı kaldır**, ya da Windows'ta **Ayarlar → Uygulamalar → Yüklü uygulamalar**). Adım adım sorar; verilerin sen "evet" demedikçe silinmez, silmeden önce `Belgeler\FinansStudio`'ya son bir yedek önerilir. Yalnızca programın kendi dosyaları silinir: klasörde başka bir şey varsa ona ve klasöre dokunulmaz. Sonunda bilgisayarda kalanlar listelenir. `Kaldir.bat --evet` soru sormaz, veriler ve Python kalır; verileri de silmek için `--verileri-sil` eklenir. Kurulum ve kaldırma düzeni RGB Studio ile aynıdır.

## İlk ayarlar

İlk açılışta **Bu Ay** ekranındaki **Başlayalım** kartı bu adımları sırayla açar; daha önce kullandıysan yedeğini de oradan geri yükleyebilirsin. Adımlar bitince kart kaybolur.

1. **Sistem → Gmail bağlantısı**
   - 1. adımda **Doğrulama sayfasını aç** → Google'da **2 Adımlı Doğrulama**'yı aç (açıksa geç).
   - 2. adımda **Şifre sayfasını aç** → isim: `Finans Studio` → çıkan 16 harfli şifreyi kopyala.
   - Gmail adresini ve bu şifreyi yazıp **"Kaydet ve bağlantıyı test et"** de; bağlantı kurulunca mailler kendiliğinden çekilir.
   - Şifre Windows Kimlik Bilgisi Yöneticisi'nde saklanır, diske düz yazılmaz.
2. **Sistem → Genel:** Adını (paylaşım dosyalarında görünür) ve aylık gelirini yaz.
3. **Kişiler:** Ayşe, Mehmet gibi kişileri ekle. İsimler istediğin zaman değiştirilebilir, kişi arşivlenebilir.
4. Üstteki **"↻ Mailleri çek"** butonuna bas.

## Ekranlar

| Ekran | Ne var |
|---|---|
| **Bu Ay** | Nakit, toplam borç, Gelir / Harcama / Ödeme / Kalan; uyarılar; gün gün harcama takvimi (tıkla: kişiye ata, böl, düzenle); harcama pastası; senin ve kişilerin bu ayki ve toplam borcu, **+ Para verdim / + Geri aldım**; ödenecek ekstreler, bu ay düşen taksitler |
| **Kayıtlar** | *Tüm kayıtlar:* filtre, arama, toplu etiket ya da kişi atama, paylaşım, içe aktarma, **Banka dosyası aktar** (Garanti dışındaki bankanın Excel / CSV dökümü). *Kontrol et:* incelenecek mailler, alışılmadık ve mükerrer olabilecek kayıtlar, beklenen iadeler. *Etiketler ve kurallar:* ör. "MIGROS" geçerse → Market, kategori öğrenme |
| **Kişiler** | Kişi listesi ve sen, **Sağlama** (toplam borcun nakit, kredi, kart kalemleri), para hareketleri, kişinin kartından yaptığı harcamalar, **Paylaş (.fstudio)** |
| **Borçlar** | *Genel:* borç kutuları, taksitli alışverişler ve krediler, önümüzdeki 12 ayın yükü, taksitlerin tarihleri, borcun azalışı, bilinmeyen tarih/tutar hesaplayıcısı. *Kredi kartları:* güncel borç, limit, ekstreden kalan, **+ Borç ödedim**, işlemleri kişiye atama, ekstre geçmişi. *Krediler ve açık hesap:* ödeme planı, erken kapatma, açık (ek) hesap |
| **Plan** | *Nakit akışı:* 6 aylık tahmin, "bunu alırsam?" senaryosu, beklenen gelirler. *Takvim:* paranın girdiği ve çıktığı günler, nakit pastası. *Bütçe ve abonelikler:* kategori sınırları, zamlar |
| **Varlıklar** | Net servet, hesaplar, döviz ve altın (kurlar açılışta internetten gelir, Sistem'den kapatılabilir), hedefler |
| **Analiz** | *Özet:* yorumlar, sağlık puanı, maaş yeterliliği, aylık karşılaştırma. *Grafikler:* hazır pasta ve grafikler, **+ Yeni pasta / + Yeni grafik** ile kendi grafiğin. *Rapor:* Excel / CSV / PDF raporu, ayı Excel'e aktarma, vergi ve faiz |
| **Tema** | Renk, yazı tipi, köşe, animasyon, arka plan; RGB Studio ile ortak temalar |
| **Sistem** | Gmail, gelir, kullanım kılavuzu, masaüstü kısayolu, açılış parolası, güncelleme, yedek, programı kaldır |

## Hesap mantığı

- **Harcama** = bu ayki kart harcamaları + bu aya düşen taksitler − iadeler
- **Ödeme** = fatura ve benzeri ödemeler + bu aya düşen kredi taksitleri
- **Kart borcu ödemesi** toplama katılmaz (harcama zaten sayıldı, çift sayım olmasın)
- Harcama, Ödeme, etiket toplamları ve Kalan **yalnızca senin payındır**: **Kalan** = Gelir − Harcama − Ödeme. Kişiler adına ödediğin ve kişilere verdiğin para Kalan'ın altında ayrıca yazar
- **Kart borcu**: limit biliniyorsa limit − kullanılabilir; bilinmiyorsa son ekstre + sonraki kayıtlar. Son ödeme günü geçince silinmez, ödeme yazılınca düşer
- **Maaş** banka kaydı olarak geldiyse Sistem'deki aylık gelir o ay ayrıca eklenmez (açıklamada "maaş" yazar ya da tutarı ±%10 yakındır). Maaş günü yazılıysa 7 güne kadar erken ya da geç yatan maaş kendi ayına sayılır
- **Kişinin borcu** = ona atanan kart harcamaları (taksitler dahil) + verdiğin para − geri aldığın para; her ekranda ayın sonuna kadar
- **Nakitim** = bankanın bildirdiği bakiye + elle yazdığın banka ve nakit hesapları

## Mail okuma hakkında

Garanti her harcama için ayrı mail atmıyor; harcamalar aylık **ekstre mailinin ekindeki PDF'te**. Uygulama:
- **Kredi kartı ekstresi** PDF'ini satır satır okur: harcamalar, iadeler, kart borcu ödemeleri ve taksitler (`611,29x9=5.500,00 3.Taksit` → 9 aylık taksit planı, ileriye dönük takvime eklenir). Ekstredeki dönem borcu, asgari tutar ve son ödeme tarihi "Kart ekstreleri" panelinde görünür.
- **Paracard hesap özeti** PDF'inden alışveriş ve nakit çekimleri okur.
- **Para Transferi Bilgilendirmesi** maillerinden giden ve gelen havaleleri okur. Bir havale aslında birine verdiğin borçsa: Kayıtlar → seç → **Kişiye verdim yap**.
- **Günlük hesap hareketleri ve bakiye** maillerinden kart ödemesini (harcama sayılmaz, kart borcundan düşer), havaleleri, nakit çekimi, eldeki nakdi ve açık hesap kullanımını okur. Adı uyan kişiye giden havale onun borcuna yazılır.
- Dekont, faiz bilgilendirmesi, poliçe gibi işlem içermeyen mailleri sessizce geçer.

- Uygulama Gmail'de **hiçbir şeyi değiştirmez**: okundu yapmaz, taşımaz, silmez.
- Yalnızca `garantibbva.com.tr` ve `garanti.com.tr` adreslerinden gelen mailleri okur.
- Okuyamadığı bir mail olursa **Kayıtlar → Kontrol et → İncelenecek mailler** listesine düşer. Oradan tek tıkla işleme çevrilebilir.
- Aynı ekstre ya da mail ikinci kez işlenmez; sonraki ayın ekstresindeki aynı taksit yeni plan açmaz.

## Veriler nerede?

- Veritabanı: `%APPDATA%\FinansStudio\finans.db` (açılış parolası konduysa `finans.kasa`, şifreli)
- Yedekler: `%APPDATA%\FinansStudio\yedekler\` (son 10 yedek tutulur). Son yedek 7 günden eskiyse açılışta kendiliğinden yenisi alınır. Sistem → *Güncelleme ve yedek*'ten ikinci bir klasör seçilirse her yedek oraya da kopyalanır
- Excel çıktıları: `Belgeler\FinansStudio\`
- Hata kaydı: `%APPDATA%\FinansStudio\hata.log`

Uygulama klasörünü silmek ya da güncellemek verilerini silmez.

## Açılış parolası

**Sistem → Açılış parolası**'ndan konur, değiştirilir ve kaldırılır. Tek parola açılışı, veri dosyasını ve yedekleri korur (AES-256).

- Parolayı koyunca (ve her değiştirişinde) bir **kurtarma kodu** gösterilir. Kodu bu bilgisayarın dışında sakla.
- Parolanı unutursan kilit ekranında **Şifremi unuttum** → kod → yeni parola.
- **Parola da kod da kaybolursa veri açılamaz.** Kurtarmanın başka yolu yoktur.
- Eski yedekler aynı bilgisayarda sorulmadan açılır; başka bilgisayarda, alındıkları sıradaki parolayı ya da kodu ister.
- Daha önce alınmış şifresiz yedekler durur; Sistem kaç tane kaldığını yazar, **Şifresiz kopyaları sil** ile silinir.
- Excel ve paylaşım dosyaları şifrelenmez.

## Güncelleme ve sürüm yayınlama

Uygulama kendini günceller, **zip indirmez**: açılışta `ibrahim0280dursun-sketch/finans-studio` deposunun en yeni sürümüne bakar. Yeni sürüm varsa sürüm notlarıyla sorar; onaylarsan veritabanını yedekler, o sürümde **değişen dosyaları doğrudan depodan** indirir (sürüm listesi imzalıdır, her dosya özetiyle doğrulanır; hepsi inmeden hiçbir şey değişmez), gerekiyorsa yeni paketleri kurar ve yeniden başlar. Kurulum yarım kalırsa ya da yeni sürüm yüklenemezse önceki sürüm kendiliğinden geri gelir. Verilere, `.venv` ve `.git` klasörlerine dokunmaz.

0.2.2 ve öncesi (PySide6 arayüzlü) kurulumlar bu sürüme kendiliğinden geçemez: yeni sürümü bir kez indirip `Kurulum.bat`'ı çalıştır. Veriler yerinde kalır.

Sürüm kendiliğinden yayınlanır: `main`'e bir PR birleştirilince (uygulama kodu değiştiyse) GitHub Actions yama numarasını bir artırır (0.3.0 → 0.3.1), `vX.Y.Z` etiketini atar ve Release'i yayınlar (`.github/workflows/release.yml`, `tools/surum_yukselt.py`). Büyük sürüm için PR'da `app/__init__.py` içindeki `VERSION` değerini elle yükselt (ör. `0.4.0`); o numara kullanılır.

## Geliştirme

```
pip install -r requirements.txt pytest
python -m pytest -q
python run.py
python tools/arayuz_dene.py     # arayüzü örnek veriyle tarayıcıda dener: http://127.0.0.1:8765/index.html?dev
```

## Lisans

[GNU GPL v3](LICENSE)
