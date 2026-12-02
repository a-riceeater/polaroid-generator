"""Center panel: live preview over a transparency checkerboard."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

CAPTION_H = 34
MARGIN = 28


def _checker_tile(size: int = 12) -> QPixmap:
    pm = QPixmap(size * 2, size * 2)
    pm.fill(QColor("#dcdcdc"))
    p = QPainter(pm)
    p.fillRect(0, 0, size, size, QColor("#c4c4c4"))
    p.fillRect(size, size, size, size, QColor("#c4c4c4"))
    p.end()
    return pm


class PreviewWidget(QWidget):
    panned = Signal(float, float)  # drag delta as a fraction of the photo size
    zoomed = Signal(float)  # multiplicative zoom factor
    resetCrop = Signal()
    resized = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 320)
        self.setMouseTracking(True)
        self._tile = _checker_tile()
        self._image: QImage | None = None
        self._photo_rect: tuple[int, int, int, int] | None = None  # in image pixels
        self._caption = ""
        self._message = "Drop photos or folders here\nor use + Files / + Folder"
        self._crop_enabled = False
        self._drag_pos: QPointF | None = None

    # --- state ---------------------------------------------------------------
    def set_result(self, image: QImage, photo_rect, caption: str):
        self._image, self._photo_rect, self._caption = image, photo_rect, caption
        self._message = ""
        self.update()

    def clear(self, message: str = "Drop photos or folders here\nor use + Files / + Folder"):
        self._image, self._photo_rect, self._caption = None, None, ""
        self._message = message
        self.update()

    def set_crop_enabled(self, enabled: bool):
        self._crop_enabled = enabled
        self.unsetCursor()

    def render_target(self) -> int:
        """Longest edge (device pixels) a preview should be rendered at."""
        dpr = self.devicePixelRatioF()
        w = max(64, self.width() - 2 * MARGIN)
        h = max(64, self.height() - 2 * MARGIN - CAPTION_H)
        return int(min(2400, max(w, h) * dpr))

    # --- geometry ------------------------------------------------------------
    def _image_rect(self) -> QRectF:
        if self._image is None:
            return QRectF()
        dpr = self.devicePixelRatioF()
        iw, ih = self._image.width() / dpr, self._image.height() / dpr
        aw = self.width() - 2 * MARGIN
        ah = self.height() - 2 * MARGIN - CAPTION_H
        s = min(1.0, aw / iw, ah / ih) if iw and ih else 1.0
        w, h = iw * s, ih * s
        x = (self.width() - w) / 2
        y = MARGIN + (ah - h) / 2
        return QRectF(x, y, w, h)

    def _photo_widget_rect(self) -> QRectF | None:
        if self._image is None or not self._photo_rect:
            return None
        r = self._image_rect()
        sx = r.width() / self._image.width()
        sy = r.height() / self._image.height()
        px, py, pw, ph = self._photo_rect
        return QRectF(r.x() + px * sx, r.y() + py * sy, pw * sx, ph * sy)

    # --- painting ------------------------------------------------------------
    def paintEvent(self, _event):
        p = QPainter(self)
        p.drawTiledPixmap(self.rect(), self._tile)
        if self._image is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(self._image_rect(), self._image)
            if self._caption:
                p.setPen(QColor("#3a3a3a"))
                cap = QRectF(0, self.height() - CAPTION_H - 8, self.width(), CAPTION_H)
                p.drawText(cap, Qt.AlignmentFlag.AlignCenter, self._caption)
        elif self._message:
            p.setPen(QColor("#555555"))
            f = p.font()
            f.setPointSizeF(f.pointSizeF() * 1.15)
            p.setFont(f)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._message)
        p.end()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()

    # --- crop interaction ----------------------------------------------------
    def _over_photo(self, pos: QPointF) -> bool:
        r = self._photo_widget_rect()
        return bool(self._crop_enabled and r is not None and r.contains(pos))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._over_photo(event.position()):
            self._drag_pos = event.position()
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self._drag_pos is not None:
            r = self._photo_widget_rect()
            if r is not None and r.width() > 0 and r.height() > 0:
                d = pos - self._drag_pos
                self.panned.emit(d.x() / r.width(), d.y() / r.height())
            self._drag_pos = pos
        elif self._over_photo(pos):
            self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        else:
            self.unsetCursor()

    def mouseReleaseEvent(self, _event):
        if self._drag_pos is not None:
            self._drag_pos = None
            self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))

    def mouseDoubleClickEvent(self, event):
        if self._over_photo(event.position()):
            self.resetCrop.emit()

    def wheelEvent(self, event):
        if not self._over_photo(event.position()):
            return
        steps = event.angleDelta().y() / 120.0
        if steps:
            self.zoomed.emit(1.1 ** steps)
