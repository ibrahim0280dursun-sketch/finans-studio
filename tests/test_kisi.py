"""Kişiler: verilen ve alınan borç, kişilere bölme, kişiye taşıma, kişi dökümü ve bakiyesi."""

from datetime import date

from app.data import calc, tahmin
from app.data.db import ALDIM, HARCAMA, PAY_ISLEM, PAY_KREDI, PAY_TAKSIT
from app.ekranlar.ortak import BEN
from app.kopru import Kopru
from tests.ornekler import nakit, ornek


def test_forward_and_debts(db):
    db.add_plan("Laptop", 3000000, 3, "2026-12-01")
    sched = calc.forward_schedule(db, 2026, 12, 4)
    assert [x[2] for x in sched] == [1000000, 1000000, 1000000, 0]
    st = calc.debt_statuses(db, today=date(2026, 12, 15))[0]
    assert st.paid_count == 1 and st.remaining_amount == 2000000
    assert st.end_date == date(2027, 2, 1)


def test_archive_person_keeps_history(db):
    pid = db.add_person("Kerem")
    db.add_transaction("2026-12-01", "X", 1000, person_id=pid)
    db.archive_person(pid)
    assert db.people() == []
    assert len(db.transactions(person_id=pid)) == 1
    db.rename_person(pid, "Kerem K.")
    assert db.people(include_inactive=True)[0]["name"] == "Kerem K."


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
    pid = db.add_person("Deniz")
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


def test_kisiye_verdim_yap_nakdi_geri_artirmaz(db):
    p = db.add_person("Ayşe")
    db.set_account_balance("1", "2026-12-10", 1000000)
    ids = [db.add_transaction("2026-12-15", "Havale → X", 300000, kind="odeme", source=k) for k in ("mail", "elle")]
    assert nakit(db)["Nakitim"] == 700000                                # elle yazılan banka bakiyesine girmez
    Kopru(db).kaydet("tasi", None, {"person": p}, {"ids": ids})
    assert nakit(db)["Nakitim"] == 700000 and calc.person_balances(db, 2026, 12)[0].toplam == 600000


BUGUN = date(2026, 12, 12)


def test_kisinin_borcu_her_yerde_ay_sonuna_kadar(db):
    ali = db.add_person("Ali")
    db.add_person_move(ali, "2026-12-01", 30000, "verdim")
    db.add_plan("TV", 120000, 12, "2026-12-28", person_id=ali)            # bu ayki taksit henüz gelmedi
    toplam = calc.person_balances(db, 2026, 12)[0].toplam
    ns = tahmin.net_servet(db, BUGUN)
    assert toplam == tahmin.kisi_bakiyeleri(db, BUGUN)[ali] == dict(ns["satirlar"])["Kişilerden alacak"] == 40000
    assert dict(ns["satirlar"])["Kişilerin gelecek taksit ve kredi payları"] == 110000 and ns["net"] == 30000


def test_kisi_dokumu_toplam_borca_esit(db):
    a, k = ornek(db), Kopru(db)
    d = k.kisi_dokum(a, 2026, 12)
    assert [b["toplam"] for b in d["bolumler"]] == [5000, 8000, 16000, -2000]      # nakit, kredi, kart, geri ödediği
    satir = {x: r for x, r in zip(*(k.sayfa("kisiler", 2026, 12)["kisiler"][y] for y in "ks"))}
    assert d["toplam"] == satir[a][-1] == 27000
    assert k.kisi_dokum(BEN, 2026, 12)["toplam"] == satir[BEN][-1]
    assert k.sayfa("kisiler", 2026, 12, {"kisi": BEN, "donem": 2})["hareketler"]["s"]
    assert "hata" in k.kisi_dokum(99, 2026, 12)


def test_krediyi_tek_kisiye_ata(db):
    a, k = ornek(db), Kopru(db)
    k.ata("kredi", [1], a)
    assert calc.dues_in_month(db, 2026, 12)[-1].my_share == 0
    k.ata("kredi", [1], None)
    assert calc.dues_in_month(db, 2026, 12)[-1].my_share == 20000


# ---------------------------------------------------------------- bölme
def test_loan_split_example(db):
    """17.500 ₺ kredi: 6.000 Selin, 6.000 Tolga, kalan 5.500 ben."""
    selin, tolga = db.add_person("Selin"), db.add_person("Tolga")
    ln = db.add_loan("İhtiyaç kredisi", 1750000, 12, "2026-11-15")
    db.set_splits(PAY_KREDI, ln, {selin: 600000, tolga: 600000})

    dues = calc.dues_in_month(db, 2026, 12)
    assert len(dues) == 1 and dues[0].my_share == 550000
    assert sorted(a for _p, _n, a in dues[0].shares) == [600000, 600000]

    b = {x.name: x for x in calc.person_balances(db, 2026, 12)}
    assert b["Selin"].bu_ay == 600000 and b["Selin"].toplam == 1200000   # Kasım + Aralık
    # Aralık'tan sonra 10 taksit daha
    fut = calc.person_future_debt(db, 2026, 12)
    assert fut[selin] == 10 * 600000 and fut[tolga] == 10 * 600000

    plan = calc.forward_plan(db, 2026, 12, 12)
    assert plan[0].by_person == {selin: 600000, tolga: 600000} and plan[0].ben == 550000
    assert plan[11].total == 0  # Kasım 2027: kredi bitti (12 taksit Ekim 2027'de son)


def test_split_caps_and_clears_single_person(db):
    selin = db.add_person("Selin")
    tx = db.add_transaction("2026-12-03", "MIGROS", 100000, person_id=selin)
    db.set_splits(PAY_ISLEM, tx, {selin: 40000})
    assert db.get_transaction(tx)["person_id"] is None          # pay verilince tek kişi ataması kalkar
    assert calc.person_balances(db, 2026, 12)[0].kart == 40000
    db.update_transaction(tx, person_id=selin)                  # yeniden tek kişiye atanınca paylar silinir
    assert db.splits(PAY_ISLEM, tx) == []
    assert calc.person_balances(db, 2026, 12)[0].kart == 100000
    # payların toplamı tutarı aşamaz
    row = db.get_transaction(tx)
    assert sum(a for *_x, a in calc.tx_share_amounts(row, [{"person_id": 1, "person_name": "x",
                                                             "amount_kurus": 999999}])) == 100000


def test_plan_split_per_month_and_last_installment(db):
    tolga = db.add_person("Tolga")
    pl = db.add_plan("Telefon", 1000000, 3, "2026-12-10")   # 3.333,33 + 3.333,33 + 3.333,34
    db.set_splits(PAY_TAKSIT, pl, {tolga: 166667})          # yarısı
    months = calc.forward_plan(db, 2026, 12, 3)
    # son taksit yuvarlama farkı kadar büyükse pay da aynı oranda büyür
    assert [m.by_person.get(tolga) for m in months] == [166667, 166667, 166668]
    assert sum(m.ben for m in months) == 1000000 - (2 * 166667 + 166668)
    db.delete_plan(pl)
    assert db.splits(PAY_TAKSIT, pl) == []


def test_kisilere_bolme_tutari_asamaz(k):
    f = k.form("bol", 1, {"hedef": PAY_ISLEM})
    assert f["toplam"] == 125050 and [a["etiket"] for a in f["alanlar"]] == ["Deniz", "Tuğçe"]
    assert "hata" in k.kaydet("bol", 1, {"1": "1.000", "2": "500"}, {"hedef": PAY_ISLEM})
    assert k.kaydet("bol", 1, {"1": "400", "2": ""}, {"hedef": PAY_ISLEM}) == {}
    kimin = k.sayfa("kartlar", 2026, 12, {})["islemler"]["s"][0][4]
    assert kimin == "Deniz 400 ₺ · Ben 850,50 ₺"
    k.ata(PAY_ISLEM, [1], None)        # bana al: bölme silinir
    assert k.sayfa("kartlar", 2026, 12, {})["islemler"]["s"][0][4] == "Ben"


def test_silme_ve_borc_kimligi(k):
    assert len(k.sayfa("borclar", 2026, 12, {})["borclar"]["s"]) == 2
    k.sil("borc", ["taksit:1", None])
    assert [r[0] for r in k.sayfa("borclar", 2026, 12, {})["borclar"]["s"]] == ["Kredi"]
