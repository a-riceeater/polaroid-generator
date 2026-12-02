# Batch Polaroid Generator

A lightweight desktop app that turns single photos or whole folders into clean,
Polaroid-style framed images, exported as transparent PNGs.

![Polaroid Generator screenshot](docs/screenshot.png)

- **Dynamic mode**: the frame adapts to each photo's aspect ratio. Nothing is cropped,
  borders stay proportionally consistent, and the bottom border stays thick.
- **Strict mode**: every Polaroid has the same shape (Classic, Square, 3:4, 2:3, 4:3,
  3:2 or a custom ratio), applied to the whole Polaroid or only to the photo area. Photos are
  center-cropped without distortion. Drag the preview to reposition and scroll to zoom.
- JPEG, PNG, WebP, TIFF and HEIC input, with EXIF orientation applied. Source files are never modified.
- Transparent PNG output: an opaque Polaroid with anti-aliased rounded corners and a soft
  shadow, padded only as much as the shadow needs.

## Setup

Requires Python 3.10 or newer.

**Windows:** double-click `run.bat`. The first launch creates `.venv` and installs the dependencies.

**macOS / Linux:** `./run.sh`

**Manual setup:**

```sh
python -m venv .venv
.venv\Scripts\activate          # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
python run.py                   # optionally: python run.py photo.jpg some/folder
```

## Using the app

| Area | What it does |
| --- | --- |
| Top bar | **+ Files**, **+ Folder**, **Remove Selected**, **Clear All**, **Export Selected**, **Export All** |
| Left panel | Imported images. Multi-select with Ctrl/Shift. Press Delete to remove. Files and folders can also be dropped anywhere on the window. |
| Center | Live preview over a transparency checkerboard, showing the final pixel size |
| Right panel | Preset, mode, shape, crop, borders, frame, shadow and output settings |

- Settings are global by default. Check **Custom settings for this image** to give the selected
  image its own frame settings. Crop position and zoom are always per image.
- **Units**: *Percent* measures borders, corner radius and shadow relative to the photo's shorter
  side, so they look the same on every image. *Pixels* are absolute, at output resolution.
- **Output size**: longest edge (2048 px by default), exact frame size, or the original photo
  resolution. The size applies to the Polaroid itself. Shadow padding is added around it.
- Files are named `<name>_polaroid.png` (the suffix is configurable). Existing files are never
  overwritten: a `_2`, `_3`, … suffix is added instead. Without an output folder, exports go
  next to each source. **Preserve source folder structure** recreates sub-folders of added folders.
- Built-in presets: Classic Polaroid, Minimal White, Thin Editorial, Vintage Off-White, Black Frame
  and Borderless Bottom. **Save Preset…** stores the current appearance as JSON. The last used
  settings are restored on the next launch.

Presets and session data are stored in `%APPDATA%\PolaroidGenerator` (Windows),
`~/Library/Application Support/PolaroidGenerator` (macOS) or `~/.config/polaroid-generator`
(Linux). Set `POLAROID_CONFIG_DIR` to use another location.

## Command line

The same engine is available without the UI:

```sh
python -m polaroid.cli photos/ -o out/ --mode strict --aspect portrait_3_4 --preset "Black Frame"
python -m polaroid.cli img.heic --size 1200 1500 --suffix _framed
python -m polaroid.cli --help
```

Or from Python:

```python
from polaroid.engine import FrameSettings, OutputSettings, render_file

result = render_file("photo.jpg", FrameSettings(mode="strict"), OutputSettings(longest_edge=3000))
result.image.save("photo_polaroid.png")
```

## Project layout

```
polaroid/
  engine/           UI-independent rendering engine
    loader.py       discovery, decoding, EXIF orientation, HEIC, sRGB conversion
    settings.py     FrameSettings / CropState / OutputSettings data classes
    geometry.py     frame and photo layout for both modes and all size options
    crop.py         aspect-preserving crop, pan/zoom, Lanczos resampling
    effects.py      rounded mask, drop shadow, paper texture, inset shadow
    render.py       composition of the final RGBA image
    export.py       parallel batch export with safe unique filenames
    presets.py      built-in/user presets and last-session persistence
  ui/               PySide6 desktop interface (background workers keep it responsive)
  cli.py            command-line batch export
tests/              engine tests: python -m unittest discover tests
```

Previews render from a reduced-resolution copy (max 1600 px) of the selected image only.
Exports load each full-resolution image on a small worker pool, so only a few are in memory at once.
