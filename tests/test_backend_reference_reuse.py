"""层别参考与批内基准缓存隔离。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ezdxf

from core import checks, service


class TestReferenceReuse(unittest.TestCase):
    def test_top_reference_fallback_reports_top_rule_in_both_size_paths(self):
        points = [(0, 0), (1, 0), (3, 0), (0, 1), (2, 1), (4, 1), (0, 2),
                  (1, 2), (3, 2), (5, 2), (0, 3), (2, 3), (4, 3), (1, 4),
                  (3, 4), (5, 4), (0, 5), (2, 5), (4, 5), (5, 6)]
        doc = ezdxf.new()
        for x, y in points:
            doc.modelspace().add_circle((x, y), 0.2)
        band = {"points": points, "bbox": (0, 0, 5, 6)}
        for extra in ([], [points[0]]):
            for mirrored in (False, True):
                ref = checks._transform_points(points + extra, mirrored, 0)
                with self.subTest(extra=len(extra), mirrored=mirrored), mock.patch.object(
                        checks, "_classify_glyph_orientation", return_value=None):
                    issues, evidence = checks._bottom_glyph_mirror_from_doc(doc, ref, "顶层", text_bands=[band])
                    if mirrored:
                        self.assertEqual(issues, [])
                        self.assertIn("顶层字形正常", evidence)
                        self.assertNotIn("已镜像", evidence)
                    else:
                        self.assertEqual([i.rule for i in issues], ["ct_text_mirror"])
                        self.assertIn("顶层字形被镜像", issues[0].message)
                        self.assertEqual(issues[0].points, [(2.5, 3.0)])

    def test_layer_pairs_preserve_model_words(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for model in ("contact", "product", "inspect"):
                for left, right in (("ct", "cb"), ("ym1", "ym2"), ("ym-1", "ym-2")):
                    paths = [root / f"{model}-{side}.dxf" for side in (left, right)]
                    for path in paths:
                        path.touch()
                    for a, b in (paths, paths[::-1]):
                        with mock.patch.object(checks, "load_dxf", return_value=(object(), None)), mock.patch.object(
                                checks, "_marker_centers", return_value=[(0, 0)] * checks.TEXT_CIRCLE_MIN):
                            _, key = service._paired_glyph_reference(a)
                        self.assertEqual(key[1], str(b))

    def test_same_model_and_version_use_directory_specific_board_size(self):
        with tempfile.TemporaryDirectory() as td:
            items = []
            sources = []
            for width in (250, 260):
                root = Path(td) / str(width) / "M1" / "A0"
                for folder in ("JG", "GERBER"):
                    (root / folder).mkdir(parents=True)
                source = root / "JG" / "M1-gko.dxf"
                doc = ezdxf.new()
                for x in (2.5, width - 2.5):
                    for y in (2.5, 302.5):
                        doc.modelspace().add_circle((x, y), 1)
                doc.saveas(source)
                sources.append(source)
                path = root / "GERBER" / "M1-gto.gbr"
                path.touch()
                jg = ("M1", "A0", source, "jg", [])
                gerber = ("M1", "A0", path, "gerber", [])
                items.extend((jg, gerber) if width == 250 else (gerber, jg))
            with mock.patch.object(checks, "check_board_gerber", return_value=([], "ok")) as check, mock.patch.object(
                    checks, "load_dxf", wraps=checks.load_dxf) as loads:
                results = service.check_items(items)
            self.assertTrue(all(result.status != "error" for result in results))
            self.assertEqual([call.kwargs["ref_board_size"] for call in check.call_args_list],
                             [(250.0, 305.0), (260.0, 305.0)])
            self.assertCountEqual([call.args[0] for call in loads.call_args_list], sources)

    def test_reference_cache_evicts_least_recently_used(self):
        for cache in (service._pair_ref_cache, service._board_ref_cache):
            cache.clear()
            self.addCleanup(cache.clear)
            for index in range(128):
                service._reference_put(cache, index, [])
            self.assertEqual(service._reference_get(cache, 0), [])
            service._reference_put(cache, 128, [])
            self.assertEqual(len(cache), 128)
            self.assertIn(0, cache)
            self.assertNotIn(1, cache)

    def test_jg_mirror_and_text_checks_share_one_band_scan(self):
        doc = ezdxf.new()
        doc.modelspace().add_line((-250, 0), (-1, 0))
        with mock.patch.object(checks, "_find_text_bands_from_buckets",
                               wraps=checks._find_text_bands_from_buckets) as bands:
            _, details = service._jg_checks(doc, Path("M-cb.dxf"), False)
        self.assertEqual(bands.call_count, 1)
        self.assertTrue(any(detail.name == "底层镜像" and detail.verdict == "pass" for detail in details))
