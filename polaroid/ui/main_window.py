"""Main window: wires the image list, preview, settings and export together."""

from __future__ import annotations

import os
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt, QThreadPool, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QProgressBar,
    QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from ..engine import (
    SUPPORTED_EXTENSIONS, CropState, FrameSettings, Job, OutputSettings,
    PresetStore, is_supported, scan_folder,
)
from ..engine.crop import apply_pan, apply_zoom
from ..engine.loader import ImageInfo
from ..engine.presets import load_session, save_session
from .preview import PreviewWidget
from .settings_panel import SettingsPanel
from .workers import ExportThread, PreviewTask, ThumbnailTask

KEY_ROLE = Qt.ItemDataRole.UserRole
PREVIEW_CACHE = 4


@dataclass
class Item:
    path: str
    root: str | None = None
    info: ImageInfo | None = None
    crop: CropState = field(default_factory=CropState)
    override: FrameSettings | None = None
    error: str | None = None

    @property
    def name(self) -> str:
        return Path(self.path).name


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Polaroid Generator")
        self.setAcceptDrops(True)
        self.resize(1320, 860)

        self.store = PresetStore()
        self.items: dict[str, Item] = {}
        self.global_frame = FrameSettings()
        self.output = OutputSettings()

        self.thumb_pool = QThreadPool(self)
        self.thumb_pool.setMaxThreadCount(max(1, min(3, (os.cpu_count() or 2) - 1)))
        self.preview_pool = QThreadPool(self)
        self.preview_pool.setMaxThreadCount(1)
        self._tasks: set = set()  # keep runnables (and their signals) alive
        self._preview_cache: OrderedDict[str, object] = OrderedDict()
        self._render_running = False
        self._render_dirty = False
        self._token = 0
        self._last_result = None
        self._export: ExportThread | None = None

        self._build_ui()
        self._restore_session()

        self._preview_timer = QTimer(self, singleShot=True, interval=0)
        self._preview_timer.timeout.connect(self._request_preview)
        self._session_timer = QTimer(self, singleShot=True, interval=1500)
        self._session_timer.timeout.connect(self._save_session)
        self._update_buttons()

    # --- layout --------------------------------------------------------------
    def _build_ui(self):
        central = QWidget()
        central.setObjectName("central")
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QWidget()
        bar.setObjectName("topBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 8, 10, 8)
        self.btn_files = QPushButton("+ Files")
        self.btn_folder = QPushButton("+ Folder")
        self.btn_remove = QPushButton("Remove Selected")
        self.btn_clear = QPushButton("Clear All")
        self.btn_export_sel = QPushButton("Export Selected")
        self.btn_export_all = QPushButton("Export All")
        self.btn_export_all.setObjectName("primary")
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.hide()
        for b in (self.btn_files, self.btn_folder, self.btn_remove, self.btn_clear):
            bl.addWidget(b)
        bl.addStretch(1)
        for b in (self.btn_cancel, self.btn_export_sel, self.btn_export_all):
            bl.addWidget(b)
        root.addWidget(bar)

        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setIconSize(QSize(64, 72))
        self.list.setUniformItemSizes(True)
        self.list.setMinimumWidth(200)

        self.preview = PreviewWidget()
        self.panel = SettingsPanel(self.store)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.list)
        self.splitter.addWidget(self.preview)
        self.splitter.addWidget(self.panel)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([240, 720, 340])
        self.splitter.setChildrenCollapsible(False)
        root.addWidget(self.splitter, 1)
        self.setCentralWidget(central)

        self.progress = QProgressBar()
        self.progress.setFixedWidth(260)
        self.progress.hide()
        self.status_label = QLabel()
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().addPermanentWidget(self.progress)

        self.btn_files.clicked.connect(self.add_files_dialog)
        self.btn_folder.clicked.connect(self.add_folder_dialog)
        self.btn_remove.clicked.connect(self.remove_selected)
        self.btn_clear.clicked.connect(self.clear_all)
        self.btn_export_sel.clicked.connect(lambda: self.export(selected_only=True))
        self.btn_export_all.clicked.connect(lambda: self.export(selected_only=False))
        self.btn_cancel.clicked.connect(self.cancel_export)
        self.list.itemSelectionChanged.connect(self._on_selection)
        QShortcut(QKeySequence.StandardKey.Delete, self.list, self.remove_selected)

        self.panel.frameChanged.connect(self._on_frame_changed)
        self.panel.outputChanged.connect(self._on_output_changed)
        self.panel.overrideToggled.connect(self._on_override)
        self.panel.cropZoomChanged.connect(self._on_zoom_value)
        self.panel.cropReset.connect(self._on_crop_reset)
        self.preview.panned.connect(self._on_pan)
        self.preview.zoomed.connect(self._on_zoom_factor)
        self.preview.resetCrop.connect(self._on_crop_reset)
        self.preview.resized.connect(self._on_preview_resized)

    # --- adding / removing images -------------------------------------------
    def add_files_dialog(self):
        exts = " ".join(f"*{e}" for e in sorted(SUPPORTED_EXTENSIONS))
        files, _ = QFileDialog.getOpenFileNames(
            self, "Add images", self._last_dir(), f"Images ({exts});;All files (*)")
        self.add_paths(files)

    def add_folder_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, "Add folder", self._last_dir())
        if folder:
            self.add_paths([folder])

    def _last_dir(self) -> str:
        item = self._current_item()
        return str(Path(item.path).parent) if item else str(Path.home())

    def add_paths(self, paths: list[str]):
        """Add files and folders (folders are scanned per the recursive option)."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        added = skipped = 0
        try:
            for p in paths:
                if os.path.isdir(p):
                    root = os.path.abspath(p)
                    for f in scan_folder(p, self.output.recursive):
                        added += self._add_one(f, root)
                elif os.path.isfile(p) and is_supported(p):
                    added += self._add_one(p, None)
                else:
                    skipped += 1
        finally:
            QApplication.restoreOverrideCursor()
        msg = f"Added {added} image{'s' if added != 1 else ''}"
        if skipped:
            msg += f" · skipped {skipped} unsupported"
        self._status(msg)
        if added and not self.list.selectedItems():
            self.list.setCurrentRow(self.list.count() - added)
        self._update_buttons()

    def _add_one(self, path: str, root: str | None) -> int:
        key = _norm(path)
        if key in self.items:
            return 0
        item = Item(os.path.abspath(path), root)
        self.items[key] = item
        li = QListWidgetItem(self._placeholder_icon(), self._item_text(item))
        li.setData(KEY_ROLE, key)
        li.setToolTip(item.path)
        li.setSizeHint(QSize(0, 92))
        self.list.addItem(li)

        task = ThumbnailTask(key, item.path)
        task.signals.done.connect(self._on_thumb)
        task.signals.failed.connect(self._on_thumb_failed)
        self._start(self.thumb_pool, task)
        return 1

    def _start(self, pool: QThreadPool, task):
        self._tasks.add(task)
        task.signals.done.connect(lambda *_: self._tasks.discard(task))
        task.signals.failed.connect(lambda *_: self._tasks.discard(task))
        pool.start(task)

    def _placeholder_icon(self) -> QIcon:
        pm = QPixmap(64, 72)
        pm.fill(Qt.GlobalColor.transparent)
        return QIcon(pm)

    def _item_text(self, item: Item) -> str:
        ext = Path(item.path).suffix.lstrip(".").upper()
        detail = ext
        if item.error:
            detail = "Unreadable"
        elif item.info:
            detail = f"{ext} · {item.info.width}×{item.info.height}"
        if item.override is not None:
            detail += " · custom"
        return f"{Path(item.path).stem}\n{detail}"

    def _list_item(self, key: str) -> QListWidgetItem | None:
        for i in range(self.list.count()):
            li = self.list.item(i)
            if li.data(KEY_ROLE) == key:
                return li
        return None

    def _refresh_item_text(self, key: str):
        li, item = self._list_item(key), self.items.get(key)
        if li and item:
            li.setText(self._item_text(item))

    def _on_thumb(self, payload):
        key, info, qimg = payload
        item = self.items.get(key)
        if item is None:
            return
        item.info = info
        li = self._list_item(key)
        if li:
            li.setIcon(QIcon(QPixmap.fromImage(qimg)))
            li.setText(self._item_text(item))
        if item is self._current_item():
            self._schedule_preview()

    def _on_thumb_failed(self, key, message):
        item = self.items.get(key)
        if item is None:
            return
        item.error = message
        self._refresh_item_text(key)
        li = self._list_item(key)
        if li:
            li.setToolTip(f"{item.path}\n{message}")
        if item is self._current_item():
            self.preview.clear(f"Cannot read {item.name}\n{message}")

    def remove_selected(self):
        rows = sorted((self.list.row(li) for li in self.list.selectedItems()), reverse=True)
        for row in rows:
            li = self.list.takeItem(row)
            key = li.data(KEY_ROLE)
            item = self.items.pop(key, None)
            if item:
                self._preview_cache.pop(item.path, None)
        if rows and self.list.count():
            self.list.setCurrentRow(min(rows[-1], self.list.count() - 1))
        self._on_selection()
        self._update_buttons()

    def clear_all(self):
        self.list.clear()
        self.items.clear()
        self._preview_cache.clear()
        self._on_selection()
        self._update_buttons()

    # drag and drop
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.add_paths(paths)
            event.acceptProposedAction()

    # --- selection & settings ------------------------------------------------
    def _current_item(self) -> Item | None:
        li = self.list.currentItem()
        if li is None or not li.isSelected():
            selected = self.list.selectedItems()
            li = selected[0] if selected else None
        return self.items.get(li.data(KEY_ROLE)) if li else None

    def _frame_for(self, item: Item | None) -> FrameSettings:
        return item.override if item and item.override is not None else self.global_frame

    def _on_selection(self):
        item = self._current_item()
        self.panel.set_scope(item.name if item else None, bool(item and item.override))
        self.panel.set_frame(self._frame_for(item))
        self.panel.set_crop_zoom(item.crop.zoom if item else 1.0)
        self._update_buttons()
        self._schedule_preview()

    def _on_frame_changed(self, fs: FrameSettings):
        item = self._current_item()
        if item and item.override is not None:
            item.override = fs
        else:
            self.global_frame = fs
        self._schedule_preview()
        self._session_timer.start()

    def _on_output_changed(self, out: OutputSettings):
        self.output = out
        self._schedule_preview()
        self._session_timer.start()

    def _on_override(self, checked: bool):
        item = self._current_item()
        if item is None:
            return
        item.override = replace(self.panel.frame()) if checked else None
        if not checked:
            self.panel.set_frame(self.global_frame)
        self._refresh_item_text(_norm(item.path))
        self._schedule_preview()

    # --- crop ----------------------------------------------------------------
    def _crop_target(self):
        """Current item if manual cropping applies to it, else None."""
        item = self._current_item()
        if item is None or item.info is None or self._last_result is None:
            return None
        if self._frame_for(item).mode != "strict":
            return None
        return item

    def _set_crop(self, item: Item, crop: CropState):
        item.crop = crop
        self.panel.set_crop_zoom(crop.zoom)
        self._schedule_preview()

    def _on_pan(self, dx: float, dy: float):
        item = self._crop_target()
        if item:
            aspect = self._last_result.spec.photo_aspect
            self._set_crop(item, apply_pan(item.crop, item.info.width, item.info.height,
                                           aspect, dx, dy))

    def _on_zoom_factor(self, factor: float):
        item = self._crop_target()
        if item:
            self._set_crop(item, apply_zoom(item.crop, factor))

    def _on_zoom_value(self, zoom: float):
        item = self._current_item()
        if item:
            self._set_crop(item, replace(item.crop, zoom=zoom))

    def _on_crop_reset(self):
        item = self._current_item()
        if item:
            self._set_crop(item, CropState())

    # --- preview -------------------------------------------------------------
    def _schedule_preview(self):
        self._preview_timer.start()

    def _on_preview_resized(self):
        if self._last_result is not None:
            have = max(self._last_result.image.size)
            if abs(self.preview.render_target() - have) > 48:
                self._schedule_preview()

    def _request_preview(self):
        item = self._current_item()
        self.preview.set_crop_enabled(bool(item and self._frame_for(item).mode == "strict"))
        if item is None:
            self._last_result = None
            self.preview.clear() if not self.items else self.preview.clear("Select an image")
            return
        if item.error:
            self.preview.clear(f"Cannot read {item.name}\n{item.error}")
            return
        if item.info is None:
            return  # thumbnail task will trigger the preview once info is known
        if self._render_running:
            self._render_dirty = True
            return
        self._render_running, self._render_dirty = True, False
        self._token += 1
        task = PreviewTask(
            self._token, item.path, (item.info.width, item.info.height),
            self._preview_cache.get(item.path), replace(self._frame_for(item)),
            replace(self.output), replace(item.crop), self.preview.render_target())
        task.signals.done.connect(self._on_preview_done)
        task.signals.failed.connect(self._on_preview_failed)
        self._start(self.preview_pool, task)

    def _on_preview_done(self, payload):
        _token, path, source, result, qimg = payload
        self._render_running = False
        self._preview_cache[path] = source
        self._preview_cache.move_to_end(path)
        while len(self._preview_cache) > PREVIEW_CACHE:
            self._preview_cache.popitem(last=False)

        item = self._current_item()
        if item is not None and item.path == path and not self._render_dirty:
            self._last_result = result
            self.panel.ref_length = min(result.spec.photo_w, result.spec.photo_h)
            fw, fh = result.frame_size
            cw, ch = result.output_size
            caption = f"{fw} × {fh} px"
            if (cw, ch) != (fw, fh):
                caption += f"  (PNG {cw} × {ch} with shadow)"
            dpr = self.preview.devicePixelRatioF()
            qimg.setDevicePixelRatio(dpr)
            self.preview.set_result(qimg, result.layout.photo, caption + " · Preview")
        elif item is not None and item.path == path:
            self._last_result = result  # keep pan math working mid-drag
        if self._render_dirty or (item is not None and item.path != path):
            self._request_preview()

    def _on_preview_failed(self, _token, message):
        self._render_running = False
        if self._render_dirty:
            self._request_preview()
            return
        item = self._current_item()
        self.preview.clear(f"Preview failed\n{message}" if item else "")

    # --- export --------------------------------------------------------------
    def _jobs(self, selected_only: bool) -> list[Job]:
        if selected_only:
            keys = [li.data(KEY_ROLE) for li in self.list.selectedItems()]
        else:
            keys = [self.list.item(i).data(KEY_ROLE) for i in range(self.list.count())]
        jobs = []
        for key in keys:
            item = self.items.get(key)
            if item and not item.error:
                jobs.append(Job(item.path, replace(self._frame_for(item)),
                                replace(item.crop), item.root))
        return jobs

    def export(self, selected_only: bool):
        if self._export is not None:
            return
        jobs = self._jobs(selected_only)
        if not jobs:
            self._status("Nothing to export.")
            return
        out = self.panel.output()
        if out.output_dir and not os.path.isdir(out.output_dir):
            try:
                os.makedirs(out.output_dir, exist_ok=True)
            except OSError as exc:
                QMessageBox.warning(self, "Export", f"Cannot create output folder:\n{exc}")
                return
        self._save_session()
        self._export_errors: list[str] = []
        self._export_last: str | None = None
        self._export = ExportThread(jobs, out, self)
        self._export.progress.connect(self._on_export_progress)
        self._export.finished_all.connect(self._on_export_done)
        self.progress.setRange(0, len(jobs))
        self.progress.setValue(0)
        self.progress.show()
        self.btn_cancel.show()
        self._status(f"Exporting {len(jobs)} image{'s' if len(jobs) != 1 else ''}…")
        self._update_buttons()
        self._export.start()

    def cancel_export(self):
        if self._export is not None:
            self._export.cancel()
            self.btn_cancel.setEnabled(False)
            self._status("Cancelling…")

    def _on_export_progress(self, done: int, total: int, result):
        self.progress.setValue(done)
        if result.ok:
            self._export_last = result.output
        elif result.error != "cancelled":
            self._export_errors.append(f"{Path(result.source).name}: {result.error}")
        self._status(f"Exported {done} / {total}")

    def _on_export_done(self, results):
        thread, self._export = self._export, None
        if thread is not None:
            thread.wait()
            thread.deleteLater()
        self.progress.hide()
        self.btn_cancel.hide()
        self.btn_cancel.setEnabled(True)
        ok = sum(r.ok for r in results)
        cancelled = sum(r.error == "cancelled" for r in results)
        msg = f"Exported {ok} of {len(results)}"
        if cancelled:
            msg += f" · {cancelled} cancelled"
        if self._export_last:
            msg += f" · {Path(self._export_last).parent}"
        self._status(msg)
        self._update_buttons()
        if self._export_errors:
            QMessageBox.warning(
                self, "Export finished with errors",
                f"{len(self._export_errors)} image(s) failed:\n\n"
                + "\n".join(self._export_errors[:20]))

    # --- misc ----------------------------------------------------------------
    def _update_buttons(self):
        busy = self._export is not None
        has_items = self.list.count() > 0
        has_sel = bool(self.list.selectedItems())
        self.btn_remove.setEnabled(has_sel and not busy)
        self.btn_clear.setEnabled(has_items and not busy)
        self.btn_export_sel.setEnabled(has_sel and not busy)
        self.btn_export_all.setEnabled(has_items and not busy)
        self.btn_files.setEnabled(not busy)
        self.btn_folder.setEnabled(not busy)

    def _status(self, text: str):
        self.status_label.setText(text)

    def _restore_session(self):
        data = load_session()
        self.global_frame = FrameSettings.from_dict(data.get("frame"))
        self.output = OutputSettings.from_dict(data.get("output"))
        self.panel.set_frame(self.global_frame)
        self.panel.set_output(self.output)
        geom = data.get("geometry")
        if geom:
            self.restoreGeometry(QByteArray.fromBase64(geom.encode()))
        sizes = data.get("splitter")
        if isinstance(sizes, list) and len(sizes) == 3:
            self.splitter.setSizes([int(s) for s in sizes])

    def _save_session(self):
        save_session({
            "frame": self.global_frame.to_dict(),
            "output": self.panel.output().to_dict(),
            "geometry": bytes(self.saveGeometry().toBase64()).decode(),
            "splitter": self.splitter.sizes(),
        })

    def closeEvent(self, event):
        if self._export is not None:
            if QMessageBox.question(self, "Export running",
                                    "An export is still running. Cancel it and quit?") \
                    != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._export.cancel()
            self._export.wait()
        self._save_session()
        self.thumb_pool.clear()
        self.thumb_pool.waitForDone(2000)
        self.preview_pool.waitForDone(2000)
        super().closeEvent(event)
