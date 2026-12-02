"""Command-line batch export, sharing the engine with the desktop app.

    python -m polaroid.cli photos/ -o out/ --preset "Black Frame" --mode strict
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .engine import (
    BUILTIN_PRESETS, FrameSettings, Job, OutputSettings, PresetStore,
    export_batch, is_supported, scan_folder,
)
from .engine.settings import ASPECT_PRESETS


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="polaroid", description=__doc__.splitlines()[0])
    p.add_argument("inputs", nargs="+", help="image files and/or folders")
    p.add_argument("-o", "--output", default="", help="output folder (default: next to source)")
    p.add_argument("--preset", default="Classic Polaroid",
                   help=f"appearance preset ({', '.join(BUILTIN_PRESETS)} or a saved one)")
    p.add_argument("--settings", help="JSON file with FrameSettings fields (overrides preset)")
    p.add_argument("--mode", choices=["dynamic", "strict"], default="dynamic")
    p.add_argument("--aspect", choices=list(ASPECT_PRESETS), default="classic")
    p.add_argument("--custom-ratio", type=float, nargs=2, metavar=("W", "H"))
    p.add_argument("--aspect-target", choices=["photo", "frame"], default="photo")
    size = p.add_mutually_exclusive_group()
    size.add_argument("--longest-edge", type=int, default=2048)
    size.add_argument("--size", type=int, nargs=2, metavar=("W", "H"), help="exact frame size")
    size.add_argument("--original", action="store_true", help="keep original photo resolution")
    p.add_argument("--suffix", default="_polaroid")
    p.add_argument("--no-recursive", action="store_true", help="do not scan subfolders")
    p.add_argument("--preserve-structure", action="store_true")
    p.add_argument("--workers", type=int, default=0)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    preset = PresetStore().get(args.preset)
    if preset is None:
        print(f"Unknown preset: {args.preset}", file=sys.stderr)
        return 2
    frame = FrameSettings(mode=args.mode, aspect_preset=args.aspect,
                          aspect_target=args.aspect_target).with_appearance(preset)
    if args.custom_ratio:
        frame.aspect_preset = "custom"
        frame.custom_ratio_w, frame.custom_ratio_h = args.custom_ratio
    if args.settings:
        with open(args.settings, encoding="utf-8") as f:
            frame = FrameSettings.from_dict({**frame.to_dict(), **json.load(f)})

    out = OutputSettings(longest_edge=args.longest_edge, suffix=args.suffix,
                         output_dir=args.output, preserve_structure=args.preserve_structure,
                         recursive=not args.no_recursive, workers=args.workers)
    if args.size:
        out.size_mode, (out.exact_width, out.exact_height) = "exact", args.size
    elif args.original:
        out.size_mode = "original"

    jobs: list[Job] = []
    for item in args.inputs:
        if os.path.isdir(item):
            root = os.path.abspath(item)
            jobs += [Job(f, frame, root=root) for f in scan_folder(item, out.recursive)]
        elif os.path.isfile(item) and is_supported(item):
            jobs.append(Job(os.path.abspath(item), frame))
        else:
            print(f"Skipping unsupported input: {item}", file=sys.stderr)
    if not jobs:
        print("No images found.", file=sys.stderr)
        return 1

    def progress(done, total, res):
        status = f"-> {res.output}" if res.ok else f"FAILED ({res.error})"
        print(f"[{done}/{total}] {os.path.basename(res.source)} {status}", flush=True)

    results = export_batch(jobs, out, progress)
    failed = sum(not r.ok for r in results)
    print(f"Done: {len(results) - failed} exported, {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
