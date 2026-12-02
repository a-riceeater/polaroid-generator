"""UI smoke test: every UI module imports and the main window builds."""

import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("POLAROID_CONFIG_DIR", tempfile.mkdtemp())

try:
    from PySide6.QtWidgets import QApplication
except ImportError:  # pragma: no cover
    QApplication = None


@unittest.skipIf(QApplication is None, "PySide6 not installed")
class UiSmokeTest(unittest.TestCase):
    def test_main_window_builds(self):
        from polaroid.ui.main_window import MainWindow
        from polaroid.ui.style import apply_theme

        app = QApplication.instance() or QApplication([])
        apply_theme(app)
        window = MainWindow()
        window.panel.unit.setCurrentIndex(1)  # exercise unit conversion
        self.assertEqual(window.panel.frame().border_unit, "px")
        window.close()


if __name__ == "__main__":
    unittest.main()
