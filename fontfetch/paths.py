"""Where FontFetch keeps its files (the search index and settings)."""
import os
import sys
from pathlib import Path


def app_home() -> Path:
    """Folder for the index database and downloaded model. Set FONTFETCH_HOME to move it."""
    env = os.environ.get("FONTFETCH_HOME")
    if env:
        p = Path(env)
    elif sys.platform.startswith("win"):
        p = Path(os.environ.get("APPDATA", str(Path.home()))) / "FontFetch"
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / "FontFetch"
    else:
        p = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "FontFetch"
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir() -> Path:
    """Downloaded Google Fonts used for previews, and the installed-fonts index."""
    d = app_home() / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def resource(name: str) -> Path:
    """Path to a bundled data file. Works from source and from a PyInstaller build."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "fontfetch" / "data" / name
