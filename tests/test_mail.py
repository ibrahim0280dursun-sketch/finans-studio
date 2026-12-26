"""Maillerin veritabanına işlenmesi (sync.py): çift kayıt, silinen kayıt, ekstre, hesap hareketi, limit."""

from datetime import date

import pytest

from app.data import calc, tahmin
from app.data.db import HARCAMA, IADE, KART_ODEMESI, ODEME, PAY_ISLEM
from app.kopru import Kopru
from app.mail import imap_client
from app.mail.imap_client import RawMail
from app.mail.sync import SyncResult, import_mails, import_statement
from app.parsers import garanti_ekstre as ek
from app.parsers.garanti_ekstre import Statement, StatementLine
from tests.ornekler import ANLIK, SAMPLE, SAMPLE_HTML, TRANSFER_HTML, hareket


def test_taninan_mail_indirilmez(monkeypatch):
    kutu = {b"7": b"Message-ID: <a@x>\r\n", b"8": b"Message-ID:\r\n <b@x>\r\n", b"9": b""}      # katlanmış başlık, kimliksiz mail
    indi, adim = [], []

    class Imap:
        def __init__(self, host, timeout): assert timeout
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def login(self, *a): pass
        def select(self, ad, readonly): assert readonly; return "OK", []

        def uid(self, komut, *a):
            if komut == "SEARCH":
                return "OK", [b" ".join(kutu)]
            assert "BODY.PEEK[" in a[1]                    # okundu yapılmaz
            if "HEADER" in a[1]:
                return "OK", [p for i, u in enumerate(a[0].split(b","))
                              for p in ((b"%d (UID %s BODY[HEADER.FIELDS (MESSAGE-ID)] {9}" % (i + 1, u), kutu[u] + b"\r\n"), b")")]
            indi.append(a[0])
            return "OK", [(b"1 (UID ...", kutu[a[0]] + b"Subject: Harcama\r\n\r\nmetin"), b")"]

    monkeypatch.setattr(imap_client.imaplib, "IMAP4_SSL", Imap)
    cek = lambda bilinen: [m.mail_id for m in imap_client.fetch_bank_mails(
        "a@b", "x", date(2026, 12, 1), bilinen, ilerleme=lambda *n: adim.append(n))]
    assert cek(set()) == ["<a@x>", "<b@x>", "uid-9"] and adim == [(0, 3), (1, 3), (2, 3)]
    indi.clear()
    assert cek({"<b@x>", "uid-9"}) == ["<a@x>"] and indi == [b"7"]
    assert cek({"<a@x>", "<b@x>", "uid-9"}) == [] and indi == [b"7"]


def test_gmail_yanlis_deneme_calisan_baglantiyi_bozmaz(db, monkeypatch):
    kasa, yanit = {"a@example.com": "eski"}, []

    class Gizli:
        get, set = staticmethod(kasa.get), staticmethod(kasa.__setitem__)

    class Imap:
        error = imap_client.imaplib.IMAP4.error

        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass

        def login(self, *a):
            if yanit:
                raise self.error(yanit[0])

    monkeypatch.setattr(imap_client.imaplib, "IMAP4_SSL", Imap)
    db.set_setting("gmail_adres", "a@example.com")
    k = Kopru(db, Gizli())
    dene = lambda adres, sifre: k.kaydet("gmail", None, {"adres": adres, "sifre": sifre, "gun": 90})      # noqa: E731
    assert "3. adım" in dene("ali", "")["hata"] and "2. adım" in dene("b@example.com", "parolam1")["hata"]
    for hata, adim in ((b"Application-specific password required", "2. adım"), (b"Invalid credentials", "3. adım"), (b"IMAP access is disabled", "IMAP")):
        yanit[:] = [hata]
        assert adim in dene("b@example.com", "abcd efgh ijkl mnop")["hata"]
    assert kasa == {"a@example.com": "eski"} and db.get_setting("gmail_adres") == "a@example.com"
    yanit.clear()
    assert dene("b@example.com", "abcd efgh ijkl mnop")["cek"] and kasa["b@example.com"] == "abcdefghijklmnop"
    assert db.get_setting("gmail_adres") == "b@example.com"


def test_banka_dosyasindaki_kayit_garanti_mailini_yutmaz(db):
    db.add_transaction("2026-12-10", "KİRA", 500000, kind="odeme", source="dosya", mail_id="dosya:x")
    db.delete_transaction(db.add_transaction("2026-12-10", "AİDAT", 500000, kind="odeme", source="dosya", mail_id="dosya:y"))
    assert import_mails(db, [hareket(1, "2026-12-10", "FAST-MEHMET YILMAZ", "Para Transferi", "-5.000,00")]).added == 1


def test_import_mails(db):
    mails = [
        RawMail("<a@x>", "Garanti BBVA <bilgilendirme@garantibbva.com.tr>", "Harcama", date(2026, 12, 5), SAMPLE_HTML),
        RawMail("<b@x>", "bilgilendirme@garantibbva.com.tr", "Hesap özetiniz", date(2026, 12, 6), "Ekstre hazır"),
        RawMail("<c@x>", "spam@baska.com", "Harcama", date(2026, 12, 6), SAMPLE_HTML),
    ]
    r = import_mails(db, mails)
    assert (r.added, r.review, r.skipped) == (1, 1, 1)
    r = import_mails(db, mails)  # ikinci kez: çift kayıt yok
    assert r.added == 0 and r.review == 0


def test_silinen_mail_kaydi_geri_gelmez(db):
    mails = [RawMail("<a@x>", "bilgilendirme@garantibbva.com.tr", "Harcama", date(2026, 12, 5), SAMPLE_HTML)]
    import_mails(db, mails)
    db.delete_transaction(db.transactions()[0]["id"])
    Kopru(db).bastan_cek()
    assert import_mails(db, mails).added == 0 and not db.transactions()


@pytest.mark.parametrize("eylem", ["tasi", "sil"])
def test_silinen_havale_hesap_mailiyle_geri_gelmez(db, eylem):
    k, p = Kopru(db), db.add_person("Kuzen")
    i = db.add_transaction("2026-12-10", "Havale → ME**** YI****", 500000, kind="odeme", source="mail", mail_id="T1")
    k.kaydet("tasi", None, {"person": p}, {"ids": [i]}) if eylem == "tasi" else k.sil("islem", [i])
    assert import_mails(db, [hareket(1, "2026-12-10", "FAST-MEHMET YILMAZ", "Para Transferi", "-5.000,00")]).added == 0
    assert calc.month_summary(db, 2026, 12).odeme == 0
    assert calc.person_balances(db, 2026, 12)[0].toplam == (500000 if eylem == "tasi" else 0)
    # yalnızca bir kez sayılır: ertesi günün aynı tutarlı havalesi yazılır
    assert import_mails(db, [hareket(2, "2026-12-11", "FAST-MEHMET YILMAZ", "Para Transferi", "-5.000,00")]).added == 1


def test_silinen_kart_harcamasi_ekstreyle_geri_gelmez(db):
    i = db.add_transaction("2026-12-10", "MIGROS KADIKOY", 12500, card="1234", source="mail", mail_id="M1")
    db.delete_transaction(i)
    st = Statement(card="1234", cut_date=date(2026, 12, 20), total=25000,
                   lines=[StatementLine(date(2026, 12, 10), "MIGROS KADIKOY", 12500), StatementLine(date(2026, 12, 11), "BAKKAL", 12500)])
    import_statement(db, st, "E1", SyncResult())
    assert [t["description"] for t in db.transactions()] == ["BAKKAL"]


def test_ayni_tutarli_ikinci_kayit_kaybolmaz(db):
    db.add_transaction("2026-12-07", "Havale → ME**** YI****", 50000, kind="odeme", source="mail", mail_id="T1")
    assert import_mails(db, [hareket(1, "2026-12-07", "FAST-MEHMET YILMAZ", "Para Transferi", "-500,00")]).added == 0
    assert import_mails(db, [hareket(2, "2026-12-08", "ISKI SU FATURASI", "Fatura Ödeme", "-500,00")]).added == 1
    assert calc.month_summary(db, 2026, 12).odeme == 100000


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


SENDER = "Garanti BBVA <garantibbva@garantibbva.com.tr>"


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


def test_instant_mail_then_statement_not_double_counted(db, monkeypatch):
    monkeypatch.setattr(ek, "pdf_to_text", lambda data: data.decode("utf-8"))
    selin = db.add_person("Selin")
    body = ANLIK.replace("06.12.2026", "25.11.2026").replace("MIGROS KADIKOY", "UBER EATS YEMEK") \
                .replace("1.250,50", "500,00")
    r = import_mails(db, [RawMail("<a1>", SENDER, "Kart Harcama Bildirimi", date(2026, 11, 25), body)])
    assert r.added == 1 and r.limits == 1
    tx = db.transactions(search="UBER")[0]
    db.set_splits(PAY_ISLEM, tx["id"], {selin: 25000})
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


GUNLUK = ("Günlük Kart Bilgilendirme\nSayın Müşterimiz, 5549********1111 numaralı kartınızın kullanılabilir "
          "limiti 18.500,00 TL'dir. Bugünkü işlemleriniz: MIGROS 1.250,50 TL, SHELL 500,00 TL")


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


def test_elle_taksit_karta_baglanir_ve_borc_iki_kez_sayilmaz(db):
    k = Kopru(db)
    db.upsert_card("1111", limit_kurus=10000000, avail_kurus=7000000, avail_date="2026-12-21")
    d = {"description": "Telefon", "total": "30.000", "count": 10, "first": "2027-01-05", "card": "1111", "purchase": "2026-12-20"}
    assert k.kaydet("taksit", None, d) == {}
    assert tahmin.benim_borcum(db, date(2026, 12, 21))["toplam"] == 3000000 and tahmin._eldeki(db, date(2026, 12, 21)) == 0
    assert {a["ad"]: a["deger"] for a in k.form("taksit", 1)["alanlar"]}["card"] == "1111"
    k.kaydet("taksit", 1, {**d, "purchase": "2026-12-22"})                 # limit bilgisinden sonra alındı: borca eklenir
    assert tahmin.benim_borcum(db, date(2026, 12, 21))["toplam"] == 6000000
    assert "hata" in k.kaydet("taksit", None, {**d, "card": "9999"})


def test_elle_taksit_ekstrede_gelince_ciftlenmez(db):
    db.add_plan("Telefon", 300000, 3, "2026-12-10")
    st = ek.Statement(card="1111", cut_date=date(2026, 12, 20), total=100000)
    st.lines = [ek.StatementLine(date(2026, 12, 10), "TEKNOSA", 100000, taksit=ek.Taksit(100000, 3, 300000, 1))]
    import_statement(db, st, "b", SyncResult())
    assert [(p["description"], p["card"]) for p in db.plans()] == [("Telefon", "1111")]


@pytest.mark.parametrize("once_mail", [True, False])
def test_paracard_harcamasi_iki_kaynaktan_bir_kez(db, once_mail):
    mail = lambda: import_mails(db, [hareket(1, "2026-12-05", "MIGROS KADIKOY", "Kart Harcaması", "-250,00"),      # noqa: E731
                                     hareket(2, "2026-12-06", "ATM KADIKOY", "Para Çekme", "-1.000,00")])
    st = ek.Statement(card="9999", card_type="paracard", cut_date=date(2026, 12, 20))
    st.lines = [ek.StatementLine(date(2026, 12, 5), "MIGROS KADIKOY", 25000), ek.StatementLine(date(2026, 12, 5), "BASKA YER", 25000),
                ek.StatementLine(date(2026, 12, 6), "FINDIKLI MAH.", 100000, cash=True)]
    ekstre = lambda: import_statement(db, st, "b", SyncResult())      # noqa: E731
    for f in (mail, ekstre) if once_mail else (ekstre, mail):
        f()
    s = calc.month_summary(db, 2026, 12)
    assert s.harcama + s.odeme == 150000 and len(db.transactions()) == 3


BAKIYE = """Hesap Numarası: 111 - ****4321
08.12.2026 tarihine ait gün sonu bakiye bilginiz
Gün Sonu Bakiye: -1.500,00
"""
HAREKET = """Hesap Numarası: 111 - ****4321
08.12.2026
K.Kartı Ödeme 5549 **** **** 1234
Kart Ödemesi
-5.000,00
-1.000,00
2026-12-08-10.00.01.000001
08.12.2026
FAST-Örnek Banka-AYŞE ÖRNEK
Para Transferi
-750,00
-1.750,00
2026-12-08-11.00.01.000002
08.12.2026
HVL-DENEME KULLANICI
Para Transferi
2.000,00
250,00
2026-12-08-12.00.01.000003
"""


def _mail(no, metin, konu="Hesap hareketleriniz"):
    return RawMail(f"m{no}", "garanti@info.garantibbva.com.tr", konu, date(2026, 12, 9), metin)


def _tur(db):
    return sorted((t["kind"], t["amount_kurus"]) for t in db.transactions())


def test_hesap_maili_odeme_havale_ve_bakiye(db):
    db.upsert_card("1234")
    ayse = db.add_person("Ayşe")
    db.set_setting("kullanici_adi", "Deneme")
    import_mails(db, [_mail(1, HAREKET), _mail(2, BAKIYE)])
    assert _tur(db) == [("aktarim", 200000), ("kart_odemesi", 500000), ("odeme", 75000)]
    s = calc.month_summary(db, 2026, 12)
    assert s.harcama == s.odeme == s.gelir == 0 and s.kisilere_net == 75000       # kart ödemesi ve kendi havalesi sayılmaz
    assert calc.person_balances(db, 2026, 12)[0].toplam == 75000 and db.people()[0]["id"] == ayse
    assert next(t["card"] for t in db.transactions() if t["kind"] == "kart_odemesi") == "1234"
    assert calc.overdraft(db) == 150000 and calc.advance_statuses(db)[0].debt == 150000
    import_mails(db, [_mail(3, HAREKET)])                                          # aynı dekontlar yeniden gelirse çiftlenmez
    assert len(db.transactions()) == 3


GUN = "2026-12-08"


def test_elle_yazilan_kart_odemesi_mail_gelince_ciftlenmez(db):
    k = Kopru(db)
    db.upsert_card("1234", limit_kurus=1000000, avail_kurus=200000, avail_date="2026-12-01", avail_source="elle")
    d = {"kart": "1234", "amount": "5.000", "date": "2026-12-07"}
    assert "mesaj" in k.kaydet("kart_odeme", None, d)
    assert "zaten kayıtlı" in k.kaydet("kart_odeme", None, {**d, "date": GUN})["hata"]
    assert calc.card_statuses(db)[0].debt == 300000                                # 8.000 - 5.000
    import_mails(db, [_mail(1, HAREKET)])
    assert sum(t["kind"] == "kart_odemesi" for t in db.transactions()) == 1


def test_limit_bilgisiyle_ayni_gun_yapilan_odeme_borcu_dusurur(db):
    for no in ("1111", "2222"):
        db.upsert_card(no, card_type="kredi", limit_kurus=1000000, avail_kurus=600000, avail_date=GUN)
        db.add_statement("k" + no, no, "kredi", "2026-12-01", "2026-12-11", 200000, 0, "1", "m" + no, 1000000, 600000)
    Kopru(db).kaydet("kart_odeme", None, {"kart": "1111", "amount": "1.000", "date": GUN})
    c = calc.card_statuses(db)
    assert c[0].shared == ["2222"] and c[0].used == 300000 and sum(x.debt for x in c) == 300000
