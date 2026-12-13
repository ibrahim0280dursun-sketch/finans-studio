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
from app.paths import db_path  # noqa: E402


def ornek_veri(db):
    bugun = date.today().isoformat()
    beyto = db.add_person("Beyto")
    db.add_person("Miraç")
    db.set_setting("aylik_gelir", 6000000)
    db.upsert_card("1234", name="Bonus", limit_kurus=10000000, avail_kurus=6500000, avail_date=bugun,
                   avail_source="elle")
    db.add_transaction(bugun, "MIGROS KADIKOY", 125050, card="1234")
    db.add_transaction(bugun, "SHELL AKARYAKIT", 180000, card="1234", person_id=beyto)
    db.add_transaction(bugun, "Havale - Ali Veli", 300000, kind="odeme")
    db.add_plan("TEKNOSA TELEFON", 5400000, 9, bugun, card="1234")
    db.add_loan("İhtiyaç kredisi", 1750000, 24, bugun, 30000000)
    db.add_person_move(beyto, bugun, 200000, "verdim")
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
    db.set_json("varliklar", [{"tur": "USD", "miktar": 50000}, {"tur": "XAU", "miktar": 1250}])
    db.set_json("hesaplar", [{"ad": "Vadesiz hesap", "tur": "Banka", "bakiye": 2350000},
                             {"ad": "Cüzdan", "tur": "Nakit", "bakiye": 180000}])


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
