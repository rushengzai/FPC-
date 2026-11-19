"""主窗口界面构建，保持正式界面与 UI Demo 的信息层级一致。"""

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
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from ui.delegate import WrapDelegate
from ui.options import TIME_OPTIONS
from ui.style import STYLE, card_shadow
from ui.widgets import Spinner


def _field(label: str, widget: QWidget) -> QWidget:
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    caption = QLabel(label)
    caption.setObjectName("field_caption")
    layout.addWidget(caption)
    layout.addWidget(widget)
    return holder


def _panel() -> QFrame:
    panel = QFrame()
    panel.setObjectName("panel")
    card_shadow(panel)
    return panel


def build_ui(win) -> None:
    central = QWidget()
    win.setCentralWidget(central)
    root = QVBoxLayout(central)
    root.setContentsMargins(24, 18, 24, 18)
    root.setSpacing(14)

    topbar = QFrame()
    topbar.setObjectName("topbar")
    top_layout = QHBoxLayout(topbar)
    top_layout.setContentsMargins(24, 13, 24, 13)
    top_layout.setSpacing(12)
    logo_pix = win._logo_pixmap()
    if not logo_pix.isNull():
        win.logo_label = QLabel()
        win.logo_label.setPixmap(logo_pix.scaledToHeight(42, Qt.SmoothTransformation))
        top_layout.addWidget(win.logo_label)
    brand = QLabel("FPC 工程自检")
    brand.setObjectName("brand_title")
    top_layout.addWidget(brand)
    company = QLabel("鑫盈通达")
    company.setObjectName("brand_company")
    top_layout.addWidget(company)
    top_layout.addStretch(1)
    win.mode_label = QLabel("●  手动扫描")
    win.mode_label.setObjectName("mode_label")
    top_layout.addWidget(win.mode_label)
    win.monitor_btn = QPushButton("开始监控")
    win.monitor_btn.setObjectName("mode_button")
    win.monitor_btn.clicked.connect(win._toggle_monitor)
    top_layout.addWidget(win.monitor_btn)
    win.settings_btn = QPushButton("设置")
    win.settings_btn.setObjectName("mode_button")
    win.settings_btn.clicked.connect(win._open_settings)
    top_layout.addWidget(win.settings_btn)
    root.addWidget(topbar)

    heading = QHBoxLayout()
    page_title = QLabel("文件复核")
    page_title.setObjectName("page_title")
    heading.addWidget(page_title)
    heading.addStretch(1)
    demo_hint = QLabel("逐料号复核")
    demo_hint.setObjectName("muted_label")
    heading.addWidget(demo_hint)
    root.addLayout(heading)

    controls = _panel()
    controls.setObjectName("controls")
    control_layout = QHBoxLayout(controls)
    control_layout.setContentsMargins(16, 13, 16, 13)
    control_layout.setSpacing(12)

    path_holder = QWidget()
    path_layout = QVBoxLayout(path_holder)
    path_layout.setContentsMargins(0, 0, 0, 0)
    path_layout.setSpacing(4)
    path_layout.addWidget(QLabel("扫描目录"))
    path_row = QHBoxLayout()
    path_row.setContentsMargins(0, 0, 0, 0)
    win.path_edit = QLineEdit(str(Path.home() / "Desktop"))
    win.path_edit.setObjectName("field")
    path_row.addWidget(win.path_edit, 1)
    browse = QPushButton("浏览…")
    browse.clicked.connect(win._browse)
    path_row.addWidget(browse)
    path_layout.addLayout(path_row)
    control_layout.addWidget(path_holder, 1)

    win.ship_combo = QComboBox()
    win.ship_combo.addItem("单 PCS 出货", False)
    win.ship_combo.addItem("连片出货", True)
    control_layout.addWidget(_field("出货方式", win.ship_combo))

    win.width_combo = QComboBox()
    win.width_combo.addItem("250 mm", 250.0)
    win.width_combo.addItem("260 mm", 260.0)
    control_layout.addWidget(_field("订单板宽", win.width_combo))

    win.time_combo = QComboBox()
    for label, minutes in TIME_OPTIONS:
        win.time_combo.addItem(label, minutes)
    control_layout.addWidget(_field("时间范围", win.time_combo))

    mode_holder = QWidget()
    mode_layout = QVBoxLayout(mode_holder)
    mode_layout.setContentsMargins(0, 0, 0, 0)
    mode_layout.setSpacing(4)
    mode_layout.addWidget(QLabel("执行方式"))
    mode_row = QHBoxLayout()
    mode_row.setContentsMargins(0, 0, 0, 0)
    win.rb_manual = QRadioButton("手动")
    win.rb_watch = QRadioButton("监控")
    win.rb_manual.setChecked(True)
    win.rb_watch.toggled.connect(win._on_watch_toggled)
    mode_row.addWidget(win.rb_manual)
    mode_row.addWidget(win.rb_watch)
    mode_holder.setMinimumWidth(105)
    mode_layout.addLayout(mode_row)
    control_layout.addWidget(mode_holder)

    win.start_btn = QPushButton("扫描")
    win.start_btn.setObjectName("primary")
    win.start_btn.setMinimumHeight(38)
    win.start_btn.clicked.connect(win._on_start)
    control_layout.addWidget(win.start_btn)
    root.addWidget(controls)

    win.pending_label = QLabel("")
    win.pending_label.setObjectName("pending_label")
    win.pending_label.setWordWrap(True)
    win.pending_label.setVisible(False)
    root.addWidget(win.pending_label)

    board = QSplitter(Qt.Horizontal)
    board.setObjectName("board")

    left_card = _panel()
    left = QVBoxLayout(left_card)
    left.setContentsMargins(0, 0, 0, 0)
    files_head = QHBoxLayout()
    files_head.setContentsMargins(20, 16, 20, 7)
    files_title_box = QVBoxLayout()
    files_title_box.setContentsMargins(0, 0, 0, 0)
    win.files_title = QLabel("文件清单")
    win.files_title.setObjectName("section_title")
    files_title_box.addWidget(win.files_title)
    win.files_subtitle = QLabel("当前料号")
    win.files_subtitle.setObjectName("muted_label")
    files_title_box.addWidget(win.files_subtitle)
    files_head.addLayout(files_title_box)
    files_head.addStretch(1)
    win.scan_time_label = QLabel("尚未扫描")
    win.scan_time_label.setObjectName("muted_label")
    files_head.addWidget(win.scan_time_label, 0, Qt.AlignTop)
    left.addLayout(files_head)

    counts_host = QWidget()
    win.counts_row = QHBoxLayout(counts_host)
    win.counts_row.setContentsMargins(20, 0, 20, 8)
    win.counts_row.setSpacing(6)
    win.count_labels = []
    left.addWidget(counts_host)

    win.applied_label = QLabel("尚未扫描")
    win.applied_label.setObjectName("conditions_label")
    win.applied_label.setWordWrap(True)
    left.addWidget(win.applied_label)

    win.loading_row = QWidget()
    loading_layout = QHBoxLayout(win.loading_row)
    loading_layout.setContentsMargins(20, 2, 20, 8)
    loading_layout.setSpacing(8)
    win.spinner = Spinner()
    win.loading_label = QLabel("正在扫描…")
    loading_layout.addWidget(win.spinner)
    loading_layout.addWidget(win.loading_label)
    loading_layout.addStretch(1)
    win.loading_row.setVisible(False)
    left.addWidget(win.loading_row)

    win.table = QTableWidget(0, 5)
    win.table.setHorizontalHeaderLabels(["料号", "版本", "文件名", "状态", "问题摘要"])
    header = win.table.horizontalHeader()
    for index in range(3):
        header.setSectionResizeMode(index, QHeaderView.ResizeToContents)
    header.setSectionResizeMode(3, QHeaderView.Fixed)
    header.resizeSection(3, 78)
    header.setSectionResizeMode(4, QHeaderView.Stretch)
    win.table.setWordWrap(True)
    win.table.setItemDelegate(WrapDelegate(win.table))
    win.table.verticalHeader().setVisible(False)
    win.table.setAlternatingRowColors(False)
    win.table.setShowGrid(False)
    win.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    win.table.setSelectionBehavior(QAbstractItemView.SelectRows)
    win.table.setFocusPolicy(Qt.StrongFocus)
    win.table.cellClicked.connect(win._on_row_clicked)
    left.addWidget(win.table, 1)

    right_card = _panel()
    right = QVBoxLayout(right_card)
    right.setContentsMargins(0, 0, 0, 0)
    detail_head = QHBoxLayout()
    detail_head.setContentsMargins(20, 16, 20, 12)
    detail_title_box = QVBoxLayout()
    detail_title_box.setContentsMargins(0, 0, 0, 0)
    detail_context = QLabel("当前文件")
    detail_context.setObjectName("muted_label")
    detail_title_box.addWidget(detail_context)
    win.detail_title = QLabel("尚未选择文件")
    win.detail_title.setObjectName("detail_title")
    win.detail_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    detail_title_box.addWidget(win.detail_title)
    detail_head.addLayout(detail_title_box, 1)
    win.locate_btn = QPushButton("在文件夹中定位")
    win.locate_btn.setEnabled(False)
    win.locate_btn.clicked.connect(win._open_result_folder)
    detail_head.addWidget(win.locate_btn, 0, Qt.AlignTop)
    win.preview_fullscreen_btn = QPushButton("⛶  全屏查看")
    win.preview_fullscreen_btn.setEnabled(False)
    win.preview_fullscreen_btn.clicked.connect(win._open_preview_fullscreen)
    detail_head.addWidget(win.preview_fullscreen_btn, 0, Qt.AlignTop)
    right.addLayout(detail_head)

    win.preview = QLabel("点击异常文件，这里显示浏览图")
    win.preview.setObjectName("preview")
    win.preview.setAlignment(Qt.AlignCenter)
    win.preview.setMinimumSize(360, 260)
    win.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
    right.addWidget(win.preview, 2)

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

    board.addWidget(left_card)
    board.addWidget(right_card)
    board.setSizes([780, 540])
    root.addWidget(board, 1)

    footer = QHBoxLayout()
    win.summary = QLabel("尚未扫描")
    win.summary.setObjectName("summary")
    footer.addWidget(win.summary, 1)
    win.next_bad_btn = QPushButton("下一个异常文件  →")
    win.next_bad_btn.setEnabled(False)
    footer.addWidget(win.next_bad_btn)
    root.addLayout(footer)

    win.setStyleSheet(STYLE)
    win.statusBar().showMessage("就绪")
