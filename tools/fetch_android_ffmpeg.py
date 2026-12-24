"""Fetch an Android arm64 ffmpeg into assets/bin. Not committed.

Uses Tyrrrz/FFmpegBin, which publishes an Android build.
A Linux arm64 ffmpeg will not run on a phone.
"""

from __future__ import annotations

import io
import urllib.request
import zipfile
from pathlib import Path

URL = "https://github.com/Tyrrrz/FFmpegBin/releases/download/9.1/ffmpeg-android-arm64.zip"
ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "assets" / "bin" / "ffmpeg"


def main() -> None:
    DEST.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {URL}")
    with urllib.request.urlopen(URL, timeout=120) as resp:
        data = resp.read()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = [n for n in zf.namelist() if n.endswith("ffmpeg") and not n.endswith("/")]
        if not names:
            raise SystemExit(f"No ffmpeg in zip: {zf.namelist()}")
        DEST.write_bytes(zf.read(names[0]))
    DEST.chmod(0o755)
    print(f"Wrote {DEST} ({DEST.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
