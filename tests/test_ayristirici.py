"""Tutar ve tarih okuma, banka maili, bildirim ve ekstre ayrıştırıcıları (veritabanı yok)."""

from datetime import date

import pytest

from app.data import calc
from app.data.db import HARCAMA, KART_ODEMESI, isim_uyar
from app.data.money import add_months, fmt_tl, parse_tl
from app.parsers import garanti, garanti_ekstre as ek
from tests.ornekler import ANLIK, SAMPLE, SAMPLE_HTML, TRANSFER_HTML


def test_money():
    assert parse_tl("1.234,56") == 123456
    assert parse_tl("1.234") == 123400
    assert parse_tl("250,5 TL") == 25050
    assert parse_tl("99.90") == 9990
    assert fmt_tl(123456) == "1.234,56 ₺"
    assert fmt_tl(200000) == "2.000 ₺"
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 1, 15), -2) == date(2025, 11, 15)


def test_calculator():
    assert calc.calc_first_date(date(2027, 5, 10), 6) == date(2026, 12, 10)
    assert calc.calc_first_from_remaining(date(2027, 1, 10), 4, 6) == date(2026, 11, 10)


def test_parser_samples():
    p = garanti.parse("Kartınızla harcama yapıldı", SAMPLE_HTML)
    assert p.kind == HARCAMA and p.amount_kurus == 125075
    assert p.date == "2026-12-05" and p.card == "1234"
    assert "MIGROS" in p.description

    p = garanti.parse("Taksitli işlem", "1234 ile biten kartınızla 01.12.2026 tarihinde TEKNOSA "
                      "işyerinde 6 taksitli 12.000,00 TL tutarında alışveriş yapılmıştır.")
    assert p.installments == 6 and p.amount_kurus == 1200000

    p = garanti.parse("Ödemeniz alındı", "Kredi kartı ödemesi 3.500,00 TL olarak 10.12.2026 tarihinde alınmıştır.")
    assert p.kind == KART_ODEMESI

    assert garanti.parse("Kampanya", "Bonus kazanma fırsatı! 100 TL") is None
    assert garanti.parse("Hesap özetiniz hazır", "Ekstre borcunuz 5.000,00 TL") is None


ANLIK_TAKSIT = ("5549********1111 numaralı kartınız ile 07.12.2026 tarihinde TEKNOSA işyerinde 6.000,00 TL "
                "tutarında 3 taksitli harcama yapılmıştır.")


# ---------------------------------------------------------------- mailler
def test_instant_mail_parse():
    p = garanti.parse("Kart Harcama Bildirimi", ANLIK, date(2026, 12, 6))
    assert p.kind == HARCAMA and p.amount_kurus == 125050 and p.card == "1111"
    assert p.date == "2026-12-06" and "MIGROS" in p.description
    lim = garanti.parse_limit(ANLIK)
    assert lim.card == "1111" and lim.available == 2000000
    t = garanti.parse("Kart Harcama Bildirimi", ANLIK_TAKSIT, date(2026, 12, 7))
    assert t.installments == 3 and t.amount_kurus == 600000


@pytest.mark.parametrize("metin, kurus", [
    ("1.250 TL tutarında", 125000), ("10.000 TL tutarında", 1000000), ("1.234.567,89 TL", 123456789), ("750 TL tutarında", 75000),
    ("1250.50 TL tutarında", None),                                      # anlaşılmayan biçim yanlış okunmaz, incelemeye düşer
    ("Kullanılabilir limitiniz 12.345,67 TL. Market 50,00 TL", 5000)])
def test_tutar_okuma(metin, kurus):
    assert garanti.find_amount(metin) == kurus


@pytest.mark.parametrize("ek, taksit", [
    ("3 taksit fırsatını kaçırmayın.", 1), ("Peşin fiyatına 6 taksit!", 1), ("Bu işlem 6 taksitlidir.", 6),
    ("1.250,00 TL işlem 4 taksitle yapıldı. 9 taksit imkanı sizi bekliyor.", 4)])
def test_taksit_reklami_plan_acmaz(ek, taksit):
    p = garanti.parse("Harcama", f"1234 ile biten kartınızla 1.250,00 TL tutarında harcama yapılmıştır. {ek}", date(2026, 12, 20))
    assert (p.amount_kurus, p.installments) == (125000, taksit)


def test_maskeli_ad_eslesmesi():
    assert isim_uyar("Ayşe", "AYŞE ÖRNEK") and isim_uyar("Ayşe", "AY** ÖR***")
    assert not isim_uyar("Ayşe", "AYDIN ÖRNEK") and not isim_uyar("Ali", "VELİ ALİ") and not isim_uyar("", "X Y")


def test_statement_header_and_total():
    st = ek.parse_statement_text(SAMPLE)
    assert st.card == "1111" and st.card_type == "kredi"
    assert st.cut_date == date(2026, 12, 4) and st.due_date == date(2026, 12, 14)
    assert st.total == 736324 and st.min_payment == 390000
    assert st.limit == 5000000 and st.available == 2125040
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


PARACARD = """PARACARD HESAP CETVELİ BİLGİLERİ
Hesap Kesim Tarihiniz 30 Kasım 2026
PARACARD İŞLEMLERİNİZ
KART NO : 5170 40** **** 2222
İşlem Tarihi Hesap No Dönem İçi İşlemler Bonus (TL) Tutar (TL)
NAKİT ÇEKİM İŞLEMLERİNİZ
03 Kasım 2026 342-1234567 İBB FINDIKLI MAH. 0,00  10.000,00
TOPLAM NAKİT ÇEKİM TUTARINIZ 0,00 10.000,00
"""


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
