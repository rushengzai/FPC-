"""Gerber/钻带升级功能的接口与联动回归测试。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ezdxf

from core import checks
from core.scanner import collect_models
from core.service import (
    _dxf_board_size_for_model,
    _result_cache,
    _result_cache_key,
    check_items,
)


class TestRatioParsing(unittest.TestCase):
    def test_drill_ratio_supports_signed_and_single_axis_tokens(self):
        cases = {
            "LOT F01X+1.0Y+3.0.DRL": (1.0, 3.0, "X+1.0Y+3.0"),
            "LOT F01X-1.5.DRL": (-1.5, 0.0, "X-1.5"),
            "LOT F01Y-2.DRL": (0.0, -2.0, "Y-2"),
            "LOT YM-1.DRL": None,
        }
        for name, expected in cases.items():
            self.assertEqual(checks.parse_drill_ratio(name), expected, name)

    def test_gerber_ratio_supports_explicit_and_compact_forms(self):
        self.assertEqual(checks.parse_gerber_ratio("2P-gbo-4-8.gbr"),
                         (-4.0, -8.0, "-4-8"))
        self.assertEqual(checks.parse_gerber_ratio("2P-gbo-y-2.gbr"),
                         (0.0, -2.0, "y-2"))
        self.assertEqual(checks.parse_gerber_ratio("2P-gboY-2.gbr"),
                         (0.0, -2.0, "Y-2"))
        self.assertEqual(checks.parse_gerber_ratio("2P-gtoX-4Y-8.gbr"),
                         (-4.0, -8.0, "X-4Y-8"))
        self.assertEqual(checks.parse_gerber_ratio("2P-gto.gbr"), None)


class TestGerberCollectionAndCache(unittest.TestCase):
    def test_gko_gtl_and_gbl_are_excluded_from_collection(self):
        with tempfile.TemporaryDirectory() as td:
            gerber = Path(td) / "M1" / "A0" / "GERBER"
            gerber.mkdir(parents=True)
            for name in ("gko-gtl.gbr", "2S43436A0-gko-gbl.gbr",
                         "2S43436A0-gtl.gbr", "2S43436A0-gto.gbr"):
                (gerber / name).write_text("", encoding="ascii")

            models = collect_models(Path(td))

            self.assertEqual(len(models), 1)
            self.assertEqual(
                {path.name for path in models[0].gerber},
                {"2S43436A0-gtl.gbr", "2S43436A0-gto.gbr"},
            )

    def test_gerber_cache_key_changes_with_board_width_and_reference(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "board.gbr"
            path.write_text("G04 test*\n", encoding="ascii")
            base = ("M1", "A0", path, "gerber", False, None, None, None)
            key_250 = _result_cache_key(*base, board_width=250.0,
                                         ref_board_size=(250.0, 350.0))
            key_260 = _result_cache_key(*base, board_width=260.0,
                                         ref_board_size=(250.0, 350.0))
            key_ref = _result_cache_key(*base, board_width=250.0,
                                        ref_board_size=(260.0, 350.0))

            self.assertNotEqual(key_250, key_260)
            self.assertNotEqual(key_250, key_ref)

    def test_check_items_forwards_board_width_and_does_not_reuse_old_gerber_cache(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "board.gbr"
            path.write_text("G04 test*\n", encoding="ascii")
            item = [("M1", "A0", path, "gerber", [])]
            _result_cache.clear()
            try:
                with mock.patch.object(checks, "check_board_gerber",
                                       return_value=([], "ok")) as checker:
                    check_items(item, board_width=250.0)
                    check_items(item, board_width=260.0)

                self.assertEqual(checker.call_count, 2)
                self.assertEqual(checker.call_args_list[0].kwargs["board_width"], 250.0)
                self.assertEqual(checker.call_args_list[1].kwargs["board_width"], 260.0)
            finally:
                _result_cache.clear()


class TestDrillPinSpans(unittest.TestCase):
    def test_1to1_drill_ignores_tool_check_hole_outside_pin_rect(self):
        bottom_holes = [(2.5, 2.5), (247.5, 2.5), (15.5, 2.5), (55.752, 2.351)]
        reference_pins = bottom_holes + [(247.5, 310.5), (2.5, 310.5)]
        self.assertEqual(checks._pin_spans(reference_pins), (245.0, 308.0, 245.0))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            doc = ezdxf.new()
            for x, y in reference_pins:
                doc.modelspace().add_circle((x, y), radius=1.005)
            dxf = root / "board.dxf"
            doc.saveas(dxf)

            with self.subTest(reference="DXF"):
                self.assertEqual(_dxf_board_size_for_model([dxf]), (250.0, 313.0))

            for name, top_y, expected_rules in (
                ("LOT F01.DRL", 310.500, []),
                ("LOT F02.DRL", 310.580, ["ratio"]),
            ):
                with self.subTest(top_y=top_y):
                    path = root / name
                    holes = bottom_holes + [(247.5, top_y), (2.5, top_y)]
                    lines = ["M48", "METRIC,TZ", ";FILE_FORMAT=3:3", "T1C2.010", "%", "T1"]
                    lines.extend(f"X{x:.3f}Y{y:.3f}" for x, y in holes)
                    path.write_text("\n".join(lines + ["M30", ""]), encoding="ascii")

                    issues, _ = checks.check_drill(
                        path, [path], board_width=250.0, ref_board_size=(250.0, 313.0),
                    )

                    self.assertEqual([issue.rule for issue in issues], expected_rules, issues)
                    if expected_rules:
                        self.assertIn("308.080mm", issues[0].message)


if __name__ == "__main__":
    unittest.main()
