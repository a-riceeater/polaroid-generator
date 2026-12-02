"""Compose a finished Polaroid: shadow, frame, texture and photo."""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageColor

from . import effects
from .crop import crop_box, fit_photo, scaled_box
from .geometry import Layout, Spec, compute_spec
from .loader import load_image
from .settings import MODE_DYNAMIC, CropState, FrameSettings, OutputSettings


@dataclass
class RenderResult:
    image: Image.Image  # RGBA
    layout: Layout
    spec: Spec
    crop_box: tuple[float, float, float, float]  # in original source pixels

    @property
    def output_size(self) -> tuple[int, int]:
        """Canvas size of the full-resolution export (frame + shadow padding)."""
        full = self.spec.layout(1.0)
        return full.canvas_w, full.canvas_h

    @property
    def frame_size(self) -> tuple[int, int]:
        return self.spec.layout(1.0).frame_size


def parse_color(value: str, fallback=(247, 245, 239)) -> tuple[int, int, int]:
    try:
        return ImageColor.getrgb(value)[:3]
    except (ValueError, AttributeError):
        return fallback


def render(img: Image.Image, src_size: tuple[int, int], fs: FrameSettings,
           out: OutputSettings, crop: CropState | None = None,
           max_size: int | None = None) -> RenderResult:
    """Render ``img`` as a Polaroid.

    ``src_size`` is the oriented size of the *original* file. ``img`` may be a
    reduced copy of it (for previews); geometry is always computed from the
    original so previews match exports exactly. With ``max_size`` the result
    is scaled down so its longest canvas edge is at most ``max_size``.
    """
    src_w, src_h = src_size
    spec = compute_spec(src_w, src_h, fs, out)
    scale = 1.0
    if max_size:
        full = spec.layout(1.0)
        scale = min(1.0, max_size / max(full.canvas_w, full.canvas_h))
    layout = spec.layout(scale)

    if fs.mode == MODE_DYNAMIC:
        box = (0.0, 0.0, float(src_w), float(src_h))
    else:
        box = crop_box(src_w, src_h, spec.photo_aspect, crop)

    image = compose(img, layout, fs, scaled_box(box, (src_w, src_h), img.size))
    return RenderResult(image, layout, spec, box)


def compose(img: Image.Image, layout: Layout, fs: FrameSettings,
            box: tuple[float, float, float, float]) -> Image.Image:
    color = parse_color(fs.frame_color)
    fx, fy, fw, fh = layout.frame
    px, py, pw, ph = layout.photo

    photo = fit_photo(img, (pw, ph), box)
    if photo.mode == "RGBA":  # transparent sources sit on the frame color
        bg = Image.new("RGBA", photo.size, color + (255,))
        photo = Image.alpha_composite(bg, photo).convert("RGB")
    elif photo.mode != "RGB":
        photo = photo.convert("RGB")
    if fs.inset_shadow:
        photo = effects.inset_shadow(photo, fs.inset_shadow_strength / 100.0)

    frame = Image.new("RGB", (fw, fh), color)
    if fs.texture:
        frame = effects.paper_texture(frame, fs.texture_strength / 100.0)
    frame.paste(photo, (px - fx, py - fy))

    mask = effects.rounded_mask((fw, fh), layout.radius)
    frame = frame.convert("RGBA")
    frame.putalpha(mask)

    canvas = Image.new("RGBA", (layout.canvas_w, layout.canvas_h), (0, 0, 0, 0))
    shadow = effects.drop_shadow(
        canvas.size, (fx, fy), mask, layout.shadow_blur,
        layout.shadow_dx, layout.shadow_dy, layout.shadow_opacity)
    if shadow is not None:
        canvas = shadow
    canvas.alpha_composite(frame, (fx, fy))
    return canvas


def render_file(path: str, fs: FrameSettings, out: OutputSettings,
                crop: CropState | None = None) -> RenderResult:
    """Full-resolution render straight from a file on disk."""
    img = load_image(path)
    try:
        return render(img, img.size, fs, out, crop)
    finally:
        img.close()
