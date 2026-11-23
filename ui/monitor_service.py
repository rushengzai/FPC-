"""常驻监控的任务调度：启停、定时快照、增量检查与失败重试。

目录枚举/差异计算在 ui.monitor 的 MonitorScanWorker 里完成；本模块只负责
调度、把结果应用到界面，以及维护 known/pending 状态。
"""

from __future__ import annotations

from pathlib import Path

from PySide2.QtCore import QTimer
from PySide2.QtWidgets import QMessageBox, QSystemTrayIcon

from ui.monitor import MonitorScanWorker, MonitorState, prime_state
from ui.scan_controller import MONITOR_TASK_KINDS, Worker


class MonitorService:
    def __init__(self, host, scans, timer):
        self._host = host
        self._scans = scans
        self._timer = timer
        self.state = MonitorState()
        self.active = False
        self.first_tick_done = False
        self.notify_on_results = True
        self.queued_stamps: dict = {}
        self._board_width = 250.0
        # 旧 Worker 线程清理期间 start_incremental 会被 busy 拒绝：先排队，线程退出后重试。
        self._deferred = None  # (items, stamps, notify, retries)

    # ------------------------------------------------------------ 状态
    def _connector_mode(self) -> bool:
        """当前出货模式：连片 True / 单 PCS False；取不到时按单 PCS 处理。"""
        try:
            return bool(self._host.ship_combo.currentData())
        except Exception:
            return False

    def _host_board_width(self) -> float:
        """启动监控时记录的订单板宽；本次监控会话内保持不变。"""
        try:
            return float(self._host.width_combo.currentData())
        except Exception:
            return 250.0

    def status_text(self) -> str:
        root = self._host.path_edit.text().strip()
        interval = max(1, self._timer.interval() // 1000)
        ship = "连片出货" if self._connector_mode() else "单 PCS 出货"
        return (f"监控中：{root} · {ship} · 订单板宽 {self._board_width:.0f} mm"
                f"（每 {interval} 秒检查一次）")

    def _show_diagnostics(self, diagnostics) -> None:
        """本轮有 stat 失败的文件时，用一条状态栏提示聚合，不逐文件刷屏。"""
        count = len(diagnostics or ())
        if count <= 0:
            return
        self._host.statusBar().showMessage(f"有 {count} 个文件暂时无法读取")

    def on_watch_toggled(self, checked: bool) -> None:
        if checked:
            self.start()
        else:
            self.stop()

    def on_tray_monitor(self) -> None:
        if self.active:
            self.stop()
        else:
            self.start()

    def toggle(self) -> None:
        if self.active:
            self.stop()
        else:
            self.start()

    def shutdown(self) -> None:
        """退出路径：只停状态与定时器，不改界面。"""
        self.active = False
        self._timer.stop()
        self._deferred = None

    # ------------------------------------------------------------ 启停
    def start(self) -> None:
        """进入常驻监控：锁定板宽、置 active，首轮目录枚举交给后台线程。

        枚举完成（on_prime）后才启动定时 tick；启动失败会退回 stop()，
        不留下「active 为真但定时器没跑」的半启动状态。
        """
        host = self._host
        if host._shutting_down or self.active:
            return
        if self._scans.busy:
            host.statusBar().showMessage("正在检查，请稍候再开始监控")
            host._set_mode(False)
            return
        root = host.path_edit.text().strip()
        if not root or not Path(root).is_dir():
            QMessageBox.warning(host, "路径无效", "请选择存在的扫描目录。")
            host._set_mode(False)
            return
        self._board_width = self._host_board_width()
        host.width_combo.setEnabled(False)
        if hasattr(host, "monitor_btn"):
            host.monitor_btn.setText("停止监控")
        if hasattr(host, "mode_label"):
            host.mode_label.setText(f"●  常驻监控 · {self._board_width:.0f} mm")
        self.state.reset()
        self.active = True
        self.first_tick_done = False
        self.queued_stamps = {}
        host._set_mode(True)
        host.start_btn.setText("停止监控")
        host.start_btn.setEnabled(True)
        host.monitor_action.setText("停止监控")
        host.tray.setToolTip(f"监控中：{root}")
        host.statusBar().showMessage("正在准备监控…")
        host._show_loading("正在准备监控…")
        # 目录枚举放后台线程，GUI 只等信号。
        worker = MonitorScanWorker(root, {}, {}, scan_id=self._scans.next_scan_id(), prime=True,
                                   connector_mode=self._connector_mode())
        if not self._scans.launch(worker, "monitor-prime", self.on_prime, self.on_failed):
            self.stop()

    def stop(self) -> None:
        """退出常驻监控，并让当前 session 失效。

        先 invalidate_active_scan 再停定时器：已在途的结果回到 GUI 时会被 scan_id
        检查丢弃，避免「停止监控后界面又被旧结果刷新」。
        """
        host = self._host
        was_active = self.active or self._timer.isActive()
        if not was_active:
            host._set_mode(False)
            return
        self.active = False
        self._timer.stop()
        # 关键：让当前 session 失效，迟到结果会被 scan_id 检查丢弃。
        self._scans.invalidate_active_scan()
        if self._scans.busy and self._scans.task_kind in MONITOR_TASK_KINDS:
            self._scans.request_interruption()
        self.queued_stamps = {}
        self._deferred = None
        self.first_tick_done = False
        host._set_mode(False)
        update_scan_label = getattr(host, "_update_scan_button_label", None)
        if update_scan_label is None:
            host.start_btn.setText("开始扫描")
        else:
            update_scan_label()
        host.start_btn.setEnabled(True)
        host.width_combo.setEnabled(True)
        if hasattr(host, "monitor_btn"):
            host.monitor_btn.setText("开始监控")
        if hasattr(host, "mode_label"):
            host.mode_label.setText("●  手动扫描")
        host.monitor_action.setText("开始监控")
        host.tray.setToolTip("鑫盈通达 FPC 工程自检工具")
        host._hide_loading()
        host.statusBar().showMessage("监控已停止")

    # ------------------------------------------------------------ 定时快照
    def tick(self) -> None:
        """GUI 定时器只负责调度；枚举/差异计算都在 MonitorScanWorker 中。"""
        host = self._host
        if host._shutting_down or not self.active:
            return
        if self._scans.busy:
            return
        root = host.path_edit.text().strip()
        if not root:
            return
        worker = MonitorScanWorker(
            root,
            known=self.state.known_copy(),
            pending=self.state.pending_copy(),
            scan_id=self._scans.next_scan_id(),
            connector_mode=self._connector_mode(),
        )
        self._scans.launch(worker, "monitor-tick", self.on_snapshot, self.on_failed)

    def on_prime(self, scan_id: int, bundle) -> None:
        host = self._host
        self._scans.finish()
        if scan_id != self._scans.active_scan or not self.active or host._shutting_down:
            return
        snapshot = getattr(bundle, "snapshot", {}) if bundle is not None else {}
        diagnostics = getattr(bundle, "diagnostics", None) if bundle is not None else None
        baseline_known = getattr(bundle, "baseline_known", None) if bundle is not None else None
        if baseline_known is None:
            # 兼容旧结果对象；正常路径由后台线程算好基线。
            recent = prime_state(self.state, snapshot)
        else:
            self.state.known = dict(baseline_known)
            self.state.pending = dict(getattr(bundle, "baseline_pending", {}) or {})
            recent = int(getattr(bundle, "recent_count", len(self.state.pending)))
        root = host.path_edit.text().strip()
        host._results.clear()
        update_badges = getattr(host, "_update_count_badges", None)
        if update_badges is not None:
            update_badges()
        host.preview.clear()
        self.first_tick_done = False
        self._timer.start()
        host.statusBar().showMessage(self.status_text())
        self._show_diagnostics(diagnostics)
        host.tray.setToolTip(f"监控中：{root}")
        host._tray_balloon("已开始常驻监控", "只检查新文件；历史资料不重复扫描。",
                           QSystemTrayIcon.Information, 3000)
        if recent:
            host._show_loading(f"发现 {recent} 个最近文件，正在确认…")
        else:
            host._hide_loading()
        # 立即做第二张快照，对最近文件做“连续两次一致”的稳定性确认。
        QTimer.singleShot(0, self.tick)

    def on_failed(self, scan_id: int, message: str) -> None:
        host = self._host
        kind = self._scans.task_kind
        self._scans.finish()
        if scan_id != self._scans.active_scan or host._shutting_down:
            return
        if not self.active:
            return
        if kind == "monitor-prime":
            self.stop()
            host.statusBar().showMessage(f"准备监控失败：{message}")
            host._tray_balloon("监控启动失败", message, QSystemTrayIcon.Warning, 5000)
            return
        if not self.first_tick_done:
            self.first_tick_done = True
            host._hide_loading()
            host.summary.setText("监控中，等待重试…")
        host.statusBar().showMessage(f"监控检查失败，稍后重试：{message}")

    def on_snapshot(self, scan_id: int, bundle) -> None:
        host = self._host
        self._scans.finish()
        if scan_id != self._scans.active_scan or not self.active or host._shutting_down:
            return
        plan = getattr(bundle, "plan", None) if bundle is not None else None
        diagnostics = getattr(bundle, "diagnostics", None) if bundle is not None else None
        if plan is None:
            self._show_diagnostics(diagnostics)
            return
        self.state.apply_plan(plan)
        first = not self.first_tick_done
        self.first_tick_done = True
        if plan.items:
            if first:
                host._show_loading(f"正在检查 {len(plan.items)} 个文件…")
                host.summary.setText("正在检查最近文件…")
            else:
                host.statusBar().showMessage(f"发现 {len(plan.items)} 个新文件，检查中…")
            notify = not first
            if not self.start_incremental(plan.items, plan.stamps, notify=notify):
                # 旧 Worker 线程还没真正退出：排队等线程收尾后立即重试，不丢这次检查。
                self._deferred = (list(plan.items), dict(plan.stamps), notify, 0)
                QTimer.singleShot(50, self._retry_deferred)
        elif first:
            host._hide_loading()
            if self.state.pending:
                host.summary.setText("监控中，等待文件稳定…")
                host.preview.setText("监控中，等待文件稳定…")
            else:
                host.summary.setText("监控中，等待新文件…")
                host.preview.setText("监控中，等待新文件…")
        self._show_diagnostics(diagnostics)

    def _retry_deferred(self) -> None:
        """被 busy 拒绝的增量检查，在旧线程退出后重试（最多约 5 秒）。"""
        deferred = self._deferred
        if deferred is None:
            return
        host = self._host
        if not self.active or host._shutting_down:
            self._deferred = None
            return
        items, stamps, notify, retries = deferred
        if self.start_incremental(items, stamps, notify):
            self._deferred = None
            return
        if retries >= 100:
            self._deferred = None
            host.statusBar().showMessage("监控检查未能启动，稍后重试")
            return
        self._deferred = (items, stamps, notify, retries + 1)
        QTimer.singleShot(50, self._retry_deferred)

    # ------------------------------------------------------------ 增量检查
    def start_incremental(self, items, stamps, notify: bool = True) -> bool:
        host = self._host
        if self._scans.busy or host._shutting_down:
            return False
        self.queued_stamps = dict(stamps)
        self.notify_on_results = bool(notify)
        worker = Worker(items=items, connector=bool(host.ship_combo.currentData()),
                        preview_dir=str(host._preview_dir), scan_id=self._scans.next_scan_id(),
                        board_width=self._board_width)
        return self._scans.launch(worker, "incremental",
                                  self.on_incremental_done, self.on_incremental_failed)

    def on_incremental_done(self, scan_id: int, results) -> None:
        host = self._host
        queued = self.queued_stamps
        self.queued_stamps = {}
        notify = self.notify_on_results
        self._scans.finish()
        if scan_id != self._scans.active_scan or not self.active or host._shutting_down:
            return
        results = list(results or [])
        by_path = {str(r.path): r for r in results}
        for key, stamp in queued.items():
            result = by_path.get(key)
            # 只有检查成功（ok / bad）才写 known；error 留在 pending 下一轮重试。
            if result is not None and result.status != "error":
                self.state.mark_checked(key, stamp)
        host._hide_loading()
        if results:
            host._results.append(results, incremental=True)
            update_badges = getattr(host, "_update_count_badges", None)
            if update_badges is not None:
                update_badges()
            host.statusBar().showMessage(self.status_text())
        else:
            host.summary.setText("监控中，等待新文件…")
        if notify:
            host._notify_bad_results(results)
            errors = [r for r in results if getattr(r, "status", "") == "error"]
            if errors:
                # 读取/解析失败单独用气泡提醒；一次扫描最多一条，绝不弹模态框。
                host._tray_balloon(
                    "监控读取失败",
                    f"发现读取失败：{len(errors)} 个文件",
                    QSystemTrayIcon.Warning, 8000)

    def on_incremental_failed(self, scan_id: int, message: str) -> None:
        host = self._host
        self.queued_stamps = {}
        self._scans.finish()
        if scan_id != self._scans.active_scan or not self.active or host._shutting_down:
            return
        # 保持 pending 不动，下一轮快照稳定后会再次检查。
        if not self.first_tick_done:
            self.first_tick_done = True
            host._hide_loading()
            host.summary.setText("监控中，等待重试…")
        host.statusBar().showMessage(f"检查失败，稍后重试：{message}")
