"""Kredi kartı limiti, krediler, avans hesabı ve kişilere bölme testleri.

Anlık işlem bildirimi örnekleri Garanti'nin bildirim dilinden üretildi; gerçek örnek
geldiğinde tests/fixtures/mails altına anonimleştirilip eklenmeli.
"""

from datetime import date
from pathlib import Path

import pytest

from app.data import calc
from app.data.db import (AVANS_KULLANIM, AVANS_ODEME, HARCAMA, IADE, KART_ODEMESI, PAY_ISLEM, PAY_KREDI,
                         PAY_TAKSIT, Database)
from app.mail.imap_client import RawMail
from app.mail.sync import import_mails
from app.parsers import garanti
from app.parsers import garanti_ekstre as ek

SAMPLE = (Path(__file__).parent / "fixtures" / "mails" / "ekstre_ornek.txt").read_text(encoding="utf-8")
SENDER = "Garanti BBVA <garantibbva@garantibbva.com.tr>"

ANLIK = ("Değerli Müşterimiz, 5549********1111 numaralı kartınız ile 06.12.2026 tarihinde MIGROS KADIKOY "
         "işyerinde 1.250,50 TL tutarında harcama yapılmıştır. Kartınızın kullanılabilir limiti 20.000,00 TL'dir.")
ANLIK_TAKSIT = ("5549********1111 numaralı kartınız ile 07.12.2026 tarihinde TEKNOSA işyerinde 6.000,00 TL "
                "tutarında 3 taksitli harcama yapılmıştır.")
GUNLUK = ("Günlük Kart Bilgilendirme\nSayın Müşterimiz, 5549********1111 numaralı kartınızın kullanılabilir "
          "limiti 18.500,00 TL'dir. Bugünkü işlemleriniz: MIGROS 1.250,50 TL, SHELL 500,00 TL")


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "t.db")
    yield d
    d.close()


# ---------------------------------------------------------------- bölme
def test_loan_split_example(db):
    """17.500 ₺ kredi: 6.000 Beyti, 6.000 Mirac, kalan 5.500 ben."""
    beyti, mirac = db.add_person("Beyti"), db.add_person("Mirac")
    ln = db.add_loan("İhtiyaç kredisi", 1750000, 12, "2026-11-15")
    db.set_splits(PAY_KREDI, ln, {beyti: 600000, mirac: 600000})

    dues = calc.dues_in_month(db, 2026, 12)
    assert len(dues) == 1 and dues[0].my_share == 550000
    assert sorted(a for _p, _n, a in dues[0].shares) == [600000, 600000]

    b = {x.name: x for x in calc.person_balances(db, 2026, 12)}
    assert b["Beyti"].bu_ay == 600000 and b["Beyti"].toplam == 1200000   # Kasım + Aralık
    # Aralık'tan sonra 10 taksit daha
    fut = calc.person_future_debt(db, 2026, 12)
    assert fut[beyti] == 10 * 600000 and fut[mirac] == 10 * 600000

    plan = calc.forward_plan(db, 2026, 12, 12)
    assert plan[0].by_person == {beyti: 600000, mirac: 600000} and plan[0].ben == 550000
    assert plan[11].total == 0  # Kasım 2027: kredi bitti (12 taksit Ekim 2027'de son)


def test_split_caps_and_clears_single_person(db):
    beyti = db.add_person("Beyti")
    tx = db.add_transaction("2026-12-03", "MIGROS", 100000, person_id=beyti)
    db.set_splits(PAY_ISLEM, tx, {beyti: 40000})
    assert db.get_transaction(tx)["person_id"] is None          # pay verilince tek kişi ataması kalkar
    assert calc.person_balances(db, 2026, 12)[0].kart == 40000
    db.update_transaction(tx, person_id=beyti)                  # yeniden tek kişiye atanınca paylar silinir
    assert db.splits(PAY_ISLEM, tx) == []
    assert calc.person_balances(db, 2026, 12)[0].kart == 100000
    # payların toplamı tutarı aşamaz
    row = db.get_transaction(tx)
    assert sum(a for *_x, a in calc.tx_share_amounts(row, [{"person_id": 1, "person_name": "x",
                                                             "amount_kurus": 999999}])) == 100000


def test_plan_split_per_month_and_last_installment(db):
    mirac = db.add_person("Mirac")
    pl = db.add_plan("Telefon", 1000000, 3, "2026-12-10")   # 3.333,33 + 3.333,33 + 3.333,34
    db.set_splits(PAY_TAKSIT, pl, {mirac: 166667})          # yarısı
    months = calc.forward_plan(db, 2026, 12, 3)
    # son taksit yuvarlama farkı kadar büyükse pay da aynı oranda büyür
    assert [m.by_person.get(mirac) for m in months] == [166667, 166667, 166668]
    assert sum(m.ben for m in months) == 1000000 - (2 * 166667 + 166668)
    db.delete_plan(pl)
    assert db.splits(PAY_TAKSIT, pl) == []


# ---------------------------------------------------------------- kart limiti
def test_statement_limit_parsed():
    st = ek.parse_statement_text(SAMPLE)
    assert st.limit == 5000000 and st.available == 2125040
    assert st.charges_total() == st.total


def test_card_available_from_statement_and_later_spend(db, monkeypatch):
    monkeypatch.setattr(ek, "pdf_to_text", lambda data: data.decode("utf-8"))
    import_mails(db, [RawMail("<e1>", SENDER, "Bonus Ekstresi (TL) - Aralık", date(2026, 12, 5), "",
                              [("a.pdf", SAMPLE.encode("utf-8"))])])
    cs = {c.card: c for c in calc.card_statuses(db)}["1111"]
    assert cs.limit == 5000000 and cs.available == 2125040 and cs.anchor_date == "2026-12-04"
    # kesimden sonra: 1.000 harcama, 6.000 taksitli alışveriş (tamamı düşer), 200 iade, 3.000 ödeme
    db.add_transaction("2026-12-06", "MIGROS", 100000, HARCAMA, card="1111")
    db.add_plan("TEKNOSA", 600000, 3, "2026-12-07", card="1111")
    db.add_transaction("2026-12-07", "IADE", 20000, IADE, card="1111")
    db.add_transaction("2026-12-08", "Kart ödemesi", 300000, KART_ODEMESI, card="1111")
    db.add_transaction("2026-12-02", "eski", 50000, HARCAMA, card="1111")  # kesimden önce: sayılmaz
    cs = {c.card: c for c in calc.card_statuses(db)}["1111"]
    assert cs.available == 2125040 - 100000 - 600000 + 20000 + 300000
    assert cs.used == 5000000 - cs.available


def test_manual_card_limit_entry(db):
    db.upsert_card("2518", name="Bonus", limit_kurus=40000000)
    db.set_card_available("2518", 20648212, "2026-12-04", "elle")
    db.set_card_available("2518", 1, "2026-11-01", "ekstre")   # eski bilgi yenisini ezmez
    cs = calc.card_statuses(db)[0]
    assert cs.available == 20648212 and cs.used == 40000000 - 20648212


# ---------------------------------------------------------------- mailler
def test_instant_mail_parse():
    p = garanti.parse("Kart Harcama Bildirimi", ANLIK, date(2026, 12, 6))
    assert p.kind == HARCAMA and p.amount_kurus == 125050 and p.card == "1111"
    assert p.date == "2026-12-06" and "MIGROS" in p.description
    lim = garanti.parse_limit(ANLIK)
    assert lim.card == "1111" and lim.available == 2000000
    t = garanti.parse("Kart Harcama Bildirimi", ANLIK_TAKSIT, date(2026, 12, 7))
    assert t.installments == 3 and t.amount_kurus == 600000


def test_instant_mail_then_statement_not_double_counted(db, monkeypatch):
    monkeypatch.setattr(ek, "pdf_to_text", lambda data: data.decode("utf-8"))
    beyti = db.add_person("Beyti")
    body = ANLIK.replace("06.12.2026", "25.11.2026").replace("MIGROS KADIKOY", "UBER EATS YEMEK") \
                .replace("1.250,50", "500,00")
    r = import_mails(db, [RawMail("<a1>", SENDER, "Kart Harcama Bildirimi", date(2026, 11, 25), body)])
    assert r.added == 1 and r.limits == 1
    tx = db.transactions(search="UBER")[0]
    db.set_splits(PAY_ISLEM, tx["id"], {beyti: 25000})
    # aynı harcama ay sonunda ekstrede de geliyor
    import_mails(db, [RawMail("<e1>", SENDER, "Bonus Ekstresi", date(2026, 12, 5), "",
                              [("a.pdf", SAMPLE.encode("utf-8"))])])
    ubers = db.transactions(search="UBER")
    assert len(ubers) == 1 and ubers[0]["source"] == "mail"
    assert db.splits(PAY_ISLEM, ubers[0]["id"])[0]["amount_kurus"] == 25000   # paylar korunur
    # ekstre limiti (04.12) anlık maildeki (25.11) bilgiden yeni olduğu için onu geçer
    assert db.card("1111")["avail_kurus"] == 2125040


def test_same_amount_different_merchant_not_merged(db, monkeypatch):
    """Aynı tutar ve tarihteki başka bir alışveriş (mailde farklı işyeri) ekstre satırını yutmaz."""
    monkeypatch.setattr(ek, "pdf_to_text", lambda data: data.decode("utf-8"))
    body = ANLIK.replace("06.12.2026", "25.11.2026").replace("MIGROS KADIKOY", "KAHVE DUNYASI") \
                .replace("1.250,50", "500,00")
    import_mails(db, [RawMail("<a1>", SENDER, "Kart Harcama Bildirimi", date(2026, 11, 25), body)])
    import_mails(db, [RawMail("<e1>", SENDER, "Bonus Ekstresi", date(2026, 12, 5), "",
                              [("a.pdf", SAMPLE.encode("utf-8"))])])
    assert len(db.transactions(search="UBER")) == 1
    assert len(db.transactions(search="KAHVE")) == 1


def test_instant_installment_mail_then_statement(db, monkeypatch):
    monkeypatch.setattr(ek, "pdf_to_text", lambda data: data.decode("utf-8"))
    body = ("5549********1111 numaralı kartınız ile 19.11.2026 tarihinde IYZICO/BKMKİTAP.COM işyerinde "
            "929,05 TL tutarında 3 taksitli harcama yapılmıştır.")
    r = import_mails(db, [RawMail("<a2>", SENDER, "Kart Harcama Bildirimi", date(2026, 11, 19), body)])
    assert r.plans == 1
    r = import_mails(db, [RawMail("<e1>", SENDER, "Bonus Ekstresi", date(2026, 12, 5), "",
                                  [("a.pdf", SAMPLE.encode("utf-8"))])])
    assert r.plans == 2   # eureko + denta; kitap taksiti mailden zaten vardı
    assert len([p for p in db.plans() if "BKM" in p["description"].upper()]) == 1


def test_daily_summary_mail_only_updates_limit(db):
    r = import_mails(db, [RawMail("<g1>", SENDER, "Günlük Kart Bilgilendirme", date(2026, 12, 7), GUNLUK)])
    assert r.added == 0 and r.review == 0 and r.limits == 1
    assert db.card("1111")["avail_kurus"] == 1850000
    # limit bilgisi olmayan günlük özet incelenecek listesine düşer, işlem olarak sayılmaz
    r = import_mails(db, [RawMail("<g2>", SENDER, "Günlük Hesap Hareketleri", date(2026, 12, 8),
                                  "Bugünkü işlemleriniz: MIGROS 1.250,50 TL harcama")])
    assert r.added == 0 and r.review == 1


def test_loan_installment_mail_not_double_counted(db):
    db.add_loan("İhtiyaç", 1750000, 12, "2026-11-15")
    body = "Kredi taksit ödemeniz 15.12.2026 tarihinde 17.500,00 TL tutarında hesabınızdan tahsil edilmiştir."
    r = import_mails(db, [RawMail("<k1>", SENDER, "Kredi Taksit Ödemesi", date(2026, 12, 15), body)])
    assert r.added == 0 and r.review == 0
    assert calc.month_summary(db, 2026, 12).odeme == 1750000


# ---------------------------------------------------------------- avans hesabı
def test_advance_account(db):
    acc = db.add_advance("Açık avans", 2000000, monthly_rate=4.25)
    db.add_advance_move(acc, "2026-12-01", 500000, AVANS_KULLANIM, "Başlangıç borcu")
    db.add_advance_move(acc, "2026-12-05", 300000, AVANS_KULLANIM)
    db.add_advance_move(acc, "2026-12-07", 200000, AVANS_ODEME)
    a = calc.advance_statuses(db)[0]
    assert a.debt == 600000 and a.remaining == 1400000 and a.est_interest == 25500
    db.delete_advance(acc)
    assert calc.advance_statuses(db) == []


def test_loan_schedule_and_update(db):
    ln = db.add_loan("Taşıt", 1000000, 4, "2026-10-01")
    db.update_loan(ln, monthly_kurus=1200000)
    rows = calc.loan_schedule(db, db.loans()[0], today=date(2026, 12, 7))
    assert [r.paid for r in rows] == [True, True, True, False] and rows[0].amount == 1200000
