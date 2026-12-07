"""main'e her birleştirmede sürümü yükseltir (GitHub Actions çalıştırır).

VERSION son etiketten büyükse (elle 0.3.0 yapıldıysa) o kullanılır; değilse yama numarası bir artar.
Yeni sürümü app/__init__.py ve README'ye yazar, çıktıya basar.
"""

import re
import subprocess
from pathlib import Path

SEMVER = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")


def next_version(current: str, tags: list[str]) -> str:
    cur = tuple(map(int, SEMVER.fullmatch(current).groups()))
    last = max((tuple(map(int, m.groups())) for m in map(SEMVER.fullmatch, tags) if m), default=(0, 0, 0))
    new = cur if cur > last else (last[0], last[1], last[2] + 1)
    return ".".join(map(str, new))


def _sub(path: str, pattern: str, repl: str):
    p = Path(path)
    with p.open(encoding="utf-8", newline="") as f:   # satır sonlarına dokunma
        s = f.read()
    with p.open("w", encoding="utf-8", newline="") as f:
        f.write(re.sub(pattern, repl, s, count=1))


if __name__ == "__main__":
    cur = re.search(r'VERSION = "([^"]+)"', Path("app/__init__.py").read_text(encoding="utf-8")).group(1)
    tags = subprocess.run(["git", "tag", "--list", "v*"], capture_output=True, text=True, check=True).stdout.split()
    v = next_version(cur, tags)
    _sub("app/__init__.py", r'VERSION = "[^"]+"', f'VERSION = "{v}"')
    _sub("README.md", r"Sürüm: \*\*[^*]+\*\*", f"Sürüm: **{v}**")
    print(v)
