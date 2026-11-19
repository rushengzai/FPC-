STYLE = """
QMainWindow { background: #f4f7fa; }
QDialog { background: #f4f7fa; }
QWidget { font-family: "Microsoft YaHei UI", "Microsoft YaHei"; font-size: 14px; color: #20313d; }
QDialog#preview_dialog { background: #f4f7fa; }
QDialog#preview_dialog QWidget { color: #20313d; }
QDialog#preview_dialog QPushButton { background: #ffffff; color: #3e5d70; border-color: #b8c9d4; }
QFrame#topbar { background: #ffffff; border: 1px solid #d7e1e8; border-radius: 6px; }
QLabel#brand_title { color: #18364a; font-size: 20px; font-weight: 700; }
QLabel#brand_company { color: #617381; border-left: 1px solid #cbd7df; padding-left: 14px; }
QLabel#mode_label { color: #536473; }
QPushButton#mode_button { background: #ffffff; color: #3e5d70; border: 1px solid #b8c9d4; border-radius: 4px; padding: 5px 10px; }
QPushButton#mode_button:hover { background: #edf4f7; border-color: #2d6a86; }
QLabel#page_title { font-size: 27px; font-weight: 700; color: #20313d; }
QLabel#muted_label, QLabel#field_caption { color: #536473; font-size: 13px; }
QFrame#panel { background: #ffffff; border: 1px solid #d7e1e8; border-radius: 9px; }
QFrame#controls { border-radius: 8px; }
QLineEdit { background: #f8faf8; border: 1px solid #ced9d3; border-radius: 5px; padding: 7px 10px; }
QLineEdit:focus { border: 1px solid #2d6a86; background: #ffffff; }
QPushButton { background: #ffffff; border: 1px solid #c5d3dc; border-radius: 5px; padding: 7px 12px; }
QPushButton:hover { background: #edf4f7; border-color: #2d6a86; }
QPushButton:pressed { background: #e0edf3; }
QPushButton#primary { background: #2d6a86; color: #ffffff; border: 1px solid #2d6a86; border-radius: 5px; font-weight: 600; padding: 7px 14px; }
QPushButton#primary:hover { background: #255a72; }
QPushButton#primary:disabled { background: #9bb6c4; border-color: #9bb6c4; }
QComboBox { background: #f8fafc; border: 1px solid #c5d3dc; border-radius: 5px; padding: 6px 10px; }
QComboBox:hover { border-color: #2d6a86; }
QComboBox QAbstractItemView { background: #ffffff; border: 1px solid #c5d3dc; selection-background-color: #e0edf3; selection-color: #20313d; outline: 0; }
QRadioButton { spacing: 7px; }
QCheckBox { spacing: 7px; }
QLabel#section_title { font-size: 18px; font-weight: 700; color: #20313d; }
QLabel#detail_title { font-family: Consolas, "Microsoft YaHei UI"; font-size: 17px; font-weight: 600; color: #20313d; }
QLabel#conditions_label { color: #536473; font-size: 12px; padding: 0 20px 8px; }
QLabel#pending_label { color: #785511; background: #fbefcf; border-radius: 5px; padding: 8px 12px; }
QTableWidget { background: #ffffff; border: none; }
QTableWidget::item { padding: 8px 10px; border-bottom: 1px solid #e5ebe6; }
QTableWidget::item:selected { background: #e2edf3; color: #20313d; border-left: 3px solid #2d6a86; }
QTableWidget::item:focus { border: none; outline: 0; }
QHeaderView::section { background: #f3f6f8; border: none; border-bottom: 1px solid #d7e1e8; padding: 10px 10px; font-weight: 500; color: #536473; }
QSplitter::handle { background: transparent; width: 16px; }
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
QLabel#preview { background: #f7f9fb; border: 1px solid #d7e1e8; border-radius: 5px; color: #536473; margin: 0 20px 12px; }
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
