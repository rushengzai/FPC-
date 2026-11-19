"""主窗口界面构建：布局、控件与信号绑定。"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from ui.delegate import WrapDelegate
from ui.options import TIME_OPTIONS
from ui.style import STYLE, card_shadow
from ui.widgets import Spinner


def build_ui(win) -> None:
    """在 win 上创建全部控件并连接信号；win 需已初始化基础属性。"""
    central = QWidget()
    win.setCentralWidget(central)
    root = QVBoxLayout(central)
    root.setContentsMargins(18, 16, 18, 12)
    root.setSpacing(14)

    top_card = QFrame()
    top_card.setObjectName("card")
    card_shadow(top_card)
    top = QVBoxLayout(top_card)
    top.setContentsMargins(18, 14, 18, 16)
    top.setSpacing(10)

    logo_row = QHBoxLayout()
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    logo_pix = win._logo_pixmap()
    if not logo_pix.isNull():
        win.logo_label = QLabel()
        win.logo_label.setPixmap(logo_pix.scaledToHeight(42, Qt.SmoothTransformation))
        logo_row.addWidget(win.logo_label)
    title = QLabel("鑫盈通达 FPC 工程自检工具")
    title.setStyleSheet("font-size: 19px; font-weight: 700; color: #0b3d2c; margin-left: 12px;")
    logo_row.addWidget(title)
    logo_row.addStretch(1)
    win.settings_btn = QPushButton("设置")
    win.settings_btn.clicked.connect(win._open_settings)
    logo_row.addWidget(win.settings_btn)
    top.addLayout(logo_row)

    row1 = QHBoxLayout()
    row1.setSpacing(8)
    row1.addWidget(QLabel("扫描目录："))
    win.path_edit = QLineEdit(str(Path.home() / "Desktop"))
    row1.addWidget(win.path_edit, 1)
    browse = QPushButton("浏览…")
    browse.clicked.connect(win._browse)
    row1.addWidget(browse)
    top.addLayout(row1)

    row2 = QHBoxLayout()
    row2.setSpacing(10)
    win.rb_manual = QRadioButton("手动扫描")
    win.rb_watch = QRadioButton("常驻监控")
    win.rb_manual.setChecked(True)
    win.rb_watch.toggled.connect(win._on_watch_toggled)
    row2.addWidget(win.rb_manual)
    row2.addWidget(win.rb_watch)
    row2.addSpacing(20)
    row2.addWidget(QLabel("出货方式："))
    win.ship_combo = QComboBox()
    win.ship_combo.addItem("单 PCS 出货", False)
    win.ship_combo.addItem("连片出货", True)
    row2.addWidget(win.ship_combo)
    row2.addSpacing(12)
    row2.addWidget(QLabel("订单板宽："))
    win.width_combo = QComboBox()
    win.width_combo.addItem("250 mm", 250.0)
    win.width_combo.addItem("260 mm", 260.0)
    row2.addWidget(win.width_combo)
    row2.addSpacing(12)
    row2.addWidget(QLabel("时间范围："))
    win.time_combo = QComboBox()
    for label, minutes in TIME_OPTIONS:
        win.time_combo.addItem(label, minutes)
    row2.addWidget(win.time_combo)
    row2.addStretch(1)
    win.start_btn = QPushButton("开始扫描")
    win.start_btn.setObjectName("primary")
    win.start_btn.setMinimumHeight(38)
    win.start_btn.setStyleSheet("padding: 8px 26px; font-size: 14px;")
    win.start_btn.clicked.connect(win._on_start)
    row2.addWidget(win.start_btn)
    top.addLayout(row2)
    root.addWidget(top_card)

    splitter = QSplitter(Qt.Horizontal)

    left_card = QFrame()
    left_card.setObjectName("card")
    card_shadow(left_card)
    left = QVBoxLayout(left_card)
    left.setContentsMargins(10, 10, 10, 10)
    win.loading_row = QWidget()
    lr = QHBoxLayout(win.loading_row)
    lr.setContentsMargins(10, 4, 10, 8)
    lr.setSpacing(10)
    win.spinner = Spinner()
    win.loading_label = QLabel("正在扫描…")
    win.loading_label.setStyleSheet("color:#4b5563;")
    lr.addWidget(win.spinner)
    lr.addWidget(win.loading_label)
    lr.addStretch(1)
    win.loading_row.setVisible(False)
    left.addWidget(win.loading_row)

    files_head = QHBoxLayout()
    files_head.setContentsMargins(6, 0, 6, 0)
    win.files_title = QLabel("文件清单")
    win.files_title.setStyleSheet("font-weight: 700; color: #0b3d2c;")
    files_head.addWidget(win.files_title)
    files_head.addStretch(1)
    win.next_bad_btn = QPushButton("下一个异常 →")
    win.next_bad_btn.setEnabled(False)
    files_head.addWidget(win.next_bad_btn)
    left.addLayout(files_head)

    win.applied_label = QLabel("尚未扫描")
    win.applied_label.setWordWrap(True)
    win.applied_label.setStyleSheet("color: #4b5563; margin-left: 6px; margin-bottom: 4px;")
    left.addWidget(win.applied_label)

    win.table = QTableWidget(0, 5)
    win.table.setHorizontalHeaderLabels(["料号", "版本", "文件名", "状态", "问题摘要"])
    header = win.table.horizontalHeader()
    header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
    header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
    header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
    header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
    header.setSectionResizeMode(4, QHeaderView.Stretch)
    win.table.setWordWrap(True)
    win.table.setItemDelegate(WrapDelegate(win.table))
    win.table.verticalHeader().setVisible(False)
    win.table.setAlternatingRowColors(True)
    win.table.setShowGrid(False)
    win.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    win.table.setSelectionBehavior(QAbstractItemView.SelectRows)
    win.table.cellClicked.connect(win._on_row_clicked)
    left.addWidget(win.table)

    right_card = QFrame()
    right_card.setObjectName("card")
    card_shadow(right_card)
    right = QVBoxLayout(right_card)
    right.setContentsMargins(12, 12, 12, 12)
    win.preview = QLabel("点击不合格的文件，这里显示浏览图")
    win.preview.setObjectName("preview")
    win.preview.setAlignment(Qt.AlignCenter)
    win.preview.setMinimumWidth(360)
    right.addWidget(win.preview, 2)

    win.detail_title = QLabel("检查项明细")
    win.detail_title.setStyleSheet("font-weight: 700; color: #0b3d2c;")
    right.addWidget(win.detail_title)
    win.detail_table = QTableWidget(0, 3)
    win.detail_table.setHorizontalHeaderLabels(["检查项", "结论", "判定依据 / 未执行原因"])
    detail_header = win.detail_table.horizontalHeader()
    detail_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
    detail_header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
    detail_header.setSectionResizeMode(2, QHeaderView.Stretch)
    win.detail_table.verticalHeader().setVisible(False)
    win.detail_table.setWordWrap(True)
    win.detail_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    win.detail_table.setSelectionBehavior(QAbstractItemView.SelectRows)
    win.detail_table.setMinimumHeight(150)
    right.addWidget(win.detail_table, 1)

    splitter.addWidget(left_card)
    splitter.addWidget(right_card)
    splitter.setSizes([780, 540])
    root.addWidget(splitter, 1)

    bottom = QHBoxLayout()
    win.summary = QLabel("尚未扫描")
    win.summary.setObjectName("summary")
    bottom.addWidget(win.summary, 1)
    root.addLayout(bottom)

    win.setStyleSheet(STYLE)
    win.statusBar().showMessage("就绪")
