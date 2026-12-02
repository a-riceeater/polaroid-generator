"""Desktop application entry point."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .main_window import MainWindow
from .style import apply_theme


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv if argv is None else argv
    app = QApplication(argv)
    app.setApplicationName("Polaroid Generator")
    app.setOrganizationName("PolaroidGenerator")
    apply_theme(app)
    window = MainWindow()
    window.show()
    if len(argv) > 1:  # allow "run.py photo.jpg folder/"
        window.add_paths(argv[1:])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
