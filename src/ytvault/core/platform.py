"""One place that says what this device can do.

Desktop and Android share the same code. Callers ask the platform
instead of scattering `if android` checks. Update this file when a
capability changes and every screen picks it up.
"""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path


def _platform_name() -> str:
    env = (os.environ.get("FLET_PLATFORM") or "").lower()
    if env in ("android", "ios"):
        return env
    if sys.platform == "android" or "ANDROID_ARGUMENT" in os.environ:
        return "android"
    if sys.platform == "ios" or os.environ.get("IPHONEOS_DEPLOYMENT_TARGET"):
        return "ios"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        return "linux"
    if sys.platform == "win32":
        return "windows"
    return sys.platform


def _app_data_dir() -> Path:
    """Writable folder that exists on every platform."""
    name = _platform_name()
    if name in ("android", "ios"):
        # App sandbox. A desktop path like E:\ does not exist here.
        base = Path(os.environ.get("HOME") or "/data/data")
        return base / "YTVault"
    return Path.home() / "YTVault"


@dataclass(frozen=True)
class Capabilities:
    name: str
    is_mobile: bool
    has_ffmpeg: bool
    has_deno: bool
    can_read_browser_cookies: bool
    can_run_local_models: bool
    data_dir: Path

    @property
    def merge_format(self) -> str:
        """Best video+audio when ffmpeg can merge, else a single playable file."""
        if self.has_ffmpeg:
            return "bv*+ba/b"
        # Vidsaver and other Flet downloaders do the same: no ffmpeg, no merge.
        return "b[ext=mp4]/b/best"

    def download_dir(self, preferred: str | None = None) -> Path:
        if self.is_mobile or not preferred:
            path = self.data_dir / "Downloads"
        else:
            path = Path(preferred)
        path.mkdir(parents=True, exist_ok=True)
        return path


def find_ffmpeg() -> str | None:
    """PATH first, then a bundled Android binary under assets or app files."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    candidates = []
    assets = os.environ.get("FLET_ASSETS_DIR")
    if assets:
        candidates.append(Path(assets) / "bin" / "ffmpeg")
    here = Path(__file__).resolve()
    candidates.append(here.parents[3] / "assets" / "bin" / "ffmpeg")
    candidates.append(_app_data_dir() / "bin" / "ffmpeg")
    for path in candidates:
        if path.is_file():
            try:
                path.chmod(0o755)
            except Exception:
                pass
            return str(path)
    return None


def storage_root(preferred: str | None = None) -> Path:
    """Desktop keeps the user path. Mobile always uses the app folder."""
    caps = detect()
    if caps.is_mobile or not preferred:
        path = caps.data_dir / "Downloads"
    else:
        path = Path(preferred)
    path.mkdir(parents=True, exist_ok=True)
    return path


def detect() -> Capabilities:
    name = _platform_name()
    mobile = name in ("android", "ios")
    # iOS will not run a bundled ffmpeg CLI. Android can, if the binary is present.
    ffmpeg = None if name == "ios" else find_ffmpeg()
    return Capabilities(
        name=name,
        is_mobile=mobile,
        has_ffmpeg=ffmpeg is not None,
        has_deno=False if mobile else shutil.which("deno") is not None,
        can_read_browser_cookies=not mobile,
        can_run_local_models=not mobile,
        data_dir=_app_data_dir(),
    )


CAPABILITIES = detect()
