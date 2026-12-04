"""单图点阵字形手性与配对兜底回归测试。"""

import unittest
from unittest import mock

from core import checks
from core.checks import mirror_text


def _glyph_points(text):
    points = []
    x_offset = 0.0
    for char in text:
        pattern = mirror_text._GENESIS_5X7.get(char)
        if pattern is None:
            x_offset += 3.0
            continue
        for row, line in enumerate(pattern):
            for column, value in enumerate(line):
                if value == "#":
                    points.append((x_offset + column, 6 - row))
        x_offset += 6.0
    return points


def _band(points):
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return {
        "points": points,
        "bbox": (min(xs), min(ys), max(xs), max(ys)),
        "orientation": "horizontal",
        "radius": 0.2,
    }


class TestGlyphChirality(unittest.TestCase):
    def _check(self, points, reference=None, label="底层"):
        document = object()
        with mock.patch.object(mirror_text, "collect_visible_points", return_value=points), \
                mock.patch.object(mirror_text, "find_text_bands",
                                  return_value=[_band(points)]):
            return checks.check_glyph_mirror_doc(
                document, reference=reference, label=label)

    def test_mirrored_bottom_is_recognized_after_rotation_and_translation(self):
        source = _glyph_points("1S43433A0CBFK")
        for rotation in (0, 90, 180, 270):
            points = mirror_text._transform_points(source, True, rotation)
            points = [(x + 120.0, y - 45.0) for x, y in points]
            issues, evidence = self._check(points)
            self.assertEqual(issues, [])
            self.assertIn("点阵自识别", evidence)

    def test_mirrored_bottom_recognizes_the_genesis_six_variant(self):
        source = _glyph_points("2S43436A0-CB-FK")
        points = mirror_text._transform_points(source, True, 180)
        issues, evidence = self._check(points)
        self.assertEqual(issues, [])
        self.assertIn("点阵自识别", evidence)

    def test_top_normal_passes_and_mirrored_top_fails_with_marker(self):
        source = _glyph_points("1S43303A0CTFK")
        issues, _evidence = self._check(source, label="顶层")
        self.assertEqual(issues, [])

        mirrored = mirror_text._transform_points(source, True, 180)
        issues, evidence = self._check(mirrored, label="顶层")
        self.assertEqual([issue.rule for issue in issues], ["ct_text_mirror"])
        bbox = _band(mirrored)["bbox"]
        self.assertEqual(issues[0].points,
                         [((bbox[0] + bbox[2]) / 2.0,
                           (bbox[1] + bbox[3]) / 2.0)])
        self.assertEqual(evidence, "")

    def test_symmetric_string_requires_manual_review_at_band_center(self):
        points = _glyph_points("0H8X0")
        issues, evidence = self._check(points)
        self.assertEqual([issue.rule for issue in issues], ["error"])
        self.assertEqual(evidence, "")
        center = ((_band(points)["bbox"][0] + _band(points)["bbox"][2]) / 2.0,
                  (_band(points)["bbox"][1] + _band(points)["bbox"][3]) / 2.0)
        self.assertEqual(issues[0].points, [center])

    def test_rotated_pair_reference_is_used_when_self_identification_is_uncertain(self):
        reference = [
            (0, 0), (1, 0), (3, 0), (0, 1), (2, 1), (4, 1),
            (0, 2), (1, 2), (3, 2), (5, 2), (0, 3), (2, 3),
            (4, 3), (1, 4), (3, 4), (5, 4), (0, 5), (2, 5),
            (4, 5), (5, 6),
        ]
        points = mirror_text._transform_points(reference, True, 90)
        issues, evidence = self._check(points, reference=reference)
        self.assertEqual(issues, [])
        self.assertIn("参考字形", evidence)


if __name__ == "__main__":
    unittest.main()
