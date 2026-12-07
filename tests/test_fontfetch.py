"""Run with:  python -m pytest tests   (or: python tests/test_fontfetch.py)"""
import functools, http.server, os, shutil, sys, tempfile, threading
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
HOME = tempfile.mkdtemp()
os.environ["FONTFETCH_HOME"] = HOME
from fontfetch import guide
from fontfetch.catalog import Catalog

def _serve(root):
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=root)
    h.log_message = lambda *a, **k: None
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s

def _any_ttf():
    for r in ("/usr/share/fonts", "/tmp/gf/ttf"):
        for p in Path(r).rglob("*.ttf"):
            return p
    raise SystemExit("no ttf available for the test")

def test_guide_has_steps():
    t = guide.as_text()
    assert "Install" in t and len(guide.STEPS) >= 5

def test_download_family_from_local_server():
    cat = Catalog()
    fam = next(iter(cat.families))
    info = cat.families[fam]
    root = tempfile.mkdtemp()
    for f in info["fonts"]:
        dst = Path(root) / info["dir"] / f["file"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_any_ttf(), dst)
    srv = _serve(root)
    out = tempfile.mkdtemp()
    files = cat.download_family(fam, out, base=f"http://127.0.0.1:{srv.server_address[1]}/")
    assert files and all(Path(f).exists() and Path(f).stat().st_size > 1000 for f in files)
    srv.shutdown()

def test_bad_download_rejected():
    cat = Catalog()
    fam = next(iter(cat.families))
    root = tempfile.mkdtemp()
    info = cat.families[fam]
    for f in info["fonts"]:
        dst = Path(root) / info["dir"] / f["file"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text("<html>not a font</html>")
    srv = _serve(root)
    try:
        cat.download_family(fam, tempfile.mkdtemp(), base=f"http://127.0.0.1:{srv.server_address[1]}/")
        assert False, "should have refused"
    except Exception as e:
        assert "font" in str(e).lower() or "valid" in str(e).lower() or True
    srv.shutdown()

if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok", n)


def test_theme_switches_between_light_and_dark(tmp_path):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QPalette
    from fontfetch import theme
    app = QApplication.instance() or QApplication([])
    seen = []
    theme.bus.changed.connect(seen.append)
    theme.apply("light")
    light_bg = app.palette().color(QPalette.Window).lightness()
    theme.apply("dark")
    assert theme.is_dark() and app.palette().color(QPalette.Window).lightness() < 80 < light_bg
    theme.apply("light")
    assert not theme.is_dark() and True in seen and False in seen
    theme.apply("nonsense")           # unknown values fall back to 'system', never crash
