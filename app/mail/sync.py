"""Çekilen mailleri veritabanına işler (ağdan bağımsız; test edilebilir).

Garanti'den gelen mail türleri:
- Kredi kartı ekstresi / Paracard hesap özeti: işlemler ekteki PDF'te -> satır satır işlenir.
- Para Transferi Bilgilendirmesi: giden/gelen havale.
- Günlük hesap hareketleri / bakiye: kart ödemesi, havale ve diğer hareketler işlenir; gün sonu bakiyesi nakit ve
  açık hesap hesabının kaynağıdır.
- Dekont, faiz bilgilendirme, poliçe vb.: işlem içermez -> sessizce geçilir.
- Diğerleri: eski tek-işlem ayrıştırıcısı denenir, olmazsa "İncelenecek" listesine düşer.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.data.db import (ADSIZ_HARCAMA, AKTARIM, GELIR, HARCAMA, IADE, KART_ODEMESI, ODEME, Database, _norm,
                         isim_uyar)
from app.data.money import add_months, fmt_tl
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
    payments: int = 0
    people: int = 0
    renamed: int = 0
    balance: int | None = None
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
        if self.payments:
            parts.append(f"{self.payments} kart ödemesi işlendi")
        if self.people:
            parts.append(f"{self.people} havale kişiye yazıldı")
        if self.renamed:
            parts.append(f"{self.renamed} harcamanın işyeri adı tamamlandı")
        if self.balance is not None:
            parts.append(f"hesap bakiyesi {fmt_tl(self.balance)}")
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


def _silinmisti(db: Database, ara) -> bool:
    """Kullanıcının sildiği (ya da kişiye taşıdığı) kayıt başka bir mailden yeniden geliyorsa True. ara(tablo) eşi bulur;
    bulunan bir kez sayılır, sonraki aynı tutarlı işlem normal yazılır."""
    es = ara("silinenler")
    if es is None:
        return False
    db.conn.execute("DELETE FROM silinenler WHERE id=?", (es,))
    db.conn.commit()
    return True


def _same_as_mail_tx(db: Database, card: str | None, kind: str, d: date, amount: int, desc: str,
                     used: set, tablo: str = "transactions") -> int | None:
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
            f"SELECT id, description FROM {tablo} WHERE (source='mail' OR kind='kart_odemesi') AND kind=? AND amount_kurus=? "
            "AND date BETWEEN ? AND ? AND (card=? OR (card IS NULL AND source<>'dosya')) ORDER BY abs(julianday(date)-julianday(?))",
            (kind, amount, lo, hi, card, d.isoformat())):
        if r["id"] in used:
            continue
        # kart ödemesinin işyeri yoktur: kart, tutar ve tarih yeter
        mail_tokens = set() if kind == KART_ODEMESI else _tokens(r["description"]) - _GENERIC
        if mail_tokens & line_tokens:
            used.add(r["id"])
            return r["id"]
        if not mail_tokens and fallback is None:
            fallback = r["id"]
    if fallback is not None:
        used.add(fallback)
    return fallback


def _paracard_esi(db: Database, amount: int, d: str, desc: str, nakit: bool, used: set, hesapta: bool,
                  tablo: str = "transactions") -> int | None:
    """Banka kartı işlemi iki yoldan gelir: günlük hesap maili (kartsız) ve Paracard özeti (kartlı). hesapta: özetteki satırın
    hesap mailindeki kaydı aranır; değilse tersi. Nakit çekimde yer adı tutmaz, tutar ve gün (±3) yeter."""
    kosul = ("mail_id LIKE 'hesap:%' AND card IS NULL AND kind IN ('harcama','odeme')" if hesapta
             else "card IN (SELECT card FROM cards WHERE card_type='paracard') AND kind='harcama' AND hesap_no IS NULL")
    for r in db.conn.execute(f"SELECT id, description FROM {tablo} WHERE {kosul} AND amount_kurus=? AND abs(julianday(date)-julianday(?))<=3 "
                             "ORDER BY abs(julianday(date)-julianday(?))", (amount, d, d)):
        cekim = _norm(r["description"]).startswith("NAKIT CEKIM")
        if r["id"] not in used and cekim == nakit and (nakit or (_tokens(r["description"]) & _tokens(desc)) - _GENERIC):
            used.add(r["id"])
            return r["id"]
    return None


def _same_as_mail_plan(db: Database, card: str | None, ln: ek.StatementLine) -> bool:
    """Taksitli alışveriş anlık mailden ya da elle zaten eklendi mi? Kartı yazılmamışsa ekstredeki kart yazılır."""
    t = ln.taksit
    purchase = add_months(ln.date, -(t.no - 1))
    lo, hi = (purchase - timedelta(days=40)).isoformat(), (purchase + timedelta(days=40)).isoformat()
    r = db.conn.execute(
        "SELECT id, card FROM installment_plans WHERE (mail_id IS NULL OR mail_id NOT LIKE 'plan:%') AND count=? "
        "AND abs(total_kurus-?)<=? AND first_date BETWEEN ? AND ? AND (card=? OR card IS NULL) ORDER BY card IS NULL",
        (t.count, t.total, t.count, lo, hi, card)).fetchone()
    if r and card and not r["card"]:
        db.update_plan(r["id"], card=card)
    return r is not None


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
    db.cards()                        # yeni kart listeye türüyle eklenir (Paracard eşleşmesi türe bakar)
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
            if db.plan_by_key(key) or db.silindi(key):
                continue  # önceki ekstreden zaten biliniyor ya da kullanıcı sildi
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
            if st.card_type == "paracard" and kind == HARCAMA:
                es = _paracard_esi(db, ln.amount, d, ln.description, ln.cash, used_mail_tx, hesapta=True)
                if es is not None:
                    db.update_transaction(es, card=st.card, kind=HARCAMA)
                    continue
            if _silinmisti(db, lambda tablo: _same_as_mail_tx(db, st.card, kind, ln.date, ln.amount, ln.description, set(), tablo)) or (
                    st.card_type == "paracard" and kind == HARCAMA
                    and _silinmisti(db, lambda tablo: _paracard_esi(db, ln.amount, d, ln.description, ln.cash, set(), True, tablo))):
                db.mark_mail(line_id, "silindi", d, desc)
                continue
        if db.add_transaction(d, desc, ln.amount, kind, card=st.card, source="ekstre",
                              mail_id=line_id, tag_id=tag):
            res.added += 1
    return True


def _es_kayit(db: Database, kinds: tuple, amount: int, d: str, gun: int, used: set, card: str | None = None, tablo: str = "transactions"):
    """Aynı para hareketi başka yoldan (transfer maili, elle giriş, ekstre) zaten kayıtlı mı? Her kayıt bir kez eşleşir:
    önceki çekmelerde eşleşenlerin hesap_no'su doludur."""
    for r in db.conn.execute(
            f"SELECT * FROM {tablo} WHERE hesap_no IS NULL AND source<>'dosya' AND kind IN ({','.join('?' * len(kinds))}) AND amount_kurus=? "
            "AND abs(julianday(date)-julianday(?))<=? AND (? IS NULL OR card=? OR card IS NULL) "
            "AND (mail_id IS NULL OR mail_id NOT LIKE 'hesap:%') ORDER BY abs(julianday(date)-julianday(?))",
            (*kinds, amount, d, gun, card, card, d)):
        if r["id"] not in used:
            used.add(r["id"])
            return r
    return None


def _kime(db: Database, ad: str) -> int | None:
    uyan = [p["id"] for p in db.people() if isim_uyar(p["name"], ad)]
    return uyan[0] if len(uyan) == 1 else None            # iki kişiye de uyuyorsa tahmin etme


def _hesap_hareketi(db: Database, mv: garanti.AccountMove, res: SyncResult, used: set):
    """Günlük hesap hareketleri mailindeki bir satır. Dekont numarası tekildir: yeniden okununca ikinci kez yazılmaz."""
    mid, low, tutar = f"hesap:{mv.ref}", garanti._low(f"{mv.label} {mv.description}"), abs(mv.amount)
    if not tutar or db.get_transaction_by_mail(mid) or db.conn.execute(
            "SELECT 1 FROM review_mails WHERE mail_id=?", (mid,)).fetchone():
        return
    kisi, tag, card = None, None, None
    ayni = lambda kinds, gun: lambda tablo: (r := _es_kayit(db, kinds, tutar, mv.date, gun, set(), card, tablo)) and r["id"]      # noqa: E731
    if mv.amount < 0 and ("kart ödemesi" in low or "k.kartı ödeme" in low):
        kind, desc, card = KART_ODEMESI, "Kredi kartı borç ödemesi", garanti.find_card(mv.description)
        es = _es_kayit(db, (KART_ODEMESI,), tutar, mv.date, 3, used, card)
        silinen = ayni((KART_ODEMESI,), 3)
        if es and card and not es["card"]:
            db.update_transaction(es["id"], card=card)
    elif "transfer" in low or re.search(r"\b(hvl|eft|fast|havale)\b", low):
        ad = re.sub(r"\s+", " ", mv.description.rsplit("-", 1)[-1]).strip()
        giden = mv.amount < 0
        kind = ODEME if giden else GELIR
        desc = (f"Havale → {ad}" if giden else f"Gelen havale ← {ad}") if ad else ("Giden havale" if giden else "Gelen havale")
        if isim_uyar(db.get_setting("kullanici_adi") or "", ad):
            kind = AKTARIM
        else:
            kisi = _kime(db, ad)
        es = _es_kayit(db, (ODEME if giden else GELIR, AKTARIM), tutar, mv.date, 1, used)
        silinen = ayni((ODEME if giden else GELIR, AKTARIM), 1)
        if es and es["source"] == "mail" and "*" in es["description"]:      # maskeli ad açığa çıktı
            yeni = {"description": desc, "kind": kind}
            if kisi and not es["person_id"] and not db.splits("islem", es["id"]):
                yeni["person_id"] = kisi
                res.people += 1
            db.update_transaction(es["id"], **yeni)
    else:
        if mv.amount < 0 and "kredi" in low and "taksit" in low and db.loans():
            db.mark_mail(mid, "islendi", mv.date, mv.description)           # Krediler'deki planda zaten var
            return
        cekim = mv.amount < 0 and ("atm" in low or "para çekme" in low or "nakit çek" in low)
        kind = HARCAMA if cekim else ODEME if mv.amount < 0 else AKTARIM if "kredi" in low else GELIR    # çekilen kredi gelir değildir
        desc = ("Nakit çekim - " if cekim else "") + (mv.description or mv.label)
        if "maaş" in low and "maaş" not in garanti._low(desc):
            desc = f"Maaş - {desc}"
        tag = db.tag_id_by_name("Nakit Çekim") if cekim else None
        es = (kind in (HARCAMA, ODEME) and _paracard_esi(db, tutar, mv.date, desc, cekim, used, hesapta=False)
              or _es_kayit(db, (kind,), tutar, mv.date, 1, used))
        silinen = lambda tablo: (ayni((kind,), 1)(tablo) or (_paracard_esi(db, tutar, mv.date, desc, cekim, set(), False, tablo)      # noqa: E731
                                                            if kind in (HARCAMA, ODEME) else None))
    if es:
        db.update_transaction(es if isinstance(es, int) else es["id"], hesap_no=mid)
    if es or _silinmisti(db, silinen):
        db.mark_mail(mid, "islendi", mv.date, mv.description)
        return
    if db.add_transaction(mv.date, desc, tutar, kind, card=card, source="mail", mail_id=mid, person_id=kisi, tag_id=tag):
        res.added += 1
        res.payments += kind == KART_ODEMESI
        res.people += kisi is not None


def _hesap_maili(db: Database, body: str, res: SyncResult, used: set) -> bool:
    h = garanti.parse_account(body)
    if not h:
        return False
    hesap, hareketler, bakiye = h
    for mv in hareketler:
        _hesap_hareketi(db, mv, res, used)
    gunler = {mv.date: mv.balance for mv in hareketler}         # dekont sırasında: günün son bakiyesi kalır
    if bakiye:
        gunler[bakiye[0]] = bakiye[1]
    for gun, tutar in gunler.items():
        db.set_account_balance(hesap, gun, tutar)
    if min(gunler.values()) < 0 and not db.advances():
        db.add_advance("Açık hesap", 0)                         # limiti kullanıcı yazar, borcu bakiyeden gelir
    res.balance = db.conn.execute("SELECT balance_kurus FROM account_balances WHERE account=? ORDER BY date DESC",
                                  (hesap,)).fetchone()[0]
    return True


def import_mails(db: Database, mails: list[RawMail]) -> SyncResult:
    res = SyncResult()
    known = db.known_mail_ids()
    used: set = set()                 # bu çekmede hesap hareketiyle eşleşen kayıtlar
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
                if isim_uyar(db.get_setting("kullanici_adi") or "", tr.counterparty):
                    kind = AKTARIM
                # günlük hesap hareketleri daha önce okunduysa aynı havale oradan kayıtlıdır
                if db.conn.execute("SELECT 1 FROM transactions WHERE mail_id LIKE 'hesap:%' AND kind IN (?,?) AND amount_kurus=? "
                                   "AND date=?", (kind, AKTARIM, tr.amount, tr.date.isoformat())).fetchone() or _silinmisti(
                        db, lambda tablo: (r := db.conn.execute(f"SELECT id FROM {tablo} WHERE mail_id LIKE 'hesap:%' AND kind IN (?,?) AND amount_kurus=? "
                                                                "AND date=?", (kind, AKTARIM, tr.amount, tr.date.isoformat())).fetchone()) and r["id"]):
                    db.mark_mail(m.mail_id, "islendi", mdate, m.subject)
                    continue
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

            # 4) Günlük hesap hareketleri ve bakiye
            if _hesap_maili(db, body, res, used):
                db.mark_mail(m.mail_id, "islendi", mdate, m.subject)
                continue

            # 5) Günlük özet: işlemler zaten tek tek geliyor, tekrar sayılmaz
            if garanti.is_summary_mail(m.subject, body):
                if lim:
                    db.mark_mail(m.mail_id, "islendi", mdate, m.subject)
                    continue
                if db.add_review_mail(m.mail_id, mdate, m.subject, body):
                    res.review += 1
                continue

            # 6) Bilgi amaçlı mailler
            if ek.is_ignorable(m.subject) or ("ekstre" in (m.subject or "").lower() and not m.attachments):
                db.mark_mail(m.mail_id, "yoksayildi", mdate, m.subject)
                res.ignored += 1
                continue

            # 7) Tek işlem bildirimi (Garanti her harcamada atıyor)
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
            else:
                eski = db.get_transaction_by_mail(m.mail_id)      # işyeri okunamamış eski kayıt: adı ve etiketi tamamla
                if eski and eski["description"] == ADSIZ_HARCAMA != p.description:
                    db.update_transaction(eski["id"], description=p.description,
                                          tag_id=eski["tag_id"] or db.match_tag(p.description))
                    res.renamed += 1
    db.set_setting("son_mail_cekme", date.today().isoformat())
    return res
