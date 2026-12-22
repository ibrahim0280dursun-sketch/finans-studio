"""Windows'un "Yüklü uygulamalar" listesindeki kayıt (yalnızca bu kullanıcı için, yönetici izni gerekmez).

Kurulum yazar, uygulama her açılışta tazeler (güncellemeden sonra sürüm eski kalmasın), kaldirma.py siler.
"""

import os
from pathlib import Path

from app import APP_NAME, VERSION

ANAHTAR = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\FinansStudio"      # kaldirma.UNINSTALL_KEY ile aynı


def _oku() -> dict:
    import winreg
    kayit = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ANAHTAR) as k:
            for ad in ("InstallLocation", "DisplayVersion"):
                kayit[ad] = winreg.QueryValueEx(k, ad)[0]
    except OSError:
        pass
    return kayit


def yaz(klasor):
    """`klasor`deki programı listeye ekler ya da kaydını yeniler. Yazılamazsa OSError çağırana gider."""
    import winreg
    cmd = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cmd.exe")
    bat = os.path.join(klasor, "Kaldir.bat")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, ANAHTAR) as k:
        for ad, deger in (("DisplayName", APP_NAME), ("DisplayVersion", VERSION), ("Publisher", APP_NAME),
                          ("DisplayIcon", os.path.join(klasor, "app", "simge.ico")), ("InstallLocation", str(klasor)),
                          ("UninstallString", f'"{cmd}" /c ""{bat}""'),
                          ("QuietUninstallString", f'"{cmd}" /c ""{bat}" --evet"')):
            winreg.SetValueEx(k, ad, 0, winreg.REG_SZ, deger)
        for ad in ("NoModify", "NoRepair"):
            winreg.SetValueEx(k, ad, 0, winreg.REG_DWORD, 1)


def tazele(klasor):
    """Açılışta: kurulmuş program (klasöründe kısayolu var) listede yoksa ya da sürümü eskiyse kaydı yazar."""
    if not (Path(klasor) / f"{APP_NAME}.lnk").exists():
        return
    kayit = _oku()
    yer = kayit.get("InstallLocation")
    if yer and os.path.normcase(yer) != os.path.normcase(klasor):
        if os.path.isdir(yer):
            return                      # başka klasördeki kurulumun kaydı
    elif yer and kayit.get("DisplayVersion") == VERSION:
        return
    yaz(klasor)
