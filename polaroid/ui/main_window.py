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
