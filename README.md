# Finans Studio

Garanti BBVA'dan Gmail'ine gelen harcama ve ödeme maillerini kendiliğinden okuyan, aylık durumunu, taksit ve kredilerini, kişilerin sana olan borcunu gösteren temalı masaüstü uygulaması.

Sürüm: **0.4.0**

## Kurulum (Windows)

1. GitHub'daki **Releases** sayfasından en yeni sürümün **Source code (zip)** dosyasını indirip istediğin yere aç.
2. **`Kurulum.bat`** dosyasına çift tıkla. Python yoksa kendisi kurar, paketleri program klasöründeki `.venv` içine yükler, klasöre ve (sorarak) masaüstüne **"Finans Studio"** kısayolunu koyar ve uygulamayı açar. Kurulum, adı ve simgesi Finans Studio olan bir çalıştırıcı da hazırlar (`.venv/calistir/Finans Studio.exe`): görev çubuğunda ve Görev Yöneticisi'nde uygulama kendi adıyla görünür. 0.3.0'ı kurduysan ya da Python'u güncellediysen simge / çalıştırıcı için `Kurulum.bat`'ı bir kez daha çalıştır.

Tablolarda sütun genişliği, başlığın sağ kenarı sürüklenerek ayarlanır ve hatırlanır; kenara çift tıklamak ilk haline döndürür.

Kaldırmak için klasördeki **`Kaldir.bat`** (ya da uygulamada **Ayarlar → Programı kaldır**). Adım adım sorar; verilerin sen "evet" demedikçe silinmez. Kurulum ve kaldırma düzeni RGB Studio ile aynıdır.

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
| **Plan** | 6 aylık nakit akışı tahmini, finansal takvim, "bunu alırsam?" senaryosu, kredi erken kapatma, beklenen gelirler |
| **Takip** | Kategori bütçeleri, abonelikler ve zamlar, beklenen iadeler, alışılmadık ve mükerrer olabilecek kayıtlar |
| **Analiz** | Yorumlar, net servet, sağlık puanı, maaş yeterliliği, aylık karşılaştırma, hedefler, döviz ve altın, hesaplar, kesintiler, kategori öğrenme, rapor |
| **Borçlar** | Taksitli alışverişler ve krediler, önümüzdeki 12 ayın yükü, bilinmeyen tarih/tutar hesaplayıcısı |
| **Kişiler** | Kişi listesi, para hareketleri, kişinin kartından yaptığı harcamalar, **Paylaş (.fstudio)** |
| **Kayıtlar** | Tüm işlemler, filtre ve arama, toplu etiket ya da kişi atama, paylaşım, içe aktarma, **İncelenecek mailler** |
| **Etiketler** | Etiketler ve otomatik kurallar (ör. "MIGROS" geçerse → Market) |
| **Ayarlar** | Gmail, gelir, tema (Karanlık / Aydınlık / RGB Studio / Özel), Excel, güncelleme, yedek, programı kaldır |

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

Uygulama kendini günceller, **zip indirmez**: açılışta `ibrahim0280dursun-sketch/finans-studio` deposunun en yeni sürümüne bakar. Yeni sürüm varsa sürüm notlarıyla sorar; onaylarsan veritabanını yedekler, o sürümde **değişen dosyaları doğrudan depodan** indirir (her dosya özetiyle doğrulanır, hepsi inmeden hiçbir şey değişmez), gerekiyorsa yeni paketleri kurar ve yeniden başlar. Verilere, `.venv` ve `.git` klasörlerine dokunmaz.

0.2.2 ve öncesi (PySide6 arayüzlü) kurulumlar bu sürüme kendiliğinden geçemez: yeni sürümü bir kez indirip `Kurulum.bat`'ı çalıştır. Veriler yerinde kalır.

Sürüm kendiliğinden yayınlanır: `main`'e bir PR birleştirilince (uygulama kodu değiştiyse) GitHub Actions yama numarasını bir artırır (0.3.0 → 0.3.1), `vX.Y.Z` etiketini atar ve Release'i yayınlar (`.github/workflows/release.yml`, `tools/surum_yukselt.py`). Büyük sürüm için PR'da `app/__init__.py` içindeki `VERSION` değerini elle yükselt (ör. `0.4.0`); o numara kullanılır.

## Geliştirme

```
pip install -r requirements.txt pytest
python -m pytest -q
python run.py
python tools/arayuz_dene.py     # arayüzü örnek veriyle tarayıcıda dener: http://127.0.0.1:8765/index.html?dev
```
