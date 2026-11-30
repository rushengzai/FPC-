"""预览画布比例回归测试。"""

import unittest

import ezdxf

from core.render import _figure_size


class TestPreviewFigureSize(unittest.TestCase):
    def test_tall_drawing_gets_a_tall_canvas(self):
        doc = ezdxf.new()
        doc.modelspace().add_lwpolyline([(0, 0), (10, 0), (10, 1000)])

        width, height = _figure_size(doc)

        self.assertLess(width, height)
        self.assertGreaterEqual(width, 4.0)
        self.assertLessEqual(height, 16.0)

    def test_empty_drawing_uses_safe_default_canvas(self):
        doc = ezdxf.new()

        self.assertEqual(_figure_size(doc), (8.0, 8.0))


if __name__ == "__main__":
    unittest.main()
