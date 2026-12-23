"""
YTVault entry point.
Run with: python main.py
Or: flet run main.py
For Android build: flet build apk
"""

import sys
from pathlib import Path

# Ensure src is in path for development
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "src"))

ICON = ROOT / "assets" / "ytvault.png"


def _already_running() -> bool:
    """Return True if another YTVault instance is already running."""
    if sys.platform == "win32":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW(None, False, "Local\\YTVaultSingleInstance")
        return kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 47621))
        # keep the socket alive for the process lifetime
        globals()["_instance_socket"] = s
        return False
    except OSError:
        return True


if __name__ == "__main__":
    if _already_running():
        print("YTVault 已經在執行。")
        sys.exit(0)

    # Keep yt-dlp current — old builds cause 412 / extract failures
    try:
        import subprocess
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "-U", "yt-dlp"],
            timeout=60,
            check=False,
        )
    except Exception:
        pass

    from ytvault.ui.app import main
    import flet as ft

    def _main(page):
        try:
            if ICON.exists():
                if hasattr(page, "window") and hasattr(page.window, "icon"):
                    page.window.icon = str(ICON)
                else:
                    page.window_icon = str(ICON)
            page.title = "YTVault"
        except Exception:
            pass
        main(page)

    run = getattr(ft, "run", None) or ft.app
    run(_main)
