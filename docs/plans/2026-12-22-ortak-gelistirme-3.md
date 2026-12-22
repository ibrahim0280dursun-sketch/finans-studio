# Finans Studio içerik düzeni: uygulama planı (3. adım)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Amaç:** Her panel adının söylediği sayfada dursun: taksit tarihleri ve ekstre geçmişi Borçlar'da, bütün dışa aktarma Analiz > Rapor'da. Başlıksız dört ana liste başlık alsın.

**Mimari:** Panel taşımak, `Kopru._s_<sayfa>` içindeki veri satırını ve `SAYFA.<sayfa>` içindeki `kart(...)` çağrısını birlikte öteki sayfaya almaktır. Hesap kodu (`app/data/`) değişmez. Taşınan panelin hatırlanan boyu ve sütun genişlikleri tek yerde, `Kopru._olculer` içinde yeni adına çevrilir.

**Araçlar:** Python 3.11+, düz HTML / CSS / JS. Yeni paket yok.

**Tasarım:** `rgb-studio-main/docs/superpowers/specs/2026-12-22-ortak-gelistirme-design.md`, 3. bölüm. Bu adım RGB Studio'yu değiştirmediği için plan burada durur; tasarımdaki bağlantısı 4. adımın RGB dalında eklenir (yalnızca belge için RGB sürümü çıkmasın).

## Başlangıç
- `claude/icerik-duzeni` dalı açık (bu plan orada). `git status --short` boş olmalı.
- Kod değişmeden önce Görev 4'teki "önce" ölçümlerini ve ekran görüntülerini al.

## Genel kurallar
- Kopya klasör ya da worktree açma. Gerçek veriye dokunma: `tools/arayuz_dene.py` ve testler geçici klasörde çalışır.
- Sayfa kimlikleri (`borclar`, `kartlar`, `takvim`, `kesinti`, `ayarlar`) ve ayar adları değişmez.
- Rakamlar değişmez; `app/data/` altında satır değişmez.
- `ortak.css`'e dokunulmaz.
- Aynı satırdaki düğmeler eşit boyda; satırında tek kalan düğme dar ekranda satırı doldurur.
- Arayüz yazıları, yorumlar ve commit mesajları Türkçe. Sürüm numarasına dokunma, kılavuz PDF'ini üretme.
- Commit kimliği: `git -c user.name="Claude" -c user.email="noreply@anthropic.com"`.
- PR açmak serbest, birleştirmek İbrahim'in ayrı onayına bağlı.

## Review Focus
1. Hiç kart yokken `_s_kartlar` erken döner: ekstre geçmişi yine gelmeli, sayfa hata vermemeli (Görev 1).
2. Elle uzatılmış ya da sütunu ayarlanmış panel taşınınca ölçüsü kaybolmamalı; sonradan sıfırlanınca eski ölçü geri gelmemeli (Görev 1).
3. Taksit tarihleri Borçlar'da da üstteki seçili aya göre değişmeli; "12 ay" tablosunda tıklanan aya göre değil (Görev 1).
4. Rapor sayfasında ay değişince Excel düğmesi yeni ayı yazmalı ve o ayı aktarmalı (Görev 2).
5. Üst çubuktaki düğme kalkınca program açılışta hata vermemeli: `basla()` ona olay bağlıyor (Görev 2).

---

### Görev 1: Taksit tarihleri ve ekstre geçmişi yeni sayfalarında

**Dosyalar:**
- Değişir: `app/kopru.py` (`_s_borclar`, `_s_kartlar`, `_s_takvim`, `_olculer`), `app/arayuz/sayfalar.js` (`SAYFA.borclar`, `SAYFA.kartlar`, `SAYFA.takvim`), `tools/kilavuz.py` (`METIN`)
- Test: `tests/test_arayuz.py`

**Arayüzler:**
- `sayfa("borclar")` artık `tarihler` döndürür, `ekstreler` döndürmez.
- `sayfa("kartlar")` artık `ekstreler` döndürür. `sayfa("takvim")` `tarihler` döndürmez.
- `TASINAN: dict[str, str]` (`app/kopru.py`, eski ölçü adı → yeni ad).

- [ ] **1. Kalacak testleri yaz:**

```python
def test_tasinan_panellerin_verisi_yeni_sayfada(k):
    k._db.add_statement("e1", "1234", "kredi", "2026-11-25", "2026-12-05", 1480000, 300000, "1", "m1", None, None)
    borclar, kartlar, takvim = (k.sayfa(s, 2026, 12, {}) for s in ("borclar", "kartlar", "takvim"))
    assert [r[0] for r in borclar["tarihler"]["s"]] == ["TELEFON"] and "ekstreler" not in borclar
    assert [r[0] for r in kartlar["ekstreler"]["s"]] == ["**** 1234"]
    assert "tarihler" not in takvim
    ay = lambda y, m, **sec: k.sayfa("borclar", y, m, sec)["tarihler"]["s"][0][2]
    assert ay(2026, 12) == ay(2026, 12, ay=3) != ay(2027, 2)        # üstteki aya bağlı, tablodaki aya değil


def test_kart_yokken_ekstre_gecmisi(tmp_path):
    db = Database(tmp_path / "bos.db")
    assert Kopru(db).sayfa("kartlar", 2026, 12, {})["ekstreler"]["s"] == []
    db.close()


def test_tasinan_panelin_olcusu_korunur(k):
    k._db.set_setting("paneller", json.dumps({"takvim:Taksitlerde tarih ve tutarlar": 300, "borclar:liste": 200}))
    k._db.set_setting("sutunlar", json.dumps({"borclar:ekstreler": [90, 80]}))
    assert k.durum()["paneller"] == {"borclar:Taksitlerde tarih ve tutarlar": 300, "borclar:liste": 200}
    assert k.durum()["sutunlar"] == {"kartlar:ekstreler": [90, 80]}
    k.panel("borclar:Taksitlerde tarih ve tutarlar", None)
    assert k.durum()["paneller"] == {"borclar:liste": 200}          # sıfırlanınca eskisi geri gelmez
```

- [ ] **2. Çalıştır:** `.venv/Scripts/python.exe -m pytest -q tests/test_arayuz.py` → üç yeni test kalır.
- [ ] **3. Python:** `tarihler` satırını `_s_takvim`'den `_s_borclar`'a, `ekstreler` satırını `_s_borclar`'dan `_s_kartlar`'ın ilk `out` sözlüğüne taşı (erken dönüşten önce). `_olculer`, okunan sözlükte `TASINAN`'daki eski adı yenisine çevirir; yeni ad zaten varsa o kalır, eski ad silinir:

| Eski ad | Yeni ad |
|---|---|
| `takvim:Taksitlerde tarih ve tutarlar` | `borclar:Taksitlerde tarih ve tutarlar` |
| `takvim:tarihler` | `borclar:tarihler` |
| `borclar:Kart ekstreleri geçmişi` | `kartlar:Kart ekstreleri geçmişi` |
| `borclar:ekstreler` | `kartlar:ekstreler` |

- [ ] **4. Sayfa:** "Taksitlerde tarih ve tutarlar" Borçlar > Genel'de "Ayın ödemeleri" ile "Borcun azalışı" arasına, "Kart ekstreleri geçmişi" Kredi kartları'nın en altına gelir. `kart(...)` çağrıları olduğu gibi taşınır; ekstre tablosu boşken "Henüz ekstre gelmedi" yazar.
- [ ] **5. Kılavuz metni:** `METIN`'de iki açıklama aynı sayfalara taşınır.
- [ ] **6. Çalıştır:** `.venv/Scripts/python.exe -m pytest -q` → hepsi geçer.
- [ ] **7. Commit:** `Taksit tarihleri Borçlar'da, ekstre geçmişi Kredi kartları'nda`

### Görev 2: Rapor sayfası

**Dosyalar:**
- Değişir: `app/kopru.py` (`EKRANLAR`, `_s_kesinti`, `_s_ayarlar`, `TASINAN`), `app/arayuz/index.html`, `app/arayuz/kopru.js` (`basla`), `app/arayuz/sayfalar.js` (`SAYFA.kesinti`, `SAYFA.ayarlar`), `app/share/excel_export.py` (docstring), `tools/kilavuz.py`
- Test: `tests/test_tek_tanim.py`, `tests/test_arayuz.py`

**Arayüzler:**
- Kullanır: Görev 1'in `TASINAN`'ı (satır eklenir: `ayarlar:Excel` → `kesinti:Excel`).
- `sayfa("kesinti")` artık `otomatik_excel: bool` da döndürür, `sayfa("ayarlar")` döndürmez.

- [ ] **1. Kalacak testleri yaz** (`test_arayuz.py` başına `from pathlib import Path`):

```python
# test_tek_tanim.py, test_her_sayfa_menude_bir_ekranda içine
    assert dict(SAYFALAR)["kesinti"] == "Rapor"

# test_arayuz.py
def test_excel_yalnizca_raporda(k):
    assert k.sayfa("kesinti", 2026, 12)["otomatik_excel"] is True and "otomatik_excel" not in k.sayfa("ayarlar", 2026, 12)
    k.ayar("otomatik_excel", False)
    assert k.sayfa("kesinti", 2026, 12)["otomatik_excel"] is False
    arayuz = Path(kurulum.APP_DIR, "app", "arayuz")
    assert 'id="excel"' not in (arayuz / "index.html").read_text(encoding="utf-8")
    assert '$("excel")' not in (arayuz / "kopru.js").read_text(encoding="utf-8")
    assert (arayuz / "sayfalar.js").read_text(encoding="utf-8").count('yap("excel"') == 1
```

- [ ] **2. Çalıştır:** `.venv/Scripts/python.exe -m pytest -q tests/test_tek_tanim.py tests/test_arayuz.py` → 2 test kalır.
- [ ] **3. Uygula:**
  - Sekmenin adı "Rapor". Panellerin sırası: Rapor, Excel, Vergi ve kesintiler.
  - "Excel" paneli Sistem'den olduğu gibi gelir: seçili ayı aktaran düğme ve "Her ay başında önceki ayı otomatik aktar" kutusu.
  - Rapor panelinde de "Excel" düğmesi olduğu için ikisinin farkı yazılır. Rapor: "Analiz ekranının özeti." mevcut PDF cümlesinin başına. Excel: "Ayın kayıtları, borçları ve kişi hareketleri, ayrı sayfalarda."
  - Üst çubuktaki "Excel'e aktar" düğmesi, ona ayrılan boşluk ögesi (`#ust .esnek`) ve `basla()` içindeki olay satırı silinir. `Kopru.excel` kalır.
  - `excel_export.py`'de "Ayarlarda açıksa" → "Ayar açıksa".
  - `METIN`: "Analiz: Rapor"; "Excel" açıklaması `ayarlar`'dan `kesinti`'ye taşınır.
- [ ] **4. Çalıştır:** aynı komut → geçer.
- [ ] **5. Commit:** `Excel ve rapor tek yerde: Analiz > Rapor`

### Görev 3: Ana listelerin başlıkları ve belgeler

**Dosyalar:**
- Değişir: `app/arayuz/sayfalar.js` (dört `kart("", ...)`), `README.md`, `CLAUDE.md`, `docs/specs/2026-12-07-finans-studio-design.md`
- Test: `tests/test_tek_tanim.py`

- [ ] **1. Kalacak testi yaz:**

```python
def test_her_panelin_basligi_var():
    js = (Path(__file__).resolve().parents[1] / "app" / "arayuz" / "sayfalar.js").read_text(encoding="utf-8")
    assert 'kart(""' not in js
    for ad in ("Taksitler ve krediler", "Krediler", "Kişiler", "Kayıtlar"):       # kayıt adı "liste": uzatılmış boy kaybolmasın
        assert f'kart({{ baslik: "{ad}", ad: "liste" }}' in js, ad
```

- [ ] **2. Çalıştır:** `.venv/Scripts/python.exe -m pytest -q tests/test_tek_tanim.py` → 1 test kalır.
- [ ] **3. Uygula:** Borçlar "Taksitler ve krediler", Krediler "Krediler", Kişiler "Kişiler", Kayıtlar "Kayıtlar".
- [ ] **4. Belgeler:**
  - `README.md` ekran tablosu: Borçlar (taksit tarihleri; ekstre geçmişi Kredi kartları'nda), Analiz ("*Rapor:* ayı Excel'e aktarma, Excel / CSV / PDF raporu, vergi ve faiz"), Sistem satırından "Excel" çıkar.
  - Tasarım belgesi: "Ekranlar" satırında "Kesintiler ve rapor" → "Rapor"; 11b'de "Sistem'de ve araç çubuğunda" → "Analiz > Rapor'da"; "6. Sistem" satırına dokunma.
  - `CLAUDE.md` "Panel" kuralı: paneli başka sayfaya taşırsan ölçüsünün eski adını `kopru.TASINAN`'a ekle.
- [ ] **5. Çalıştır:** `.venv/Scripts/python.exe -m pytest -q` → 176 test geçer.
- [ ] **6. Commit:** `Ana listelerin başlığı var`

### Görev 4: Karşılaştır, ölç, PR'ı aç

- [ ] **1. Önce / sonra ölçümü**, beşer ölçümün ortancası, testlerle aynı anda değil: Bu Ay'ın çizimi (`rgb-studio-main/testler/arayuz_olc.py finans`), veri eklenen Borçlar > Genel'in çizimi (aynı araç, en ağır sayfa yerine `borclar` ile geçici ölçüm), açılış süresi ve boştaki bellek (gerçek pencere, `FINANS_STUDIO_HOME` ve `STUDIO_TEMALARI` geçici klasörde). %10'dan çok kötüleşen değer olursa nedenini bul ve İbrahim'e söyle.
- [ ] **2. Tarayıcıda dene** (`tools/arayuz_dene.py`), konsolda hata olmamalı:
  - 1320 x 860 ve 1000 x 640'ta Borçlar'ın üç sekmesi, Takvim, Rapor, Sistem, Kişiler, Kayıtlar: başlıklar ve düğmeler düzgün, yatay taşma yok
  - Rapor'da ay değiştir → düğme yeni ayı yazar; bas → o ayın dosyası geçici klasöre yazılır (denemede `os.startfile` boş işlevle değiştirilir, ekranda Excel açılmasın); kutuyu kapat, Bu Ay'a gidip dön → kapalı kalır
  - Taşınan paneli uzat, sayfayı değiştirip dön → boyu durur; çift tıkla → ilk hâli
- [ ] **3. Son denetim:** dalın tamamını ayrı bir denetçi inceler; Review Focus tek tek bakılır. Önemli bulgular düzeltilir, bütün testler yeniden çalışır.
- [ ] **4. PR:** önce / sonra tablosu ve denenmeyenlerle aç, birleştirmek için İbrahim'e sor.

## Bu adımda yok
- Panelleri kapatma, Finans'taki "?" ve açıklamaların ayrılması 4. adımdadır.
- Kılavuz PDF'i yenilenmez; paneller orada eski yerlerinde görünür.
- RGB Studio değişmez.
