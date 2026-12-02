"""Batch export: output naming, collision handling and parallel rendering."""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from .render import render_file
from .settings import Job, OutputSettings


@dataclass
class ExportResult:
    source: str
    output: str | None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


class NameReserver:
    """Hands out unique output paths; never returns an existing file or a source."""

    def __init__(self, protected: Iterable[str] = ()):
        self._lock = threading.Lock()
        self._taken: set[str] = {os.path.normcase(os.path.abspath(p)) for p in protected}

    def reserve(self, path: Path) -> Path:
        with self._lock:
            candidate, n = path, 1
            while True:
                key = os.path.normcase(os.path.abspath(candidate))
                if key not in self._taken and not candidate.exists():
                    self._taken.add(key)
                    return candidate
                n += 1
                candidate = path.with_name(f"{path.stem}_{n}{path.suffix}")


def planned_path(job: Job, out: OutputSettings) -> Path:
    """Where a job would be written, before collision handling."""
    src = Path(job.source)
    base = Path(out.output_dir) if out.output_dir else src.parent
    if out.preserve_structure and job.root and out.output_dir:
        try:
            rel = src.parent.relative_to(Path(job.root).parent)
            base = base / rel
        except ValueError:
            pass
    return base / f"{src.stem}{out.suffix}.png"


def export_one(job: Job, out: OutputSettings, reserver: NameReserver) -> ExportResult:
    try:
        result = render_file(job.source, job.frame, out, job.crop)
        target = reserver.reserve(planned_path(job, out))
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".part")
        try:
            result.image.save(tmp, "PNG", compress_level=6)
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                tmp.unlink()
        result.image.close()
        return ExportResult(job.source, str(target))
    except Exception as exc:  # report per-file errors, keep the batch going
        return ExportResult(job.source, None, f"{type(exc).__name__}: {exc}")


def default_workers() -> int:
    return max(1, min(4, (os.cpu_count() or 2) - 1))


def export_batch(jobs: list[Job], out: OutputSettings,
                 progress: Callable[[int, int, ExportResult], None] | None = None,
                 cancel: threading.Event | None = None) -> list[ExportResult]:
    """Export jobs in parallel. Only a few images are in memory at once.

    ``progress(done, total, result)`` is called from worker threads.
    """
    reserver = NameReserver(j.source for j in jobs)
    workers = out.workers or default_workers()
    total, done = len(jobs), 0
    results: list[ExportResult] = []

    def run(job: Job) -> ExportResult:
        if cancel is not None and cancel.is_set():
            return ExportResult(job.source, None, "cancelled")
        return export_one(job, out, reserver)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run, job) for job in jobs]
        for fut in as_completed(futures):
            res = fut.result()
            results.append(res)
            done += 1
            if progress:
                progress(done, total, res)
    return results
