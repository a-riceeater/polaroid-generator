"""Frame geometry: where the frame, photo and shadow go, in output pixels."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .settings import (
    MODE_DYNAMIC, SIZE_EXACT, SIZE_ORIGINAL, TARGET_FRAME, UNIT_PCT,
    FrameSettings, OutputSettings,
)


@dataclass(frozen=True)
class Spec:
    """Unrounded geometry at final output scale (all values in pixels)."""
    frame_w: float
    frame_h: float
    photo_w: float
    photo_h: float
    top: float
    radius: float
    shadow_blur: float
    shadow_dx: float
    shadow_dy: float
    shadow_opacity: float  # 0..1

    @property
    def photo_aspect(self) -> float:
        return self.photo_w / self.photo_h

    def layout(self, scale: float = 1.0) -> "Layout":
        return Layout.from_spec(self, scale)


@dataclass(frozen=True)
class Layout:
    """Integer pixel layout of a rendered Polaroid at some scale."""
    canvas_w: int
    canvas_h: int
    frame: tuple[int, int, int, int]  # x, y, w, h
    photo: tuple[int, int, int, int]
    radius: float
    shadow_blur: float
    shadow_dx: float
    shadow_dy: float
    shadow_opacity: float
    scale: float

    @classmethod
    def from_spec(cls, spec: Spec, scale: float) -> "Layout":
        fw = max(2, round(spec.frame_w * scale))
        fh = max(2, round(spec.frame_h * scale))
        pw = min(fw, max(1, round(spec.photo_w * scale)))
        ph = min(fh, max(1, round(spec.photo_h * scale)))
        side = (fw - pw) // 2
        top = min(fh - ph, max(0, round(spec.top * scale)))

        blur = spec.shadow_blur * scale
        dx, dy = spec.shadow_dx * scale, spec.shadow_dy * scale
        if spec.shadow_opacity > 0:
            ext = 3.0 * blur
            pl = max(0, math.ceil(ext - dx))
            pr = max(0, math.ceil(ext + dx))
            pt = max(0, math.ceil(ext - dy))
            pb = max(0, math.ceil(ext + dy))
        else:
            pl = pr = pt = pb = 0

        radius = min(spec.radius * scale, min(fw, fh) / 2)
        return cls(
            canvas_w=fw + pl + pr,
            canvas_h=fh + pt + pb,
            frame=(pl, pt, fw, fh),
            photo=(pl + side, pt + top, pw, ph),
            radius=max(0.0, radius),
            shadow_blur=blur,
            shadow_dx=dx,
            shadow_dy=dy,
            shadow_opacity=spec.shadow_opacity,
            scale=scale,
        )

    @property
    def frame_size(self) -> tuple[int, int]:
        return self.frame[2], self.frame[3]


def _border_fracs(fs: FrameSettings) -> tuple[float, float, float]:
    return (max(0.0, fs.border_top), max(0.0, fs.border_side), max(0.0, fs.border_bottom))


def _from_photo(fs: FrameSettings, pw: float, ph: float) -> Spec:
    m = min(pw, ph)
    t, s, b = _border_fracs(fs)
    k = m / 100.0 if fs.border_unit == UNIT_PCT else 1.0
    t, s, b = t * k, s * k, b * k
    return Spec(
        frame_w=pw + 2 * s,
        frame_h=ph + t + b,
        photo_w=pw,
        photo_h=ph,
        top=t,
        radius=max(0.0, fs.corner_radius) * k,
        shadow_blur=max(0.0, fs.shadow_blur) * k,
        shadow_dx=fs.shadow_offset_x * k,
        shadow_dy=fs.shadow_offset_y * k,
        shadow_opacity=min(max(fs.shadow_opacity, 0.0), 100.0) / 100.0,
    )


def _solve_photo_aspect(fs: FrameSettings, r: float, box_w: float, box_h: float) -> Spec:
    """Largest frame fitting in box_w x box_h whose photo area has aspect r."""
    t, s, b = _border_fracs(fs)
    # photo size as a multiple of its short side m
    uw, uh = (r, 1.0) if r >= 1 else (1.0, 1.0 / r)
    if fs.border_unit == UNIT_PCT:
        aw, cw = uw + 2 * s / 100, 0.0
        ah, ch = uh + (t + b) / 100, 0.0
    else:
        aw, cw = uw, 2 * s
        ah, ch = uh, t + b
    m = max(1.0, min((box_w - cw) / aw, (box_h - ch) / ah))
    return _from_photo(fs, m * uw, m * uh)


def _solve_frame_size(fs: FrameSettings, fw: float, fh: float) -> Spec:
    """Photo area for a frame of exactly fw x fh."""
    t, s, b = _border_fracs(fs)
    if fs.border_unit == UNIT_PCT:
        s, tb = s / 100, (t + b) / 100
        pw = fw / (1 + 2 * s)
        ph = fh - tb * pw
        if ph < pw:  # height is the short side
            ph = fh / (1 + tb)
            pw = fw - 2 * s * ph
    else:
        pw, ph = fw - 2 * s, fh - t - b
    pw, ph = max(1.0, pw), max(1.0, ph)
    spec = _from_photo(fs, pw, ph)
    # Force exact frame size (absorbs clamping when borders are oversized).
    return Spec(fw, fh, min(pw, fw), min(ph, fh), min(spec.top, fh - min(ph, fh)),
                spec.radius, spec.shadow_blur, spec.shadow_dx, spec.shadow_dy,
                spec.shadow_opacity)


def _box_for_aspect(a: float, longest: float) -> tuple[float, float]:
    return (longest, longest / a) if a >= 1 else (longest * a, longest)


def _max_crop(src_w: float, src_h: float, aspect: float) -> tuple[float, float]:
    cw = min(src_w, src_h * aspect)
    return cw, cw / aspect


def compute_spec(src_w: int, src_h: int, fs: FrameSettings, out: OutputSettings) -> Spec:
    """Geometry at final output resolution for a source of src_w x src_h."""
    src_w, src_h = max(1, src_w), max(1, src_h)
    longest = float(max(16, out.longest_edge))
    ex_w, ex_h = float(max(16, out.exact_width)), float(max(16, out.exact_height))

    if fs.mode == MODE_DYNAMIC:
        r = src_w / src_h
        if out.size_mode == SIZE_EXACT:
            return _solve_photo_aspect(fs, r, ex_w, ex_h)
        if out.size_mode == SIZE_ORIGINAL:
            return _from_photo(fs, float(src_w), float(src_h))
        return _solve_photo_aspect(fs, r, longest, longest)

    # Strict mode.
    if out.size_mode == SIZE_EXACT:
        return _solve_frame_size(fs, ex_w, ex_h)

    a = fs.aspect_ratio()
    if fs.aspect_target == TARGET_FRAME:
        if out.size_mode == SIZE_ORIGINAL:
            # Iterate: scale the frame until the photo area matches the
            # largest crop the source can supply at that photo aspect.
            size = float(max(src_w, src_h))
            spec = _solve_frame_size(fs, *_box_for_aspect(a, size))
            for _ in range(4):
                cw, _ch = _max_crop(src_w, src_h, spec.photo_aspect)
                size *= cw / spec.photo_w
                spec = _solve_frame_size(fs, *_box_for_aspect(a, size))
            return spec
        return _solve_frame_size(fs, *_box_for_aspect(a, longest))

    if out.size_mode == SIZE_ORIGINAL:
        cw, ch = _max_crop(src_w, src_h, a)
        return _from_photo(fs, cw, ch)
    return _solve_photo_aspect(fs, a, longest, longest)
