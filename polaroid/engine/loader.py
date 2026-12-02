"""Image discovery, loading and EXIF orientation handling.

Source files are only ever opened for reading.
"""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

try:  # HEIC/HEIF support is optional.
    from pillow_heif import register_heif_opener

    register_heif_opener()
    HEIF_AVAILABLE = True
except Exception:  # pragma: no cover - depends on environment
    HEIF_AVAILABLE = False

try:
    from PIL import ImageCms

    _SRGB = ImageCms.createProfile("sRGB")
except Exception:  # pragma: no cover
    ImageCms = None
    _SRGB = None

Image.MAX_IMAGE_PIXELS = 400_000_000  # allow large scans, still guard bombs

SUPPORTED_EXTENSIONS = {
    ".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".webp", ".tif", ".tiff",
}
if HEIF_AVAILABLE:
    SUPPORTED_EXTENSIONS |= {".heic", ".heif", ".hif"}

_SWAPPING_ORIENTATIONS = {5, 6, 7, 8}


def is_supported(path: str | os.PathLike) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS


def scan_folder(folder: str | os.PathLike, recursive: bool = True) -> list[str]:
    """Return supported image files in a folder, sorted naturally by path."""
    folder = Path(folder)
    pattern = folder.rglob("*") if recursive else folder.glob("*")
    files = [str(p) for p in pattern if p.is_file() and is_supported(p)]
    files.sort(key=lambda s: s.lower())
    return files


@dataclass(frozen=True)
class ImageInfo:
    width: int  # oriented (as displayed) dimensions
    height: int
    format: str


def read_info(path: str) -> ImageInfo:
    """Read oriented dimensions without decoding pixel data where possible."""
    with Image.open(path) as im:
        w, h = im.size
        orientation = _orientation(im)
        fmt = im.format or Path(path).suffix.lstrip(".").upper()
    if orientation in _SWAPPING_ORIENTATIONS:
        w, h = h, w
    return ImageInfo(w, h, fmt)


def _orientation(im: Image.Image) -> int:
    try:
        return int(im.getexif().get(0x0112, 1) or 1)
    except Exception:
        return 1


def load_image(path: str, max_size: int | None = None) -> Image.Image:
    """Load an image upright, in RGB or RGBA, converted to sRGB.

    With ``max_size`` the image is reduced (cheaply where the codec allows,
    e.g. JPEG DCT scaling) so its longest edge is at most ``max_size``.
    """
    with Image.open(path) as im:
        if getattr(im, "n_frames", 1) > 1:
            im.seek(0)
        if max_size and im.format == "JPEG":
            im.draft("RGB", (max_size, max_size))
        im.load()
        icc = im.info.get("icc_profile")
        img = ImageOps.exif_transpose(im)
        if img is im:
            img = im.copy()
    img = _normalize_mode(img)
    if icc:
        img = _to_srgb(img, icc)
    if max_size and max(img.size) > max_size:
        img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS, reducing_gap=2.0)
    return img


def _normalize_mode(img: Image.Image) -> Image.Image:
    if img.mode in ("RGB", "RGBA"):
        return img
    if img.mode in ("I;16", "I;16B", "I;16L", "I;16N", "I"):
        # 16/32-bit greyscale: scale down to 8 bit.
        import numpy as np

        arr = np.asarray(img, dtype=np.float32)
        peak = 65535.0 if arr.max() > 255 else 255.0
        arr = np.clip(arr / peak * 255.0 + 0.5, 0, 255).astype(np.uint8)
        return Image.fromarray(arr, "L").convert("RGB")
    if img.mode == "F":
        return img.convert("L").convert("RGB")
    has_alpha = img.mode in ("LA", "PA", "La") or (
        img.mode == "P" and "transparency" in img.info
    )
    return img.convert("RGBA" if has_alpha else "RGB")


def _to_srgb(img: Image.Image, icc: bytes) -> Image.Image:
    if ImageCms is None:
        return img
    try:
        src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        mode = img.mode
        return ImageCms.profileToProfile(img, src, _SRGB, outputMode=mode)
    except Exception:
        return img


def make_thumbnail(path: str, size: int = 160) -> Image.Image:
    return load_image(path, max_size=size)
