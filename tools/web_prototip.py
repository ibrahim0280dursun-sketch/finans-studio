"""Uygulamayı sunucusuz bir web sayfası olarak paketler (geliştirme aracı; kullanıcıya gitmez).

    python tools/web_prototip.py   ->  build/web/ (index.html ve yanındaki dosyalar)

Sayfa, app/ altındaki gerçek Python kodunu Pyodide ile tarayıcıda çalıştırır; veri arayuz_dene.py'nin örnek verisidir
ve sayfa yenilenince sıfırlanır. Pakete gerçek veri, şifre ya da veritabanı girmez: yalnızca .py dosyaları alınır.
"""

import importlib.util
import json
import shutil
import zipfile
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
HEDEF = KOK / "build" / "web"
# https://cdn.jsdelivr.net/pyodide/v0.28.3/full/ içinden indirilir. Yayın adresi dış sunucudan veri okumaya izin
# vermediği için sayfanın yanında durur.
PYODIDE = KOK / "build" / "pyodide"

BAS = """<meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="claude:search" content="Kişisel finans uygulaması prototipi. Örnek veriyle aylık durum, nakit akışı tahmini, finansal takvim, bütçeler, abonelikler, finansal sağlık puanı, maaş yeterliliği, harcama karşılaştırması, hedef birikim, döviz ve altın, hesaplar, kesintiler ve rapor denenir. Koyu temalı, menülü uygulama ekranı.">
  <link rel="stylesheet" href="stil.css">
  <style>
    #acilis { overflow-wrap: anywhere; position: fixed; inset: 0; z-index: 9; display: grid; place-content: center; gap: 10px; text-align: center; padding: 24px; background: var(--zemin); }
    @media (max-width: 760px) {
      :root { --yazi-boyu: 15px; --bosluk: 12px; }
      body { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr); height: 100dvh; }
      #menu { height: auto; padding-bottom: 0; }
      .logo { margin-bottom: 0; }
      #menu-liste { flex-direction: row; overflow-x: auto; }
      .menu-oge { flex: none; width: auto; white-space: nowrap; padding: 10px 12px; }
      .surum, #cek { display: none; }
      .durum { margin-top: 0; padding: 4px 0; }
      #govde { height: auto; min-height: 0; }
      #ust { padding-left: var(--bosluk); flex-wrap: wrap; }
      #sayfa { padding-left: var(--bosluk); }
      .yan, .yan.genis-dar { grid-template-columns: minmax(0, 1fr); gap: 0; }
      .ozet { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 var(--bosluk); }
      .ozet .deger { font-size: 1.35em; }
      .kart { padding: 14px; }
      .dugme, .dugme.kucuk { padding: 11px 14px; }
      .cubuk { grid-template-columns: 6em minmax(0, 1fr) 6.5em; }
      label.alan { grid-template-columns: minmax(0, 1fr); gap: 4px; }
      input, select, textarea { font-size: 16px; }
    }
  </style>"""

ACILIS = """  <div id="acilis" role="status"><strong class="buyuk">Finans Studio</strong><span id="acilis-yazi">Açılıyor, ilk açılış yarım dakika sürebilir.</span></div>
"""

BETIK = """<script>
  // Sayfa güvenlik kuralına takılırsa açılış ekranı sessizce beklemesin.
  addEventListener("securitypolicyviolation", e => {
    const y = document.getElementById("acilis-yazi");
    if (y) y.textContent = `Açılamadı, engellenen: ${e.violatedDirective} ${e.blockedURI}`;
  });
  </script>
  <script src="pyodide.js"></script>
  <script>
  // Yayın adresi arşiv dosyası sunmaz: Python kütüphanesi düz metin olarak gelir, Pyodide'nin beklediği zip bellekte kurulur.
  const CRC = Uint32Array.from({ length: 256 }, (_, n) => { for (let i = 0; i < 8; i++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n; });
  const crc32 = b => { let c = -1; for (const x of b) c = CRC[(c ^ x) & 255] ^ (c >>> 8); return (c ^ -1) >>> 0; };
  function zip(dosyalar) {
    const govde = [], dizin = [], kod = new TextEncoder();
    let yer = 0, dizinBoyu = 0;
    for (const [yol, icerik] of dosyalar) {
      const ad = kod.encode(yol), v = typeof icerik === "string" ? kod.encode(icerik) : icerik;
      // sürüm, UTF-8 ad, sıkıştırma yok, saat, tarih, sonra crc, boy, boy, ad boyu
      const yaz = (b, o) => {
        [20, 0x800, 0, 0, 0x5a21].forEach((x, i) => b.setUint16(o + i * 2, x, true));
        [crc32(v), v.length, v.length].forEach((x, i) => b.setUint32(o + 10 + i * 4, x, true));
        b.setUint16(o + 22, ad.length, true);
      };
      const y = new DataView(new ArrayBuffer(30)), d = new DataView(new ArrayBuffer(46));
      y.setUint32(0, 0x04034b50, true); yaz(y, 4);
      d.setUint32(0, 0x02014b50, true); d.setUint16(4, 20, true); yaz(d, 6); d.setUint32(42, yer, true);
      govde.push(y.buffer, ad, v); yer += 30 + ad.length + v.length;
      dizin.push(d.buffer, ad); dizinBoyu += 46 + ad.length;
    }
    const son = new DataView(new ArrayBuffer(22));
    son.setUint32(0, 0x06054b50, true);
    son.setUint16(8, dosyalar.length, true); son.setUint16(10, dosyalar.length, true);
    son.setUint32(12, dizinBoyu, true); son.setUint32(16, yer, true);
    return new Blob([...govde, ...dizin, son.buffer]);
  }
  const oku = async ad => (await (await fetch(ad)).json()).map(x => [x.yol, x.metin]);
  // pywebview'in yerini tutar: sayfanın çağrılarını tarayıcıdaki Python'a iletir.
  (async () => {
    const yaz = t => { document.getElementById("acilis-yazi").textContent = t; };
    try {
      const asil = window.fetch.bind(window), bellek = {
        "python_stdlib.zip": zip(await oku("python.json")),
        "%(sqlite)s": zip([...await oku("sqlite.json"), ["_sqlite3.so", new Uint8Array(await (await asil("sqlite.wasm")).arrayBuffer())]]),
      };
      window.fetch = (u, o) => {
        const b = bellek[String(u.url || u).split("/").pop()];
        return b ? Promise.resolve(new Response(b)) : asil(u, o);
      };
      const pyo = await loadPyodide({ indexURL: new URL("./", location.href).href });
      yaz("Uygulama yükleniyor…");
      await pyo.loadPackage(["sqlite3"], { checkIntegrity: false });
      for (const { yol, metin } of await (await fetch("kaynak.json")).json()) {
        pyo.FS.mkdirTree("/w/" + yol.split("/").slice(0, -1).join("/"));
        pyo.FS.writeFile("/w/" + yol, metin);
      }
      const cagir = pyo.runPython(`
import sys, json
sys.path[:0] = ["/w", "/w/paket"]
from tools import arayuz_dene as d
_db = d.Database(d.db_path())
d.ornek_veri(_db)
_api = d.Kopru(_db)
def cagir(ad, args):
    return json.dumps(getattr(_api, ad)(*json.loads(args)), ensure_ascii=False)
cagir`);
      const kapali = { hata: "Bu işlem web denemesinde kapalı; masaüstü uygulamasında çalışır." };
      const indir = async r => {
        const yol = r.dosya || (r.mesaj || "").split("\\n")[1];
        if (r.hata || !yol) return r;
        const d = window.claude && await claude.use("downloads");
        if (!d) return { hata: "Bu görünümde dosya indirilemiyor." };
        const ad = yol.split("/").pop();
        try { await d.save({ filename: ad, data: new Blob([pyo.FS.readFile(yol)]) }); }
        catch (e) { return { hata: "Dosya indirilmedi." }; }
        return { mesaj: ad + " hazır." };
      };
      const api = new Proxy({}, { get: (_, ad) => async (...args) => {
        if (ad === "guncelleme_bak") return { yeni: false, mesaj: kapali.hata };
        if (["mail_cek", "bastan_cek", "guncelle", "kaldir", "yedekle", "yedek_klasoru_sec", "galeri_ac", "masaustu_kisayolu"].includes(ad) || args[0] === "gmail") return kapali;
        const r = JSON.parse(cagir(ad, JSON.stringify(args)));
        if (ad === "acilis") {
          setTimeout(() => git("buay"));
          return { mesaj: "Örnek veri. Sayfa yenilenince sıfırlanır." };
        }
        return ad === "rapor" || ad === "excel" ? indir(r) : r;
      } });
      window.pywebview = { api };
      window.dispatchEvent(new Event("pywebviewready"));
      document.getElementById("acilis").remove();
    } catch (e) { yaz("Açılamadı: " + e.message); console.error(e); }
  })();
  </script>
</body>"""


def yaz(ad, dosyalar):
    """Sunucunun okunur tuttuğu biçim: satır başına bir dosya."""
    (HEDEF / ad).write_text("[\n" + ",\n".join(json.dumps({"yol": y, "metin": m}, ensure_ascii=False) for y, m in dosyalar)
                            + "\n]", encoding="utf-8")


def main():
    shutil.rmtree(HEDEF, ignore_errors=True)
    HEDEF.mkdir(parents=True)
    kaynak = [(p.relative_to(KOK), p) for p in [*(KOK / "app").rglob("*.py"), KOK / "tools" / "arayuz_dene.py"]]
    for paket in ("openpyxl", "et_xmlfile"):
        kok = Path(importlib.util.find_spec(paket).origin).parent
        kaynak += [(Path("paket") / paket / p.relative_to(kok), p) for p in kok.rglob("*.py")]
    yaz("kaynak.json", [(y.as_posix(), p.read_text(encoding="utf-8")) for y, p in kaynak])
    if not (PYODIDE / "pyodide.asm.wasm").exists():
        raise SystemExit(f"Önce Pyodide dosyalarını {PYODIDE} klasörüne indir.")
    for ad in ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json"):
        shutil.copy(PYODIDE / ad, HEDEF / ad)
    with zipfile.ZipFile(PYODIDE / "python_stdlib.zip") as z:
        yaz("python.json", [(n, z.read(n).decode("utf-8")) for n in z.namelist() if not n.endswith("/")])
    tekerlek = next(PYODIDE.glob("sqlite3-*.whl"))
    with zipfile.ZipFile(tekerlek) as z:
        yaz("sqlite.json", [(n, z.read(n).decode("utf-8")) for n in z.namelist() if not n.endswith(".so")])
        (HEDEF / "sqlite.wasm").write_bytes(z.read("_sqlite3.so"))
    for ad in ("ortak.css", "stil.css", "ortak.js", "kopru.js", "tema.js", "sayfalar.js"):
        shutil.copy(KOK / "app" / "arayuz" / ad, HEDEF / ad)
    sayfa = (KOK / "app" / "arayuz" / "index.html").read_text(encoding="utf-8")
    for a, b in (('<link rel="stylesheet" href="stil.css">', BAS), ("<title>Finans Studio</title>", "<title>Finans Studio prototip</title>"),
                 ("<body>\n", "<body>\n" + ACILIS), ("</body>", BETIK.replace("%(sqlite)s", tekerlek.name))):
        assert sayfa.count(a) == 1, a
        sayfa = sayfa.replace(a, b)
    (HEDEF / "index.html").write_text(sayfa, encoding="utf-8")
    print(HEDEF, sum(p.stat().st_size for p in HEDEF.iterdir()) // 1024, "KB")


if __name__ == "__main__":
    main()
