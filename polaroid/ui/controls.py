"""Small reusable input widgets."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog, QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton, QSlider,
    QVBoxLayout, QWidget,
)


class SliderRow(QWidget):
    """Label + value spinbox on one line, slider underneath. Float valued."""

    valueChanged = Signal(float)

    def __init__(self, label: str, minimum: float, maximum: float, step: float = 0.1,
                 decimals: int = 1, suffix: str = "", parent=None):
        super().__init__(parent)
        self._factor = 1.0 / step
        self._block = False

        self.label = QLabel(label)
        self.spin = QDoubleSpinBox()
        self.spin.setDecimals(decimals)
        self.spin.setSingleStep(step)
        self.spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.spin.setFixedWidth(76)
        self.spin.setKeyboardTracking(False)
        self.slider = QSlider(Qt.Orientation.Horizontal)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.label)
        top.addStretch(1)
        top.addWidget(self.spin)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(2)
        lay.addLayout(top)
        lay.addWidget(self.slider)

        self.set_range(minimum, maximum, suffix)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)

    def set_range(self, minimum: float, maximum: float, suffix: str | None = None):
        self._block = True
        self.spin.setRange(minimum, maximum)
        if suffix is not None:
            self.spin.setSuffix(f" {suffix}" if suffix else "")
        self.slider.setRange(round(minimum * self._factor), round(maximum * self._factor))
        self._block = False

    def value(self) -> float:
        return self.spin.value()

    def set_value(self, value: float):
        """Set without emitting valueChanged."""
        self._block = True
        self.spin.setValue(value)
        self.slider.setValue(round(value * self._factor))
        self._block = False

    def _from_slider(self, v: int):
        if self._block:
            return
        self._block = True
        self.spin.setValue(v / self._factor)
        self._block = False
        self.valueChanged.emit(self.spin.value())

    def _from_spin(self, v: float):
        if self._block:
            return
        self._block = True
        self.slider.setValue(round(v * self._factor))
        self._block = False
        self.valueChanged.emit(v)


class ColorButton(QPushButton):
    colorChanged = Signal(str)

    def __init__(self, color: str = "#F7F5EF", parent=None):
        super().__init__(parent)
        self.setFixedSize(44, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._color = color
        self._apply()
        self.clicked.connect(self._pick)

    def color(self) -> str:
        return self._color

    def set_color(self, color: str):
        self._color = QColor(color).name().upper() if QColor(color).isValid() else self._color
        self._apply()

    def _apply(self):
        self.setStyleSheet(
            f"QPushButton {{ background: {self._color}; border: 1px solid #555;"
            f" border-radius: 5px; }}")
        self.setToolTip(self._color)

    def _pick(self):
        c = QColorDialog.getColor(QColor(self._color), self, "Frame color")
        if c.isValid():
            self.set_color(c.name())
            self.colorChanged.emit(self._color)
