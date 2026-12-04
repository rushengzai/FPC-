"""扫描线程的异常必须进入应用轮转日志。"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ui.scan_controller import Worker


class TestWorkerLogging(unittest.TestCase):
    def test_worker_failure_uses_application_logger(self):
        with tempfile.TemporaryDirectory() as td:
            worker = Worker(items=[], preview_dir=td, scan_id=17)
            failures = []
            worker.failed.connect(lambda job, message: failures.append((job, message)))
            with mock.patch("tempfile.gettempdir", return_value=td), mock.patch(
                    "ui.scan_controller.check_items", side_effect=ValueError("invalid scan")), self.assertLogs(
                        "FPCInspect.scan", level="ERROR") as logs:
                worker.run()
            self.assertEqual(failures, [(17, "ValueError: invalid scan")])
            self.assertEqual(logs.records[0].exc_info[0], ValueError)
            self.assertFalse((Path(td) / "fpc_inspect_error.log").exists())
