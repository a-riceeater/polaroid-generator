"""Plain data classes describing how a Polaroid is generated.

All proportional lengths ("pct" unit) are a percentage of the photo area's
shorter side, so borders stay visually consistent across portrait, landscape
and square images. Pixel lengths ("px" unit) are measured at final output
resolution.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, replace

MODE_STRICT = "strict"
MODE_DYNAMIC = "dynamic"

UNIT_PCT = "pct"
UNIT_PX = "px"

TARGET_FRAME = "frame"
TARGET_PHOTO = "photo"

SIZE_LONGEST = "longest"
SIZE_EXACT = "exact"
SIZE_ORIGINAL = "original"

# name -> (width, height) ratio. "classic" is resolved specially (see aspect_ratio).
ASPECT_PRESETS = {
    "classic": "Classic Polaroid",
    "square": "Square (1:1)",
    "portrait_3_4": "Portrait (3:4)",
    "portrait_2_3": "Portrait (2:3)",
    "landscape_4_3": "Landscape (4:3)",
    "landscape_3_2": "Landscape (3:2)",
    "custom": "Custom",
}
_RATIOS = {
    "square": (1, 1),
    "portrait_3_4": (3, 4),
    "portrait_2_3": (2, 3),
    "landscape_4_3": (4, 3),
    "landscape_3_2": (3, 2),
}

# Fields that make up an "appearance" preset (shape/mode are left alone).
APPEARANCE_KEYS = (
    "border_unit", "border_top", "border_side", "border_bottom",
    "frame_color", "corner_radius",
    "shadow_opacity", "shadow_blur", "shadow_offset_x", "shadow_offset_y",
    "texture", "texture_strength", "inset_shadow", "inset_shadow_strength",
)


def _from_dict(cls, data: dict | None):
    """Build a dataclass from a dict, ignoring unknown keys and bad types."""
    obj = cls()
    if not data:
        return obj
    valid = {f.name: f for f in fields(cls)}
    kwargs = {}
    for key, value in data.items():
        if key not in valid:
            continue
        default = getattr(obj, key)
        try:
            if isinstance(default, bool):
                value = bool(value)
            elif isinstance(default, int):
                value = int(value)
            elif isinstance(default, float):
                value = float(value)
            elif isinstance(default, str):
                value = str(value)
        except (TypeError, ValueError):
            continue
        kwargs[key] = value
    return replace(obj, **kwargs)


@dataclass
class FrameSettings:
    mode: str = MODE_DYNAMIC
    aspect_preset: str = "classic"
    custom_ratio_w: float = 4.0
    custom_ratio_h: float = 5.0
    aspect_target: str = TARGET_PHOTO

    border_unit: str = UNIT_PCT
    border_top: float = 6.0
    border_side: float = 6.0
    border_bottom: float = 24.0
    frame_color: str = "#F7F5EF"
    corner_radius: float = 0.6

    shadow_opacity: float = 25.0  # percent
    shadow_blur: float = 2.5
    shadow_offset_x: float = 0.0
    shadow_offset_y: float = 1.0

    texture: bool = False
    texture_strength: float = 35.0  # percent
    inset_shadow: bool = False
    inset_shadow_strength: float = 35.0  # percent

    def aspect_ratio(self) -> float:
        """Width / height of whatever `aspect_target` refers to."""
        if self.aspect_preset == "classic":
            # Polaroid 600: 88 x 107 mm card, 79 x 79 mm image.
            return 88 / 107 if self.aspect_target == TARGET_FRAME else 1.0
        if self.aspect_preset == "custom":
            w = max(self.custom_ratio_w, 0.01)
            h = max(self.custom_ratio_h, 0.01)
            return w / h
        w, h = _RATIOS.get(self.aspect_preset, (1, 1))
        return w / h

    def appearance(self) -> dict:
        d = asdict(self)
        return {k: d[k] for k in APPEARANCE_KEYS}

    def with_appearance(self, data: dict) -> "FrameSettings":
        merged = asdict(self)
        merged.update({k: v for k, v in data.items() if k in APPEARANCE_KEYS})
        return FrameSettings.from_dict(merged)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "FrameSettings":
        return _from_dict(cls, data)


@dataclass
class CropState:
    """Manual crop for strict mode. zoom >= 1; offsets in [-1, 1] (0 = centered)."""
    zoom: float = 1.0
    offset_x: float = 0.0
    offset_y: float = 0.0

    def is_default(self) -> bool:
        return self.zoom == 1.0 and self.offset_x == 0.0 and self.offset_y == 0.0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "CropState":
        return _from_dict(cls, data)


@dataclass
class OutputSettings:
    size_mode: str = SIZE_LONGEST
    longest_edge: int = 2048
    exact_width: int = 2048
    exact_height: int = 2490
    suffix: str = "_polaroid"
    output_dir: str = ""
    preserve_structure: bool = False
    recursive: bool = True
    workers: int = 0  # 0 = automatic

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "OutputSettings":
        return _from_dict(cls, data)


@dataclass
class Job:
    """One image to export."""
    source: str
    frame: FrameSettings = field(default_factory=FrameSettings)
    crop: CropState = field(default_factory=CropState)
    root: str | None = None  # folder the source was imported from, if any
