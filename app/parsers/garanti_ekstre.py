"""Garanti BBVA kredi kartı ekstresi ve Paracard hesap özeti PDF'lerini ayrıştırır.

Garanti her harcama için ayrı mail atmıyor; işlemler aylık ekstre mailinin ekindeki
PDF'te. Satır biçimi (pypdf metin çıktısı):

    19 Kasım 2026 IYZICO/BKMKİTAP.COM 309,69x3=929,05 1.Taksit 0,84 309,69
    20 Kasım 2026 HİZMET PETROL 0,78 2.500,00
    05 Kasım 2026 TRENDYOL.COM 0,16- 792,10+          (+ = alacak: iade/ödeme)
    28 Kasım 2026 ANTHROPIC* CLAUDE SUB 24,00 USD 1.252,05
    03 Kasım 2026 342-6832327 İBB FINDIKLI MAH. 0,00 10.000,00   (Paracard, hesap no'lu)

Son sayı her zaman TL tutarıdır; ondan önceki sayı (varsa) bonus sütunudur.
"""

import io
import re
from dataclasses import dataclass, field
from datetime import date

AYLAR = {"Ocak": 1, "Şubat": 2, "Mart": 3, "Nisan": 4, "Mayıs": 5, "Haziran": 6, "Temmuz": 7,
         "Ağustos": 8, "Eylül": 9, "Ekim": 10, "Kasım": 11, "Aralık": 12}
_AY = "|".join(AYLAR)
_AMT = r"\d{1,3}(?:\.\d{3})*,\d{2}"
_LINE = re.compile(r"^(\d{1,2}) (" + _AY + r") (\d{4}) (.+)$")
_TAKSIT = re.compile(r"(" + _AMT + r")x(\d+)=(" + _AMT + r")\s+(\d+)\.Taksit")
_FX = re.compile(_AMT + r"\s+(?:TL|USD|EUR|GBP)\b")
_TRAIL = re.compile(r"\s(" + _AMT + r")([+-]?)\s*$")
_ACCOUNT_NO = re.compile(r"^\d{3}-\d{4,}\s+")
_DATE_TXT = r"(\d{1,2}) (" + _AY + r") (\d{4})"


def _kurus(s: str) -> int:
    return int(s.replace(".", "").replace(",", ""))


def _tdate(d: str, m: str, y: str) -> date:
    return date(int(y), AYLAR[m], int(d))


@dataclass
class Taksit:
    monthly: int
    count: int
    total: int
    no: int


@dataclass
class StatementLine:
    date: date
    description: str
    amount: int            # kuruş, pozitif
    credit: bool = False   # True: kartın alacağı (iade / ödeme)
    payment: bool = False  # "ÖDEMENİZ İÇİN TEŞEKKÜR EDERİZ"
    cash: bool = False     # nakit çekim / nakit avans
    taksit: Taksit | None = None


@dataclass
class Statement:
    card: str | None = None          # son 4 hane
    card_type: str = "kredi"         # kredi | paracard
    cut_date: date | None = None     # hesap kesim tarihi
    due_date: date | None = None     # son ödeme tarihi
    total: int | None = None         # dönem borcu (kuruş)
    min_payment: int | None = None
    statement_no: str | None = None
    limit: int | None = None         # kart limiti
    available: int | None = None     # hesap kesim tarihindeki kullanılabilir limit
    lines: list[StatementLine] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"ekstre:{self.card or '?'}:{self.cut_date.isoformat() if self.cut_date else self.statement_no}"

    def charges_total(self) -> int:
        """Kontrol için: dönem harcamaları (ödeme hariç, iadeler düşülmüş)."""
        return sum((-ln.amount if ln.credit else ln.amount) for ln in self.lines if not ln.payment)


def pdf_to_text(data: bytes) -> str:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            raise ValueError("Ekstre PDF'i şifreli; okunamadı.") from None
    return "\n".join((p.extract_text() or "") for p in reader.pages)


def looks_like_statement(text: str) -> bool:
    return ("Dönem İçi İşlemler" in text) or ("PARACARD HESAP CETVEL" in text)


def parse_statement_text(text: str) -> Statement:
    st = Statement()
    if "PARACARD HESAP CETVEL" in text:
        st.card_type = "paracard"

    m = re.search(r"(?:Kart Numarası|KART NO\s*:)\s*\d{4}\s*\d{2}\*\*\s*\*{4}\s*(\d{4})", text)
    if m:
        st.card = m.group(1)
    m = re.search(r"Hesap Kesim Tarihi(?:niz)?\s+" + _DATE_TXT, text)
    if m:
        st.cut_date = _tdate(*m.groups())
    m = re.search(r"Son Ödeme Tarihi:?\s+" + _DATE_TXT, text)
    if m:
        st.due_date = _tdate(*m.groups())
    m = re.search(r"Dönem Borcunuz\s+(" + _AMT + ")", text)
    if m:
        st.total = _kurus(m.group(1))
    m = re.search(r"Min\. Ödeme Tutarı\s+(" + _AMT + ")", text)
    if m:
        st.min_payment = _kurus(m.group(1))
    m = re.search(r"Ekstre No\s*:\s*([\d-]+)", text)
    if m:
        st.statement_no = m.group(1)
    m = re.search(r"Kart Limiti\s+(" + _AMT + ")", text)
    if m:
        st.limit = _kurus(m.group(1))
    m = re.search(r"kullanılabilir limitiniz\s+(" + _AMT + ")", text, re.I)
    if m:
        st.available = _kurus(m.group(1))

    in_cash = False
    for raw in text.splitlines():
        line = raw.strip()
        up = line.upper()
        if "NAKİT ÇEKİM" in up or "NAKIT CEKIM" in up or "NAKİT AVANS İŞLEM" in up:
            in_cash = not up.startswith("TOPLAM")
            continue
        if up.endswith("HARCAMALARINIZ") or "İŞLEMLERİNİZ" in up or "HARCAMALAR" in up:
            in_cash = False
        m = _LINE.match(line)
        if not m:
            continue
        d = _tdate(m.group(1), m.group(2), m.group(3))
        rest = m.group(4)
        tk = _TAKSIT.search(rest)
        if tk:
            rest = rest[:tk.start()] + " " + rest[tk.end():]
        rest = _FX.sub(" ", rest)
        nums: list[tuple[str, str]] = []
        while True:
            mm = _TRAIL.search(rest)
            if not mm:
                break
            nums.insert(0, (mm.group(1), mm.group(2)))
            rest = rest[:mm.start()]
        desc = re.sub(r"\s+", " ", _ACCOUNT_NO.sub("", rest.strip())).strip()
        if not nums or not desc:
            continue
        amount_s, sign = nums[-1]
        if len(nums) == 1 and sign == "-":
            continue  # yalnızca bonus sütunu dolu
        up_desc = desc.upper()
        if "DEVİR" in up_desc or "DEVIR" in up_desc:
            continue
        if up_desc.startswith("BONUS"):
            continue  # bonus programı hareketleri (TL borca etkisi yok)
        amount = _kurus(amount_s)
        if amount == 0:
            continue
        credit = sign == "+"
        payment = credit and ("ÖDEMENİZ" in up_desc or "ODEMENIZ" in up_desc or "ÖDEME" == up_desc)
        taksit = None
        if tk:
            taksit = Taksit(_kurus(tk.group(1)), int(tk.group(2)), _kurus(tk.group(3)), int(tk.group(4)))
        st.lines.append(StatementLine(d, desc, amount, credit, payment, in_cash and not credit, taksit))
    return st


# ------------------------------------------------------------------ para transferi maili

@dataclass
class Transfer:
    outgoing: bool
    amount: int
    date: date
    counterparty: str
    note: str = ""


_TR_AMT = re.compile(r"Tutar\s*:\s*(" + _AMT + r")\s*TL", re.I)
_TR_DATE = re.compile(r"İşlem Tarihi\s*:\s*(\d{2})\.(\d{2})\.(\d{4})", re.I)
_TR_WHO = {True: re.compile(r"Alıcı Bilgileri\s*:\s*(.+?)\s+-\s"),
           False: re.compile(r"Gönderen Bilgileri\s*:\s*(.+?)\s+-\s")}


def _masked_name(segment: str) -> str:
    """'*SE** TÜ**** YAKACIK' -> 'SE** TÜ****' (maskeli isim; şube adı atılır)."""
    toks = [t for t in segment.replace("|", " ").split() if t.strip("*")]
    toks = [t.lstrip("*") for t in toks]
    masked = [t for t in toks if "*" in t]
    return " ".join(masked) if masked else " ".join(toks)


_TR_NOTE = re.compile(r"Açıklama\s*:\s*(.+?)\s*(?:Garanti BBVA|\||$)")


def parse_transfer(subject: str, text: str) -> Transfer | None:
    flat = re.sub(r"\s+", " ", text or "")
    if "transfer" not in (subject or "").lower() and "para transferi" not in flat.lower():
        return None
    no_stars = flat.replace("*", " ").replace("|", " ")
    no_stars = re.sub(r"\s+", " ", no_stars)
    m_amt = _TR_AMT.search(no_stars)
    m_date = _TR_DATE.search(no_stars)
    if not m_amt or not m_date:
        return None
    low = flat.lower()
    outgoing = not ("gelen pt" in low or "hesabınıza gelen" in low or "gelen para" in low)
    m_who = _TR_WHO[outgoing].search(flat)
    who = _masked_name(m_who.group(1)) if m_who else ""
    m_note = _TR_NOTE.search(no_stars)
    note = m_note.group(1).strip() if m_note else ""
    d = date(int(m_date.group(3)), int(m_date.group(2)), int(m_date.group(1)))
    return Transfer(outgoing, _kurus(m_amt.group(1)), d, who, note)


# Bilgi amaçlı, işlem içermeyen mailler: incelenecek listesine düşmesin.
IGNORE_SUBJECT_HINTS = ("dekont", "faiz oran", "poliçe", "police", "sözleşme", "kampanya",
                        "şifre", "sifre", "güvenlik", "duyuru", "bilgilendirme metni")


def is_ignorable(subject: str) -> bool:
    s = (subject or "").lower()
    return any(h in s for h in IGNORE_SUBJECT_HINTS)
