"""Çekilen mailleri veritabanına işler (ağdan bağımsız; test edilebilir)."""

from dataclasses import dataclass, field
from datetime import date

from app.data.db import HARCAMA, Database
from app.mail.imap_client import RawMail
from app.parsers import garanti


@dataclass
class SyncResult:
    added: int = 0
    plans: int = 0
    review: int = 0
    skipped: int = 0
    errors: list = field(default_factory=list)

    def message(self) -> str:
        parts = [f"{self.added} yeni işlem"]
        if self.plans:
            parts.append(f"{self.plans} taksitli alışveriş")
        if self.review:
            parts.append(f"{self.review} mail incelenecek listesine düştü")
        return ", ".join(parts) + "."


def import_mails(db: Database, mails: list[RawMail]) -> SyncResult:
    res = SyncResult()
    known = db.known_mail_ids()
    for m in mails:
        if m.mail_id in known:
            res.skipped += 1
            continue
        if not garanti.is_bank_mail(m.sender):
            res.skipped += 1
            continue
        try:
            p = garanti.parse(m.subject, m.body, m.date)
        except Exception as e:  # tek bir bozuk mail tüm çekmeyi durdurmasın
            res.errors.append(f"{m.subject}: {e}")
            p = None
        if p is None:
            body = garanti.html_to_text(m.body) if "<" in m.body else m.body
            if db.add_review_mail(m.mail_id, m.date.isoformat() if m.date else None, m.subject, body):
                res.review += 1
            continue
        if p.kind == HARCAMA and p.installments > 1:
            pid = db.add_plan(p.description, p.amount_kurus, p.installments, p.date,
                              card=p.card, mail_id=m.mail_id)
            if pid:
                res.plans += 1
        else:
            tid = db.add_transaction(p.date, p.description, p.amount_kurus, p.kind, card=p.card,
                                     source="mail", mail_id=m.mail_id)
            if tid:
                res.added += 1
        known.add(m.mail_id)
    db.set_setting("son_mail_cekme", date.today().isoformat())
    return res
