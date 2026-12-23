"""
YTVault entry point.
Run with: python main.py
Or: flet run main.py
For Android build: flet build apk
"""

import sys
from pathlib import Path

# Ensure src is in path for development
sys.path.insert(0, str(Path(__file__).parent / "src"))

from ytvault.ui.app import main
import flet as ft

if __name__ == "__main__":
    # ft.app was renamed to ft.run in Flet 1.0
    run = getattr(ft, "run", None) or ft.app
    run(main)
