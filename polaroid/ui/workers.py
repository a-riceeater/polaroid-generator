"""Background work for the UI: thumbnails, previews and batch export."""

from __future__ import annotations

import threading
import traceback

from PIL import Image
from PySide6.QtCore import QObject, QRunnable, QThread, Signal
from PySide6.QtGui import QImage

from ..engine import (
    CropState, FrameSettings, Job, OutputSettings, export_batch, load_image,
    read_info, render,
)

PREVIEW_SOURCE_SIZE = 1600  # longest edge of the reduced image used for previews
THUMB_SIZE = 112


def pil_to_qimage(img: Image.Image) -> QImage:
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    qimg = QImage(data, img.width, img.height, img.width * 4, QImage.Format.Format_RGBA8888)
    return qimg.copy()  # detach from the Python buffer


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(object, str)


class ThumbnailTask(QRunnable):
    """Reads image info and makes a small Polaroid-style icon."""

    def __init__(self, key: str, path: str):
        super().__init__()
        self.key, self.path = key, path
        self.signals = _Signals()

    def run(self):
        try:
            info = read_info(self.path)
            img = load_image(self.path, max_size=THUMB_SIZE * 2)
            if (img.width > img.height) != (info.width > info.height):
                info = type(info)(info.height, info.width, info.format)
            fs = FrameSettings(shadow_opacity=0, corner_radius=0)
            out = OutputSettings(longest_edge=THUMB_SIZE)
            icon = render(img, img.size, fs, out).image
            self.signals.done.emit((self.key, info, pil_to_qimage(icon)))
        except Exception as exc:
            self.signals.failed.emit(self.key, f"{type(exc).__name__}: {exc}")


class PreviewTask(QRunnable):
    """Renders a reduced-resolution preview. Loads the preview source if needed."""

    def __init__(self, token: int, path: str, src_size: tuple[int, int],
                 source: Image.Image | None, fs: FrameSettings, out: OutputSettings,
                 crop: CropState, max_size: int):
        super().__init__()
        self.token, self.path, self.src_size = token, path, src_size
        self.source, self.fs, self.out, self.crop = source, fs, out, crop
        self.max_size = max_size
        self.signals = _Signals()

    def run(self):
        try:
            source = self.source
            if source is None:
                source = load_image(self.path, max_size=PREVIEW_SOURCE_SIZE)
            result = render(source, self.src_size, self.fs, self.out, self.crop,
                            max_size=self.max_size)
            qimg = pil_to_qimage(result.image)
            self.signals.done.emit((self.token, self.path, source, result, qimg))
        except Exception as exc:
            traceback.print_exc()
            self.signals.failed.emit(self.token, f"{type(exc).__name__}: {exc}")


class ExportThread(QThread):
    progress = Signal(int, int, object)  # done, total, ExportResult
    finished_all = Signal(object)  # list[ExportResult]

    def __init__(self, jobs: list[Job], out: OutputSettings, parent=None):
        super().__init__(parent)
        self.jobs, self.out = jobs, out
        self.cancel_event = threading.Event()

    def cancel(self):
        self.cancel_event.set()

    def run(self):
        results = export_batch(
            self.jobs, self.out,
            progress=lambda d, t, r: self.progress.emit(d, t, r),
            cancel=self.cancel_event)
        self.finished_all.emit(results)
