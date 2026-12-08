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
from app.kopru import Kopru  # noqa: E402

app.kopru.export_dir = lambda: Path(os.environ["FINANS_STUDIO_HOME"])     # Excel çıktısı Belgeler'e gitmesin
from app.paths import db_path  # noqa: E402


def ornek_veri(db):
    bugun = date.today().isoformat()
    beyto = db.add_person("Beyto")
    db.add_person("Miraç")
    db.set_setting("aylik_gelir", 4500000)
    db.upsert_card("1234", name="Bonus", limit_kurus=10000000, avail_kurus=6500000, avail_date=bugun,
                   avail_source="elle")
    db.add_transaction(bugun, "MIGROS KADIKOY", 125050, card="1234")
    db.add_transaction(bugun, "SHELL AKARYAKIT", 180000, card="1234", person_id=beyto)
    db.add_transaction(bugun, "Havale - Ali Veli", 300000, kind="odeme")
    db.add_plan("TEKNOSA TELEFON", 5400000, 9, bugun, card="1234")
    db.add_loan("İhtiyaç kredisi", 1750000, 24, bugun, 30000000)
    db.add_person_move(beyto, bugun, 200000, "verdim")
    db.add_review_mail("dene-1", bugun, "Okunamayan örnek mail", "Sayın müşterimiz,\n<b>işlem</b> yapılmıştır.")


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
