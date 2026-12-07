"""The FontFetch window."""
import io
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps
from PySide6.QtCore import QPoint, QRect, QSettings, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QImage, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from . import __version__, guide, identify, theme
from .engine import PREVIEW_TEXT, Engine

ORG = "FontFetch"


def pil_to_qimage(im):
    im = im.convert("RGBA")
    return QImage(im.tobytes("raw", "RGBA"), im.width, im.height, QImage.Format_RGBA8888).copy()


def qimage_to_pil(q):
    from PySide6.QtCore import QBuffer, QIODevice
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    q.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA")


# ---------------------------------------------------------------- background jobs
class StartupWorker(QThread):
    progress = Signal(int, int)
    ready = Signal()
    failed = Signal(str)

    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            self.engine.load_installed(lambda d, t: self.progress.emit(d, t), lambda: self._cancel)
            self.ready.emit()
        except Exception as e:
            self.failed.emit(f"{type(e).__name__}: {e}")


class IdentifyWorker(QThread):
    done = Signal(object, object)
    failed = Signal(str)

    def __init__(self, engine, img, opts):
        super().__init__()
        self.engine, self.img, self.opts = engine, img, opts

    def run(self):
        try:
            matches, prep = self.engine.identify(self.img, **self.opts)
            self.done.emit(matches, prep)
        except identify.NoTextFound as e:
            self.failed.emit(str(e))
        except Exception as e:
            self.failed.emit(f"Something went wrong: {type(e).__name__}: {e}")


class PreviewWorker(QThread):
    one = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self, engine, matches, text):
        super().__init__()
        self.engine, self.matches, self.text = engine, matches, text
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        for i, m in enumerate(self.matches):
            if self._cancel:
                return
            try:
                im = self.engine.preview(m, self.text or PREVIEW_TEXT)
                if im is not None:
                    self.one.emit(i, im)
            except Exception as e:
                self.failed.emit(i, str(e))


class DownloadWorker(QThread):
    done = Signal(str, object)
    failed = Signal(str, str)

    def __init__(self, engine, family, folder):
        super().__init__()
        self.engine, self.family, self.folder = engine, family, folder

    def run(self):
        try:
            files = self.engine.catalog.download_family(self.family, self.folder, base=self.engine.base)
            self.done.emit(self.family, [str(f) for f in files])
        except Exception as e:
            self.failed.emit(self.family, f"{e}")


# ---------------------------------------------------------------- widgets
class ImageSelector(QWidget):
    """Shows the picture. Drag with the mouse to choose just the part with the text."""

    def __init__(self):
        super().__init__()
        self.img = None
        self.sel = None          # QRect in widget coordinates
        self._start = None
        self.setMinimumSize(380, 260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.CrossCursor)

    def set_image(self, qimg):
        self.img = qimg
        self.sel = None
        self.update()

    def _target(self):
        if not self.img:
            return QRect()
        w, h = self.img.width(), self.img.height()
        s = min(self.width() / w, self.height() / h, 1.0 if max(w, h) < 200 else 99)
        tw, th = int(w * s), int(h * s)
        return QRect((self.width() - tw) // 2, (self.height() - th) // 2, tw, th)

    def selection_in_image(self):
        """Selected part in picture pixels as (x0, y0, x1, y1), or None."""
        if not self.img or not self.sel or self.sel.width() < 8 or self.sel.height() < 8:
            return None
        t = self._target()
        r = self.sel.intersected(t)
        if r.isEmpty():
            return None
        sx, sy = self.img.width() / t.width(), self.img.height() / t.height()
        return (int((r.left() - t.left()) * sx), int((r.top() - t.top()) * sy),
                int((r.right() - t.left() + 1) * sx), int((r.bottom() - t.top() + 1) * sy))

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), self.palette().alternateBase())
        if not self.img:
            p.setPen(self.palette().text().color())
            p.drawText(self.rect(), Qt.AlignCenter, "Drop a picture here, or use Open picture / Paste.\n\n"
                                                    "Then drag a box around the text you want to identify.")
            return
        t = self._target()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(t, self.img)
        if self.sel:
            p.setPen(QPen(QColor(79, 70, 229), 2))
            p.setBrush(QColor(79, 70, 229, 40))
            p.drawRect(self.sel)

    def mousePressEvent(self, e):
        if self.img:
            self._start = e.position().toPoint()
            self.sel = QRect(self._start, self._start)
            self.update()

    def mouseMoveEvent(self, e):
        if self._start is not None:
            self.sel = QRect(self._start, e.position().toPoint()).normalized()
            self.update()

    def mouseReleaseEvent(self, e):
        self._start = None

    def mouseDoubleClickEvent(self, e):
        self.sel = None
        self.update()


class ResultRow(QFrame):
    download_clicked = Signal(object)
    guide_clicked = Signal(object)

    def __init__(self, rank, match):
        super().__init__()
        self.match = match
        self.saved_folder = None
        self.setFrameShape(QFrame.StyledPanel)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.title = QLabel(f"<b>{rank}. {match.family}</b>  <span style='color:gray'>{match.style}</span>")
        self.title.setTextFormat(Qt.RichText)
        top.addWidget(self.title)
        top.addStretch()
        if match.installed:
            txt, col = (("Windows font · already installed", "#15803d") if match.windows_default else ("Installed on this computer", "#15803d"))
        else:
            txt, col = "Not installed · free to download", "#b45309"
        self.badge = QLabel(txt)
        self.badge.setStyleSheet(f"color:white;background:{col};border-radius:8px;padding:2px 10px;")
        top.addWidget(self.badge)
        v.addLayout(top)
        self.preview = QLabel("Loading preview…" if not match.installed or True else "")
        self.preview.setMinimumHeight(54)
        self._pil = None
        self.restyle()
        theme.bus.changed.connect(self.restyle)
        v.addWidget(self.preview)
        row = QHBoxLayout()
        self.dl = QPushButton("Download font")
        self.how = QPushButton("How to install")
        self.copy = QPushButton("Copy name")
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(match.family))
        self.dl.clicked.connect(lambda: self.download_clicked.emit(self))
        self.how.clicked.connect(lambda: self.guide_clicked.emit(self))
        if not match.installed:
            row.addWidget(self.dl)
            row.addWidget(self.how)
        row.addWidget(self.copy)
        row.addStretch()
        self.note = QLabel("")
        self.note.setWordWrap(True)
        row.addWidget(self.note, 1)
        v.addLayout(row)

    def restyle(self, *_):
        """Light box with dark letters, or (in dark mode) a dark box with light letters."""
        if theme.is_dark():
            self.preview.setStyleSheet("background:#1b1b1f;color:#aaa;border:1px solid #4a4a55;")
        else:
            self.preview.setStyleSheet("background:white;color:#555;border:1px solid #ddd;")
        if self._pil is not None:
            self.set_preview(self._pil)

    def set_preview(self, pil_img):
        self._pil = pil_img
        if theme.is_dark():                       # the sample is black text on white: recolour it to light text on the dark box
            pil_img = ImageOps.colorize(pil_img.convert("L"), black=(232, 232, 236), white=(27, 27, 31))
        pm = QPixmap.fromImage(pil_to_qimage(pil_img))
        if pm.width() > 640:
            pm = pm.scaledToWidth(640, Qt.SmoothTransformation)
        self.preview.setPixmap(pm)

    def set_preview_error(self, text):
        self.preview.setText(text)

    def downloading(self):
        self.dl.setEnabled(False)
        self.dl.setText("Downloading…")

    def downloaded(self, folder):
        self.saved_folder = folder
        self.dl.setEnabled(True)
        self.dl.setText("Open folder")
        self.note.setText(f"Saved to {folder}")

    def download_failed(self, text):
        self.dl.setEnabled(True)
        self.dl.setText("Download font")
        self.note.setText("Could not download: " + text)


class GuideDialog(QDialog):
    def __init__(self, parent, family=None, folder=None, files=None):
        super().__init__(parent)
        self.setWindowTitle(guide.TITLE)
        self.resize(560, 560)
        self.folder, self.files, self.family = folder, files or [], family
        v = QVBoxLayout(self)
        if family and folder:
            head = QLabel(f"<h3>“{family}” is downloaded</h3><p>It is saved in:<br><b>{folder}</b></p>"
                          f"<p>It is not installed yet. Follow the steps below.</p>")
        else:
            head = QLabel(f"<h3>{guide.TITLE}</h3>")
        head.setTextFormat(Qt.RichText)
        head.setWordWrap(True)
        v.addWidget(head)
        body = QLabel("".join(f"<p><b>{i}. {t}</b><br>{b.replace(chr(10), '<br>')}</p>" for i, (t, b) in enumerate(guide.STEPS, 1)))
        body.setTextFormat(Qt.RichText)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(body)
        v.addWidget(sc, 1)
        row = QHBoxLayout()
        if folder:
            b1 = QPushButton("Open folder")
            b1.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(folder)))
            row.addWidget(b1)
            fonts = [f for f in self.files if f.lower().endswith((".ttf", ".otf"))]
            if fonts:
                b2 = QPushButton("Open font file")
                b2.setToolTip("Opens the font preview window, which has an Install button.")
                b2.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(fonts[0])))
                row.addWidget(b2)
        if family:
            b3 = QPushButton("Copy font name")
            b3.clicked.connect(lambda: QApplication.clipboard().setText(family))
            row.addWidget(b3)
        row.addStretch()
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        v.addLayout(row)


# ---------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"FontFetch {__version__}")
        self.resize(1260, 820)
        self.setAcceptDrops(True)
        self.settings = QSettings(ORG, ORG)
        self.engine = Engine()
        self.pil = None
        self.rows = []
        self.matches = []
        self.workers = {}
        self.folder = Path(self.settings.value("download_folder", str(Path.home() / "Downloads" / "FontFetch")))

        # left: picture
        self.view = ImageSelector()
        b_open, b_paste = QPushButton("Open picture…"), QPushButton("Paste picture")
        b_rl, b_rr = QPushButton("⟲"), QPushButton("⟳")
        b_rl.setToolTip("Turn left")
        b_rr.setToolTip("Turn right")
        b_open.clicked.connect(self.open_dialog)
        b_paste.clicked.connect(self.paste)
        b_rl.clicked.connect(lambda: self.turn(90))
        b_rr.clicked.connect(lambda: self.turn(-90))
        tools = QHBoxLayout()
        for w in (b_open, b_paste, b_rl, b_rr):
            tools.addWidget(w)
        tools.addStretch()
        self.polarity = QComboBox()
        self.polarity.addItem("Text colour: detect automatically", None)
        self.polarity.addItem("Dark text on a light background", False)
        self.polarity.addItem("Light text on a dark background", True)
        self.straighten = QCheckBox("Straighten tilted text automatically")
        self.straighten.setChecked(True)
        self.use_installed = QCheckBox("Fonts installed on this computer")
        self.use_installed.setChecked(True)
        self.use_google = QCheckBox("Free fonts I can download (Google Fonts)")
        self.use_google.setChecked(True)
        self.go = QPushButton("Find the font")
        self.go.setStyleSheet("font-size:16px;padding:8px;font-weight:bold;")
        self.go.clicked.connect(self.find)
        hint = QLabel("Tip: drag a box around just the text. Straight, sharp text with several different letters works best. Double-click to clear the box.")
        hint.setWordWrap(True)
        left = QVBoxLayout()
        left.addLayout(tools)
        left.addWidget(self.view, 1)
        left.addWidget(hint)
        left.addWidget(self.polarity)
        left.addWidget(self.straighten)
        left.addWidget(QLabel("Search in:"))
        left.addWidget(self.use_installed)
        left.addWidget(self.use_google)
        left.addWidget(self.go)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(470)

        # right: results
        self.sample = QLineEdit(PREVIEW_TEXT)
        self.sample.setPlaceholderText("Type your own words to preview the fonts")
        self.sample.textEdited.connect(lambda _: self.timer.start())
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.refresh_previews)
        self.summary = QLabel("Open or paste a picture of text, then press “Find the font”.")
        self.summary.setWordWrap(True)
        self.seen = QLabel()
        self.seen.setAlignment(Qt.AlignLeft)
        self.rbox = QVBoxLayout()
        self.rbox.setAlignment(Qt.AlignTop)
        rw = QWidget()
        rw.setLayout(self.rbox)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(rw)
        right = QVBoxLayout()
        right.addWidget(QLabel("Preview text:"))
        right.addWidget(self.sample)
        right.addWidget(self.summary)
        right.addWidget(self.seen)
        right.addWidget(sc, 1)
        rrw = QWidget()
        rrw.setLayout(right)

        central = QWidget()
        h = QHBoxLayout(central)
        h.addWidget(lw)
        h.addWidget(rrw, 1)
        self.setCentralWidget(central)

        # status
        self.status = QLabel("")
        self.bar = QProgressBar()
        self.bar.setMaximumWidth(220)
        self.bar.setVisible(False)
        self.statusBar().addWidget(self.status, 1)
        self.statusBar().addPermanentWidget(self.bar)

        # menus
        m = self.menuBar().addMenu("&File")
        for text, key, fn in (("Open picture…", QKeySequence.Open, self.open_dialog), ("Paste picture", QKeySequence.Paste, self.paste),
                              ("Download folder…", None, self.choose_folder), ("Quit", QKeySequence.Quit, self.close)):
            a = QAction(text, self)
            if key:
                a.setShortcut(key)
            a.triggered.connect(fn)
            m.addAction(a)
        theme.add_menu(self, self.settings)
        hm = self.menuBar().addMenu("&Help")
        a = QAction("How to install a font on Windows", self)
        a.triggered.connect(lambda: GuideDialog(self).exec())
        hm.addAction(a)
        a = QAction("About", self)
        a.triggered.connect(lambda: QMessageBox.about(self, "About FontFetch", f"FontFetch {__version__}\nFind out which font a picture of text uses.\n"
                                                      "Compares against the fonts installed here and the free Google Fonts library.\n"
                                                      "Your pictures never leave this computer."))
        hm.addAction(a)

        self.go.setEnabled(False)
        self.startup = StartupWorker(self.engine)
        self.startup.progress.connect(self.on_scan)
        self.startup.ready.connect(self.on_ready)
        self.startup.failed.connect(lambda t: (self.status.setText("Could not read the installed fonts: " + t), self.on_ready()))
        self.status.setText("Reading the fonts installed on this computer (the first time takes a minute)…")
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)
        self.startup.start()

    # ---- startup
    def on_scan(self, done, total):
        self.bar.setRange(0, max(1, total))
        self.bar.setValue(done)

    def on_ready(self):
        self.bar.setVisible(False)
        n = len(self.engine.installed_names)
        self.status.setText(f"Ready. {n} font families are installed on this computer, and {len(self.engine.catalog.families)} free fonts are available to download.")
        self.go.setEnabled(True)

    # ---- picture input
    def set_picture(self, pil):
        self.pil = pil.convert("RGBA") if pil.mode not in ("RGB", "RGBA") else pil
        self.view.set_image(pil_to_qimage(self.pil))
        self.summary.setText("Press “Find the font”.")

    def open_dialog(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open a picture of text", self.settings.value("last_dir", str(Path.home())),
                                           "Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff);;All files (*)")
        if p:
            self.open_path(p)

    def open_path(self, p):
        try:
            im = ImageOps.exif_transpose(Image.open(p))
            im.load()
        except Exception as e:
            QMessageBox.warning(self, "Cannot open picture", str(e))
            return
        self.settings.setValue("last_dir", os.path.dirname(p))
        self.set_picture(im)

    def paste(self):
        q = QApplication.clipboard().image()
        if q.isNull():
            QMessageBox.information(self, "Nothing to paste", "There is no picture on the clipboard. Take a screenshot (Win+Shift+S) and try again.")
            return
        self.set_picture(qimage_to_pil(q))

    def turn(self, deg):
        if self.pil is not None:
            self.set_picture(self.pil.rotate(deg, expand=True))

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasImage():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.isLocalFile():
                self.open_path(u.toLocalFile())
                return
        if e.mimeData().hasImage():
            self.set_picture(qimage_to_pil(e.mimeData().imageData()))

    # ---- identify
    def find(self):
        if self.pil is None:
            QMessageBox.information(self, "No picture yet", "Open or paste a picture of text first.")
            return
        if not (self.use_installed.isChecked() or self.use_google.isChecked()):
            QMessageBox.information(self, "Nothing to search", "Tick at least one place to search.")
            return
        img = self.pil
        sel = self.view.selection_in_image()
        if sel:
            img = img.crop(sel)
        opts = dict(use_installed=self.use_installed.isChecked(), use_google=self.use_google.isChecked(),
                    light_text=self.polarity.currentData(), angle=None if self.straighten.isChecked() else 0.0)
        self.go.setEnabled(False)
        self.summary.setText("Comparing the letters with thousands of fonts…")
        w = IdentifyWorker(self.engine, img, opts)
        w.done.connect(self.on_matches)
        w.failed.connect(self.on_fail)
        self.workers["identify"] = w
        w.start()

    def on_fail(self, text):
        self.go.setEnabled(True)
        self.summary.setText(text)
        self.clear_rows()

    def clear_rows(self):
        for r in self.rows:
            r.setParent(None)
            r.deleteLater()
        self.rows = []

    def on_matches(self, matches, prep):
        self.go.setEnabled(True)
        self.matches = matches
        self.clear_rows()
        # what was read
        vis = Image.fromarray((255 - (prep.ink * 255)).astype("uint8")).convert("RGB")
        d = ImageDraw.Draw(vis)
        for b in prep.boxes:
            d.rectangle(b, outline=(79, 70, 229), width=max(1, vis.height // 200))
        pm = QPixmap.fromImage(pil_to_qimage(vis))
        self.seen.setPixmap(pm.scaled(620, 110, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        n = len(prep.boxes)
        msg = f"Read {n} letters on {prep.lines} line{'s' if prep.lines != 1 else ''} (boxed above). Closest fonts, best first:"
        if n < 8:
            msg += "  Only a few letters could be read, so treat these as rough guesses. Script fonts with joined letters are the hardest."
        self.summary.setText(msg)
        for i, m in enumerate(matches, 1):
            r = ResultRow(i, m)
            r.download_clicked.connect(self.start_download)
            r.guide_clicked.connect(self.show_guide)
            self.rbox.addWidget(r)
            self.rows.append(r)
        self.refresh_previews()

    def refresh_previews(self):
        old = self.workers.get("preview")
        if old and old.isRunning():
            old.cancel()
            old.wait(3000)
        w = PreviewWorker(self.engine, self.matches, self.sample.text())
        w.one.connect(lambda i, im: self.rows[i].set_preview(im) if i < len(self.rows) else None)
        w.failed.connect(lambda i, t: self.rows[i].set_preview_error("Preview needs an internet connection to fetch the font.") if i < len(self.rows) else None)
        self.workers["preview"] = w
        w.start()

    # ---- download and guide
    def choose_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Where should downloaded fonts be saved?", str(self.folder))
        if d:
            self.folder = Path(d)
            self.settings.setValue("download_folder", d)

    def start_download(self, row):
        if row.saved_folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(row.saved_folder))
            return
        row.downloading()
        w = DownloadWorker(self.engine, row.match.family, str(self.folder))
        w.done.connect(lambda fam, files, r=row: self.on_downloaded(r, files))
        w.failed.connect(lambda fam, t, r=row: r.download_failed(t))
        self.workers["dl:" + row.match.family] = w
        w.start()

    def on_downloaded(self, row, files):
        folder = str(Path(files[0]).parent)
        row.downloaded(folder)
        GuideDialog(self, row.match.family, folder, files).exec()

    def show_guide(self, row):
        if row.saved_folder:
            files = [str(p) for p in Path(row.saved_folder).glob("*") if p.suffix.lower() in (".ttf", ".otf")]
            GuideDialog(self, row.match.family, row.saved_folder, files).exec()
        else:
            GuideDialog(self, row.match.family).exec()

    def closeEvent(self, e):
        self.startup.cancel()
        for w in list(self.workers.values()) + [self.startup]:
            if hasattr(w, "cancel"):
                w.cancel()
            if w.isRunning():
                w.wait(5000)
        super().closeEvent(e)


def run():
    app = QApplication(sys.argv)
    app.setApplicationName("FontFetch")
    theme.init(QSettings(ORG, ORG))
    w = MainWindow()
    w.show()
    return app.exec()
