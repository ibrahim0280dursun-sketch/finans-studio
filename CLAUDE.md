# CLAUDE.md — Finans Studio

Kişisel finans masaüstü uygulaması. Python 3.11+ ile yazılıyor; arayüz HTML/CSS/JS, pywebview (WebView2) penceresinde açılıyor (RGB Studio ile aynı yöntem), Windows'ta çalışıyor. Kullanıcı Türkçe konuşur; arayüz metinleri ve commit mesajları Türkçe.

## Tasarım

`docs/specs/2026-12-07-finans-studio-design.md` belgesindeki kararlar esastır. Değişiklik gerekirse önce o belgeyi güncelle.

## Yapı

- `app/data/` → SQLite (`db.py`), hesaplar (`calc.py`), para/tarih (`money.py`). Tutarlar **kuruş (int)**, tarihler **ISO metin**.
- `app/mail/` → IMAP (salt okunur) ve maillerin veritabanına işlenmesi (`sync.py`, ağdan bağımsız, test edilebilir).
- `app/parsers/garanti_ekstre.py` → ekstre PDF'i, Paracard hesap özeti ve para transferi maili. Satır toplamı ekstredeki dönem borcunu tutmalı (testte kontrol ediliyor).
- `app/parsers/garanti.py` → anlık işlem bildirimi ayrıştırıcı ve maildeki kullanılabilir limit (`parse_limit`). Emin değilse `None` döner, mail "incelenecek" listesine düşer. Günlük özet mailleri işlem olarak sayılmaz. Ekstre satırı, anlık mailden eklenmiş aynı işlemi çiftlemez (`sync.py`).
- `app/share/` → Excel'e aktarma, `.fstudio` paylaşım dosyası, başka bankanın Excel / CSV dökümünü içe aktarma (`banka_dosyasi.py`; kaydın kaynağı `dosya`, kimliği `dosya:<banka>:<kart>:…`: Garanti bakiyesine ve mail eşleştirmesine katılmaz).
- `app/data/analiz.py` → Analiz ve Varlıklar ekranlarının hesapları; `app/share/rapor.py` → aynı bölümlerin Excel / CSV / HTML raporu.
- Aylık geliri `calc.gelir_yaz` ile değiştir, bir ayın gelirini `calc.gelir_ayari` ile oku (geçmişi `gelir_gecmisi` ayarında). Elle yazılan hesapları `analiz.elle_hesaplar` ile oku: `ayni` olan toplama girmez.
- `app/kur.py` → döviz ve altın kuru (açılışta `Kopru.kur_cek`; ayar `acilista_kur`). Harcama, ödeme, etiket ve Kalan her ekranda yalnızca kullanıcının payıdır: `calc.month_summary`, `calc.benim_payim`, `calc.etiket_payim`; kişilerin payı `kisiler_adina`.
- `app/data/tahmin.py` → nakit akışı, takvim, senaryo, borç kapatma, net servet; `app/data/takip.py` → bütçe, abonelik, iade, şüpheli kayıt ile uyarı ve yorum cümleleri (ödeme ve nakit uyarıları `tahmin.odeme_uyarilari`: `takip` `tahmin`'i içe aktaramaz). Harcama ayı ile para çıkış günü ayrıdır (tahmin.py başındaki not); elle girilen listeler `analiz.LISTELER`.
- `app/data/grafikler.py` → Grafikler ekranının kayıtlardan gelen pasta ve grafikleri. Kullanıcının elle girdiği grafikler `analiz.LISTELER["grafik"]`; hesaplara girmez. Çizim `sayfalar.js`: `cizim(tür, [[ad, kuruş, renk]])`.
- `tools/web_prototip.py` → uygulamayı örnek veriyle, sunucusuz web sayfası olarak `build/web`'e paketler (Pyodide).
- `app/theme/` → `tema.py` (RGB Studio'nun `studio/tema.py`'siyle aynı biçim, sınırlar ve kod; `css()` temayı CSS değişkenlerine çevirir), `gallery.py` (ortak klasör), `duvar.py` (Wallpaper Engine için yerel sunucu), `sahne.py` (sahnenin `scene.pkg`'sinden ana görsel), `renk_uyumu.py` (vurgular masaüstündeki duvar kağıdına uyar; ayar `renk_kaynak`), `yazitipi.py`. Pillow yalnızca bu ikisinde, gerektiğinde yüklenir. Sayfaya giden hali `Kopru._gorunum()`; arayüzü `app/arayuz/tema.js`. Yeni tema alanı eklersen RGB Studio ile uyumu koru.
- Günlük hesap maili (`garanti.parse_account` → `sync._hesap_maili`): dekont numarası `mail_id` olur (`hesap:<no>`), tekrar okunsa çiftlenmez. Kart ödemesi `kart_odemesi`, kendi hesaplar arası `aktarim` (hiçbir toplama girmez), kişinin adına giden havale kişiye yazılır. Bakiyeler `account_balances`; nakit ve açık hesap buradan (`calc.bank_accounts`, `calc.overdraft`).
- Borcun tek kaynağı: kartta `CardStatus.debt` (ortak limit bir kez), benim toplamım `tahmin.borc_dokumu`, kişide `calc.person_balances`. Yeni ekranda ayrıca hesaplama.
- Silinen / kişiye taşınan mail kaydı `silinenler` tablosunda durur: aynı para başka mailden gelince `sync._silinmisti` geri yazmaz. Hesap hareketiyle eşleşen kaydın `hesap_no`'su dolar, ikinci harekete sayılmaz.
- Tek tanım: ayın maaşı `calc.maas` (hangi kayıt hangi ayın maaşı: `calc.maaslar`), elle yazılan nakit `analiz.elle_nakit`, kişinin borcu ayın sonuna kadar (`calc.person_balances`, `tahmin.kisi_bakiyeleri`), haftanın günleri `takip.haftanin_gunleri`.
- Aynı para iki kez sayılmasın: gelen paranın maaş olup olmadığına `calc.maas_mi`, beklenen gelirin gelip gelmediğine `tahmin.gelen_beklenenler`, Paracard'a `calc.paracardlar` (harcaması nakitten hemen çıkar), kredi eklenmeden yazılmış taksit kaydına `calc.kredi_kayitlarini_ayir` bakar. Limiti bilinmeyen kartın `debt`'i ekstre ve sonraki kayıtlardan bulunur; ekstresi de yoksa `None`.
- `tools/kilavuz.py` → `app/kilavuz.pdf` (Sistem'den indirilir).
- `app/kopru.py` → arayüzün Python tarafı (pywebview `js_api`). Üç genel kapı: `sayfa(ad, yıl, ay, seçim)` → `_s_<ad>` ekranın bütün verisini döndürür; `form(ad, kimlik, ek)` → `_f_<ad>` pencerenin alanlarını; `kaydet(...)` → `_k_<ad>` doğrular ve yazar. Gerisi tek tek eylemler (`sil`, `ata`, `mail_cek`, `guncelle`...). Yalnızca JSON alır/döndürür; kullanıcıya gösterilecek hata `raise Hata(...)` ile verilir ve `{"hata": ...}` olarak döner. Alt çizgisiz her yöntem sayfaya açıktır; nesne alanları `_` ile başlamalı.
- `app/ekranlar/` → `Kopru`'nun ekran ekran parçaları: menüdeki her ekranın `_s_` / `_f_` / `_k_` yöntemleri ve eylemleri kendi dosyasında (`buay`, `kayitlar`, `kisiler`, `borclar`, `plan`, `varliklar`, `analiz`, `tema`, `sistem`; Sistem'in yedek ve parola kısmı `yedek`). Her dosyada `Ortak`'tan türeyen bir sınıf vardır, `Kopru` hepsini devralır: yöntemler birbirini `self` ile çağırır, dosyalar birbirini içe aktarmaz. İki ekranın kullandığı parça `ortak.py`'ye yazılır (`Hata`, `_t`, `_a`, `_tutar`...). `kopru.py`'de menü, genel kapılar, silme / geri alma, açılış işleri ve korumalar (kilit, örnek veri, parola) kalır. Klasörler `paths.export_dir()` / `paths.backup_dir()` diye çağrılır: testler oradan yönlendirir.
- `app/arayuz/` → `index.html` (kabuk), `ortak.css` (RGB Studio ile birebir aynı ortak görünüm; başında tasarım kuralları: birinde değişince ötekine kopyala, `tests/test_ortak.py` denetler), `ortak.js` (yine birebir aynı: "?" açıklamaları `ipucu`, başlığından kapanan paneller, arama Ctrl+K), `stil.css` (yalnızca Finans'a özgü yerleşim), `tema.js` (Tema sayfası ve görünüm), `kopru.js` (ortak parçalar: `py`, `yap`, `tablo`, `formAc`, `onay`, `bildir`, `yenile`), `sayfalar.js` (ekranlar: `SAYFA.<ad> = (veri, seçim) => [öğeler]`). Sayfaya yazı `el()` / `textContent` ile yazılır (mail konusu HTML sayılmaz). Para kuruş, tarih ISO gider; biçimi ve sıralamayı sayfa yapar. Menü `kopru.EKRANLAR`: 9 ekran, her sekme ayrı bir sayfadır (`git("takvim")` sekmeyi açar). Yeni sayfayı oraya ekle. Yeni sayfa / pencere: ekranın `app/ekranlar/` dosyasına `_s_` / `_f_` + `_k_`, `sayfalar.js`'e çizim.
- `app/data/kasa.py` → açılış parolası: `finans.kasa` dosyasının biçimi (AES-GCM; veri anahtarı parola ve kurtarma koduyla ayrı ayrı sarılı). Parola varken `Database(yol, kasa)` bellekte çalışır, her `conn.commit()`'te dosyanın tamamını şifreleyip yazar (`_sakla`): `with conn:` kullanma, o `commit`'i atlar. Parola girilmeden `Kopru` yalnızca `KAPALIYKEN_ACIK` yöntemlerini çalıştırır. Veriyi şifresiz diske yazan yeni bir yer eklersen `Kopru._sifresizler`'e de ekle.
- `app/data/ornek.py` → örnek veri. Bu Ay > Başlayalım > "Örnek veriyle gez" (`Kopru.ornek`) `_db`'yi bellekteki örnek veritabanıyla değiştirir, gerçeği `_asil`'de bekler. Gerçek veriye, dosyaya ya da şifreye dokunan yeni bir eylemi `kopru.ORNEKTE_KAPALI`'ya ekle.
- `tools/arayuz_dene.py` → arayüzü örnek veriyle tarayıcıda dener (gerçek veriye dokunmaz). JS tarafı pytest'te görünmez: arayüz değişikliğini bununla dene.
- `Kurulum.bat` + `kurulum.py`, `Kaldir.bat` + `kaldirma.py` → RGB Studio'nun kurulum / kaldırma düzeni; paketler `.venv` içinde. Kurulanlar `kurulum_kaydi.json`'a yazılır. `.git` olan klasör kaldırmada silinmez; kaldırma yalnızca `kaldirma.OURS` / `MAYBE_OURS` adlarını siler: yeni kök dosya eklersen oraya da ekle. Desteklenen Python aralığı `kurulum.EN_ESKI` / `EN_YENI` (üst sınır pythonnet'e bağlı), `Kurulum.bat`'taki `PYMINOR` onunla aynı kalmalı. Windows'un "Yüklü uygulamalar" kaydı `app/windows_kaydi.py`'de: kurulum yazar, `main.py` açılışta tazeler (yalnızca klasörde `Finans Studio.lnk` varsa), `kaldirma.unregister` siler. Kurulum, asıl `pythonw.exe`'nin kopyasından `.venv/calistir/Finans Studio.exe` hazırlar (ad + `app/simge.ico`, yolları `._pth` dosyasında); pencere simgesini pywebview bu exe'den alır. Sistem'deki kısayol düğmesi (`Kopru.masaustu_kisayolu`) aynı `kurulum.make_shortcut`'ı kullanır, hedefi `kurulum.calistirici` bulur. Bu exe'de `pip` `.venv`'e kurmaz: paket kurarken `.venv/Scripts/python.exe` kullan (`updater.install` öyle yapar).
- Kişilere bölme `splits` tablosundadır (işlem / taksit / kredi). Taksit ve kredide pay aylıktır; kalan kısım kullanıcınındır. Kişi borcu, 12 aylık plan ve ileriye dönük borç `calc.py` içinde paylardan hesaplanır.

## Kurallar

- Gmail'de **asla** yazma işlemi yapma (readonly select + `BODY.PEEK`). Banka maillerine dokunulmaz.
- pywebview her JS çağrısını ayrı iş parçacığında yapar: tek SQLite bağlantısı `Kopru._kilit` ile sıraya girer (dosyanın sonundaki `_kilitli`). Ağ işleri (`mail_cek`, `kur_cek`, `guncelle`) kilidi yalnızca veritabanına dokunurken alır.
- Sık okunan sorgu ve hesaplar `db.bellekli` ile veritabanı değişene kadar saklanır. Dönen liste ortaktır: yerinde değiştirme (`sorted(...)` kullan). `today`'e bağlı hesaba koyma.
- `webview.start()` özel modda kalmalı: `private_mode=False` sabit 42001 portunu kullanır ve açık RGB Studio ile çakışır.
- Özelliği anlatan sabit yazı `ipucu(...)` ("?" altına girer); rakam, durum, sınır ve hata yazısı `aciklama(...)` (hep görünür).
- Silme `Kopru.sil`'den geçer: önce bütün verinin bellekte kopyası alınır, `geri_al` onu geri koyar. Silmeden sonra başka bir şey yazıldıysa (`db._surum()`) kopya atılır; sayfa çizerken veritabanına yazma.
- Panel `kart(başlık, ...)` ile yapılır: alttan uzatma, yan yana eş boy ve hatırlama `panelleriHazirla` ile kendiliğinden gelir. Başlığı aya ya da seçime göre değişen panele sabit ad ver: `kart({ baslik, ad }, ...)`. Paneli ya da tabloyu başka sayfaya taşırsan (ya da adını değiştirirsen) hatırlanan ölçüsünün eski adını `kopru.TASINAN`'a ekle. Tabloda son sütun kalan yeri doldurur. Panel başlığından kapanır (`katla`, ayar `katli_paneller`); uyarı paneli kapanmaz: `kart({ baslik, hepAcik: true }, ...)`. Yeni paneli `kopru.js` `ARAMA`'ya da yaz.
- **Kılavuz PDF'i her sürümde yenilenmez; yalnızca kullanıcı isteyince** `python tools/kilavuz.py` ile yeniden üret (yeni panelin açıklaması `METIN`'e yazılmalı).
- Şifreler `keyring` ile saklanır, asla diske ya da log'a yazılmaz.
- Her değişiklikten sonra `python -m pytest -q` çalıştır. Yeni hesap ya da ayrıştırıcı kuralına test ekle. Testi nereye yazacağını aşağıdaki haritadan bul. GitHub da her PR'da çalıştırır (`.github/workflows/testler.yml`): geçmeden birleştirme.
- Gerçek mail örnekleri `tests/fixtures/mails/` altına **anonimleştirilmiş** olarak konur (isim, kart numarası, hesap bilgisi silinmiş).
- Güncelleme zip'siz (`app/updater.py`): en yeni sürümün imzalı dosya listesi (`dosyalar.txt`, `tools/surum_listesi.py`; gizli anahtar GitHub Secrets'ta `GUNCELLEME_ANAHTARI`) okunur ve `updater.ACIK_ANAHTAR` ile doğrulanır, yerelde farklı olan dosyalar doğrudan depodan indirilir (özetiyle doğrulanır). Önceki dosyalar `yedek/`e alınır: kurulum yarım kalırsa `updater.install`, yeni sürüm yüklenemezse `run.py` geri koyar; açılınca `main.py` siler. `run.py` bu yüzden yalnızca standart kütüphaneyle çalışır. Paket sürümleri `requirements.txt`'te sabittir. Yalnızca `updater.SYNC` içindeki yollar güncellenir; kullanıcıya gitmesi gereken yeni bir kök dosya eklersen oraya da ekle. `.bat` dosyaları depoda CRLF kalır (`.gitattributes`). Sürüm `main`'e birleştirmede kendiliğinden yükselir ve etiketlenir (yama numarası; `.github/workflows/release.yml`). Elle etiket atma. Büyük sürüm için PR'da `app/__init__.py` içindeki `VERSION` değerini yükselt.

## Test haritası

Yeni test **konusu en yakın dosyaya** yazılır, en son eklenen dosyaya değil. Sıra:

1. Değişen dosyanın satırını bul. Aynı davranışı deneyen test varsa yenisini açma: o teste satır ya da `parametrize` örneği ekle.
2. Yoksa o dosyada, konusu en yakın testin yanına yeni test yaz.
3. Yeni test dosyası yalnızca hiçbir satıra uymayan yeni bir konu için açılır ve buraya yazılır. Hata düzeltmesinin testi de konusunun dosyasına gider ("hata düzeltme" dosyası açılmaz).

| Test dosyası | Konusu | Denediği kod |
|---|---|---|
| `test_ayristirici.py` | tutar ve tarih okuma, banka maili ve ekstre metni (veritabanı yok) | `parsers/garanti.py`, `parsers/garanti_ekstre.py`, `data/money.py` |
| `test_mail.py` | mailin veritabanına işlenmesi: çift kayıt, silinen kayıt, ekstre, hesap hareketi | `mail/sync.py`, `mail/imap_client.py` |
| `test_hesap.py` | ay özeti, maaş, nakit, kart borcu ve limiti, taksit, kredi, avans, etiket kuralı | `data/calc.py`, `data/db.py`, `ekranlar/borclar.py` |
| `test_kisi.py` | kişiler: borç, bölme, kişiye taşıma, döküm | `data/calc.py`, `ekranlar/kisiler.py` |
| `test_plan_takip.py` | nakit akışı, takvim, senaryo, borç kapatma, bütçe, abonelik, iade, uyarı | `data/tahmin.py`, `data/takip.py`, `ekranlar/plan.py` |
| `test_analiz.py` | Analiz, Varlıklar, Grafikler, Rapor; etiket öğrenme; kur | `data/analiz.py`, `data/grafikler.py`, `share/rapor.py`, `kur.py`, `ekranlar/analiz.py`, `ekranlar/varliklar.py` |
| `test_yedek.py` | Excel, paylaşım dosyası, banka dökümü aktarma, yedek ve geri yükleme, silmeyi geri alma, açılış parolası ve şifreli veri | `share/excel_export.py`, `share/share_file.py`, `share/banka_dosyasi.py`, `data/kasa.py`, `ekranlar/yedek.py` |
| `test_arayuz.py` | sayfalar, menü, pencereler, hatırlanan görünüm ayarları, örnek veriyle gezme, yöntemlerin korumaları | `kopru.py`, `data/ornek.py`, `ekranlar/ortak.py`, `ekranlar/buay.py`, `ekranlar/kayitlar.py`, `ekranlar/sistem.py` |
| `test_ortak.py` | arayüz dosyalarının (css / js) denetimi; bu haritanın denetimi | `arayuz/` |
| `test_theme.py` | temalar, ortak galeri, yazı tipi, duvar kağıdı sunucusu, sahne görseli, renk uyumu | `theme/tema.py`, `theme/gallery.py`, `theme/duvar.py`, `theme/sahne.py`, `theme/renk_uyumu.py`, `theme/yazitipi.py`, `ekranlar/tema.py` |
| `test_kurulum.py` | kurulum, kısayol, güncelleme, kaldırma, Windows kaydı, sürüm numarası | `updater.py`, `windows_kaydi.py`, `main.py`, `paths.py`, `secrets_store.py` |

Ortak hazırlık (`db`, örnek kayıtlı `k`) `tests/conftest.py`'de, birden çok dosyanın kullandığı örnek mail ve kayıtlar `tests/ornekler.py`'de: dosyada yeniden yazma. Haritada olmayan test dosyası ya da `app/` modülü `test_ortak.py`'yi düşürür.

## Sıradaki işler

1. Ekstre ayrıştırıcı gerçek Garanti ekstresiyle doğrulandı (v0.1.1); başka kart tiplerinin (Shop&Fly, Miles&Smiles) ekstreleri gelirse `tests/fixtures/mails` örneğiyle test et.
2. Tahmin ve uyarılar gerçek veriyle denendikten sonra eşikleri (zam %10, anomali 3 kat, iade 14 gün) gözden geçir.
3. Yapı Kredi ve Papara mail ayrıştırıcıları (dökümleri dosyadan aktarılabiliyor).
