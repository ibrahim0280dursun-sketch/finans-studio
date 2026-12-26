"""Gmail'den Garanti maillerini SADECE OKUYARAK çeker.

- Klasör readonly açılır, mailler BODY.PEEK ile alınır: okundu yapılmaz, taşınmaz, silinmez.
- Bağlantı: IMAP + Google "uygulama şifresi" (Google hesabında 2 adımlı doğrulama açık olmalı).
"""

import email
import email.message
import imaplib
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime

IMAP_HOST = "imap.gmail.com"
ZAMAN_ASIMI = 30          # sn; yanıt vermeyen bağlantı uygulamayı bekletmesin
ALL_MAIL = '"[Gmail]/All Mail"'
ALL_MAIL_TR = '"[Gmail]/T&APw-m Postalar"'  # Türkçe Gmail arayüzünde "Tüm Postalar"


@dataclass
class RawMail:
    mail_id: str
    sender: str
    subject: str
    date: date | None
    body: str
    attachments: list = field(default_factory=list)  # [(dosya_adı, bytes)] yalnızca PDF'ler


class MailError(Exception):
    pass


def _decode(value) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return str(value)


def _body(msg: email.message.Message) -> str:
    plain, htmlpart = None, None
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_maintype() == "multipart":
            continue
        if part.get("Content-Disposition", "").lower().startswith("attachment"):
            continue
        ctype = part.get_content_type()
        try:
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            charset = part.get_content_charset() or "utf-8"
            text = payload.decode(charset, errors="replace")
        except (LookupError, AttributeError):
            continue
        if ctype == "text/plain" and plain is None:
            plain = text
        elif ctype == "text/html" and htmlpart is None:
            htmlpart = text
    return plain if plain and plain.strip() else (htmlpart or "")


def _pdf_attachments(msg: email.message.Message) -> list[tuple[str, bytes]]:
    out = []
    for part in msg.walk():
        name = part.get_filename()
        if name:
            name = _decode(name)
        ctype = part.get_content_type()
        if (name and name.lower().endswith(".pdf")) or ctype == "application/pdf":
            data = part.get_payload(decode=True)
            if data:
                out.append((name or "ek.pdf", data))
    return out


def test_login(address: str, app_password: str) -> None:
    try:
        with imaplib.IMAP4_SSL(IMAP_HOST, timeout=ZAMAN_ASIMI) as imap:
            imap.login(address, app_password.replace(" ", ""))
    except imaplib.IMAP4.error as e:
        neden = str(e).lower()
        if "application-specific" in neden:
            raise MailError("Bu, Gmail'in kendi parolası. 2. adımdaki düğmeyle uygulama şifresi oluşturup onu yapıştır.") from e
        if "imap" in neden and ("disabled" in neden or "not enabled" in neden):
            raise MailError("Bu hesapta IMAP kapalı. İş ya da okul hesabıysa yöneticisinin açması gerekir; kişisel Gmail adresini dene.") from e
        raise MailError("Google girişi kabul etmedi. 3. adımdaki adresi kontrol et; doğruysa 2. adımdan yeni bir şifre oluşturup yapıştır.") from e
    except OSError as e:
        raise MailError(f"Gmail'e bağlanılamadı. İnternet bağlantını kontrol edip yeniden dene. ({e})") from e


def _mail_id(msg: email.message.Message, uid: bytes) -> str:
    return (msg.get("Message-ID") or f"uid-{uid.decode()}").strip()


def _yeniler(imap, uids: list[bytes], known_ids: set[str]) -> list[bytes]:
    """Yalnızca kimlik başlıklarını okuyup tanınan mailleri ayıklar: ekleriyle birlikte boşuna inmesinler."""
    tanidik = set()
    for i in range(0, len(uids), 200):          # tek komut satırı fazla uzamasın
        typ, data = imap.uid("FETCH", b",".join(uids[i:i + 200]), "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
        for parca in data if typ == "OK" else []:
            uid = re.search(rb"UID (\d+)", parca[0]) if isinstance(parca, tuple) else None
            if uid and _mail_id(email.message_from_bytes(parca[1]), uid[1]) in known_ids:
                tanidik.add(uid[1])
    return [u for u in uids if u not in tanidik]


def fetch_bank_mails(address: str, app_password: str, since: date,
                     known_ids: set[str] | None = None,
                     sender_query: str = "from:(garantibbva.com.tr OR garanti.com.tr)",
                     ilerleme=lambda inen, toplam: None) -> list[RawMail]:
    known_ids = known_ids or set()
    out: list[RawMail] = []
    try:
        with imaplib.IMAP4_SSL(IMAP_HOST, timeout=ZAMAN_ASIMI) as imap:
            imap.login(address, app_password.replace(" ", ""))
            typ, _ = imap.select(ALL_MAIL, readonly=True)
            if typ != "OK":
                typ, _ = imap.select(ALL_MAIL_TR, readonly=True)
            if typ != "OK":
                typ, _ = imap.select("INBOX", readonly=True)
            if typ != "OK":
                raise MailError("Gmail klasörü açılamadı.")
            query = f'{sender_query} after:{since.strftime("%Y/%m/%d")}'
            typ, data = imap.uid("SEARCH", "X-GM-RAW", f'"{query}"')
            if typ != "OK":
                raise MailError("Mail araması başarısız.")
            uids = data[0].split() if data and data[0] else []
            if known_ids:
                uids = _yeniler(imap, uids, known_ids)
            for sira, uid in enumerate(uids):
                ilerleme(sira, len(uids))
                typ, msg_data = imap.uid("FETCH", uid, "(BODY.PEEK[])")
                if typ != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                    continue
                msg = email.message_from_bytes(msg_data[0][1])
                mail_id = _mail_id(msg, uid)
                if mail_id in known_ids:
                    continue
                try:
                    dt = parsedate_to_datetime(msg.get("Date"))
                    d = dt.date() if isinstance(dt, datetime) else None
                except (TypeError, ValueError):
                    d = None
                out.append(RawMail(mail_id, _decode(msg.get("From")), _decode(msg.get("Subject")),
                                   d, _body(msg), _pdf_attachments(msg)))
    except imaplib.IMAP4.error as e:
        raise MailError(f"Gmail hatası: {e}") from e
    except OSError as e:
        raise MailError(f"Gmail'e bağlanılamadı: {e}") from e
    return out


def default_since(last_sync: str | None, first_days: int = 90) -> date:
    if last_sync:
        try:
            return date.fromisoformat(last_sync) - timedelta(days=2)
        except ValueError:
            pass
    return date.today() - timedelta(days=first_days)
