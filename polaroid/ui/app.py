"""Desktop application entry point."""

from __future__ import annotations

import sys
import traceback

from PySide6.QtWidgets import QApplication, QMessageBox

from ..engine.presets import config_dir
from .main_window import MainWindow
from .style import apply_theme


def _install_error_handler() -> None:
    """Show unexpected errors (pythonw has no console) and log them to crash.log."""

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log = config_dir() / "crash.log"
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError:
            pass
        sys.__stderr__ and sys.__stderr__.write(text)
        if QApplication.instance() is not None:
            QMessageBox.critical(None, "Polaroid Generator",
                                 f"Unexpected error:\n\n{exc}\n\nDetails were written to:\n{log}")

    sys.excepthook = hook


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv if argv is None else argv
    _install_error_handler()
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
