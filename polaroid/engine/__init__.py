"""UI-independent rendering engine.

Example::

    from polaroid.engine import FrameSettings, OutputSettings, render_file
    result = render_file("photo.jpg", FrameSettings(mode="strict"), OutputSettings())
    result.image.save("photo_polaroid.png")
"""

from .export import ExportResult, export_batch, planned_path
from .loader import SUPPORTED_EXTENSIONS, is_supported, load_image, read_info, scan_folder
from .presets import BUILTIN_PRESETS, PresetStore
from .render import RenderResult, render, render_file
from .settings import CropState, FrameSettings, Job, OutputSettings

__all__ = [
    "BUILTIN_PRESETS", "CropState", "ExportResult", "FrameSettings", "Job",
    "OutputSettings", "PresetStore", "RenderResult", "SUPPORTED_EXTENSIONS",
    "export_batch", "is_supported", "load_image", "planned_path", "read_info",
    "render", "render_file", "scan_folder",
]
