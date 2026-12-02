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
