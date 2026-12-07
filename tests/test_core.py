from datetime import date

import pytest
from openpyxl import load_workbook

from app.data import calc
from app.data.db import ALDIM, HARCAMA, KART_ODEMESI, VERDIM, Database
from app.data.money import add_months, fmt_tl, parse_tl
from app.mail.imap_client import RawMail
from app.mail.sync import import_mails
from app.parsers import garanti
from app.share import excel_export, share_file


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "t.db")
    yield d
    d.close()


def test_money():
    assert parse_tl("1.234,56") == 123456
    assert parse_tl("1.234") == 123400
    assert parse_tl("250,5 TL") == 25050
    assert parse_tl("99.90") == 9990
    assert fmt_tl(123456) == "1.234,56 ₺"
    assert fmt_tl(200000) == "2.000 ₺"
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 1, 15), -2) == date(2025, 11, 15)


def test_auto_tag_rules(db):
    tid = db.add_transaction("2026-12-03", "MİGROS KADIKÖY", 85000)
    row = db.get_transaction(tid)
    assert row["tag_id"] == db.tag_id_by_name("Market")


def test_month_summary_and_people(db):
    db.set_setting("aylik_gelir", 4500000)
    beyto = db.add_person("Beyto")
    db.add_transaction("2026-12-03", "MIGROS", 100000)
    db.add_transaction("2026-12-04", "SHELL", 50000, person_id=beyto)
    db.add_transaction("2026-12-05", "Kart borcu", 999999, KART_ODEMESI)  # toplama katılmaz
    db.add_plan("Telefon", 1200000, 12, "2026-10-10", person_id=beyto)    # aylık 1000 TL
    db.add_loan("İhtiyaç kredisi", 300000, 24, "2026-06-15")
    db.add_person_move(beyto, "2026-12-06", 200000, VERDIM)
    db.add_person_move(beyto, "2026-12-07", 50000, ALDIM)

    s = calc.month_summary(db, 2026, 12)
    assert s.harcama == 100000 + 50000 + 100000
    assert s.odeme == 300000
    assert s.kisilere_net == 150000
    assert s.kalan == 4500000 - 250000 - 300000 - 150000

    b = calc.person_balances(db, 2026, 12)[0]
    assert b.kart == 50000 + 100000
    assert b.verdim == 200000 and b.aldim == 50000
    assert b.bu_ay == 150000 + 150000
    assert b.toplam == 50000 + 3 * 100000 + 150000  # Ekim, Kasım, Aralık taksitleri

    tags = dict((n, a) for n, _c, a in calc.tag_breakdown(db, 2026, 12))
    assert tags["Market"] == 100000
    assert tags["Kredi"] == 300000


def test_forward_and_debts(db):
    db.add_plan("Laptop", 3000000, 3, "2026-12-01")
    sched = calc.forward_schedule(db, 2026, 12, 4)
    assert [x[2] for x in sched] == [1000000, 1000000, 1000000, 0]
    st = calc.debt_statuses(db, today=date(2026, 12, 15))[0]
    assert st.paid_count == 1 and st.remaining_amount == 2000000
    assert st.end_date == date(2027, 2, 1)


def test_plan_rounding(db):
    db.add_plan("X", 100000, 3, "2026-01-01")
    pl = db.plans()[0]
    assert sum(calc.plan_amount_for(pl, i) for i in range(3)) == 100000


def test_calculator():
    assert calc.calc_first_date(date(2027, 5, 10), 6) == date(2026, 12, 10)
    assert calc.calc_first_from_remaining(date(2027, 1, 10), 4, 6) == date(2026, 11, 10)


SAMPLE_HTML = """<html><body><p>Sayın IBRAHIM DURSUN,</p>
<p>**** **** **** 1234 numaralı kartınızla 05.12.2026 tarihinde MIGROS KADIKOY işyerinde
1.250,75 TL tutarında harcama yapılmıştır.</p></body></html>"""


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


def test_excel_and_share(db, tmp_path):
    beyto = db.add_person("Beyto")
    db.add_transaction("2026-12-03", "MIGROS", 100000, person_id=beyto)
    db.add_person_move(beyto, "2026-12-06", 200000, VERDIM)
    out = excel_export.export_month(db, 2026, 12, tmp_path / "a.xlsx")
    wb = load_workbook(out)
    assert wb.sheetnames == ["Bu Ay", "Borçlar", "Kişi hareketleri", "Kayıtlar"]

    data = share_file.build_share(db, "İbrahim", person_id=beyto)
    f = share_file.write_share(data, tmp_path / "paylasim")
    other = Database(tmp_path / "o.db")
    assert share_file.import_share(other, share_file.read_share(f)) == (1, 0)
    assert share_file.import_share(other, share_file.read_share(f)) == (0, 1)
    other.close()


def test_auto_export_once(db, tmp_path):
    p = excel_export.maybe_auto_export(db, tmp_path, today=date(2027, 1, 2))
    assert p and p.name == "FinansStudio-2026-12.xlsx"
    assert excel_export.maybe_auto_export(db, tmp_path, today=date(2027, 1, 5)) is None


def test_archive_person_keeps_history(db):
    pid = db.add_person("Sefa")
    db.add_transaction("2026-12-01", "X", 1000, person_id=pid)
    db.archive_person(pid)
    assert db.people() == []
    assert len(db.transactions(person_id=pid)) == 1
    db.rename_person(pid, "Sefa K.")
    assert db.people(include_inactive=True)[0]["name"] == "Sefa K."


def test_kisiye_tasima_yalnizca_havale_ve_nakit():
    from app.data import calc
    from app.data.db import GELIR, HARCAMA, IADE, ODEME
    assert calc.can_move_to_person(ODEME, "Havale → Ali")
    assert calc.can_move_to_person(HARCAMA, "Nakit çekim - ATM")
    assert calc.can_move_to_person(ODEME, "Giden havale")
    assert not calc.can_move_to_person(ODEME, "Kira")
    assert not calc.can_move_to_person(ODEME, "IGDAS fatura")
    assert not calc.can_move_to_person(HARCAMA, "TRENDYOL.COM")
    assert not calc.can_move_to_person(GELIR, "Gelen havale ← Ali")
    assert not calc.can_move_to_person(IADE, "TRENDYOL.COM")


def test_kisi_kalemleri_ve_gelecek_ay(db):
    pid = db.add_person("Beyto")
    db.add_transaction("2026-12-03", "MARKET", 10000, HARCAMA, person_id=pid)
    db.add_plan("TELEFON", 30000, 3, "2026-12-10", person_id=pid, card="2518")
    mv = db.add_person_move(pid, "2026-12-20", 5000, ALDIM, "nakit")
    es = [e for e in calc.person_entries(db) if e.person_id == pid]
    assert sorted((e.date, e.kind, e.amount) for e in es) == [
        ("2026-12-03", "harcama", 10000), ("2026-12-10", "taksit", 10000), ("2026-12-20", "aldim", -5000),
        ("2027-01-10", "taksit", 10000), ("2027-02-10", "taksit", 10000)]
    assert next(e for e in es if e.kind == "aldim").move_id == mv
    b = calc.person_balances(db, 2026, 12)[0]
    assert (b.kart, b.aldim, b.bu_ay, b.toplam) == (20000, 5000, 15000, 15000)
    # gelecek ayın taksiti hem kişi kaleminde hem ayın ödemelerinde (kart bilgisiyle) görünür
    ocak = calc.dues_in_month(db, 2027, 1)
    assert [(d.card, d.no, d.amount) for d in ocak] == [("2518", 2, 10000)]


def test_surum_yukseltme():
    from tools.surum_yukselt import next_version
    assert next_version("0.2.0", ["v0.1.1", "v0.2.0"]) == "0.2.1"      # birleştirmede yama artar
    assert next_version("0.2.0", ["v0.2.9", "v0.2.10"]) == "0.2.11"    # sayısal karşılaştırma
    assert next_version("0.3.0", ["v0.2.5", "eski"]) == "0.3.0"        # elle yükseltilen sürüm korunur


def test_guncelleme_paketi_program_klasorune_acilir(tmp_path, monkeypatch):
    """CI'daki gibi 'git archive' ile üretilen zip kurulur; zip'te olmayan dosyalara dokunulmaz."""
    import subprocess
    from pathlib import Path

    from app import updater
    repo = Path(__file__).resolve().parents[1]
    z = tmp_path / "paket.zip"
    subprocess.run(["git", "archive", "--format=zip", "--prefix=Finans Studio/", "-o", str(z), "HEAD",
                    "app", "run.py", "requirements.txt", "kur.bat", "baslat.bat", "README.md"], cwd=repo, check=True)
    app_dir = tmp_path / "kurulu"
    (app_dir / "app").mkdir(parents=True)
    (app_dir / "app" / "__init__.py").write_text('VERSION = "0.0.1"', encoding="utf-8")
    (app_dir / "requirements.txt").write_bytes((repo / "requirements.txt").read_bytes())   # aynı: pip çalışmaz
    (app_dir / ".venv").mkdir()
    (app_dir / ".venv" / "kalir.txt").write_text("x")
    monkeypatch.setattr(updater, "_get", lambda url, timeout: open(url, "rb"))
    updater.install(str(z), app_dir)
    assert (app_dir / "run.py").is_file() and (app_dir / "app" / "ui" / "pages.py").is_file()
    assert 'VERSION = "0.0.1"' not in (app_dir / "app" / "__init__.py").read_text(encoding="utf-8")
    assert (app_dir / ".venv" / "kalir.txt").read_text() == "x"
    # yanlış paket (ör. eski exe zip'i) hiçbir şeyi değiştirmeden reddedilir
    import zipfile
    bad = tmp_path / "exe.zip"
    with zipfile.ZipFile(bad, "w") as f:
        f.writestr("FinansStudio.exe", "x")
    with pytest.raises(RuntimeError):
        updater.install(str(bad), app_dir)
