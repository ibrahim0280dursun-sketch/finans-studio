"""Arayüzü pencere açmadan tarayıcıda dener (geliştirme aracı; kullanıcıya gitmez).

    python tools/arayuz_dene.py [port]   ->  http://127.0.0.1:8765/index.html?dev

Gerçek veriye dokunmaz: geçici klasörde örnek veriyle boş bir veritabanı açar. Dosya seçme pencereleri burada çalışmaz.
"""

import json
import os
import sys
import tempfile
from datetime import date
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
os.environ["FINANS_STUDIO_HOME"] = tempfile.mkdtemp(prefix="finans_dene_")
os.environ["STUDIO_TEMALARI"] = os.environ["FINANS_STUDIO_HOME"] + "/temalar"

import app.kopru  # noqa: E402
from app.data.db import Database  # noqa: E402
from app.data.money import add_months  # noqa: E402
from app.kopru import Kopru  # noqa: E402

app.kopru.export_dir = lambda: Path(os.environ["FINANS_STUDIO_HOME"])     # Excel çıktısı Belgeler'e gitmesin
Kopru.masaustu_kisayolu = lambda self: {"mesaj": "Deneme: kısayol konmadı."}     # gerçek masaüstüne dokunmasın
from app.paths import db_path  # noqa: E402


def ornek_veri(db):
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
    db.add_review_mail("dene-1", bugun, "Okunamayan örnek mail", "Sayın müşterimiz,\n<b>işlem</b> yapılmıştır.")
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


class Istek(SimpleHTTPRequestHandler):
    api = None

    def do_POST(self):
        ad = self.path.removeprefix("/api/")
        args = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or "[]")
        f = getattr(self.api, ad, None) if not ad.startswith("_") else None
        sonuc = f(*args) if callable(f) else {"hata": f"Bilinmeyen yöntem: {ad}"}
        govde = json.dumps(sonuc, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(govde)))
        self.end_headers()
        self.wfile.write(govde)


if __name__ == "__main__":
    db = Database(db_path())
    ornek_veri(db)
    Istek.api = Kopru(db)
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"http://127.0.0.1:{port}/index.html?dev")
    ThreadingHTTPServer(("127.0.0.1", port), partial(Istek, directory=str(KOK / "app" / "arayuz"))).serve_forever()
