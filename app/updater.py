"""Sürüm kontrolü: GitHub Releases üzerinden en son sürüme bakar.

v0.1: Yeni sürüm varsa kullanıcıya bildirir ve indirme sayfasını açar.
Güncellemeden önce veritabanı yedeği alınır (main_window içinde).
"""

import json
import re
import urllib.request

DEFAULT_REPO = "ibrahim0280dursun-sketch/finans-studio"


def parse_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:3]) or (0,)


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def check_latest(repo: str, timeout: float = 6.0) -> tuple[str, str] | None:
    """(sürüm etiketi, indirme sayfası) ya da hiç sürüm yoksa None."""
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "FinansStudio"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return None
    tag = data.get("tag_name")
    page = data.get("html_url") or f"https://github.com/{repo}/releases/latest"
    return (tag, page) if tag else None
