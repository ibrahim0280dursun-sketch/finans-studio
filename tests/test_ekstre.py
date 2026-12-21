"""Garanti ekstre ve para transferi ayrıştırma testleri.

Örnek metin gerçek ekstre biçiminden üretildi; kişisel bilgiler değiştirildi.
"""

from datetime import date
from pathlib import Path

import pytest

from app.data import calc
from app.data.db import IADE, KART_ODEMESI, ODEME, Database
from app.mail.imap_client import RawMail
from app.mail.sync import import_mails
from app.parsers import garanti_ekstre as ek

SAMPLE = (Path(__file__).parent / "fixtures" / "mails" / "ekstre_ornek.txt").read_text(encoding="utf-8")

PARACARD = """PARACARD HESAP CETVELİ BİLGİLERİ
Hesap Kesim Tarihiniz 30 Kasım 2026
PARACARD İŞLEMLERİNİZ
KART NO : 5170 40** **** 2222
İşlem Tarihi Hesap No Dönem İçi İşlemler Bonus (TL) Tutar (TL)
NAKİT ÇEKİM İŞLEMLERİNİZ
03 Kasım 2026 342-1234567 İBB FINDIKLI MAH. 0,00  10.000,00
TOPLAM NAKİT ÇEKİM TUTARINIZ 0,00 10.000,00
"""

TRANSFER_HTML = """<td>Giden PT Bilgilendirmesi<h2>Havale</h2> Değerli Müşterimiz, <b>Para transferi işleminiz
gerçekleşmiştir.</b><br><b>Gönderen Bilgileri: </b>ÖR***** Kİ**** MASLAK - 342 ****327<br>
<b>Alıcı Bilgileri: </b>SE** TÜ**** YAKACIK - 1230 TR79000***179<br>Tutar: 2.000,00 TL<br>
İşlem Tarihi: 04.12.2026 16:47<br>Açıklama: borç<br>Garanti BBVA</td>"""


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "t.db")
    yield d
    d.close()


def test_statement_header_and_total():
    st = ek.parse_statement_text(SAMPLE)
    assert st.card == "1111" and st.card_type == "kredi"
    assert st.cut_date == date(2026, 12, 4) and st.due_date == date(2026, 12, 14)
    assert st.total == 736324 and st.min_payment == 390000
    # Satırların toplamı ekstredeki dönem borcunu tutmalı
    assert st.charges_total() == st.total


def test_statement_lines():
    st = ek.parse_statement_text(SAMPLE)
    by = {ln.description: ln for ln in st.lines}
    assert by["ÖDEMENİZ İÇİN TEŞEKKÜR EDERİZ"].payment
    assert not any(d.startswith("BONUS") for d in by)
    t = by["EUREKO- 0000000000-000"].taksit
    assert (t.monthly, t.count, t.total, t.no) == (61129, 9, 550000, 3)
    assert by["ANTHROPIC* CLAUDE SUB"].amount == 125205
    assert by["Google YouTube"].amount == 11999


def test_paracard_cash():
    st = ek.parse_statement_text(PARACARD)
    assert st.card == "2222" and st.card_type == "paracard"
    assert len(st.lines) == 1 and st.lines[0].cash and st.lines[0].amount == 1000000
    assert st.lines[0].description == "İBB FINDIKLI MAH."


def test_transfer():
    from app.parsers.garanti import html_to_text
    tr = ek.parse_transfer("Para Transferi Bilgilendirmesi", html_to_text(TRANSFER_HTML))
    assert tr.outgoing and tr.amount == 200000 and tr.date == date(2026, 12, 4)
    assert tr.counterparty == "SE** TÜ****"


def test_import_statement_mail(db, monkeypatch):
    monkeypatch.setattr(ek, "pdf_to_text", lambda data: data.decode("utf-8"))
    sender = "Garanti BBVA <garantibbva@garantibbva.com.tr>"
    mails = [
        RawMail("<e1>", sender, "Bonus Ekstresi (TL) - Aralık", date(2026, 12, 5), "özet",
                [("BonusCardEkstre.pdf", SAMPLE.encode("utf-8"))]),
        RawMail("<t1>", sender, "Para Transferi Bilgilendirmesi", date(2026, 12, 4), TRANSFER_HTML),
        RawMail("<d1>", "dekont@garantibbva.com.tr", "DEKONT", date(2026, 12, 1), "ekte", []),
        RawMail("<f1>", sender, "Avans Hesap Faiz Oranı Bilgilendirmesi", date(2026, 12, 1), "oran"),
    ]
    r = import_mails(db, mails)
    assert r.statements == 1 and r.transfers == 1 and r.ignored == 2 and r.review == 0
    # 3 taksit planı (kitap, eureko, denta); EERA iptal edildi
    assert r.plans == 3
    assert len(db.latest_statements()) == 1
    kinds = [t["kind"] for t in db.transactions()]
    assert kinds.count(KART_ODEMESI) == 1
    assert kinds.count(IADE) == 2          # trendyol iadesi + hepsipay taksit iadesi
    assert kinds.count(ODEME) == 1         # havale
    assert db.transactions(search="UBER")[0]["tag_name"] == "Yemek"
    assert db.transactions(search="Havale")[0]["tag_name"] == "Transfer"

    # Aynı mailler tekrar gelirse hiçbir şey çiftlenmez
    r2 = import_mails(db, mails)
    assert r2.added == 0 and r2.plans == 0 and r2.statements == 0

    # Silinen taksit planı sonraki ekstreyle geri gelmez
    db.delete_plan(next(p["id"] for p in db.plans() if "EUREKO" in p["description"]))

    # Bir sonraki ayın ekstresi aynı taksitleri gösterirse yeni plan açılmaz
    nxt = SAMPLE.replace("04 Aralık 2026", "03 Ocak 2027").replace("3.Taksit", "4.Taksit") \
                .replace("1.Taksit 0,84", "2.Taksit 0,84").replace("4.Taksit 1.373,61", "5.Taksit 1.373,61")
    r3 = import_mails(db, [RawMail("<e2>", sender, "Bonus Ekstresi (TL) - Ocak", date(2027, 1, 4), "",
                                   [("x.pdf", nxt.encode("utf-8"))])])
    assert r3.statements == 1 and r3.plans == 0


def test_plan_schedule_from_statement(db, monkeypatch):
    monkeypatch.setattr(ek, "pdf_to_text", lambda data: data.decode("utf-8"))
    import_mails(db, [RawMail("<e1>", "garantibbva@garantibbva.com.tr", "Bonus Ekstresi", date(2026, 12, 5),
                              "", [("a.pdf", SAMPLE.encode("utf-8"))])])
    # Eureko 9 taksit, Aralık'ta 3. taksit -> Ekim'de başlamış, Haziran 2027'de biter
    eureko = next(d for d in calc.debt_statuses(db, today=date(2026, 12, 10)) if "EUREKO" in d.description)
    assert eureko.end_date == date(2027, 6, 2)
    assert eureko.paid_count == 3 and eureko.remaining_amount == 61129 * 5 + (550000 - 61129 * 8)
