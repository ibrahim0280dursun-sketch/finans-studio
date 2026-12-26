"""SQLite veritabanı: tablolar ve temel kayıt işlemleri.

Tutarlar kuruş (int), tarihler 'YYYY-AA-GG' metin olarak tutulur.
"""

import functools
import json
import re
import shutil
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from app.data import kasa as kasa_

SCHEMA_VERSION = 1
PARSER_VERSION = 4  # artınca okunamamış mailler (3: ekstreler de, limit bilgisi için) yeniden çekilir

# İşlem türleri
HARCAMA = "harcama"        # kart harcaması
ODEME = "odeme"            # fatura, kira vb. ödeme
KART_ODEMESI = "kart_odemesi"  # kart borcunu ödeme (toplamlara katılmaz, çift sayım olmasın)
IADE = "iade"
GELIR = "gelir"
AKTARIM = "aktarim"   # kendi hesaplarım arası (toplamlara katılmaz)
TURLER = {
    HARCAMA: "Harcama",
    ODEME: "Ödeme",
    KART_ODEMESI: "Kart borcu ödemesi",
    IADE: "İade",
    GELIR: "Gelir",
    AKTARIM: "Hesaplarım arası",
}
# Harcama mailinden işyeri okunamadığında açıklamaya düşen konu satırı: sonraki çekmede tamamlanır
ADSIZ_HARCAMA = "Kredi Kartı Harcama Uyarısı"

# Pay (bölme) hedefleri: tutarın kimin ne kadarı olduğu
PAY_ISLEM = "islem"     # transactions.id; pay = işlemin bu kişiye düşen kısmı
PAY_TAKSIT = "taksit"   # installment_plans.id; pay = her taksitten düşen aylık kısım
PAY_KREDI = "kredi"     # loans.id; pay = her kredi taksitinden düşen aylık kısım
PAY_HEDEFLERI = (PAY_ISLEM, PAY_TAKSIT, PAY_KREDI)

# Avans hesabı hareketleri
AVANS_KULLANIM = "kullanim"  # borç artar
AVANS_ODEME = "odeme"        # borç düşer

# Kişi hareketi türleri
VERDIM = "verdim"   # kişiye para verdim -> borcu artar
ALDIM = "aldim"     # kişiden geri aldım -> borcu düşer

SCHEMA = """
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL DEFAULT '#8b5cf6',
    kind TEXT NOT NULL DEFAULT 'her_ikisi'
);
CREATE TABLE IF NOT EXISTS tag_rules (
    id INTEGER PRIMARY KEY,
    pattern TEXT NOT NULL,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    priority INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT '#22c55e',
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS installment_plans (
    id INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    total_kurus INTEGER NOT NULL,
    count INTEGER NOT NULL,
    monthly_kurus INTEGER NOT NULL,
    first_date TEXT NOT NULL,
    card TEXT,
    person_id INTEGER REFERENCES people(id) ON DELETE SET NULL,
    tag_id INTEGER REFERENCES tags(id) ON DELETE SET NULL,
    mail_id TEXT UNIQUE,
    note TEXT,
    purchase_date TEXT
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY,
    uid TEXT NOT NULL UNIQUE,
    date TEXT NOT NULL,
    description TEXT NOT NULL,
    amount_kurus INTEGER NOT NULL,
    kind TEXT NOT NULL,
    card TEXT,
    source TEXT NOT NULL DEFAULT 'elle',
    mail_id TEXT UNIQUE,
    tag_id INTEGER REFERENCES tags(id) ON DELETE SET NULL,
    person_id INTEGER REFERENCES people(id) ON DELETE SET NULL,
    plan_id INTEGER REFERENCES installment_plans(id) ON DELETE SET NULL,
    shared_from TEXT,
    note TEXT,
    hesap_no TEXT
);
CREATE TABLE IF NOT EXISTS silinenler (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,
    description TEXT NOT NULL,
    amount_kurus INTEGER NOT NULL,
    kind TEXT NOT NULL,
    card TEXT,
    source TEXT NOT NULL,
    mail_id TEXT NOT NULL,
    hesap_no TEXT
);
CREATE INDEX IF NOT EXISTS ix_tx_date ON transactions(date);
CREATE TABLE IF NOT EXISTS loans (
    id INTEGER PRIMARY KEY,
    bank TEXT NOT NULL DEFAULT 'Garanti BBVA',
    description TEXT NOT NULL,
    principal_kurus INTEGER NOT NULL DEFAULT 0,
    monthly_kurus INTEGER NOT NULL,
    term_count INTEGER NOT NULL,
    first_date TEXT NOT NULL,
    note TEXT
);
CREATE TABLE IF NOT EXISTS person_moves (
    id INTEGER PRIMARY KEY,
    uid TEXT NOT NULL UNIQUE,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    amount_kurus INTEGER NOT NULL,
    kind TEXT NOT NULL,
    method TEXT NOT NULL DEFAULT 'nakit',
    note TEXT
);
CREATE TABLE IF NOT EXISTS review_mails (
    id INTEGER PRIMARY KEY,
    mail_id TEXT NOT NULL UNIQUE,
    date TEXT,
    subject TEXT,
    body TEXT,
    status TEXT NOT NULL DEFAULT 'bekliyor'
);
CREATE TABLE IF NOT EXISTS card_statements (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,
    card TEXT,
    card_type TEXT NOT NULL DEFAULT 'kredi',
    cut_date TEXT,
    due_date TEXT,
    total_kurus INTEGER,
    min_kurus INTEGER,
    statement_no TEXT,
    mail_id TEXT
);
CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY,
    card TEXT NOT NULL UNIQUE,
    name TEXT,
    card_type TEXT NOT NULL DEFAULT 'kredi',
    limit_kurus INTEGER,
    avail_kurus INTEGER,
    avail_date TEXT,
    avail_source TEXT,
    note TEXT
);
CREATE TABLE IF NOT EXISTS splits (
    id INTEGER PRIMARY KEY,
    target TEXT NOT NULL,
    target_id INTEGER NOT NULL,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    amount_kurus INTEGER NOT NULL,
    UNIQUE(target, target_id, person_id)
);
CREATE TABLE IF NOT EXISTS advance_accounts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    bank TEXT NOT NULL DEFAULT 'Garanti BBVA',
    limit_kurus INTEGER NOT NULL DEFAULT 0,
    monthly_rate REAL,
    note TEXT
);
CREATE TABLE IF NOT EXISTS advance_moves (
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES advance_accounts(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    amount_kurus INTEGER NOT NULL,
    kind TEXT NOT NULL,
    note TEXT,
    mail_id TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS account_balances (
    account TEXT NOT NULL,
    date TEXT NOT NULL,
    balance_kurus INTEGER NOT NULL,
    PRIMARY KEY(account, date)
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""

DEFAULT_TAGS = [
    ("Market", "#22c55e", "harcama"),
    ("Yemek", "#f97316", "harcama"),
    ("Yakıt", "#ef4444", "harcama"),
    ("Ulaşım", "#0ea5e9", "harcama"),
    ("Fatura", "#eab308", "odeme"),
    ("Kira", "#a855f7", "odeme"),
    ("Giyim", "#ec4899", "harcama"),
    ("Eğlence", "#6366f1", "harcama"),
    ("Sağlık", "#14b8a6", "harcama"),
    ("Kredi", "#9a5b34", "odeme"),
    ("Diğer", "#8a9a1f", "her_ikisi"),
    ("Alışveriş", "#f43f5e", "harcama"),
    ("Abonelik", "#8b5cf6", "harcama"),
    ("Eğitim", "#0891b2", "harcama"),
    ("Sigorta", "#3b5bb5", "odeme"),
    ("Transfer", "#06b6d4", "odeme"),
    ("Nakit Çekim", "#c9a27a", "harcama"),
]
# İlk sürümlerin birbirinden ayırt edilemeyen gri etiketleri; gri yalnızca "Etiketsiz"e kaldı
ESKI_GRI = {"Kredi": "#64748b", "Diğer": "#94a3b8", "Sigorta": "#78716c", "Nakit Çekim": "#a3a3a3"}

DEFAULT_RULES = [
    ("MIGROS", "Market"), ("A101", "Market"), ("BIM", "Market"), ("ŞOK", "Market"),
    ("CARREFOUR", "Market"), ("YEMEKSEPETI", "Yemek"), ("GETIR", "Yemek"),
    ("TRENDYOL YEMEK", "Yemek"), ("SHELL", "Yakıt"), ("OPET", "Yakıt"),
    ("PETROL OFISI", "Yakıt"), ("BP ", "Yakıt"), ("ISTANBULKART", "Ulaşım"),
    ("UBER", "Ulaşım"), ("TURKCELL", "Fatura"), ("VODAFONE", "Fatura"),
    ("TURK TELEKOM", "Fatura"), ("IGDAS", "Fatura"), ("ISKI", "Fatura"),
    ("ENERJISA", "Fatura"), ("CK BOGAZICI", "Fatura"),
    ("SPOTIFY", "Abonelik"), ("ECZANE", "Sağlık"),
    ("NETFLIX", "Abonelik"), ("DISNEY", "Abonelik"), ("YOUTUBE", "Abonelik"),
    ("AMAZONPRIME", "Abonelik"), ("ANTHROPIC", "Abonelik"), ("GOOGLE", "Abonelik"),
    ("UBER EATS", "Yemek"), ("TRENDYOL", "Alışveriş"), ("HEPSIBURADA", "Alışveriş"),
    ("HEPSIPAY", "Alışveriş"), ("AMAZON", "Alışveriş"), ("N11", "Alışveriş"),
    ("TEMU", "Alışveriş"), ("PETROL", "Yakıt"), ("ISTANBULKART", "Ulaşım"),
    ("PTT AVM", "Alışveriş"), ("GETMOBIL", "Alışveriş"), ("DENTA", "Sağlık"),
    ("HASTANE", "Sağlık"), ("AÖF", "Eğitim"), ("KITAP", "Eğitim"), ("EUREKO", "Sigorta"),
    ("SIGORTA", "Sigorta"), ("MASTERPASS FATUR", "Fatura"), ("HAVALE", "Transfer"),
    ("NAKIT CEKIM", "Nakit Çekim"), ("GIDA", "Market"), ("MUZE", "Eğlence"),
]


def new_uid() -> str:
    return uuid.uuid4().hex


def bellekli(f):
    """Okuma sonucunu veritabanı değişene kadar saklar: bir ekran aynı listeyi onlarca kez ister. İlk parametre `db`.
    Dönen liste / sözlük ortaktır, çağıran değiştirmemeli; bugünün tarihine göre değişen hesapta kullanma."""
    @functools.wraps(f)
    def sarili(db, *a, **k):
        surum = db._surum()
        if surum != db._bellek_surum:
            db._bellek, db._bellek_surum = {}, surum
        anahtar = (f, a, tuple(sorted(k.items())))
        if anahtar not in db._bellek:
            sonuc = f(db, *a, **k)
            if db._surum() != surum:        # okurken yazıldı (ör. cards() yeni kart ekledi): bir dahaki sefere saklanır
                return sonuc
            db._bellek[anahtar] = sonuc
        return db._bellek[anahtar]
    return sarili


class _Baglanti(sqlite3.Connection):
    """commit'ten sonra şifreli dosyayı da yazdırır (Database._sakla)."""
    yazinca = None

    def commit(self):
        super().commit()
        if self.yazinca:
            self.yazinca()


class Database:
    """kasa verilirse veritabanı bellekte durur, her commit'te bütünüyle şifrelenip `path`e yazılır: şifresiz hali diske
    hiç inmez. shortcut: her yazmada bütün dosya; veri on MB'ları geçerse yavaşlar, o zaman yazmayı seyrelt."""

    def __init__(self, path: str | Path, kasa: "kasa_.Kasa | None" = None, veri: bytes | None = None):
        self.path, self.kasa = Path(path), kasa
        self.conn = sqlite3.connect(":memory:" if kasa else str(self.path), check_same_thread=False, factory=_Baglanti)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._bellek, self._bellek_surum = {}, None       # bellekli() sonuçları
        if kasa:
            if veri is not None:
                self._doldur(veri)
            self._iz, self._yazilan = self._dosya_izi(), self.conn.total_changes
            self.conn.yazinca = self._sakla
        self._init()
        if kasa and self._iz is None:
            self._sakla(True)

    def _doldur(self, veri: bytes):
        k = sqlite3.connect(":memory:")
        try:
            k.deserialize(veri)
            k.backup(self.conn)
        finally:
            k.close()

    def _dosya_izi(self):
        try:
            s = self.path.stat()
        except FileNotFoundError:
            return None
        return s.st_mtime_ns, s.st_size

    def _sakla(self, zorla=False):
        """Şifreli dosyayı yazar. Yazılamazsa hata verir; değişiklik bellekte kalır ve sonraki kayıtta yeniden denenir."""
        if self.kasa is None or not zorla and self.conn.total_changes == self._yazilan:
            return
        n = self.conn.total_changes
        if self._dosya_izi() not in (None, self._iz):        # ikinci pencere: onun yazdıkları ezilmesin
            raise OSError("Veri başka bir Finans Studio penceresinde değişti, bu değişiklik kaydedilmedi. Bu pencereyi kapatıp yeniden aç.")
        kasa_.dosya_yaz(self.path, self.kasa.kapat(self.conn.serialize()))
        self._iz, self._yazilan = self._dosya_izi(), n

    def _surum(self):
        """Her yazmada değişir: bu bağlantının yazdıkları, başka bağlantınınkiler."""
        return self.conn.total_changes, self.conn.execute("PRAGMA data_version").fetchone()[0]

    # ---------- kurulum ----------
    def _init(self):
        self.conn.executescript(SCHEMA)
        if self.get_setting("schema_version") is None:
            self.set_setting("schema_version", str(SCHEMA_VERSION))
            for name, color, kind in DEFAULT_TAGS:
                self.conn.execute(
                    "INSERT OR IGNORE INTO tags(name,color,kind) VALUES (?,?,?)",
                    (name, color, kind))
            for pattern, tag in DEFAULT_RULES:
                tag_id = self.tag_id_by_name(tag)
                if tag_id:
                    self.conn.execute(
                        "INSERT INTO tag_rules(pattern,tag_id,priority) VALUES (?,?,0)",
                        (pattern, tag_id))
            self.conn.commit()
        self._migrate()

    def _migrate(self):
        """Sürüm yükseltmelerinde eksik etiket/kuralları ekler, gerekiyorsa mailleri yeniden çektirir."""
        for name, color, kind in DEFAULT_TAGS:
            self.conn.execute("INSERT OR IGNORE INTO tags(name,color,kind) VALUES (?,?,?)", (name, color, kind))
        if self.get_setting("gri_etiketler") is None:           # bir kez: kullanıcının sonradan seçtiği griye dokunulmaz
            yeni = {name: color for name, color, _k in DEFAULT_TAGS}
            for name, eski in ESKI_GRI.items():
                self.conn.execute("UPDATE tags SET color=? WHERE name=? AND lower(color)=?", (yeni[name], name, eski))
            self.set_setting("gri_etiketler", "1")
        existing = {_norm(r["pattern"]) for r in self.conn.execute("SELECT pattern FROM tag_rules")}
        for pattern, tag in DEFAULT_RULES:
            if _norm(pattern) not in existing:
                tag_id = self.tag_id_by_name(tag)
                if tag_id:
                    self.conn.execute("INSERT INTO tag_rules(pattern,tag_id,priority) VALUES (?,?,0)",
                                      (pattern, tag_id))
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(installment_plans)")}
        if "mail_id" not in cols:
            self.conn.execute("ALTER TABLE installment_plans ADD COLUMN mail_id TEXT")
            self.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_plan_mail ON installment_plans(mail_id)")
        if "purchase_date" not in cols:                 # elle girilen taksitte alışveriş günü; boşsa ilk taksit günüdür
            self.conn.execute("ALTER TABLE installment_plans ADD COLUMN purchase_date TEXT")
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(card_statements)")}
        for col in ("limit_kurus", "avail_kurus"):
            if col not in cols:
                self.conn.execute(f"ALTER TABLE card_statements ADD COLUMN {col} INTEGER")
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(cards)")}
        # hesap_no: kaydın eşleştiği günlük hesap hareketi; bir kayıt ikinci bir harekete sayılmaz
        if "hesap_no" not in {r[1] for r in self.conn.execute("PRAGMA table_info(transactions)")}:
            self.conn.execute("ALTER TABLE transactions ADD COLUMN hesap_no TEXT")
        if "hidden" not in cols:
            self.conn.execute("ALTER TABLE cards ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
            self.conn.execute("ALTER TABLE cards ADD COLUMN shared_with TEXT")   # limiti ortak kart; 'ayri': ortak değil
        old_parser = int(self.get_setting("ayristirici_surum", "1") or 1)
        if old_parser < 4:
            ad = self.get_setting("kullanici_adi") or ""      # kendi hesabına giden havale ödeme değildir
            for r in self.conn.execute("SELECT id, description FROM transactions WHERE source='mail' AND kind=? "
                                       "AND description LIKE 'Havale → %'", (ODEME,)).fetchall():
                if isim_uyar(ad, r["description"][9:]):
                    self.conn.execute("UPDATE transactions SET kind=? WHERE id=?", (AKTARIM, r["id"]))
        if old_parser < 3:
            # Ekstre mailleri bir kez daha okunur: kart limiti ve kullanılabilir limit alınır.
            # Satırlar ve taksitler anahtarlı olduğundan çift kayıt oluşmaz.
            self.conn.execute("DELETE FROM review_mails WHERE status='islendi' AND "
                              "(subject LIKE '%kstre%' OR subject LIKE '%Hesap Özeti%')")
        if old_parser < PARSER_VERSION:
            # Eski sürümün okuyamadığı mailler silinir; bir sonraki çekmede yeniden okunur.
            self.conn.execute("DELETE FROM review_mails WHERE status='bekliyor'")
            self.conn.execute("DELETE FROM settings WHERE key='son_mail_cekme'")
            self.conn.execute("INSERT INTO settings(key,value) VALUES('ayristirici_surum',?) "
                              "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(PARSER_VERSION),))
        self.conn.commit()

    def backup(self, target_dir: Path, koru: Path | None = None) -> Path:
        """koru: geri yüklenecek yedek; en eskisi olsa da silinmez."""
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = target_dir / f"finans-{stamp}{'.kasa' if self.kasa else '.db'}"
        self.conn.commit()
        if self.kasa:
            kasa_.dosya_yaz(dest, self.kasa.kapat(self.conn.serialize()))
        else:
            gecici = dest.with_suffix(".tmp")            # yarıda kalan yedek sağlam sanılmasın
            try:
                bck = sqlite3.connect(str(gecici))
                try:
                    self.conn.backup(bck)
                finally:
                    bck.close()
                gecici.replace(dest)
            finally:
                gecici.unlink(missing_ok=True)
        self._eski_yedekleri_sil(target_dir, koru)
        return dest

    def backup_copy(self, yedek: Path, klasor: Path, koru: Path | None = None) -> Path:
        """Alınmış yedeği ikinci klasöre kopyalar. Klasör yoksa (takılı olmayan USB) oluşturmaz, OSError verir."""
        hedef = klasor / yedek.name
        gecici = hedef.with_suffix(".tmp")           # yarıda kesilen kopya yedek sanılmasın
        try:
            shutil.copyfile(yedek, gecici)
            gecici.replace(hedef)
        finally:
            gecici.unlink(missing_ok=True)
        self._eski_yedekleri_sil(klasor, koru)
        return hedef

    @staticmethod
    def yedekler(klasor: Path) -> list[Path]:
        """Uygulamanın aldığı yedekler, eskiden yeniye (kullanıcının kendi adlandırdığı dosyalar girmez)."""
        ad = f"finans-{'[0-9]' * 8}-{'[0-9]' * 6}"
        return sorted([*klasor.glob(ad + ".db"), *klasor.glob(ad + ".kasa")])

    def _eski_yedekleri_sil(self, klasor: Path, koru: Path | None):
        """En fazla 10 yedek tutar."""
        for old in self.yedekler(klasor)[:-10]:
            if koru is None or old.resolve() != Path(koru).resolve():
                old.unlink(missing_ok=True)

    def restore(self, source: Path, icerik: bytes | None = None):
        """Yedeği yükler (icerik: şifreli yedeğin çözülmüş hali). Dosya sağlam bir Finans Studio yedeği değilse ValueError; mevcut veriye dokunulmaz."""
        if Path(source).resolve() == self.path.resolve():
            raise ValueError("Bu dosya zaten kullanılan veritabanı.")
        if not Path(source).is_file():
            raise ValueError("Yedek dosyası bulunamadı.")
        kaynak = sqlite3.connect(":memory:" if icerik is not None else f"{Path(source).resolve().as_uri()}?mode=ro", uri=True)
        try:
            if icerik is not None:
                kaynak.deserialize(icerik)
            tablolar = {r[0] for r in kaynak.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"transactions", "settings", "people"} <= tablolar or kaynak.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Bu dosya sağlam bir Finans Studio yedeği değil.")
            self.conn.commit()
            kaynak.backup(self.conn)
        except sqlite3.DatabaseError as e:
            raise ValueError(f"Yedek okunamadı: {e}") from None
        finally:
            kaynak.close()
        self._bellek, self._bellek_surum = {}, None
        self._init()                                # eski sürümün yedeğinde eksik tablo ve sütunlar tamamlanır
        self._sakla(True)

    def kopya(self) -> sqlite3.Connection:
        """Bütün verinin bellekteki kopyası (silmeyi geri almak için)."""
        k = sqlite3.connect(":memory:", check_same_thread=False)
        self.conn.commit()
        self.conn.execute("SELECT 1 FROM sqlite_master").fetchone()      # dosya kilitliyse burada hata verir; backup() sonsuza dek bekler
        self.conn.backup(k)
        return k

    def kopyaya_don(self, kopya: sqlite3.Connection):
        self.conn.execute("BEGIN IMMEDIATE")      # aynı nedenle
        self.conn.rollback()
        kopya.backup(self.conn)
        self._bellek, self._bellek_surum = {}, None
        self._sakla(True)

    def close(self):
        try:
            self._sakla()          # yazılamamış değişiklik kaldıysa son kez
        finally:
            self.kasa = None
            self.conn.close()

    # ---------- ayarlar ----------
    def get_setting(self, key: str, default=None):
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value):
        self.conn.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, None if value is None else str(value)))
        self.conn.commit()

    def get_json(self, key: str, default=None):
        raw = self.get_setting(key)
        if raw is None:
            return default
        try:
            return json.loads(raw)
        except ValueError:
            return default

    def set_json(self, key: str, value):
        self.set_setting(key, json.dumps(value, ensure_ascii=False))

    # ---------- etiketler ----------
    @bellekli
    def tags(self):
        return self.conn.execute("SELECT * FROM tags ORDER BY name COLLATE NOCASE").fetchall()

    def tag_id_by_name(self, name: str):
        row = self.conn.execute("SELECT id FROM tags WHERE name=?", (name,)).fetchone()
        return row["id"] if row else None

    def add_tag(self, name: str, color: str = "#8b5cf6", kind: str = "her_ikisi") -> int:
        cur = self.conn.execute("INSERT INTO tags(name,color,kind) VALUES (?,?,?)",
                                (name.strip(), color, kind))
        self.conn.commit()
        return cur.lastrowid

    def update_tag(self, tag_id: int, name: str, color: str, kind: str):
        self.conn.execute("UPDATE tags SET name=?, color=?, kind=? WHERE id=?",
                          (name.strip(), color, kind, tag_id))
        self.conn.commit()

    def delete_tag(self, tag_id: int):
        self.conn.execute("DELETE FROM tags WHERE id=?", (tag_id,))
        self.conn.commit()

    def rules(self):
        return self.conn.execute(
            "SELECT r.*, t.name AS tag_name FROM tag_rules r JOIN tags t ON t.id=r.tag_id "
            "ORDER BY r.priority DESC, length(r.pattern) DESC").fetchall()

    def add_rule(self, pattern: str, tag_id: int, priority: int = 0) -> int:
        cur = self.conn.execute("INSERT INTO tag_rules(pattern,tag_id,priority) VALUES (?,?,?)",
                                (pattern.strip(), tag_id, priority))
        self.conn.commit()
        return cur.lastrowid

    def delete_rule(self, rule_id: int):
        self.conn.execute("DELETE FROM tag_rules WHERE id=?", (rule_id,))
        self.conn.commit()

    def match_tag(self, description: str):
        text = _norm(description)
        for r in self.rules():
            kalip = _norm(r["pattern"])
            kisa = kalip.strip()
            # üç harfe kadar olanlar kelimenin içinde sayılmaz: ŞOK, SOKAK değildir
            if (re.search(rf"(?<![A-Z]){re.escape(kisa)}(?![A-Z])", text) if len(kisa) <= 3 else kalip in text):
                return r["tag_id"]
        return None

    def apply_rules_to_untagged(self) -> int:
        n = 0
        for row in self.conn.execute(
                "SELECT id, description FROM transactions WHERE tag_id IS NULL").fetchall():
            tag_id = self.match_tag(row["description"])
            if tag_id:
                self.conn.execute("UPDATE transactions SET tag_id=? WHERE id=?", (tag_id, row["id"]))
                n += 1
        self.conn.commit()
        return n

    # ---------- kişiler ----------
    @bellekli
    def people(self, include_inactive: bool = False):
        q = "SELECT * FROM people"
        if not include_inactive:
            q += " WHERE active=1"
        return self.conn.execute(q + " ORDER BY name COLLATE NOCASE").fetchall()

    def add_person(self, name: str, color: str = "#22c55e") -> int:
        cur = self.conn.execute("INSERT INTO people(name,color) VALUES (?,?)", (name.strip(), color))
        self.conn.commit()
        return cur.lastrowid

    def rename_person(self, person_id: int, name: str, color: str | None = None):
        if color:
            self.conn.execute("UPDATE people SET name=?, color=? WHERE id=?", (name.strip(), color, person_id))
        else:
            self.conn.execute("UPDATE people SET name=? WHERE id=?", (name.strip(), person_id))
        self.conn.commit()

    def archive_person(self, person_id: int, active: bool = False):
        """Kişi silinmez, arşivlenir; geçmiş kayıtlar korunur."""
        self.conn.execute("UPDATE people SET active=? WHERE id=?", (1 if active else 0, person_id))
        self.conn.commit()

    def add_person_move(self, person_id: int, date: str, amount_kurus: int, kind: str,
                        method: str = "nakit", note: str = "", uid: str | None = None) -> int:
        if kind not in (VERDIM, ALDIM):
            raise ValueError(kind)
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO person_moves(uid,person_id,date,amount_kurus,kind,method,note) "
            "VALUES (?,?,?,?,?,?,?)",
            (uid or new_uid(), person_id, date, abs(amount_kurus), kind, method, note))
        self.conn.commit()
        return cur.lastrowid

    @bellekli
    def person_moves(self, person_id: int | None = None):
        q = ("SELECT m.*, p.name AS person_name FROM person_moves m "
             "JOIN people p ON p.id=m.person_id")
        args = ()
        if person_id is not None:
            q += " WHERE m.person_id=?"
            args = (person_id,)
        return self.conn.execute(q + " ORDER BY m.date DESC, m.id DESC", args).fetchall()

    def delete_person_move(self, move_id: int):
        self.conn.execute("DELETE FROM person_moves WHERE id=?", (move_id,))
        self.conn.commit()

    # ---------- işlemler ----------
    def add_transaction(self, date: str, description: str, amount_kurus: int, kind: str = HARCAMA,
                        card: str | None = None, source: str = "elle", mail_id: str | None = None,
                        tag_id: int | None = None, person_id: int | None = None,
                        plan_id: int | None = None, note: str | None = None,
                        shared_from: str | None = None, uid: str | None = None,
                        auto_tag: bool = True) -> int | None:
        """Yeni işlem ekler. Aynı mail veya aynı uid daha önce eklendiyse None döner."""
        if kind not in TURLER:
            raise ValueError(kind)
        if tag_id is None and auto_tag:
            tag_id = self.match_tag(description)
        try:
            cur = self.conn.execute(
                "INSERT INTO transactions(uid,date,description,amount_kurus,kind,card,source,mail_id,"
                "tag_id,person_id,plan_id,shared_from,note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (uid or new_uid(), date, description.strip(), abs(amount_kurus), kind, card, source,
                 mail_id, tag_id, person_id, plan_id, shared_from, note))
        except sqlite3.IntegrityError:
            return None
        self.conn.commit()
        return cur.lastrowid

    def update_transaction(self, tx_id: int, **fields):
        allowed = {"date", "description", "amount_kurus", "kind", "card", "tag_id",
                   "person_id", "plan_id", "note", "hesap_no"}
        sets = [k for k in fields if k in allowed]
        if not sets:
            return
        if fields.get("person_id") is not None:
            self.conn.execute("DELETE FROM splits WHERE target=? AND target_id=?", (PAY_ISLEM, tx_id))
        self.conn.execute(
            f"UPDATE transactions SET {', '.join(k + '=?' for k in sets)} WHERE id=?",
            [fields[k] for k in sets] + [tx_id])
        self.conn.commit()

    def _silineni_unutma(self, tablo: str, kimlik: int):
        """Mailden gelen kayıt silinince maili / ekstre satırı işaretlenir: yeniden okununca kayıt geri gelmez."""
        r = self.conn.execute(f"SELECT mail_id, description FROM {tablo} WHERE id=?", (kimlik,)).fetchone()
        if r and r["mail_id"]:
            self.mark_mail(r["mail_id"], "silindi", None, r["description"])

    def silindi(self, mail_id: str) -> bool:
        return self.conn.execute("SELECT 1 FROM review_mails WHERE mail_id=? AND status='silindi'", (mail_id,)).fetchone() is not None

    def delete_transaction(self, tx_id: int):
        self._silineni_unutma("transactions", tx_id)
        # aynı para başka bir mailden (hesap hareketi, ekstre) de gelir: sync.py orada bununla eşleyip geri yazmaz
        self.conn.execute("INSERT INTO silinenler(date,description,amount_kurus,kind,card,source,mail_id,hesap_no) SELECT date,description,"
                          "amount_kurus,kind,card,source,mail_id,hesap_no FROM transactions WHERE id=? AND mail_id IS NOT NULL", (tx_id,))
        self.conn.execute("DELETE FROM splits WHERE target=? AND target_id=?", (PAY_ISLEM, tx_id))
        self.conn.execute("DELETE FROM transactions WHERE id=?", (tx_id,))
        self.conn.commit()

    @bellekli
    def transactions(self, start: str | None = None, end: str | None = None,
                     search: str | None = None, tag_id: int | None = None,
                     person_id: int | None = None, kind: str | None = None):
        q = ("SELECT t.*, g.name AS tag_name, g.color AS tag_color, p.name AS person_name "
             "FROM transactions t LEFT JOIN tags g ON g.id=t.tag_id "
             "LEFT JOIN people p ON p.id=t.person_id WHERE 1=1")
        args: list = []
        if start:
            q += " AND t.date>=?"
            args.append(start)
        if end:
            q += " AND t.date<=?"
            args.append(end)
        if tag_id is not None:
            q += " AND t.tag_id=?"
            args.append(tag_id)
        if person_id is not None:
            q += " AND t.person_id=?"
            args.append(person_id)
        if kind:
            q += " AND t.kind=?"
            args.append(kind)
        rows = self.conn.execute(q + " ORDER BY t.date DESC, t.id DESC", args).fetchall()
        if search:
            s = _norm(search)
            rows = [r for r in rows if s in _norm(r["description"]) or s in _norm(r["note"] or "")]
        return rows

    def get_transaction_by_mail(self, mail_id: str):
        return self.conn.execute("SELECT * FROM transactions WHERE mail_id=?", (mail_id,)).fetchone()

    def get_transaction(self, tx_id: int):
        return self.conn.execute("SELECT * FROM transactions WHERE id=?", (tx_id,)).fetchone()

    # ---------- taksitler ----------
    def add_plan(self, description: str, total_kurus: int, count: int, first_date: str,
                 monthly_kurus: int | None = None, card: str | None = None,
                 person_id: int | None = None, tag_id: int | None = None, note: str | None = None,
                 mail_id: str | None = None, purchase_date: str | None = None) -> int | None:
        if count < 1:
            raise ValueError("taksit sayısı en az 1")
        if monthly_kurus is None:
            monthly_kurus = round(total_kurus / count)
        if tag_id is None:
            tag_id = self.match_tag(description)
        try:
            cur = self.conn.execute(
                "INSERT INTO installment_plans(description,total_kurus,count,monthly_kurus,first_date,"
                "card,person_id,tag_id,note,mail_id,purchase_date) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (description.strip(), total_kurus, count, monthly_kurus, first_date, card, person_id,
                 tag_id, note, mail_id, purchase_date))
        except sqlite3.IntegrityError:
            return None
        self.conn.commit()
        return cur.lastrowid

    @bellekli
    def plans(self):
        return self.conn.execute(
            "SELECT pl.*, g.name AS tag_name, p.name AS person_name FROM installment_plans pl "
            "LEFT JOIN tags g ON g.id=pl.tag_id LEFT JOIN people p ON p.id=pl.person_id "
            "ORDER BY pl.first_date").fetchall()

    def update_plan(self, plan_id: int, **fields):
        allowed = {"description", "total_kurus", "count", "monthly_kurus", "first_date",
                   "card", "person_id", "tag_id", "note", "purchase_date"}
        sets = [k for k in fields if k in allowed]
        if not sets:
            return
        if fields.get("person_id") is not None:
            self.conn.execute("DELETE FROM splits WHERE target=? AND target_id=?", (PAY_TAKSIT, plan_id))
        self.conn.execute(
            f"UPDATE installment_plans SET {', '.join(k + '=?' for k in sets)} WHERE id=?",
            [fields[k] for k in sets] + [plan_id])
        self.conn.commit()

    def delete_plan(self, plan_id: int):
        self._silineni_unutma("installment_plans", plan_id)
        self.conn.execute("DELETE FROM splits WHERE target=? AND target_id=?", (PAY_TAKSIT, plan_id))
        self.conn.execute("DELETE FROM installment_plans WHERE id=?", (plan_id,))
        self.conn.commit()

    # ---------- krediler ----------
    def add_loan(self, description: str, monthly_kurus: int, term_count: int, first_date: str,
                 principal_kurus: int = 0, bank: str = "Garanti BBVA", note: str | None = None) -> int:
        cur = self.conn.execute(
            "INSERT INTO loans(bank,description,principal_kurus,monthly_kurus,term_count,first_date,note) "
            "VALUES (?,?,?,?,?,?,?)",
            (bank, description.strip(), principal_kurus, monthly_kurus, term_count, first_date, note))
        self.conn.commit()
        return cur.lastrowid

    def update_loan(self, loan_id: int, **fields):
        allowed = {"bank", "description", "principal_kurus", "monthly_kurus", "term_count", "first_date", "note"}
        sets = [k for k in fields if k in allowed]
        if sets:
            self.conn.execute(f"UPDATE loans SET {', '.join(k + '=?' for k in sets)} WHERE id=?",
                              [fields[k] for k in sets] + [loan_id])
            self.conn.commit()

    @bellekli
    def loans(self):
        return self.conn.execute("SELECT * FROM loans ORDER BY first_date").fetchall()

    def delete_loan(self, loan_id: int):
        self.conn.execute("DELETE FROM splits WHERE target=? AND target_id=?", (PAY_KREDI, loan_id))
        self.conn.execute("DELETE FROM loans WHERE id=?", (loan_id,))
        self.conn.commit()

    # ---------- incelenecek mailler ----------
    def add_review_mail(self, mail_id: str, date: str | None, subject: str, body: str) -> bool:
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO review_mails(mail_id,date,subject,body) VALUES (?,?,?,?)",
            (mail_id, date, subject, body[:20000]))
        self.conn.commit()
        return cur.rowcount > 0

    def review_mails(self, status: str = "bekliyor"):
        return self.conn.execute("SELECT * FROM review_mails WHERE status=? ORDER BY date DESC",
                                 (status,)).fetchall()

    def set_review_status(self, review_id: int, status: str):
        self.conn.execute("UPDATE review_mails SET status=? WHERE id=?", (status, review_id))
        self.conn.commit()

    def mark_mail(self, mail_id: str, status: str, date: str | None = None, subject: str = ""):
        """İşlenen/yoksayılan maili kaydeder ki bir daha çekilmesin."""
        self.conn.execute(
            "INSERT INTO review_mails(mail_id,date,subject,body,status) VALUES (?,?,?,'',?) "
            "ON CONFLICT(mail_id) DO UPDATE SET status=excluded.status", (mail_id, date, subject, status))
        self.conn.commit()

    # ---------- kart ekstreleri ----------
    def statement_exists(self, key: str) -> bool:
        return self.conn.execute("SELECT 1 FROM card_statements WHERE key=?", (key,)).fetchone() is not None

    def add_statement(self, key: str, card: str | None, card_type: str, cut_date: str | None,
                      due_date: str | None, total: int | None, min_payment: int | None,
                      statement_no: str | None, mail_id: str | None,
                      limit_kurus: int | None = None, avail_kurus: int | None = None) -> int | None:
        try:
            cur = self.conn.execute(
                "INSERT INTO card_statements(key,card,card_type,cut_date,due_date,total_kurus,min_kurus,"
                "statement_no,mail_id,limit_kurus,avail_kurus) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (key, card, card_type, cut_date, due_date, total, min_payment, statement_no, mail_id,
                 limit_kurus, avail_kurus))
        except sqlite3.IntegrityError:
            return None
        self.conn.commit()
        return cur.lastrowid

    def set_statement_limits(self, key: str, limit_kurus: int | None, avail_kurus: int | None):
        self.conn.execute("UPDATE card_statements SET limit_kurus=COALESCE(?,limit_kurus), "
                          "avail_kurus=COALESCE(?,avail_kurus) WHERE key=?", (limit_kurus, avail_kurus, key))
        self.conn.commit()

    @bellekli
    def statements(self, card_type: str | None = "kredi"):
        q = "SELECT * FROM card_statements WHERE (card IS NULL OR card NOT IN (SELECT card FROM cards WHERE hidden=1))"
        args = ()
        if card_type:
            q += " AND card_type=?"
            args = (card_type,)
        return self.conn.execute(q + " ORDER BY cut_date DESC", args).fetchall()

    @bellekli
    def latest_statements(self):
        """Her kartın en son ekstresi."""
        rows = self.conn.execute(
            "SELECT s.* FROM card_statements s JOIN (SELECT card, MAX(cut_date) AS mx FROM card_statements "
            "WHERE card_type='kredi' GROUP BY card) l ON l.card=s.card AND l.mx=s.cut_date "
            "WHERE s.card_type='kredi' AND s.card NOT IN (SELECT card FROM cards WHERE hidden=1) "
            "ORDER BY s.due_date").fetchall()
        return rows

    # ---------- kartlar (limit) ----------
    def cards(self):
        """Tanımlı kartlar; ekstresi gelmiş ama tanımlanmamış kartlar da kendiliğinden eklenir."""
        for r in self.conn.execute("SELECT DISTINCT card, card_type FROM card_statements WHERE card IS NOT NULL"):
            self.conn.execute("INSERT OR IGNORE INTO cards(card,card_type) VALUES (?,?)", (r[0], r[1]))
        self.conn.commit()
        return self.conn.execute("SELECT * FROM cards WHERE hidden=0 ORDER BY card_type, card").fetchall()

    def delete_card(self, card: str):
        """Kartı listeden çıkarır. İşlemleri ve ekstreleri durur; ekstre yeniden gelince kart geri dönmesin diye gizlenir."""
        self.conn.execute("UPDATE cards SET hidden=1 WHERE card=?", (card,))
        self.conn.execute("UPDATE cards SET shared_with=NULL WHERE shared_with=?", (card,))
        self.conn.commit()

    def card(self, card: str):
        return self.conn.execute("SELECT * FROM cards WHERE card=?", (card,)).fetchone()

    def upsert_card(self, card: str, **fields):
        allowed = {"name", "card_type", "limit_kurus", "avail_kurus", "avail_date", "avail_source", "note",
                   "hidden", "shared_with"}
        self.conn.execute("INSERT OR IGNORE INTO cards(card) VALUES (?)", (card,))
        sets = [k for k in fields if k in allowed]
        if sets:
            self.conn.execute(f"UPDATE cards SET {', '.join(k + '=?' for k in sets)} WHERE card=?",
                              [fields[k] for k in sets] + [card])
        self.conn.commit()

    def set_card_available(self, card: str, avail_kurus: int, as_of: str, source: str,
                           limit_kurus: int | None = None):
        """Bankanın bildirdiği kullanılabilir limiti kaydeder (daha eski bir bilgi yenisini ezmez)."""
        row = self.card(card)
        if row and row["avail_date"] and row["avail_date"] > as_of:
            if limit_kurus is not None and row["limit_kurus"] is None:
                self.upsert_card(card, limit_kurus=limit_kurus)
            return
        fields = dict(avail_kurus=avail_kurus, avail_date=as_of, avail_source=source)
        if limit_kurus is not None:
            fields["limit_kurus"] = limit_kurus
        self.upsert_card(card, **fields)

    # ---------- paylar (bölme) ----------
    def splits(self, target: str, target_id: int):
        return self.conn.execute(
            "SELECT s.*, p.name AS person_name FROM splits s JOIN people p ON p.id=s.person_id "
            "WHERE s.target=? AND s.target_id=? ORDER BY p.name COLLATE NOCASE", (target, target_id)).fetchall()

    @bellekli
    def all_splits(self, target: str) -> dict[int, list]:
        out: dict[int, list] = {}
        for r in self.conn.execute(
                "SELECT s.*, p.name AS person_name FROM splits s JOIN people p ON p.id=s.person_id "
                "WHERE s.target=?", (target,)):
            out.setdefault(r["target_id"], []).append(r)
        return out

    def set_splits(self, target: str, target_id: int, shares: dict[int, int]):
        """shares: {kişi_id: kuruş}. Kalan kısım kullanıcının kendisine aittir.

        Pay verilince kaydın tek kişiye atanması (person_id) kaldırılır; ikisi aynı anda geçerli olmaz.
        """
        if target not in PAY_HEDEFLERI:
            raise ValueError(target)
        self.conn.execute("DELETE FROM splits WHERE target=? AND target_id=?", (target, target_id))
        for pid, amt in shares.items():
            if amt and amt > 0:
                self.conn.execute("INSERT INTO splits(target,target_id,person_id,amount_kurus) VALUES (?,?,?,?)",
                                  (target, target_id, pid, int(amt)))
        if shares and any(a > 0 for a in shares.values()):
            table = {PAY_ISLEM: "transactions", PAY_TAKSIT: "installment_plans"}.get(target)
            if table:
                self.conn.execute(f"UPDATE {table} SET person_id=NULL WHERE id=?", (target_id,))
        self.conn.commit()

    def clear_splits(self, target: str, target_id: int):
        self.conn.execute("DELETE FROM splits WHERE target=? AND target_id=?", (target, target_id))
        self.conn.commit()

    # ---------- banka hesabı bakiyesi (günlük bildirimlerden) ----------
    def set_account_balance(self, account: str, day: str, balance_kurus: int):
        self.conn.execute("INSERT INTO account_balances(account,date,balance_kurus) VALUES (?,?,?) ON CONFLICT(account,date) "
                          "DO UPDATE SET balance_kurus=excluded.balance_kurus", (account, day, balance_kurus))
        self.conn.commit()

    def account_balances(self):
        """Her hesabın gün sonu bakiyeleri, eskiden yeniye."""
        return self.conn.execute("SELECT * FROM account_balances ORDER BY account, date").fetchall()

    # ---------- avans hesabı ----------
    def add_advance(self, name: str, limit_kurus: int, bank: str = "Garanti BBVA",
                    monthly_rate: float | None = None, note: str | None = None) -> int:
        cur = self.conn.execute(
            "INSERT INTO advance_accounts(name,bank,limit_kurus,monthly_rate,note) VALUES (?,?,?,?,?)",
            (name.strip(), bank, limit_kurus, monthly_rate, note))
        self.conn.commit()
        return cur.lastrowid

    def update_advance(self, acc_id: int, **fields):
        allowed = {"name", "bank", "limit_kurus", "monthly_rate", "note"}
        sets = [k for k in fields if k in allowed]
        if sets:
            self.conn.execute(f"UPDATE advance_accounts SET {', '.join(k + '=?' for k in sets)} WHERE id=?",
                              [fields[k] for k in sets] + [acc_id])
            self.conn.commit()

    def advances(self):
        return self.conn.execute("SELECT * FROM advance_accounts ORDER BY name COLLATE NOCASE").fetchall()

    def delete_advance(self, acc_id: int):
        self.conn.execute("DELETE FROM advance_accounts WHERE id=?", (acc_id,))
        self.conn.commit()

    def add_advance_move(self, acc_id: int, date: str, amount_kurus: int, kind: str,
                         note: str | None = None, mail_id: str | None = None) -> int | None:
        if kind not in (AVANS_KULLANIM, AVANS_ODEME):
            raise ValueError(kind)
        try:
            cur = self.conn.execute(
                "INSERT INTO advance_moves(account_id,date,amount_kurus,kind,note,mail_id) VALUES (?,?,?,?,?,?)",
                (acc_id, date, abs(amount_kurus), kind, note, mail_id))
        except sqlite3.IntegrityError:
            return None
        self.conn.commit()
        return cur.lastrowid

    def advance_moves(self, acc_id: int):
        return self.conn.execute("SELECT * FROM advance_moves WHERE account_id=? ORDER BY date DESC, id DESC",
                                 (acc_id,)).fetchall()

    def delete_advance_move(self, move_id: int):
        self.conn.execute("DELETE FROM advance_moves WHERE id=?", (move_id,))
        self.conn.commit()

    def plan_by_key(self, key: str):
        return self.conn.execute("SELECT * FROM installment_plans WHERE mail_id=?", (key,)).fetchone()

    def known_mail_ids(self) -> set[str]:
        ids = {r[0] for r in self.conn.execute(
            "SELECT mail_id FROM transactions WHERE mail_id IS NOT NULL AND description<>?", (ADSIZ_HARCAMA,))}
        ids |= {r[0] for r in self.conn.execute("SELECT mail_id FROM review_mails")}
        ids |= {r[0] for r in self.conn.execute(
            "SELECT mail_id FROM installment_plans WHERE mail_id IS NOT NULL")}
        return ids


_TR_MAP = str.maketrans("çğıöşüÇĞİÖŞÜâîû", "cgiosuCGIOSUaiu")


def _norm(text: str) -> str:
    """Büyük/küçük harf ve Türkçe karakter farkını yok sayan karşılaştırma için."""
    return (text or "").translate(_TR_MAP).upper()


def isim_uyar(ad: str, aranan: str) -> bool:
    """Kişi adı ("Ayşe") banka kaydındaki tam ya da maskeli adla ("AYŞE ÖRNEK", "AY** ÖR***") aynı mı?
    Soyadı (son kelime) sayılmaz. Maskede uzunluk ve görünen harfler, tam adda ilk 4 harf tutmalı."""
    ilk = (_norm(ad).split() or [""])[0]
    for k in _norm(aranan).split()[:-1] if len(ilk) >= 3 else ():
        acik = k.rstrip("*")
        if k == ilk or (acik != k and len(acik) >= 2 and len(k) == len(ilk) and ilk.startswith(acik)):
            return True
        if acik == k and min(len(k), len(ilk)) >= 4 and k[:4] == ilk[:4]:
            return True
    return False
