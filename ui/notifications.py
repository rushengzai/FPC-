"""扫描结果通知：聚合、限频与渠道选择。

策略（与重构前一致）：
- 一次扫描最多一个通知，只有 status=bad 的结果触发；
- 通知正文最多列 5 条，其余只报数量；
- notify=off 时完全不弹；托盘不可用时气泡静默丢弃；
- dialog 模式同一时间只保留一个结果弹窗，非模态 + 置顶但不抢焦点。
"""

from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QMessageBox, QSystemTrayIcon

# 一次通知里最多列出的不合格文件数；其余只报数量。
NOTIFY_LIST_LIMIT = 5


class NotificationService:
    """通知渠道与文案的唯一出口；配置由 QmlSystemShell 通过 set_config 同步。"""

    def __init__(self, parent):
        self._parent = parent
        self._tray = None
        self._tray_available = False
        self._mode = "balloon"
        self._box = None

    # ------------------------------------------------------------ 配置
    def set_tray(self, tray, available: bool) -> None:
        self._tray = tray
        self._tray_available = bool(available)

    def set_config(self, cfg: dict) -> None:
        self._mode = str(cfg.get("notify", "balloon") or "balloon")

    @property
    def mode(self) -> str:
        return self._mode

    def enabled(self) -> bool:
        return self._mode != "off"

    # ------------------------------------------------------------ 渠道
    def balloon(self, title: str, msg: str,
                icon=QSystemTrayIcon.Information, msecs: int = 3000) -> None:
        """所有气泡都走这里：不提醒或托盘不可用时完全不弹。"""
        if not self.enabled() or not self._tray_available or self._tray is None:
            return
        try:
            self._tray.showMessage(title, msg, icon, msecs)
        except Exception:
            pass

    def show_dialog(self, title: str, msg: str) -> None:
        # 同一时间只保留一个结果弹窗。
        if self._box is not None:
            try:
                self._box.close()
            except Exception:
                pass
            self._box = None
        box = QMessageBox()
        box.setWindowTitle(title)
        box.setText(msg)
        box.setIcon(QMessageBox.Warning)
        # 非模态 + 置顶可见；不 setFocus / activateWindow，避免打断用户正在做的事。
        box.setWindowModality(Qt.NonModal)
        box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        box.setAttribute(Qt.WA_ShowWithoutActivating, True)
        box.setAttribute(Qt.WA_DeleteOnClose, True)
        box.finished.connect(self._on_box_closed)
        self._box = box
        box.show()

    def _on_box_closed(self, _result: int = 0) -> None:
        self._box = None

    # ------------------------------------------------------------ 文案
    def bad_results_message(self, bad) -> str:
        lines = [f"{r.model}：{r.path.name}" for r in bad[:NOTIFY_LIST_LIMIT]]
        remaining = len(bad) - NOTIFY_LIST_LIMIT
        if remaining > 0:
            lines.append(f"另有 {remaining} 个未列出")
        return "\n".join(lines)

    def notify_bad_results(self, results) -> None:
        """一次扫描最多一个通知；超过上限只列前几条并说明剩余数量。"""
        if not self.enabled():
            return
        bad = [r for r in results if r.status == "bad"]
        if bad:
            self.notify("发现不合格文件", self.bad_results_message(bad))

    def notify(self, title: str, msg: str) -> None:
        if not self.enabled():
            return
        if self._mode == "dialog":
            self.show_dialog(title, msg)
        else:
            self.balloon(title, msg, QSystemTrayIcon.Warning, 8000)
