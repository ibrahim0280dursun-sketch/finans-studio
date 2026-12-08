"""Gmail uygulama şifresinin güvenli saklanması (Windows Kimlik Bilgisi Yöneticisi)."""

SERVICE = "FinansStudio-Gmail"


class Secrets:
    def __init__(self):
        try:
            import keyring  # noqa: F401
            self._kr = keyring
        except ImportError:
            self._kr = None

    @property
    def available(self) -> bool:
        return self._kr is not None

    def set(self, account: str, password: str):
        if not self._kr:
            raise RuntimeError("'keyring' paketi kurulu değil (Kurulum.bat'ı yeniden çalıştır).")
        self._kr.set_password(SERVICE, account, password)

    def get(self, account: str) -> str | None:
        if not self._kr or not account:
            return None
        try:
            return self._kr.get_password(SERVICE, account)
        except Exception:
            return None
