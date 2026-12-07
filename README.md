# Finans Studio

Garanti BBVA'dan Gmail'ine gelen harcama ve ödeme maillerini kendiliğinden okuyan, aylık durumunu, taksit ve kredilerini, kişilerin sana olan borcunu gösteren temalı masaüstü uygulaması.

Sürüm: **0.2.1**

## Kurulum (Windows)

1. Bilgisayarında Python 3.11 veya üstü yoksa kur: https://www.python.org/downloads/
   Kurulumda **"Add python.exe to PATH"** kutusunu işaretle.
2. Bu klasörü istediğin yere çıkar (ör. `Masaüstü\Claude\finans-studio`).
3. **`kur.bat`** dosyasına çift tıkla. Paketleri kurar, masaüstüne **"Finans Studio"** kısayolunu ekler ve uygulamayı açar.


## İlk ayarlar

1. **Ayarlar → Gmail bağlantısı**
   - Google Hesabı → Güvenlik → **2 Adımlı Doğrulama**'yı aç.
   - Aynı sayfada **Uygulama şifreleri** → isim: `Finans Studio` → çıkan 16 haneli şifreyi kopyala.
   - Gmail adresini ve bu şifreyi yazıp **"Kaydet ve bağlantıyı test et"** de.
   - Şifre Windows Kimlik Bilgisi Yöneticisi'nde saklanır, diske düz yazılmaz.
2. **Ayarlar → Genel:** Adını (paylaşım dosyalarında görünür) ve aylık gelirini yaz.
3. **Kişiler:** Beyto, Miraç gibi kişileri ekle. İsimler istediğin zaman değiştirilebilir, kişi arşivlenebilir.
4. Üstteki **"↻ Mailleri çek"** butonuna bas.

## Ekranlar

| Ekran | Ne var |
|---|---|
| **Bu Ay** | Gelir / Harcama / Ödeme / Kalan, etiket dağılımı, kişilerin bu ayki ve toplam borcu, **+ Para verdim / + Geri aldım**, bu ay düşen taksitler |
| **Borçlar** | Taksitli alışverişler ve krediler, önümüzdeki 12 ayın yükü, bilinmeyen tarih/tutar hesaplayıcısı |
| **Kişiler** | Kişi listesi, para hareketleri, kişinin kartından yaptığı harcamalar, **Paylaş (.fstudio)** |
| **Kayıtlar** | Tüm işlemler, filtre ve arama, toplu etiket ya da kişi atama, paylaşım, içe aktarma, **İncelenecek mailler** |
| **Etiketler** | Etiketler ve otomatik kurallar (ör. "MIGROS" geçerse → Market) |
| **Ayarlar** | Gmail, gelir, tema (Karanlık / Aydınlık / Mor / Özel), Excel, güncelleme, yedek |

## Hesap mantığı

- **Harcama** = bu ayki kart harcamaları + bu aya düşen taksitler − iadeler
- **Ödeme** = fatura ve benzeri ödemeler + bu aya düşen kredi taksitleri
- **Kart borcu ödemesi** toplama katılmaz (harcama zaten sayıldı, çift sayım olmasın)
- **Kalan** = Gelir − Harcama − Ödeme − (kişilere verilen − kişilerden geri alınan)
- **Kişinin borcu** = ona atanan kart harcamaları (taksitler dahil) + verdiğin para − geri aldığın para

## Mail okuma hakkında

Garanti her harcama için ayrı mail atmıyor; harcamalar aylık **ekstre mailinin ekindeki PDF'te**. Uygulama:
- **Kredi kartı ekstresi** PDF'ini satır satır okur: harcamalar, iadeler, kart borcu ödemeleri ve taksitler (`611,29x9=5.500,00 3.Taksit` → 9 aylık taksit planı, ileriye dönük takvime eklenir). Ekstredeki dönem borcu, asgari tutar ve son ödeme tarihi "Kart ekstreleri" panelinde görünür.
- **Paracard hesap özeti** PDF'inden alışveriş ve nakit çekimleri okur.
- **Para Transferi Bilgilendirmesi** maillerinden giden ve gelen havaleleri okur. Bir havale aslında birine verdiğin borçsa: Kayıtlar → seç → **Kişiye verdim yap**.
- Dekont, faiz bilgilendirmesi, poliçe gibi işlem içermeyen mailleri sessizce geçer.

- Uygulama Gmail'de **hiçbir şeyi değiştirmez**: okundu yapmaz, taşımaz, silmez.
- Yalnızca `garantibbva.com.tr` ve `garanti.com.tr` adreslerinden gelen mailleri okur.
- Okuyamadığı bir mail olursa **Kayıtlar → İncelenecek mailler** listesine düşer. Oradan tek tıkla işleme çevrilebilir.
- Aynı ekstre ya da mail ikinci kez işlenmez; sonraki ayın ekstresindeki aynı taksit yeni plan açmaz.

## Veriler nerede?

- Veritabanı: `%APPDATA%\FinansStudio\finans.db`
- Yedekler: `%APPDATA%\FinansStudio\yedekler\` (son 10 yedek tutulur)
- Excel çıktıları: `Belgeler\FinansStudio\`
- Hata kaydı: `%APPDATA%\FinansStudio\hata.log`

Uygulama klasörünü silmek ya da güncellemek verilerini silmez.

## Güncelleme ve sürüm yayınlama

Uygulama kendini günceller (RGB Studio ile aynı yöntem): açılışta `ibrahim0280dursun-sketch/finans-studio` deposunun GitHub Releases sayfasına bakar. Yeni sürüm varsa sorar; onaylarsan veritabanını yedekler, güncelleme paketini indirip program klasörünün üstüne açar ve yeniden başlar. Verilere, `.venv` ve `.git` klasörlerine dokunmaz.

Sürüm kendiliğinden yayınlanır: `main`'e bir PR birleştirilince (uygulama kodu değiştiyse) GitHub Actions yama numarasını bir artırır (0.2.0 → 0.2.1), `vX.Y.Z` etiketini atar ve güncelleme paketini (kaynak zip) Release'e ekler (`.github/workflows/release.yml`, `tools/surum_yukselt.py`). Büyük sürüm için PR'da `app/__init__.py` içindeki `VERSION` değerini elle yükselt (ör. `0.3.0`); o numara kullanılır.

## Geliştirme

```
pip install -r requirements.txt pytest
python -m pytest -q
python run.py
```
