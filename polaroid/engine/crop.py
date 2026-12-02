"""Aspect-preserving crop and high-quality scaling into the photo area."""

from __future__ import annotations

from PIL import Image

from .settings import CropState

MAX_ZOOM = 8.0


def crop_box(src_w: float, src_h: float, aspect: float, crop: CropState | None,
             ) -> tuple[float, float, float, float]:
    """Source rectangle (l, t, r, b) with the given aspect that fills the photo.

    The base crop is the largest centered rectangle of ``aspect``; zoom shrinks
    it and offsets (-1..1) slide it across the remaining slack.
    """
    crop = crop or CropState()
    zoom = min(max(crop.zoom, 1.0), MAX_ZOOM)
    cw = min(src_w, src_h * aspect) / zoom
    ch = cw / aspect
    ox = min(max(crop.offset_x, -1.0), 1.0)
    oy = min(max(crop.offset_y, -1.0), 1.0)
    cx = src_w / 2 + ox * (src_w - cw) / 2
    cy = src_h / 2 + oy * (src_h - ch) / 2
    return (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)


def apply_pan(crop: CropState, src_w: float, src_h: float, aspect: float,
              dx_frac: float, dy_frac: float) -> CropState:
    """Move the crop as if the photo were dragged by a fraction of its size.

    ``dx_frac``/``dy_frac`` are drag distances relative to the photo area's
    width/height; dragging right reveals more of the left of the image.
    """
    l, t, r, b = crop_box(src_w, src_h, aspect, crop)
    cw, ch = r - l, b - t
    slack_x, slack_y = src_w - cw, src_h - ch
    ox, oy = crop.offset_x, crop.offset_y
    if slack_x > 1e-6:
        ox -= dx_frac * cw / (slack_x / 2)
    if slack_y > 1e-6:
        oy -= dy_frac * ch / (slack_y / 2)
    return CropState(crop.zoom, min(max(ox, -1.0), 1.0), min(max(oy, -1.0), 1.0))


def apply_zoom(crop: CropState, factor: float) -> CropState:
    zoom = min(max(crop.zoom * factor, 1.0), MAX_ZOOM)
    return CropState(zoom, crop.offset_x, crop.offset_y)


def fit_photo(img: Image.Image, size: tuple[int, int], box: tuple[float, float, float, float],
              ) -> Image.Image:
    """Resample ``box`` of ``img`` to exactly ``size`` with Lanczos filtering."""
    l, t, r, b = box
    l, t = max(0.0, l), max(0.0, t)
    r, b = min(float(img.width), r), min(float(img.height), b)
    if (round(l), round(t), round(r), round(b)) == (0, 0, img.width, img.height) \
            and size == img.size:
        return img.copy()
    return img.resize(size, Image.Resampling.LANCZOS, box=(l, t, r, b), reducing_gap=3.0)


def scaled_box(box: tuple[float, float, float, float], from_size: tuple[int, int],
               to_size: tuple[int, int]) -> tuple[float, float, float, float]:
    """Map a box from one image resolution (e.g. original) to another (preview)."""
    sx = to_size[0] / from_size[0]
    sy = to_size[1] / from_size[1]
    l, t, r, b = box
    return (l * sx, t * sy, r * sx, b * sy)
