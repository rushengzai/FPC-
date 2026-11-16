STYLE = """
QMainWindow { background: #eef3f2; }
QDialog { background: #eef3f2; }
QWidget { font-family: "Microsoft YaHei UI", "Microsoft YaHei"; font-size: 13px; color: #1f2937; }
QFrame#card { background: #ffffff; border-radius: 14px; }
QLineEdit { background: #f7faf9; border: 1px solid #dfe8e5; border-radius: 9px; padding: 8px 12px; }
QLineEdit:focus { border: 1px solid #2b7a78; background: #ffffff; }
QPushButton { background: #ffffff; border: 1px solid #dfe8e5; border-radius: 9px; padding: 8px 16px; }
QPushButton:hover { background: #f0f6f4; border-color: #2b7a78; }
QPushButton:pressed { background: #e4efec; }
QPushButton#primary { background: #2b7a78; color: #ffffff; border: none; font-weight: 600; }
QPushButton#primary:hover { background: #236662; }
QPushButton#primary:pressed { background: #1c524f; }
QPushButton#primary:disabled { background: #a9c9c4; }
QComboBox { background: #f7faf9; border: 1px solid #dfe8e5; border-radius: 9px; padding: 6px 12px; }
QComboBox:hover { border-color: #2b7a78; }
QComboBox QAbstractItemView { background: #ffffff; border: 1px solid #dfe8e5; selection-background-color: #e6f2ef; selection-color: #1f2937; outline: 0; }
QRadioButton { spacing: 7px; }
QCheckBox { spacing: 7px; }
QTableWidget { background: #ffffff; border: none; alternate-background-color: #f7faf9; }
QTableWidget::item { padding: 6px 10px; border-bottom: 1px solid #f0f4f3; }
QTableWidget::item:selected { background: #e6f2ef; color: #1f2937; }
QHeaderView::section { background: #ffffff; border: none; border-bottom: 1px solid #e2eae7; padding: 10px 10px; font-weight: 600; color: #4b5563; }
QSplitter::handle { background: transparent; width: 12px; }
QScrollBar:vertical { background: transparent; width: 9px; margin: 2px; }
QScrollBar::handle:vertical { background: #cfdbd8; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: #a9bdb8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 9px; margin: 2px; }
QScrollBar::handle:horizontal { background: #cfdbd8; border-radius: 4px; min-width: 32px; }
QScrollBar::handle:horizontal:hover { background: #a9bdb8; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
QStatusBar { background: transparent; color: #6b7280; }
QLabel#preview { background: #fbfdfc; border: 1.5px dashed #cfdcd8; border-radius: 14px; color: #8294a0; }
QLabel#summary { color: #4b5563; }
QMenu { background: #ffffff; border: 1px solid #e2eae7; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 7px 20px; border-radius: 6px; }
QMenu::item:selected { background: #e6f2ef; }
QMenu::separator { height: 1px; background: #eef2f1; margin: 5px 8px; }
"""


def card_shadow(widget):
    from PySide2.QtGui import QColor
    from PySide2.QtWidgets import QGraphicsDropShadowEffect

    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(26)
    effect.setOffset(0, 5)
    effect.setColor(QColor(31, 41, 55, 26))
    widget.setGraphicsEffect(effect)
