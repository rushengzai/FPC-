from __future__ import annotations

from pathlib import Path

from PySide2.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ui.style import STYLE


class SettingsDialog(QDialog):
    def __init__(self, parent, cfg: dict):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(580)
        self._cfg = dict(cfg)
        self._build_ui()
        self.setStyleSheet(STYLE)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("设置")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #0b3d2c;")
        root.addWidget(title)

        row = QHBoxLayout()
        row.addWidget(QLabel("默认扫描路径："))
        self.path_edit = QLineEdit(self._cfg.get("last_root") or str(Path.home() / "Desktop"))
        row.addWidget(self.path_edit, 1)
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        root.addLayout(row)

        row = QHBoxLayout()
        row.addWidget(QLabel("监控间隔："))
        self.interval_combo = QComboBox()
        for sec in (5, 10, 30, 60):
            self.interval_combo.addItem(f"{sec} 秒", sec)
        idx = self.interval_combo.findData(self._cfg.get("watch_interval", 10))
        self.interval_combo.setCurrentIndex(idx if idx >= 0 else 1)
        row.addWidget(self.interval_combo)
        root.addLayout(row)

        row = QHBoxLayout()
        row.addWidget(QLabel("默认时间范围："))
        self.time_combo = QComboBox()
        self.time_combo.addItem("全部文件", None)
        self.time_combo.addItem("最近 10 分钟", 10)
        self.time_combo.addItem("最近 30 分钟", 30)
        self.time_combo.addItem("最近 60 分钟", 60)
        idx = self.time_combo.findData(self._cfg.get("minutes"))
        self.time_combo.setCurrentIndex(idx if idx >= 0 else 0)
        row.addWidget(self.time_combo)
        root.addLayout(row)

        row = QHBoxLayout()
        row.addWidget(QLabel("通知方式："))
        self.notify_combo = QComboBox()
        self.notify_combo.addItem("托盘气泡提醒", "balloon")
        self.notify_combo.addItem("弹窗提醒", "dialog")
        self.notify_combo.addItem("不提醒", "off")
        idx = self.notify_combo.findData(self._cfg.get("notify", "balloon"))
        self.notify_combo.setCurrentIndex(idx if idx >= 0 else 0)
        row.addWidget(self.notify_combo)
        root.addLayout(row)

        self.autostart_check = QCheckBox("开机自动启动（托盘常驻）")
        self.autostart_check.setChecked(bool(self._cfg.get("auto_start")))
        root.addWidget(self.autostart_check)

        hint = QLabel("提示：出货方式每份资料不同，不设默认值，每次扫描时手动选择。")
        hint.setStyleSheet("color: #6b7280;")
        root.addWidget(hint)

        root.addStretch(1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = QPushButton("保存")
        save.setObjectName("primary")
        save.clicked.connect(self.accept)
        buttons.addWidget(save)
        root.addLayout(buttons)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择默认扫描路径", self.path_edit.text())
        if folder:
            self.path_edit.setText(folder)

    def result_config(self) -> dict:
        cfg = dict(self._cfg)
        cfg["last_root"] = self.path_edit.text().strip()
        cfg["watch_interval"] = self.interval_combo.currentData()
        cfg["minutes"] = self.time_combo.currentData()
        cfg["notify"] = self.notify_combo.currentData()
        cfg["auto_start"] = self.autostart_check.isChecked()
        return cfg
