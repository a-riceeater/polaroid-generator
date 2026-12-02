"""Right panel: frame, sizing, crop, appearance and export settings."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
    QSpinBox, QVBoxLayout, QWidget,
)

from ..engine import FrameSettings, OutputSettings, PresetStore
from ..engine.settings import ASPECT_PRESETS
from .controls import ColorButton, SliderRow

# (min, max, step, decimals) per unit for each length setting
_RANGES = {
    "border": {"pct": (0, 60, 0.1, 1), "px": (0, 2000, 1, 0)},
    "radius": {"pct": (0, 25, 0.1, 1), "px": (0, 600, 1, 0)},
    "blur": {"pct": (0, 15, 0.1, 1), "px": (0, 300, 1, 0)},
    "offset": {"pct": (-10, 10, 0.1, 1), "px": (-200, 200, 1, 0)},
}


def _section(title: str) -> QLabel:
    label = QLabel(title)
    label.setObjectName("sectionTitle")
    return label


def _combo(items: dict[str, str]) -> QComboBox:
    combo = QComboBox()
    for key, text in items.items():
        combo.addItem(text, key)
    return combo


def _select(combo: QComboBox, key):
    idx = combo.findData(key)
    if idx >= 0:
        combo.setCurrentIndex(idx)


def _row(*widgets, stretch_first=True) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setContentsMargins(0, 0, 0, 0)
    for i, w in enumerate(widgets):
        if isinstance(w, str):
            w = QLabel(w)
        lay.addWidget(w, 1 if (i == 0 and stretch_first) else 0)
    return lay


class SettingsPanel(QScrollArea):
    frameChanged = Signal(object)  # FrameSettings
    outputChanged = Signal(object)  # OutputSettings
    overrideToggled = Signal(bool)
    cropZoomChanged = Signal(float)
    cropReset = Signal()

    def __init__(self, store: PresetStore, parent=None):
        super().__init__(parent)
        self.store = store
        self.ref_length = 1500.0  # photo short side in output px, for unit conversion
        self._loading = False
        self._unit = "pct"
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(300)
        self.setObjectName("settingsPanel")

        body = QWidget()
        body.setObjectName("settingsBody")
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(18, 14, 18, 18)
        self.lay.setSpacing(6)
        self.setWidget(body)

        title = QLabel("Frame settings")
        title.setObjectName("panelTitle")
        self.lay.addWidget(title)

        self._build_scope()
        self._build_preset()
        self._build_mode()
        self._build_borders()
        self._build_appearance()
        self._build_shadow()
        self._build_output()
        self.lay.addStretch(1)

        self.refresh_presets()
        self.set_frame(FrameSettings())
        self.set_output(OutputSettings())

    # --- construction --------------------------------------------------------
    def _build_scope(self):
        self.scope_label = QLabel("No image selected")
        self.scope_label.setObjectName("hint")
        self.override = QCheckBox("Custom settings for this image")
        self.override.setToolTip(
            "When checked, frame changes apply only to the selected image.\n"
            "When unchecked, the image follows the global settings.")
        self.override.toggled.connect(self._on_override)
        self.lay.addWidget(self.scope_label)
        self.lay.addWidget(self.override)

    def _build_preset(self):
        self.lay.addWidget(_section("Preset"))
        self.preset = QComboBox()
        self.preset.setPlaceholderText("Custom")
        self.preset.activated.connect(self._on_preset)
        self.lay.addWidget(self.preset)
        save = QPushButton("Save Preset…")
        self.delete_btn = QPushButton("Delete")
        save.clicked.connect(self._save_preset)
        self.delete_btn.clicked.connect(self._delete_preset)
        row = QHBoxLayout()
        row.addWidget(save, 1)
        row.addWidget(self.delete_btn)
        self.lay.addLayout(row)

    def _build_mode(self):
        self.lay.addWidget(_section("Mode"))
        self.mode = _combo({"dynamic": "Dynamic — keep whole photo",
                            "strict": "Strict — fixed shape, cropped"})
        self.mode.currentIndexChanged.connect(self._changed)
        self.lay.addWidget(self.mode)

        self.strict_box = QWidget()
        sl = QVBoxLayout(self.strict_box)
        sl.setContentsMargins(0, 4, 0, 0)
        sl.setSpacing(6)
        self.aspect = _combo(ASPECT_PRESETS)
        self.aspect.currentIndexChanged.connect(self._changed)
        sl.addLayout(_row("Shape", self.aspect))
        self.custom_w = QDoubleSpinBox()
        self.custom_h = QDoubleSpinBox()
        for spin in (self.custom_w, self.custom_h):
            spin.setRange(0.1, 10000)
            spin.setDecimals(2)
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(self._changed)
        self.custom_row = QWidget()
        self.custom_row.setLayout(_row("Ratio", self.custom_w, QLabel("×"), self.custom_h))
        sl.addWidget(self.custom_row)
        self.target = _combo({"photo": "Photo area", "frame": "Whole Polaroid"})
        self.target.currentIndexChanged.connect(self._changed)
        sl.addLayout(_row("Ratio applies to", self.target))

        self.zoom = SliderRow("Crop zoom", 1.0, 8.0, 0.01, 2, "×")
        self.zoom.valueChanged.connect(self.cropZoomChanged)
        sl.addWidget(self.zoom)
        reset = QPushButton("Reset Crop")
        reset.clicked.connect(self.cropReset)
        hint = QLabel("Drag the photo to reposition · scroll to zoom")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        sl.addWidget(hint)
        sl.addWidget(reset)
        self.lay.addWidget(self.strict_box)

    def _build_borders(self):
        self.lay.addWidget(_section("Borders"))
        self.unit = _combo({"pct": "% of photo short side", "px": "Pixels (at output size)"})
        self.unit.currentIndexChanged.connect(self._on_unit)
        self.lay.addLayout(_row("Units", self.unit))
        self.border_top = SliderRow("Top border", 0, 60)
        self.border_side = SliderRow("Side border", 0, 60)
        self.border_bottom = SliderRow("Bottom border", 0, 60)
        for w in (self.border_top, self.border_side, self.border_bottom):
            w.valueChanged.connect(self._changed)
            self.lay.addWidget(w)

    def _build_appearance(self):
        self.lay.addWidget(_section("Frame"))
        self.color = ColorButton()
        self.color.colorChanged.connect(self._changed)
        self.lay.addLayout(_row("Frame color", self.color))
        self.radius = SliderRow("Corner radius", 0, 25)
        self.radius.valueChanged.connect(self._changed)
        self.lay.addWidget(self.radius)

        self.texture = QCheckBox("Subtle paper texture")
        self.texture_strength = SliderRow("Texture strength", 0, 100, 1, 0, "%")
        self.inset = QCheckBox("Photo inset shadow")
        self.inset_strength = SliderRow("Inset strength", 0, 100, 1, 0, "%")
        for w in (self.texture, self.inset):
            w.toggled.connect(self._changed)
        for w in (self.texture_strength, self.inset_strength):
            w.valueChanged.connect(self._changed)
        for w in (self.texture, self.texture_strength, self.inset, self.inset_strength):
            self.lay.addWidget(w)

    def _build_shadow(self):
        self.lay.addWidget(_section("Shadow"))
        self.shadow_opacity = SliderRow("Opacity", 0, 100, 1, 0, "%")
        self.shadow_blur = SliderRow("Blur", 0, 15)
        self.shadow_x = SliderRow("Offset X", -10, 10)
        self.shadow_y = SliderRow("Offset Y", -10, 10)
        for w in (self.shadow_opacity, self.shadow_blur, self.shadow_x, self.shadow_y):
            w.valueChanged.connect(self._changed)
            self.lay.addWidget(w)
