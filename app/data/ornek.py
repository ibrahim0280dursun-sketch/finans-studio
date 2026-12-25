"""Örnek veri: "Örnek veriyle gez" (Kopru.ornek), tools/arayuz_dene.py, web prototipi ve kılavuz bunu kullanır."""

from datetime import date

from app.data.money import add_months


def ornek_veri(db):
    """Bütün ekranları dolduran uydurma kayıtlar; tarihler bugüne göredir."""
    bugun = date.today().isoformat()
    beyto = db.add_person("Ayşe")
    db.add_person("Mehmet")
    db.set_setting("aylik_gelir", 6000000)
    db.upsert_card("1234", name="Bonus", limit_kurus=10000000, avail_kurus=6500000, avail_date=bugun,
                   avail_source="elle")
    db.add_transaction(bugun, "MIGROS KADIKOY", 125050, card="1234")
    db.add_transaction(bugun, "SHELL AKARYAKIT", 180000, card="1234", person_id=beyto)
    db.add_transaction(bugun, "Havale - Ali Veli", 300000, kind="odeme")
    db.add_plan("TEKNOSA TELEFON", 5400000, 9, bugun, card="1234")
    db.add_loan("İhtiyaç kredisi", 1750000, 24, bugun, 30000000)
    db.add_person_move(beyto, bugun, 200000, "verdim")
    # takvim dolu görünsün: ayın başından bugüne birkaç harcama
    for gun, ad, tutar, tur, kart in ((2, "ELEKTRIK FATURASI", 84000, "odeme", None), (3, "CARREFOURSA", 163500, "harcama", "1234"),
                                      (5, "Nakit çekim", 200000, "harcama", None), (6, "YEMEKSEPETI", 41500, "harcama", "1234"),
                                      (8, "SHELL AKARYAKIT", 150000, "harcama", "1234"), (9, "SINEMA", 36000, "harcama", "1234"),
                                      (9, "KITAPCI", 27500, "harcama", "1234"), (11, "ECZANE", 31200, "harcama", "1234")):
        if gun < date.today().day:
            db.add_transaction(date.today().replace(day=gun).isoformat(), ad, tutar, kind=tur, card=kart)
    # banka bakiyesi (açık hesap), limiti ortak iki kart ve kart ödemesi
    db.set_account_balance("4321", bugun, -420000)
    db.add_advance("Açık hesap", 2000000, "Garanti BBVA", 5.0)
    db.upsert_card("5678", name="Alışveriş", limit_kurus=10000000, shared_with="1234")
    db.add_transaction(bugun, "PETROL OFISI", 95000, card="5678")
    db.add_transaction(bugun, "Kart borcu ödemesi", 900000, kind="kart_odemesi", card="1234")
    db.add_review_mail("dene-1", bugun, "Okunamayan örnek mail", "Sayın müşterimiz,\nişleminiz yapılmıştır.")
    # Analiz ekranı: üç aylık geçmiş ve elle girilen listeler
    etiket = db.tag_id_by_name
    for i in (1, 2, 3):
        gun = add_months(date.today().replace(day=10), -i).isoformat()
        db.add_transaction(gun, "MIGROS KADIKOY", 620000 + i * 45000, card="1234")
        db.add_transaction(gun, "SHELL AKARYAKIT", 210000 - i * 20000, card="1234")
        db.add_transaction(gun, "YEMEKSEPETI", 340000 - i * 60000, card="1234")
        db.add_transaction(gun, "KIRA ODEMESI", 1200000, kind="odeme", tag_id=etiket("Kira"))
        db.add_transaction(gun, "KKDF VE BSMV KESINTISI", 18500 + i * 1000, kind="odeme", tag_id=etiket("Diğer"))
    db.add_transaction(bugun, "KAHVECI NUR 0012", 18000, card="1234", tag_id=etiket("Yemek"))
    db.add_transaction(bugun, "KAHVECI NUR 0047", 21000, card="1234", tag_id=etiket("Yemek"))
    db.set_setting("brut_gelir", 8200000)
    db.set_json("hedefler", [{"ad": "Tatil", "tutar": 4000000, "biriken": 1000000,
                              "tarih": add_months(date.today(), 8).isoformat()}])
    db.set_json("kurlar", {"USD": 4000, "EUR": 4500, "XAU": 500000})       # örnek sayılar, gerçek kur değil
    db.set_setting("acilista_kur", 0)
    db.set_json("varliklar", [{"tur": "USD", "miktar": 50000}, {"tur": "XAU", "miktar": 1250}])
    db.set_json("hesaplar", [{"ad": "Vadesiz hesap", "tur": "Banka", "bakiye": 2350000},
                             {"ad": "Cüzdan", "tur": "Nakit", "bakiye": 180000}])
    # Plan ve Takip ekranları
    once = lambda ay, gun: add_months(date.today().replace(day=1), -ay).replace(day=gun).isoformat()      # noqa: E731
    for i, (internet, film) in enumerate(((62000, 22999), (45000, 22999), (45000, 22999))):
        db.add_transaction(once(i + 1, 18), "TURKNET INTERNET", internet, kind="odeme")
        db.add_transaction(once(i + 1, 21), "NETFLIX.COM", film, card="1234")
        db.add_transaction(once(i + 1, 24), "MIGROS KADIKOY", 310000, card="1234")
        for gun in (4, 11, 19):
            db.add_transaction(once(i + 1, gun), "KASAP ALI", 24000 + gun * 300, card="1234")
    db.add_transaction(bugun, "KASAP ALI", 250000, card="1234")
    db.add_transaction(bugun, "BUFE 34", 9500, card="1234")
    db.add_transaction(bugun, "BUFE 34", 9500, card="1234")
    db.add_transaction(once(1, 20), "TRENDYOL IADE", 60000, kind="iade", card="1234")
    db.add_statement("dene-ekstre", "1234", "kredi", once(1, 25), add_months(date.today().replace(day=5), 0).isoformat(),
                     1480000, 300000, "1", "dene-2", None, None)
    db.set_setting("maas_gunu", 15)
    db.set_json("beklenenler", [{"ad": "İkramiye", "tutar": 1500000, "tarih": add_months(date.today(), 1).isoformat()}])
    db.set_json("butceler", [{"etiket": etiket("Market"), "tutar": 500000}, {"etiket": etiket("Yakıt"), "tutar": 200000},
                             {"etiket": etiket("Yemek"), "tutar": 30000}])
    db.set_json("abonelikler", [
        {"ad": "İnternet", "kalip": "TURKNET", "tutar": 45000, "dongu": "ay", "tarih": once(0, 18), "kullanim": True},
        {"ad": "Spor salonu", "kalip": "SPOR SALONU", "tutar": 90000, "dongu": "ay", "tarih": once(0, 27), "kullanim": False}])
    db.set_json("iadeler", [{"ad": "Trendyol ayakkabı", "kalip": "TRENDYOL", "tutar": 100000, "tarih": once(1, 10)}])
