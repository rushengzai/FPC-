"""设置读写与设置对话框交互。

SettingsRepository 封装 config.load/save、开机自启注册和"应用到主窗口"
三件事；MainWindow 只提供控件并显示结果文案。
"""

from __future__ import annotations

from pathlib import Path

from PySide2.QtWidgets import QMessageBox

import config
from ui.autostart import set_autostart
from ui.settings_dialog import SettingsDialog


class SettingsRepository:
    def __init__(self, host):
        self._host = host

    def load(self) -> dict:
        return config.load()

    def mark_intro_seen(self, version: str) -> bool:
        """记录用户已确认的功能介绍版本，写盘失败时保持未确认状态。"""
        cfg = dict(self._host._cfg or config.load())
        versions = list(cfg.get("seen_intro_versions") or [])
        if version not in versions:
            versions.append(version)
        cfg["seen_intro_versions"] = versions
        if not config.save(cfg):
            return False
        self.apply_config(cfg)
        return True

    def open_settings(self) -> None:
        host = self._host
        dlg = SettingsDialog(host, config.load())
        if not dlg.exec():
            return
        cfg = dlg.result_config()
        saved = config.save(cfg)
        auto_ok = set_autostart(bool(cfg.get("auto_start")))
        self.apply_config(cfg)
        if saved and auto_ok:
            host.statusBar().showMessage("设置已保存")
            return
        problems = []
        if not saved:
            problems.append("设置文件写入失败")
        if not auto_ok:
            problems.append("开机自启动注册失败")
        message = "；".join(problems)
        host.statusBar().showMessage(f"设置保存失败：{message}")
        QMessageBox.warning(host, "设置未完全保存", message)

    def apply_config(self, cfg: dict) -> None:
        host = self._host
        host._cfg = cfg
        root = cfg.get("last_root") or str(Path.home() / "Desktop")
        host.path_edit.setText(root)
        time_combo = getattr(host, "time_combo", None)
        if time_combo is not None:
            idx = time_combo.findData(cfg.get("minutes"))
            if idx >= 0:
                time_combo.setCurrentIndex(idx)
        host._notifications.set_config(cfg)
