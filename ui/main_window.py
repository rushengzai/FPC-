from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.models import FileResult
from core.service import scan_and_check

STATUS_TEXT = {"ok": "合格", "bad": "不合格", "error": "读取失败"}
STATUS_COLOR = {"ok": "#15803d", "bad": "#dc2626", "error": "#b45309"}

STYLE = """
QMainWindow { background: #eef3f2; }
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
"""


class Spinner(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(70)
        self._timer.timeout.connect(self._tick)
        self.setFixedSize(22, 22)
        self.hide()

    def start(self):
        self.show()
        self._timer.start()

    def stop(self):
        self._timer.stop()
        self.hide()

    def _tick(self):
        self._angle = (self._angle + 30) % 360
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = min(self.width(), self.height()) - 4
        rect = QRectF((self.width() - r) / 2, (self.height() - r) / 2, r, r)
        pen = QPen(QColor("#2b7a78"), 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, self._angle * 16, 110 * 16)


class Worker(QObject):
    finished = Signal(object)

    def __init__(self, root: str, connector: bool, minutes, preview_dir: str):
        super().__init__()
        self.root = root
        self.connector = connector
        self.minutes = minutes
        self.preview_dir = preview_dir

    def run(self):
        try:
            results = scan_and_check(self.root, self.connector, Path(self.preview_dir), self.minutes)
        except Exception:
            results = []
        self.finished.emit(results)


def _shadow(widget: QWidget, blur: int = 26, dy: int = 5) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    effect.setColor(QColor(31, 41, 55, 26))
    widget.setGraphicsEffect(effect)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("鑫盈通达 FPC 工程自检工具")
        self.resize(1340, 800)
        self._results: list[FileResult] = []
        self._thread: QThread | None = None
        self._worker: Worker | None = None
        self._preview_dir = Path(tempfile.gettempdir()) / "fpc_inspect_preview"
        self._timer = QTimer(self)
        self._timer.setInterval(10000)
        self._timer.timeout.connect(self._monitor_tick)
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 16, 18, 12)
        root.setSpacing(14)

        # ---- 顶部卡片 ----
        top_card = QFrame()
        top_card.setObjectName("card")
        _shadow(top_card)
        top = QVBoxLayout(top_card)
        top.setContentsMargins(18, 14, 18, 16)
        top.setSpacing(10)

        logo_row = QHBoxLayout()
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        logo_path = base / "assets" / "logo_xy.png"
        if not logo_path.exists():
            logo_path = base / "assets" / "logo.png"
        logo_pix = QPixmap(str(logo_path)) if logo_path.exists() else QPixmap()
        if not logo_pix.isNull():
            self.logo_label = QLabel()
            self.logo_label.setPixmap(logo_pix.scaledToHeight(42, Qt.TransformationMode.SmoothTransformation))
            logo_row.addWidget(self.logo_label)
        title = QLabel("鑫盈通达 FPC 工程自检工具")
        title.setStyleSheet("font-size: 19px; font-weight: 700; color: #0b3d2c; margin-left: 12px;")
        logo_row.addWidget(title)
        logo_row.addStretch(1)
        top.addLayout(logo_row)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        row1.addWidget(QLabel("扫描目录："))
        self.path_edit = QLineEdit(str(Path.home() / "Desktop"))
        row1.addWidget(self.path_edit, 1)
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse)
        row1.addWidget(browse)
        top.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.rb_manual = QRadioButton("手动扫描")
        self.rb_watch = QRadioButton("常驻监控")
        self.rb_manual.setChecked(True)
        row2.addWidget(self.rb_manual)
        row2.addWidget(self.rb_watch)
        row2.addSpacing(20)
        row2.addWidget(QLabel("出货方式："))
        self.ship_combo = QComboBox()
        self.ship_combo.addItem("单 PCS 出货", False)
        self.ship_combo.addItem("连片出货", True)
        row2.addWidget(self.ship_combo)
        row2.addSpacing(12)
        row2.addWidget(QLabel("时间范围："))
        self.time_combo = QComboBox()
        self.time_combo.addItem("全部文件", None)
        self.time_combo.addItem("最近 10 分钟", 10)
        self.time_combo.addItem("最近 30 分钟", 30)
        self.time_combo.addItem("最近 60 分钟", 60)
        row2.addWidget(self.time_combo)
        row2.addStretch(1)
        self.start_btn = QPushButton("开始扫描")
        self.start_btn.setObjectName("primary")
        self.start_btn.setMinimumHeight(38)
        self.start_btn.setStyleSheet("padding: 8px 26px; font-size: 14px;")
        self.start_btn.clicked.connect(self._on_start)
        row2.addWidget(self.start_btn)
        top.addLayout(row2)
        root.addWidget(top_card)

        # ---- 中部：结果 + 预览 ----
        splitter = QSplitter(Qt.Orientation.Horizontal)

        left_card = QFrame()
        left_card.setObjectName("card")
        _shadow(left_card)
        left = QVBoxLayout(left_card)
        left.setContentsMargins(10, 10, 10, 10)
        self.loading_row = QWidget()
        lr = QHBoxLayout(self.loading_row)
        lr.setContentsMargins(10, 4, 10, 8)
        lr.setSpacing(10)
        self.spinner = Spinner()
        self.loading_label = QLabel("正在扫描…")
        self.loading_label.setStyleSheet("color:#4b5563;")
        lr.addWidget(self.spinner)
        lr.addWidget(self.loading_label)
        lr.addStretch(1)
        self.loading_row.setVisible(False)
        left.addWidget(self.loading_row)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["料号", "文件", "状态", "说明"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.cellClicked.connect(self._on_row_clicked)
        left.addWidget(self.table)

        right_card = QFrame()
        right_card.setObjectName("card")
        _shadow(right_card)
        right = QVBoxLayout(right_card)
        right.setContentsMargins(12, 12, 12, 12)
        self.preview = QLabel("点击不合格的文件，这里显示浏览图")
        self.preview.setObjectName("preview")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumWidth(360)
        right.addWidget(self.preview)

        splitter.addWidget(left_card)
        splitter.addWidget(right_card)
        splitter.setSizes([780, 540])
        root.addWidget(splitter, 1)

        # ---- 底部 ----
        bottom = QHBoxLayout()
        self.summary = QLabel("尚未扫描")
        self.summary.setObjectName("summary")
        bottom.addWidget(self.summary, 1)
        root.addLayout(bottom)

        self.setStyleSheet(STYLE)
        self.statusBar().showMessage("就绪")

    # ------------------------------------------------------------- 动作
    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择扫描目录", self.path_edit.text())
        if folder:
            self.path_edit.setText(folder)

    def _on_start(self) -> None:
        if self.rb_watch.isChecked():
            self._toggle_monitor()
            return
        self._start_scan()

    def _start_scan(self) -> None:
        root = self.path_edit.text().strip()
        if not root or not Path(root).is_dir():
            QMessageBox.warning(self, "路径无效", "请选择存在的扫描目录。")
            return
        self.table.setRowCount(0)
        self._results.clear()
        self.preview.clear()
        self.summary.setText("扫描中…")
        self.start_btn.setEnabled(False)
        self.loading_row.setVisible(True)
        self.spinner.start()
        self._worker = Worker(root, bool(self.ship_combo.currentData()),
                              self.time_combo.currentData(), str(self._preview_dir))
        self._thread = QThread(self)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_done)
        self._thread.start()

    def _on_done(self, results) -> None:
        self.start_btn.setEnabled(True)
        self.spinner.stop()
        self.loading_row.setVisible(False)
        self._results = list(results)
        self._fill_table()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(2000)
            self._thread.deleteLater()
            self._thread = None
            self._worker = None

    def _fill_table(self) -> None:
        self.table.setRowCount(0)
        for r in self._results:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(r.model))
            name_item = QTableWidgetItem(r.path.name)
            name_item.setToolTip(str(r.path))
            self.table.setItem(row, 1, name_item)
            status_item = QTableWidgetItem(STATUS_TEXT.get(r.status, r.status))
            font = status_item.font()
            font.setPointSize(12)
            font.setBold(True)
            status_item.setFont(font)
            status_item.setForeground(QColor(STATUS_COLOR.get(r.status, "#24292f")))
            self.table.setItem(row, 2, status_item)
            seen_msgs = []
            for issue in r.issues:
                if issue.message not in seen_msgs:
                    seen_msgs.append(issue.message)
            reason = "；".join(seen_msgs)
            self.table.setItem(row, 3, QTableWidgetItem(reason))
            self.table.setRowHeight(row, 34)
        total = len(self._results)
        bad = sum(1 for r in self._results if r.status == "bad")
        err = sum(1 for r in self._results if r.status == "error")
        ok = total - bad - err
        self.summary.setText(f"共扫描 {total} 个文件：合格 {ok} 个，不合格 {bad} 个，读取失败 {err} 个")
        self.statusBar().showMessage("扫描完成")
        if bad:
            self.preview.setText(f"发现 {bad} 个不合格文件，点击对应行查看浏览图")
        else:
            self.preview.setText("全部合格")

    def _on_row_clicked(self, row: int, _col: int) -> None:
        if not (0 <= row < len(self._results)):
            return
        r = self._results[row]
        if r.preview and r.preview.exists():
            pix = QPixmap(str(r.preview))
            if not pix.isNull():
                self.preview.setPixmap(pix.scaled(self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                  Qt.TransformationMode.SmoothTransformation))
                return
        if r.issues:
            self.preview.setText("\n".join(i.message for i in r.issues))
        else:
            self.preview.setText("该文件没有浏览图")

    # ------------------------------------------------------------- 监控
    def _toggle_monitor(self) -> None:
        if self._timer.isActive():
            self._timer.stop()
            self.start_btn.setText("开始扫描")
            self.statusBar().showMessage("监控已停止")
        else:
            if not Path(self.path_edit.text().strip()).is_dir():
                QMessageBox.warning(self, "路径无效", "请选择存在的扫描目录。")
                return
            self._timer.start()
            self.start_btn.setText("停止监控")
            self.statusBar().showMessage(f"监控中：{self.path_edit.text().strip()}（每 10 秒扫描一次）")
            self._start_scan()

    def _monitor_tick(self) -> None:
        if self._thread is None:
            self._start_scan()
