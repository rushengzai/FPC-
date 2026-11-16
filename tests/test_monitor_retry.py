"""监控增量在旧线程清理窗口期被 busy 拒绝时的排队重试（回归用）。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from ui.monitor_service import MonitorService


class _FakeScans:
    def __init__(self):
        self.busy = True
        self.active_scan = 1
        self.task_kind = ""
        self.launched = None
        self._next = 1

    def next_scan_id(self):
        self._next += 1
        return self._next

    def launch(self, worker, kind, on_ok, on_fail):
        if self.busy:
            return False
        self.launched = (worker, kind)
        self.busy = True
        return True

    def finish(self):
        pass

    def invalidate_active_scan(self):
        pass

    def request_interruption(self):
        pass


class _FakeHost:
    def __init__(self):
        self._shutting_down = False
        self.status_msgs = []
        self.summary = SimpleNamespace(setText=lambda t: None)
        self.preview = SimpleNamespace(setText=lambda t: None)
        self.ship_combo = SimpleNamespace(currentData=lambda: False)
        self._preview_dir = "x"

    def statusBar(self):
        return SimpleNamespace(showMessage=lambda m: self.status_msgs.append(m))

    def _show_loading(self, m):
        pass

    def _hide_loading(self):
        pass


class TestMonitorDeferredRetry(unittest.TestCase):
    def _make(self):
        scans = _FakeScans()
        host = _FakeHost()
        svc = MonitorService(host, scans, SimpleNamespace(interval=lambda: 10000))
        svc.active = True
        svc.state = SimpleNamespace(apply_plan=lambda p: None, pending={})
        return svc, scans

    def test_busy_rejection_queues_incremental(self):
        svc, scans = self._make()
        bundle = SimpleNamespace(plan=SimpleNamespace(items=["a"], stamps={"a": (1, 2)}))
        svc.on_snapshot(1, bundle)
        self.assertIsNotNone(svc._deferred)
        self.assertIsNone(scans.launched)

    def test_retry_succeeds_after_thread_exits(self):
        svc, scans = self._make()
        svc._deferred = (["a"], {"a": (1, 2)}, True, 0)
        svc._retry_deferred()
        self.assertIsNotNone(svc._deferred)  # 线程未退出，继续等待
        scans.busy = False
        svc._retry_deferred()
        self.assertIsNotNone(scans.launched)
        self.assertIsNone(svc._deferred)

    def test_stop_clears_deferred(self):
        svc, scans = self._make()
        svc._deferred = (["a"], {}, True, 0)
        svc.active = False
        svc._retry_deferred()
        self.assertIsNone(svc._deferred)

    def test_deferred_gives_up_after_limit(self):
        svc, scans = self._make()
        svc._deferred = (["a"], {}, True, 100)
        scans.busy = True
        svc._retry_deferred()
        self.assertIsNone(svc._deferred)
        self.assertTrue(any("未能启动" in m for m in svc._host.status_msgs))


if __name__ == "__main__":
    unittest.main()
