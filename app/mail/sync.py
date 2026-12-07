"""Çekilen mailleri veritabanına işler (ağdan bağımsız; test edilebilir).

Garanti'den gelen mail türleri:
- Kredi kartı ekstresi / Paracard hesap özeti: işlemler ekteki PDF'te -> satır satır işlenir.
- Para Transferi Bilgilendirmesi: giden/gelen havale.
- Dekont, faiz bilgilendirme, poliçe vb.: işlem içermez -> sessizce geçilir.
- Diğerleri: eski tek-işlem ayrıştırıcısı denenir, olmazsa "İncelenecek" listesine düşer.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.data.db import GELIR, HARCAMA, IADE, KART_ODEMESI, ODEME, Database, _norm
from app.data.money import add_months
from app.mail.imap_client import RawMail
from app.parsers import garanti
from app.parsers import garanti_ekstre as ek


@dataclass
class SyncResult:
    added: int = 0
    plans: int = 0
    statements: int = 0
    transfers: int = 0
    ignored: int = 0
    review: int = 0
    limits: int = 0
    skipped: int = 0
    errors: list = field(default_factory=list)

    def message(self) -> str:
        parts = []
        if self.statements:
            parts.append(f"{self.statements} ekstre okundu")
        parts.append(f"{self.added} yeni işlem")
        if self.plans:
            parts.append(f"{self.plans} taksitli alışveriş")
        if self.transfers:
            parts.append(f"{self.transfers} para transferi")
        if self.limits:
            parts.append(f"{self.limits} limit bilgisi güncellendi")
        if self.review:
            parts.append(f"{self.review} mail incelenecek listesine düştü")
        msg = ", ".join(parts) + "."
        if self.errors:
            msg += f"\n{len(self.errors)} mail okunurken hata oldu: " + "; ".join(self.errors[:3])
        return msg


def _plan_key(card: str | None, desc: str, t: ek.Taksit, occurrence: int) -> str:
    base = re.sub(r"\s+", " ", _norm(desc)).strip()
    return f"plan:{card or '?'}:{base}:{t.total}:{t.count}:{occurrence}"


def _record_card_limits(db: Database, st: ek.Statement):
    if st.card and (st.limit is not None or st.available is not None):
        db.upsert_card(st.card, card_type=st.card_type)
        if st.available is not None and st.cut_date:
            db.set_card_available(st.card, st.available, st.cut_date.isoformat(), "ekstre", st.limit)
        elif st.limit is not None:
            db.upsert_card(st.card, limit_kurus=st.limit)


_GENERIC = {"KART", "KREDI", "HARCAMA", "BILDIRIMI", "BILDIRIM", "BILGILENDIRME", "BILGILENDIRMESI",
            "GARANTI", "BBVA", "ISLEM", "ISLEMI", "BONUS", "ALISVERIS", "ODEME", "TL"}


def _tokens(text: str) -> set[str]:
    return {t for t in re.split(r"[^0-9A-Z]+", _norm(text)) if len(t) >= 3}


def _same_as_mail_tx(db: Database, card: str | None, kind: str, d: date, amount: int, desc: str,
                     used: set) -> int | None:
    """Ekstre satırı, daha önce anlık bildirim mailinden eklenmiş bir işlemle aynı mı?

    Garanti artık her harcamada mail atıyor; aynı harcama ay sonunda ekstrede de gelir.
    Kart, tür, tutar ve tarih (±3 gün) tutmalı; ayrıca işyeri adında ortak bir kelime olmalı.
    Mailden işyeri okunamamışsa (açıklama yalnızca genel kelimeler) tarih/tutar eşleşmesi yeter.
    Böylece aynı tutarlı iki farklı alışveriş birbirine karışmaz.
    """
    lo, hi = (d - timedelta(days=3)).isoformat(), (d + timedelta(days=3)).isoformat()
    line_tokens = _tokens(desc)
    fallback = None
    for r in db.conn.execute(
            "SELECT id, description FROM transactions WHERE source='mail' AND kind=? AND amount_kurus=? "
            "AND date BETWEEN ? AND ? AND (card=? OR card IS NULL) ORDER BY abs(julianday(date)-julianday(?))",
            (kind, amount, lo, hi, card, d.isoformat())):
        if r["id"] in used:
            continue
        mail_tokens = _tokens(r["description"]) - _GENERIC
        if mail_tokens & line_tokens:
            used.add(r["id"])
            return r["id"]
        if not mail_tokens and fallback is None:
            fallback = r["id"]
    if fallback is not None:
        used.add(fallback)
    return fallback


def _same_as_mail_plan(db: Database, card: str | None, ln: ek.StatementLine) -> bool:
    t = ln.taksit
    purchase = add_months(ln.date, -(t.no - 1))
    lo, hi = (purchase - timedelta(days=40)).isoformat(), (purchase + timedelta(days=40)).isoformat()
    return db.conn.execute(
        "SELECT 1 FROM installment_plans WHERE mail_id NOT LIKE 'plan:%' AND count=? "
        "AND abs(total_kurus-?)<=? AND first_date BETWEEN ? AND ? AND (card=? OR card IS NULL)",
        (t.count, t.total, t.count, lo, hi, card)).fetchone() is not None


def import_statement(db: Database, st: ek.Statement, mail_id: str, res: SyncResult) -> bool:
    if db.statement_exists(st.key):
        # Eski sürümle okunmuş ekstre: yalnızca limit bilgisini tamamla.
        db.set_statement_limits(st.key, st.limit, st.available)
        _record_card_limits(db, st)
        return False
    db.add_statement(st.key, st.card, st.card_type,
                     st.cut_date.isoformat() if st.cut_date else None,
                     st.due_date.isoformat() if st.due_date else None,
                     st.total, st.min_payment, st.statement_no, mail_id, st.limit, st.available)
    _record_card_limits(db, st)
    res.statements += 1
    used_mail_tx: set = set()
    cash_tag = db.tag_id_by_name("Nakit Çekim")

    # Aynı ekstrede iptal edilen taksitler (aynı satır hem borç hem alacak) birbirini götürür.
    taksit_charges: dict[str, int] = {}
    for ln in st.lines:
        if ln.taksit:
            base = f"{_norm(ln.description)}:{ln.taksit.total}:{ln.taksit.count}"
            taksit_charges[base] = taksit_charges.get(base, 0) + (-1 if ln.credit else 1)

    occurrence: dict[str, int] = {}
    for i, ln in enumerate(st.lines):
        line_id = f"{st.key}#{i}"
        d = ln.date.isoformat()
        if ln.taksit:
            base = f"{_norm(ln.description)}:{ln.taksit.total}:{ln.taksit.count}"
            if ln.credit:
                if taksit_charges.get(base, 0) < 0:
                    # karşılığı olmayan taksit iadesi: bu ayın taksiti kadar iade
                    if db.add_transaction(d, ln.description, ln.amount, IADE, card=st.card,
                                          source="ekstre", mail_id=line_id):
                        res.added += 1
                    taksit_charges[base] += 1
                continue
            if taksit_charges.get(base, 0) <= 0:
                continue  # aynı ekstrede iptal edilmiş
            taksit_charges[base] -= 1
            n = occurrence.get(base, 0)
            occurrence[base] = n + 1
            key = _plan_key(st.card, ln.description, ln.taksit, n)
            if db.plan_by_key(key):
                continue  # önceki ekstreden zaten biliniyor
            if _same_as_mail_plan(db, st.card, ln):
                continue  # anlık bildirim mailinden zaten eklendi
            first = add_months(ln.date, -(ln.taksit.no - 1))
            if db.add_plan(ln.description, ln.taksit.total, ln.taksit.count, first.isoformat(),
                           monthly_kurus=ln.taksit.monthly, card=st.card, mail_id=key):
                res.plans += 1
            continue
        if ln.payment:
            kind, tag = KART_ODEMESI, None
        elif ln.credit:
            kind, tag = IADE, None
        elif ln.cash:
            kind, tag = HARCAMA, cash_tag
        else:
            kind, tag = HARCAMA, None
        desc = ("Nakit çekim - " + ln.description) if ln.cash else ln.description
        if db.get_transaction_by_mail(line_id) is None:
            mtx = _same_as_mail_tx(db, st.card, kind, ln.date, ln.amount, ln.description, used_mail_tx)
            if mtx is not None:
                # anlık maildeki kayıt kalır (kişi/pay ayarları korunur); kartı ve açıklaması tamamlanır
                db.update_transaction(mtx, card=st.card)
                continue
        if db.add_transaction(d, desc, ln.amount, kind, card=st.card, source="ekstre",
                              mail_id=line_id, tag_id=tag):
            res.added += 1
    return True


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
        mdate = m.date.isoformat() if m.date else None
        known.add(m.mail_id)
        try:
            # 1) Ekli PDF ekstre / hesap özeti
            handled = False
            for _name, data in m.attachments:
                try:
                    text = ek.pdf_to_text(data)
                except Exception as e:
                    res.errors.append(f"{m.subject}: PDF okunamadı ({e})")
                    continue
                if ek.looks_like_statement(text):
                    st = ek.parse_statement_text(text)
                    import_statement(db, st, m.mail_id, res)
                    handled = True
            if handled:
                db.mark_mail(m.mail_id, "islendi", mdate, m.subject)
                continue

            body = garanti.html_to_text(m.body) if "<" in m.body and ">" in m.body else m.body

            # 2) Para transferi
            tr = ek.parse_transfer(m.subject, body)
            if tr:
                if tr.outgoing:
                    desc = f"Havale → {tr.counterparty}" if tr.counterparty else "Giden havale"
                    kind = ODEME
                else:
                    desc = f"Gelen havale ← {tr.counterparty}" if tr.counterparty else "Gelen havale"
                    kind = GELIR
                if db.add_transaction(tr.date.isoformat(), desc, tr.amount, kind, source="mail",
                                      mail_id=m.mail_id, note=tr.note or None):
                    res.transfers += 1
                    res.added += 1
                db.mark_mail(m.mail_id, "islendi", mdate, m.subject)
                continue

            # 3) Limit bilgisi (anlık harcama ve günlük bilgilendirme maillerinde olabilir)
            lim = garanti.parse_limit(body)
            if lim and lim.card and m.date:
                db.set_card_available(lim.card, lim.available, m.date.isoformat(), "mail", lim.limit)
                res.limits += 1

            # 4) Günlük özet: işlemler zaten tek tek geliyor, tekrar sayılmaz
            if garanti.is_summary_mail(m.subject, body):
                if lim:
                    db.mark_mail(m.mail_id, "islendi", mdate, m.subject)
                    continue
                if db.add_review_mail(m.mail_id, mdate, m.subject, body):
                    res.review += 1
                continue

            # 5) Bilgi amaçlı mailler
            if ek.is_ignorable(m.subject) or ("ekstre" in (m.subject or "").lower() and not m.attachments):
                db.mark_mail(m.mail_id, "yoksayildi", mdate, m.subject)
                res.ignored += 1
                continue

            # 6) Tek işlem bildirimi (Garanti her harcamada atıyor)
            p = garanti.parse(m.subject, m.body, m.date)
            if p and p.kind == ODEME and "kredi" in garanti._low(body) and "taksit" in garanti._low(body) \
                    and db.loans():
                # Kredi taksiti zaten Krediler'deki ödeme planından sayılıyor; çift sayılmasın.
                db.mark_mail(m.mail_id, "islendi", mdate, m.subject)
                continue
        except Exception as e:  # tek bir bozuk mail tüm çekmeyi durdurmasın
            res.errors.append(f"{m.subject}: {e}")
            p = None
        if p is None:
            body = garanti.html_to_text(m.body) if "<" in m.body else m.body
            if garanti.parse_limit(body):
                db.mark_mail(m.mail_id, "islendi", mdate, m.subject)
                continue
            if db.add_review_mail(m.mail_id, mdate, m.subject, body):
                res.review += 1
            continue
        if p.kind == HARCAMA and p.installments > 1:
            if db.add_plan(p.description, p.amount_kurus, p.installments, p.date, card=p.card,
                           mail_id=m.mail_id):
                res.plans += 1
        else:
            if db.add_transaction(p.date, p.description, p.amount_kurus, p.kind, card=p.card,
                                  source="mail", mail_id=m.mail_id):
                res.added += 1
    db.set_setting("son_mail_cekme", date.today().isoformat())
    return res
