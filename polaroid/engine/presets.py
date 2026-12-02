"""Built-in and user appearance presets, plus last-session persistence (JSON)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

from .settings import APPEARANCE_KEYS, FrameSettings

_BASE = dict(
    border_unit="pct", border_top=6.0, border_side=6.0, border_bottom=24.0,
    frame_color="#F7F5EF", corner_radius=0.6,
    shadow_opacity=25.0, shadow_blur=2.5, shadow_offset_x=0.0, shadow_offset_y=1.0,
    texture=False, texture_strength=35.0, inset_shadow=False, inset_shadow_strength=35.0,
)

BUILTIN_PRESETS: dict[str, dict] = {
    "Classic Polaroid": dict(_BASE),
    "Minimal White": dict(_BASE, border_top=4.0, border_side=4.0, border_bottom=12.0,
                          frame_color="#FFFFFF", corner_radius=0.0, shadow_opacity=15.0),
    "Thin Editorial": dict(_BASE, border_top=2.5, border_side=2.5, border_bottom=9.0,
                           frame_color="#FBFBF9", corner_radius=0.0, shadow_opacity=12.0,
                           shadow_blur=1.8, shadow_offset_y=0.6),
    "Vintage Off-White": dict(_BASE, frame_color="#EEE7D7", corner_radius=1.0,
                              shadow_opacity=30.0, texture=True, texture_strength=40.0,
                              inset_shadow=True, inset_shadow_strength=30.0),
    "Black Frame": dict(_BASE, frame_color="#1B1B1B", shadow_opacity=35.0),
    "Borderless Bottom": dict(_BASE, border_bottom=6.0),
}
DEFAULT_PRESET = "Classic Polaroid"


def config_dir() -> Path:
    override = os.environ.get("POLAROID_CONFIG_DIR")
    if override:
        path = Path(override)
    elif sys.platform == "win32":
        path = Path(os.environ.get("APPDATA", Path.home())) / "PolaroidGenerator"
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / "PolaroidGenerator"
    else:
        path = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) \
            / "polaroid-generator"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _read_json(path: Path) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, data: dict) -> None:
    """Atomic write so a crash never leaves a half-written settings file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


class PresetStore:
    def __init__(self, directory: Path | None = None):
        self.directory = directory or config_dir()
        self.path = self.directory / "presets.json"

    def user_presets(self) -> dict[str, dict]:
        data = _read_json(self.path)
        return {k: v for k, v in data.items() if isinstance(v, dict)}

    def names(self) -> list[str]:
        return list(BUILTIN_PRESETS) + sorted(self.user_presets(), key=str.lower)

    def is_builtin(self, name: str) -> bool:
        return name in BUILTIN_PRESETS

    def get(self, name: str) -> dict | None:
        if name in BUILTIN_PRESETS:
            return dict(BUILTIN_PRESETS[name])
        return self.user_presets().get(name)

    def save(self, name: str, settings: FrameSettings) -> None:
        name = name.strip()
        if not name:
            raise ValueError("Preset name is empty.")
        if name in BUILTIN_PRESETS:
            raise ValueError(f"'{name}' is a built-in preset.")
        data = self.user_presets()
        data[name] = settings.appearance()
        _write_json(self.path, data)

    def delete(self, name: str) -> bool:
        data = self.user_presets()
        if name not in data:
            return False
        del data[name]
        _write_json(self.path, data)
        return True

    def match(self, settings: FrameSettings) -> str | None:
        """Name of the preset whose appearance equals ``settings``, if any."""
        current = settings.appearance()
        for name in self.names():
            preset = FrameSettings().with_appearance(self.get(name) or {}).appearance()
            if all(_same(current[k], preset[k]) for k in APPEARANCE_KEYS):
                return name
        return None


def _same(a, b) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        return abs(float(a) - float(b)) < 1e-6
    if isinstance(a, str) and isinstance(b, str):
        return a.lower() == b.lower()
    return a == b


def load_session() -> dict:
    return _read_json(config_dir() / "session.json")


def save_session(data: dict) -> None:
    try:
        _write_json(config_dir() / "session.json", data)
    except OSError:
        pass
