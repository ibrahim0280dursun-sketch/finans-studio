# CLAUDE.md — Finans Studio

İbrahim'in kişisel finans masaüstü uygulaması. Python 3.11+ ve PySide6 ile yazılıyor, Windows'ta çalışıyor. Kullanıcı Türkçe konuşur; arayüz metinleri ve commit mesajları Türkçe.

## Tasarım

`docs/specs/2026-12-07-finans-studio-design.md` belgesindeki kararlar esastır. Değişiklik gerekirse önce o belgeyi güncelle.

## Yapı

- `app/data/` → SQLite (`db.py`), hesaplar (`calc.py`), para/tarih (`money.py`). Tutarlar **kuruş (int)**, tarihler **ISO metin**.
- `app/mail/` → IMAP (salt okunur) ve maillerin veritabanına işlenmesi (`sync.py`, ağdan bağımsız, test edilebilir).
- `app/parsers/garanti_ekstre.py` → ekstre PDF'i, Paracard hesap özeti ve para transferi maili. Satır toplamı ekstredeki dönem borcunu tutmalı (testte kontrol ediliyor).
- `app/parsers/garanti.py` → anlık işlem bildirimi ayrıştırıcı ve maildeki kullanılabilir limit (`parse_limit`). Emin değilse `None` döner, mail "incelenecek" listesine düşer. Günlük özet mailleri işlem olarak sayılmaz. Ekstre satırı, anlık mailden eklenmiş aynı işlemi çiftlemez (`sync.py`).
- `app/share/` → Excel'e aktarma, `.fstudio` paylaşım dosyası.
- `app/theme/` → paletten QSS üretir. Arayüzden bağımsızdır, RGB Studio ile ortak kullanılabilir.
- `app/ui/` → PySide6 ekranları. Veri değişince sayfa `changed` sinyali yayar, ana pencere yeniler. Kredi kartları ve Krediler (avans hesabı dahil) `pages_kredi.py`, bölme/limit pencereleri `dialogs_kredi.py`.
- Kişilere bölme `splits` tablosundadır (işlem / taksit / kredi). Taksit ve kredide pay aylıktır; kalan kısım kullanıcınındır. Kişi borcu, 12 aylık plan ve ileriye dönük borç `calc.py` içinde paylardan hesaplanır.

## Kurallar

- Gmail'de **asla** yazma işlemi yapma (readonly select + `BODY.PEEK`). Banka maillerine dokunulmaz.
- SQLite bağlantısı yalnızca ana iş parçacığında kullanılır. Ağ işleri `QThread` içinde yapılır, sonuç sinyalle döner.
- Şifreler `keyring` ile saklanır, asla diske ya da log'a yazılmaz.
- Her değişiklikten sonra `python -m pytest -q` çalıştır. Yeni hesap ya da ayrıştırıcı kuralına test ekle.
- Gerçek mail örnekleri `tests/fixtures/mails/` altına **anonimleştirilmiş** olarak konur (isim, kart numarası, hesap bilgisi silinmiş).
- Uygulama kendini Release'teki kaynak zip'inden günceller (`app/updater.py`, RGB Studio ile aynı yöntem); exe paketi yok. Sürüm `main`'e birleştirmede kendiliğinden yükselir ve etiketlenir (yama numarası; `.github/workflows/release.yml`). Elle etiket atma. Büyük sürüm için PR'da `app/__init__.py` içindeki `VERSION` değerini yükselt.

## Sıradaki işler

1. Ekstre ayrıştırıcı gerçek Garanti ekstresiyle doğrulandı (v0.1.1); başka kart tiplerinin (Shop&Fly, Miles&Smiles) ekstreleri gelirse `tests/fixtures/mails` örneğiyle test et.
2. PDF özet çıktısı.
3. Yapı Kredi ve Papara ayrıştırıcıları.
