"""代码审查整改的行为回归。"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ezdxf
from PySide2.QtCore import QObject

from core import checks, service
from core.checks import connector
from core.models import Issue
from ui import status
from ui.scan_controller import ScanController


class TestReviewFixes(unittest.TestCase):
    def test_shutdown_timeout_logs_and_terminates(self):
        parent = QObject()
        controller = ScanController(parent)
        thread = controller._thread = mock.Mock()
        thread.wait.side_effect = [False, True]
        with self.assertLogs("FPCInspect.scan", "ERROR"):
            controller.wait_current_task(10)
        thread.terminate.assert_called_once_with()

    def test_shallow_edge_text_needs_independent_reference(self):
        doc = ezdxf.new()
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (240, 0), (240, 200)])
        for i in range(40):
            msp.add_circle((60 + (i // 8) * 4 + i % 2 * 0.5, 195 + (i % 8 // 2) * 0.5), 0.2)
        issues, _ = checks.check_glyph_mirror_doc(doc)
        self.assertEqual(issues[0].rule, "error")
        self.assertIn("人工复核", issues[0].message)

    def test_merged_ambiguity_uses_flag(self):
        doc = ezdxf.new()
        for idx, layer in enumerate(("gko1", "gko2")):
            doc.layers.new(layer)
            doc.modelspace().add_line((5.2 * idx, 0), (5.2 * idx + 5, 0),
                                      dxfattribs={"layer": layer})
        with mock.patch.object(connector, "_merged_connector_groups", return_value=([], [], True)):
            self.assertTrue(connector._merged_connector_from_doc(doc, Path("gko.dxf"))[2])
        custom = [Issue("connector", "多个候选")]
        with mock.patch.object(connector, "_merged_connector_from_doc", return_value=(custom, "", True)):
            self.assertEqual(checks.check_connector_doc(doc, gko_path=Path("gko.dxf")), (custom, ""))

    def test_rule_exception_is_logged_reviewed_and_retried(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "board.gbr"
            path.touch()
            item = [("model", "A0", path, "gerber", [])]
            with mock.patch.object(checks, "check_board_gerber", side_effect=RuntimeError("boom")) as rule:
                with self.assertLogs("core.service", "ERROR") as logs:
                    for _ in range(2):
                        result = service.check_items(item)[0]
                self.assertIsNotNone(logs.records[0].exc_info)
                self.assertEqual(rule.call_count, 2)
            self.assertEqual(result.status, "error")
            self.assertEqual(status.file_status_text(result), "无法判定 · 需人工复核")

    def test_reference_failure_is_isolated_before_rule_dispatch(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "m-ct.dxf"
            path.touch()
            items = [("M", "A0", path, "jg", []),
                     ("M", "A0", path.with_suffix(".gbr"), "gerber", [])]
            with mock.patch.object(service, "_board_reference", side_effect=RuntimeError("reference")), \
                    mock.patch.object(checks, "check_board_gerber", return_value=([], "")), \
                    self.assertLogs("core.service", "ERROR"):
                bad, good = service.check_items(items)
            self.assertEqual(bad.issues[0].error_kind, "internal")
            self.assertEqual(good.status, "ok")
