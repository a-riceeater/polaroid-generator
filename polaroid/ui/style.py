"""Dark theme close to the reference layout."""

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

ACCENT = "#2f7d4f"

STYLESHEET = f"""
QMainWindow, QWidget#central {{ background: #121212; }}
QWidget {{ color: #e6e6e6; font-size: 10pt; }}
QToolBar, QWidget#topBar {{ background: #121212; border-bottom: 1px solid #2a2a2a; }}
QPushButton {{
    background: #2b2b2b; border: 1px solid #3c3c3c; border-radius: 6px;
    padding: 5px 12px;
}}
QPushButton:hover {{ background: #363636; }}
QPushButton:pressed {{ background: #242424; }}
QPushButton:disabled {{ color: #6b6b6b; background: #222; border-color: #2c2c2c; }}
QPushButton#primary {{ background: {ACCENT}; border-color: #3c9a63; color: white; }}
QPushButton#primary:hover {{ background: #369159; }}
QPushButton#primary:disabled {{ background: #23402f; color: #8aa597; }}
QListWidget {{
    background: #1e1e1e; border: none; outline: none; padding: 8px;
}}
QListWidget::item {{
    background: #2c2c2c; border-radius: 8px; margin: 4px 2px; padding: 8px;
}}
QListWidget::item:hover {{ background: #343434; }}
QListWidget::item:selected {{ background: #44627e; color: white; }}
QScrollArea#settingsPanel, QWidget#settingsBody {{ background: #232323; border: none; }}
QLabel#panelTitle {{ font-size: 15pt; font-weight: 600; padding-bottom: 4px; }}
QLabel#sectionTitle {{
    color: #9fb4c8; font-weight: 600; padding-top: 12px; font-size: 9pt;
}}
QLabel#hint {{ color: #8c8c8c; font-size: 9pt; }}
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{
    background: #333; border: 1px solid #4a4a4a; border-radius: 6px; padding: 4px 8px;
    selection-background-color: #44627e;
}}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: #6a8db0;
}}
QComboBox QAbstractItemView {{ background: #2e2e2e; border: 1px solid #4a4a4a; }}
QSlider::groove:horizontal {{ height: 4px; background: #4a4a4a; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: #a9a9a9; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: #f2f2f2; width: 14px; height: 14px; margin: -6px 0; border-radius: 7px;
}}
QSlider::handle:horizontal:disabled {{ background: #777; }}
QCheckBox {{ spacing: 8px; padding: 3px 0; }}
QProgressBar {{
    background: #2b2b2b; border: 1px solid #3c3c3c; border-radius: 5px;
    text-align: center; height: 16px;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QStatusBar {{ background: #121212; color: #9a9a9a; }}
QSplitter::handle {{ background: #2a2a2a; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #444; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#121212"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#e6e6e6"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#2b2b2b"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#333333"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#e6e6e6"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#2b2b2b"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#e6e6e6"))
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#44627e"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#2b2b2b"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#e6e6e6"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#7a7a7a"))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET)
