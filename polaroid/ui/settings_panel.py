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
    label = QLabel(title.upper())
    label.setObjectName("sectionTitle")
    return label


def _shrinkable(combo: QComboBox) -> QComboBox:
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(8)
    return combo


def _combo(items: dict[str, str]) -> QComboBox:
    combo = _shrinkable(QComboBox())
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
        self.preset = _shrinkable(QComboBox())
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
        self.unit = _combo({"pct": "Percent", "px": "Pixels"})
        self.unit.setToolTip("Percent: relative to the photo's shorter side, consistent across"
                             " images.\nPixels: absolute, measured at output resolution.")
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

    def _build_output(self):
        self.lay.addWidget(_section("Output"))
        self.size_mode = _combo({"longest": "Longest edge", "exact": "Exact frame size",
                                 "original": "Original photo resolution"})
        self.size_mode.currentIndexChanged.connect(self._out_changed)
        self.lay.addLayout(_row("Size", self.size_mode))

        self.longest = QSpinBox()
        self.longest.setRange(64, 20000)
        self.longest.setSuffix(" px")
        self.longest_row = QWidget()
        self.longest_row.setLayout(_row("Longest edge", self.longest))
        self.lay.addWidget(self.longest_row)

        self.exact_w, self.exact_h = QSpinBox(), QSpinBox()
        for spin in (self.exact_w, self.exact_h):
            spin.setRange(64, 20000)
        self.exact_row = QWidget()
        self.exact_row.setLayout(_row("Size (px)", self.exact_w, QLabel("×"), self.exact_h))
        self.lay.addWidget(self.exact_row)
        self.size_hint = QLabel()
        self.size_hint.setObjectName("hint")
        self.size_hint.setWordWrap(True)
        self.lay.addWidget(self.size_hint)
        for spin in (self.longest, self.exact_w, self.exact_h):
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(self._out_changed)

        self.suffix = QLineEdit()
        self.suffix.setPlaceholderText("(none)")
        self.suffix.editingFinished.connect(self._out_changed)
        self.lay.addLayout(_row("Filename suffix", self.suffix))

        self.out_dir = QLineEdit()
        self.out_dir.setPlaceholderText("Same folder as each source")
        self.out_dir.setReadOnly(True)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_output)
        clear = QPushButton("×")
        clear.setFixedWidth(28)
        clear.setToolTip("Write next to each source image")
        clear.clicked.connect(lambda: (self.out_dir.clear(), self._out_changed()))
        self.lay.addWidget(QLabel("Output folder"))
        self.lay.addLayout(_row(self.out_dir, browse, clear))

        self.preserve = QCheckBox("Preserve source folder structure")
        self.recursive = QCheckBox("Include subfolders when adding folders")
        for w in (self.preserve, self.recursive):
            w.toggled.connect(self._out_changed)
            self.lay.addWidget(w)

    # --- values in / out -----------------------------------------------------
    def frame(self) -> FrameSettings:
        return FrameSettings(
            mode=self.mode.currentData(),
            aspect_preset=self.aspect.currentData(),
            custom_ratio_w=self.custom_w.value(),
            custom_ratio_h=self.custom_h.value(),
            aspect_target=self.target.currentData(),
            border_unit=self.unit.currentData(),
            border_top=self.border_top.value(),
            border_side=self.border_side.value(),
            border_bottom=self.border_bottom.value(),
            frame_color=self.color.color(),
            corner_radius=self.radius.value(),
            shadow_opacity=self.shadow_opacity.value(),
            shadow_blur=self.shadow_blur.value(),
            shadow_offset_x=self.shadow_x.value(),
            shadow_offset_y=self.shadow_y.value(),
            texture=self.texture.isChecked(),
            texture_strength=self.texture_strength.value(),
            inset_shadow=self.inset.isChecked(),
            inset_shadow_strength=self.inset_strength.value(),
        )

    def set_frame(self, fs: FrameSettings):
        self._loading = True
        try:
            _select(self.mode, fs.mode)
            _select(self.aspect, fs.aspect_preset)
            self.custom_w.setValue(fs.custom_ratio_w)
            self.custom_h.setValue(fs.custom_ratio_h)
            _select(self.target, fs.aspect_target)
            _select(self.unit, fs.border_unit)
            self._apply_unit_ranges(fs.border_unit)
            self.border_top.set_value(fs.border_top)
            self.border_side.set_value(fs.border_side)
            self.border_bottom.set_value(fs.border_bottom)
            self.color.set_color(fs.frame_color)
            self.radius.set_value(fs.corner_radius)
            self.shadow_opacity.set_value(fs.shadow_opacity)
            self.shadow_blur.set_value(fs.shadow_blur)
            self.shadow_x.set_value(fs.shadow_offset_x)
            self.shadow_y.set_value(fs.shadow_offset_y)
            self.texture.setChecked(fs.texture)
            self.texture_strength.set_value(fs.texture_strength)
            self.inset.setChecked(fs.inset_shadow)
            self.inset_strength.set_value(fs.inset_shadow_strength)
        finally:
            self._loading = False
        self._sync_visibility()
        self._sync_preset_combo()

    def output(self) -> OutputSettings:
        return OutputSettings(
            size_mode=self.size_mode.currentData(),
            longest_edge=self.longest.value(),
            exact_width=self.exact_w.value(),
            exact_height=self.exact_h.value(),
            suffix=self.suffix.text(),
            output_dir=self.out_dir.text(),
            preserve_structure=self.preserve.isChecked(),
            recursive=self.recursive.isChecked(),
        )

    def set_output(self, out: OutputSettings):
        self._loading = True
        try:
            _select(self.size_mode, out.size_mode)
            self.longest.setValue(out.longest_edge)
            self.exact_w.setValue(out.exact_width)
            self.exact_h.setValue(out.exact_height)
            self.suffix.setText(out.suffix)
            self.out_dir.setText(out.output_dir)
            self.preserve.setChecked(out.preserve_structure)
            self.recursive.setChecked(out.recursive)
        finally:
            self._loading = False
        self._sync_visibility()

    def set_scope(self, name: str | None, has_override: bool):
        self.scope_label.setText(f"Selected: {name}" if name else "No image selected")
        self.override.setEnabled(name is not None)
        self.override.blockSignals(True)
        self.override.setChecked(has_override)
        self.override.blockSignals(False)

    def set_crop_zoom(self, zoom: float):
        self.zoom.set_value(zoom)

    # --- reactions -----------------------------------------------------------
    def _changed(self, *_):
        if self._loading:
            return
        self._sync_visibility()
        self._sync_preset_combo()
        self.frameChanged.emit(self.frame())

    def _out_changed(self, *_):
        if self._loading:
            return
        self._sync_visibility()
        self.outputChanged.emit(self.output())

    def _on_override(self, checked: bool):
        self.overrideToggled.emit(checked)

    def _length_rows(self):
        return [(self.border_top, "border"), (self.border_side, "border"),
                (self.border_bottom, "border"), (self.radius, "radius"),
                (self.shadow_blur, "blur"), (self.shadow_x, "offset"),
                (self.shadow_y, "offset")]

    def _apply_unit_ranges(self, unit: str):
        self._unit = unit
        suffix = "%" if unit == "pct" else "px"
        for row, kind in self._length_rows():
            lo, hi, _step, _dec = _RANGES[kind][unit]
            row.set_range(lo, hi, suffix)

    def _on_unit(self, *_):
        new = self.unit.currentData()
        if self._loading or new == self._unit:
            return
        ref = max(1.0, self.ref_length)
        k = ref / 100.0 if new == "px" else 100.0 / ref
        values = [row.value() * k for row, _ in self._length_rows()]
        self._loading = True
        self._apply_unit_ranges(new)
        for (row, _), v in zip(self._length_rows(), values):
            row.set_value(round(v, 1))
        self._loading = False
        self._changed()

    def _sync_visibility(self):
        strict = self.mode.currentData() == "strict"
        self.strict_box.setVisible(strict)
        self.custom_row.setVisible(self.aspect.currentData() == "custom")
        self.texture_strength.setEnabled(self.texture.isChecked())
        self.inset_strength.setEnabled(self.inset.isChecked())
        size = self.size_mode.currentData()
        self.longest_row.setVisible(size == "longest")
        self.exact_row.setVisible(size == "exact")
        hints = {
            "longest": "Applies to the Polaroid; shadow padding is added around it.",
            "exact": ("Strict mode: the Polaroid is exactly this size (overrides the shape)."
                      " Dynamic mode: it fits within this size."),
            "original": "The photo area keeps the source's pixel resolution.",
        }
        self.size_hint.setText(hints.get(size, ""))

    # --- presets -------------------------------------------------------------
    def refresh_presets(self):
        self.preset.blockSignals(True)
        self.preset.clear()
        builtin = True
        for name in self.store.names():
            if builtin and not self.store.is_builtin(name):
                self.preset.insertSeparator(self.preset.count())
                builtin = False
            self.preset.addItem(name, name)
        self.preset.blockSignals(False)
        self._sync_preset_combo()

    def _sync_preset_combo(self):
        name = self.store.match(self.frame())
        idx = self.preset.findData(name) if name else -1
        self.preset.setCurrentIndex(idx)
        self.delete_btn.setEnabled(bool(name) and not self.store.is_builtin(name))

    def _on_preset(self, index: int):
        name = self.preset.itemData(index)
        data = self.store.get(name) if name else None
        if data is None:
            return
        self.set_frame(self.frame().with_appearance(data))
        self.frameChanged.emit(self.frame())

    def _save_preset(self):
        name, ok = QInputDialog.getText(self, "Save Preset", "Preset name:")
        name = name.strip()
        if not ok or not name:
            return
        if self.store.is_builtin(name):
            QMessageBox.warning(self, "Save Preset", f"“{name}” is a built-in preset name.")
            return
        if name in self.store.user_presets() and QMessageBox.question(
                self, "Save Preset", f"Replace the existing preset “{name}”?") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            self.store.save(name, self.frame())
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Save Preset", str(exc))
            return
        self.refresh_presets()

    def _delete_preset(self):
        name = self.preset.currentData()
        if not name or self.store.is_builtin(name):
            return
        if QMessageBox.question(self, "Delete Preset", f"Delete preset “{name}”?") \
                == QMessageBox.StandardButton.Yes:
            self.store.delete(name)
            self.refresh_presets()

    def _browse_output(self):
        folder = QFileDialog.getExistingDirectory(self, "Output folder", self.out_dir.text())
        if folder:
            self.out_dir.setText(folder)
            self._out_changed()
