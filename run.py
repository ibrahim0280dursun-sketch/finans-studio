import os
import shutil
import subprocess
import sys

try:
    from app.main import main
except Exception:
    # Güncellemeden sonra program yüklenemiyorsa önceki sürüm (yedek/, app/updater.py) geri konur ve o açılır.
    yedek = os.path.join(os.path.dirname(os.path.abspath(__file__)), "yedek")
    if __name__ != "__main__" or not os.path.isdir(yedek):
        raise
    shutil.copytree(yedek, os.path.dirname(yedek), dirs_exist_ok=True)
    shutil.rmtree(yedek)            # silinemezse dur: aynı yedekle sonsuz yeniden başlatma olmasın
    subprocess.Popen([sys.executable, os.path.abspath(__file__), *sys.argv[1:]])
    sys.exit(1)

if __name__ == "__main__":
    main()
