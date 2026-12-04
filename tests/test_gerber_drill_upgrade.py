"""Gerber/钻带升级功能的接口与联动回归测试。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ezdxf

from core import checks
from core.checks import board_array
from core.scanner import collect_models
from core.service import (
    _dxf_board_size_for_model,
    _result_cache,
    _result_cache_key,
    check_items,
)


def _corner_pins(width, height):
    return [(2.5, 2.5), (2.5 + width, 2.5),
            (2.5 + width, 2.5 + height), (2.5, 2.5 + height)]


def _write_pin_dxf(path, pins):
    doc = ezdxf.new()
    for x, y in pins:
        doc.modelspace().add_circle((x, y), radius=1.005)
    doc.saveas(path)
    return doc


def _write_pin_drill(path, pins):
    lines = ["M48", "METRIC,TZ", ";FILE_FORMAT=3:3", "T1C2.010", "%", "T1"]
    lines.extend(f"X{x:.3f}Y{y:.3f}" for x, y in pins)
    path.write_text("\n".join(lines + ["M30", ""]), encoding="ascii")


def _write_character_gerber(path, line_width, y_scale=1.0):
    def point(x, y, operation):
        return f"X{round(x * 1000000)}Y{round(y * y_scale * 1000000)}D{operation:02d}*"

    lines = ["%FSLAX36Y36*%", "%MOMM*%", f"%ADD10C,{line_width:.4f}*%", "D10*"]
    for x, y, dx, dy in ((0, 0, 10, 10), (260, 0, -10, 10),
                         (260, 487, -10, -10), (0, 487, 10, -10)):
        lines.extend((point(x, y, 2), point(x + dx, y, 1),
                      point(x, y, 2), point(x, y + dy, 1)))
    lines.extend((point(5, 5, 3), point(255, 482, 3), "M02*", ""))
    path.write_text("\n".join(lines), encoding="ascii")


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
    def test_long_board_spans_with_and_without_guide_and_after_rotation(self):
        corners = _corner_pins(245.0, 472.0)
        guided = corners + [(15.5, 2.5)]
        rotated = [(-y, x) for x, y in guided]
        with tempfile.TemporaryDirectory() as td:
            for name, pins in (("unguided", corners), ("guided", guided),
                               ("rotated", rotated)):
                with self.subTest(name=name):
                    dxf = Path(td) / f"{name}.dxf"
                    doc = _write_pin_dxf(dxf, pins)
                    self.assertEqual(checks.pin_spans(pins), (245.0, 472.0))
                    self.assertEqual(_dxf_board_size_for_model([dxf]), (250.0, 477.0))
                    if name == "unguided":
                        width, evidence, state = board_array._board_width_from_pins(doc)
                        self.assertEqual((width, state), (250.0, "ok"), evidence)

    def test_short_and_square_board_spans(self):
        for height in (85.0, 245.0):
            with self.subTest(height=height):
                self.assertEqual(checks.pin_spans(_corner_pins(245.0, height)),
                                 (245.0, height))

    def test_long_board_drill_checks_y_span(self):
        cases = (
            ("LOT F01.DRL", 472.000, None),
            ("LOT F02.DRL", 472.140, "高边定位孔跨度异常：实测 472.140mm"),
            ("LOT F03Y+5.0.DRL", 472.236, None),
            ("LOT F04Y+5.0.DRL", 472.000, "实测 X+0.00/Y+0.00 万分比"),
        )
        with tempfile.TemporaryDirectory() as td:
            for name, height, error_text in cases:
                with self.subTest(name=name):
                    path = Path(td) / name
                    _write_pin_drill(path, _corner_pins(245.0, height))
                    issues, evidence = checks.check_drill(
                        path, [path], board_width=250.0, ref_board_size=(250.0, 477.0),
                    )
                    if error_text is None:
                        self.assertEqual(issues, [])
                        if "Y+5.0" in name:
                            self.assertIn("实测 X+0.00/Y+5.00 万分比", evidence)
                    else:
                        self.assertEqual([issue.rule for issue in issues], ["ratio"])
                        self.assertIn(error_text, issues[0].message)

    def test_1to1_drill_ignores_tool_check_hole_outside_pin_rect(self):
        bottom_holes = [(2.5, 2.5), (247.5, 2.5), (15.5, 2.5), (55.752, 2.351)]
        reference_pins = bottom_holes + [(247.5, 310.5), (2.5, 310.5)]
        self.assertEqual(checks.pin_spans(reference_pins), (245.0, 308.0))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dxf = root / "board.dxf"
            _write_pin_dxf(dxf, reference_pins)

            with self.subTest(reference="DXF"):
                self.assertEqual(_dxf_board_size_for_model([dxf]), (250.0, 313.0))

            for name, top_y, expected_rules in (
                ("LOT F01.DRL", 310.500, []),
                ("LOT F02.DRL", 310.580, ["ratio"]),
            ):
                with self.subTest(top_y=top_y):
                    path = root / name
                    holes = bottom_holes + [(247.5, top_y), (2.5, top_y)]
                    _write_pin_drill(path, holes)

                    issues, _ = checks.check_drill(
                        path, [path], board_width=250.0, ref_board_size=(250.0, 313.0),
                    )

                    self.assertEqual([issue.rule for issue in issues], expected_rules, issues)
                    if expected_rules:
                        self.assertIn("308.080mm", issues[0].message)


class TestLongBoardCharacterGerber(unittest.TestCase):
    def test_long_board_1to1_uses_dxf_size_and_ignores_mark_line_width(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dxf = root / "LOT-gko.dxf"
            _write_pin_dxf(dxf, _corner_pins(245.0, 472.0))
            ref_size = _dxf_board_size_for_model([dxf])
            for name in ("LOT-gto.gbr", "LOT-gbo.gbr"):
                for line_width in (0.0001, 0.10):
                    with self.subTest(name=name, line_width=line_width):
                        path = root / name
                        _write_character_gerber(path, line_width)
                        issues, evidence = checks.check_board_gerber(
                            path, board_width=250.0, ref_board_size=ref_size,
                        )
                        self.assertEqual(issues, [])
                        self.assertIn("涨缩核验一致（声明 1:1，实测 X+0.00/Y+0.00 万分比）", evidence)

    def test_long_board_1to1_detects_actual_y_expansion(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "LOT-gto.gbr"
            _write_character_gerber(path, line_width=0.10, y_scale=1.0005)
            issues, _ = checks.check_board_gerber(
                path, board_width=250.0, ref_board_size=(250.0, 477.0),
            )
            self.assertEqual([issue.rule for issue in issues], ["ratio"])
            self.assertIn("实测 X+0.00/Y+5.00", issues[0].message)


if __name__ == "__main__":
    unittest.main()
