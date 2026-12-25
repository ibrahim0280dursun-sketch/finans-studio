"""Uygulamayı başlatır: pywebview (WebView2) penceresinde app/arayuz/index.html'i açar."""

import traceback
from pathlib import Path

from app import APP_NAME, VERSION, updater, windows_kaydi
from app.data.db import Database
from app.kopru import Kopru
from app.paths import data_dir, db_path

UI = Path(__file__).resolve().parent / "arayuz" / "index.html"


def main():
    try:
        windows_kaydi.tazele(UI.parents[2])
    except Exception:       # Windows'un uygulama listesindeki kayıt açılışı engellemesin
        pass
    try:
        import webview
        db = Database(db_path())
        api = Kopru(db)
        api._pencere = webview.create_window(f"{APP_NAME} {VERSION}", url=str(UI), js_api=api, width=1320,
                                             height=860, min_size=(1000, 640),
                                             background_color=api._gorunum()["tema"]["--zemin"][:7])
        updater.yedegi_sil()        # yeni sürüm açılabildi: güncellemeden önceki dosyalar gerekmez
        # private_mode (varsayılan) açık kalmalı: kapalıyken pywebview sabit 42001 portunu kullanır ve aynı
        # anda açık RGB Studio'nun sayfası yüklenir. Kalıcı tarayıcı verisi gerekmiyor, her şey veritabanında.
        # Simge verilmezse kurulumun hazırladığı exe'den alınır; güncelleme o exe'yi yenilemez (eski logo kalıyordu).
        webview.start(icon=str(UI.parents[1] / "simge.ico"))
        db.close()
    except Exception as e:      # pencere açılamadı: sessizce kapanmasın
        text = traceback.format_exc()
        try:
            (data_dir() / "hata.log").open("a", encoding="utf-8").write(text + "\n")
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f"Uygulama açılamadı:\n{e}\n\nAyrıntı: {data_dir() / 'hata.log'}",
                                             APP_NAME, 0x10)
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
