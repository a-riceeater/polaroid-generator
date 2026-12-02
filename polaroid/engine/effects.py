"""Masks, shadows and texture. Everything here works on Pillow images."""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

_SUPERSAMPLE = 4


def rounded_mask(size: tuple[int, int], radius: float) -> Image.Image:
    """Opaque rectangle mask with anti-aliased rounded corners.

    Only the corners are supersampled, so this stays cheap at high resolution.
    """
    w, h = size
    mask = Image.new("L", size, 255)
    r = int(math.ceil(radius))
    if r <= 0:
        return mask
    r = min(r, w // 2, h // 2)
    ss = _SUPERSAMPLE
    big = Image.new("L", (r * ss * 2, r * ss * 2), 0)
    ImageDraw.Draw(big).ellipse((0, 0, r * ss * 2 - 1, r * ss * 2 - 1), fill=255)
    circle = big.resize((r * 2, r * 2), Image.Resampling.LANCZOS)
    mask.paste(circle.crop((0, 0, r, r)), (0, 0))
    mask.paste(circle.crop((r, 0, 2 * r, r)), (w - r, 0))
    mask.paste(circle.crop((0, r, r, 2 * r)), (0, h - r))
    mask.paste(circle.crop((r, r, 2 * r, 2 * r)), (w - r, h - r))
    return mask


def blur(img: Image.Image, radius: float) -> Image.Image:
    """Gaussian blur; large radii are blurred at reduced resolution for speed."""
    if radius <= 0.25:
        return img
    factor = max(1, int(radius // 6))
    if factor == 1:
        return img.filter(ImageFilter.GaussianBlur(radius))
    small = img.resize((max(1, img.width // factor), max(1, img.height // factor)),
                       Image.Resampling.BILINEAR, reducing_gap=None)
    small = small.filter(ImageFilter.GaussianBlur(radius / factor))
    return small.resize(img.size, Image.Resampling.BICUBIC)


def drop_shadow(canvas_size: tuple[int, int], frame_xy: tuple[int, int],
                frame_mask: Image.Image, blur_radius: float, dx: float, dy: float,
                opacity: float) -> Image.Image | None:
    """RGBA black shadow layer for a frame mask placed at ``frame_xy``."""
    if opacity <= 0:
        return None
    alpha = Image.new("L", canvas_size, 0)
    ix, iy = math.floor(dx), math.floor(dy)
    alpha.paste(frame_mask, (frame_xy[0] + ix, frame_xy[1] + iy))
    fx, fy = dx - ix, dy - iy
    if fx or fy:  # sub-pixel offset matters for small previews
        alpha = alpha.transform(canvas_size, Image.Transform.AFFINE,
                                (1, 0, -fx, 0, 1, -fy), Image.Resampling.BILINEAR)
    alpha = blur(alpha, blur_radius)
    alpha = alpha.point(lambda v: int(v * opacity + 0.5))
    shadow = Image.new("RGBA", canvas_size, (0, 0, 0, 0))
    shadow.putalpha(alpha)
    return shadow


def paper_texture(base: Image.Image, strength: float, seed: int = 7) -> Image.Image:
    """Add subtle grain and soft mottling to an RGB image. strength is 0..1."""
    if strength <= 0:
        return base
    w, h = base.size
    rng = np.random.default_rng(seed)
    grain = rng.normal(0.0, 1.0, (h, w)).astype(np.float32)
    lw, lh = max(2, w // 48), max(2, h // 48)
    low = rng.normal(0.0, 1.0, (lh, lw)).astype(np.float32)
    low_img = Image.fromarray(((low * 40) + 128).clip(0, 255).astype(np.uint8), "L")
    low = (np.asarray(low_img.resize((w, h), Image.Resampling.BICUBIC), np.float32)
           - 128.0) / 40.0
    noise = grain * 2.2 + low * 3.0
    arr = np.asarray(base, np.float32)
    arr += (noise * strength)[..., None]
    return Image.fromarray(arr.clip(0, 255).astype(np.uint8), "RGB")


def inset_shadow(photo: Image.Image, strength: float) -> Image.Image:
    """Darken the photo's edges slightly, as if recessed under the frame."""
    if strength <= 0:
        return photo
    w, h = photo.size
    ref = min(w, h)
    scale = max(1, ref // 400)  # build the gradient at reduced resolution
    sw, sh = max(4, w // scale), max(4, h // scale)
    r = max(1.0, min(sw, sh) * 0.018)
    inner = Image.new("L", (sw, sh), 0)
    off = int(round(r * 0.35))
    ImageDraw.Draw(inner).rectangle(
        (int(r), int(r) + off, sw - 1 - int(r), sh - 1 - int(r) + off), fill=255)
    inner = inner.filter(ImageFilter.GaussianBlur(r))
    if (sw, sh) != (w, h):
        inner = inner.resize((w, h), Image.Resampling.BICUBIC)
    shade = ImageChops.invert(inner).point(lambda v: int(v * 0.55 * strength + 0.5))
    rgb = photo.convert("RGB")
    dark = Image.new("RGB", (w, h), (0, 0, 0))
    out = Image.composite(dark, rgb, shade)
    if photo.mode == "RGBA":
        out.putalpha(photo.getchannel("A"))
    return out
