"""Завантажує fpcalc для Windows у packaging/bin і звіряє контрольну суму."""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path

import httpx

VERSION = "1.6.2"
SHA256 = "b74369726676670af3ab0eadff45f960cf969fdf4a87a971ba37eaf8d530e874"
URL = (
    f"https://github.com/acoustid/chromaprint/releases/download/v{VERSION}/"
    f"chromaprint-fpcalc-{VERSION}-windows-x86_64.zip"
)


def main() -> None:
    archive = httpx.get(URL, follow_redirects=True, timeout=60).raise_for_status().content
    if hashlib.sha256(archive).hexdigest() != SHA256:
        raise SystemExit("Контрольна сума fpcalc не збігається")
    with zipfile.ZipFile(io.BytesIO(archive)) as files:
        name = next(name for name in files.namelist() if name.endswith("fpcalc.exe"))
        data = files.read(name)
    target = Path(__file__).parent / "bin" / "fpcalc.exe"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(data)
    print(target)


if __name__ == "__main__":
    main()
