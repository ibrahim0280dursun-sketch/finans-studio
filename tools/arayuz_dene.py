"""Arayüzü pencere açmadan tarayıcıda dener (geliştirme aracı; kullanıcıya gitmez).

    python tools/arayuz_dene.py [port]   ->  http://127.0.0.1:8765/index.html?dev

Gerçek veriye dokunmaz: geçici klasörde örnek veriyle boş bir veritabanı açar. Dosya seçme pencereleri burada çalışmaz.
"""

import json
import os
import sys
import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
os.environ["FINANS_STUDIO_HOME"] = tempfile.mkdtemp(prefix="finans_dene_")
os.environ["STUDIO_TEMALARI"] = os.environ["FINANS_STUDIO_HOME"] + "/temalar"

import app.kopru  # noqa: E402
from app.data.db import Database  # noqa: E402
from app.data.ornek import ornek_veri  # noqa: E402
from app.kopru import Kopru  # noqa: E402

app.kopru.export_dir = lambda: Path(os.environ["FINANS_STUDIO_HOME"])     # Excel çıktısı Belgeler'e gitmesin
Kopru.masaustu_kisayolu = lambda self: {"mesaj": "Deneme: kısayol konmadı."}     # gerçek masaüstüne dokunmasın
from app.paths import db_path  # noqa: E402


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
