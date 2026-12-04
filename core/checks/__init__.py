"""FPC 工艺检查的公开接口。"""

from . import board_array, connector, duplicates, dxf_io, geom, gerber_drill, mirror_text
from .board_array import check_board_dxf, check_board_doc, collect_pin, pins_from_doc
from .connector import check_connector, check_connector_doc
from .duplicates import check_duplicates, check_duplicate_doc
from .dxf_io import (
    FILL_TYPES, TransientReadError, load_dxf, sibling_dxf_names, layer_tokens, is_gko_name,
    is_transient_io_error, iter_entities, visible_points, bbox, parse_error,
    ensure_gerbonara_moire_support,
)
from .gerber_drill import (
    check_board_gerber, check_drill, is_fr4_drill, parse_drill_ratio, parse_gerber_ratio,
    drill_ratio_factors, pin_spans,
)
from .mirror_text import (
    TEXT_CIRCLE_MIN, check_solid, check_solid_doc, check_mirror, check_ct_mirror,
    check_position_mirror_doc, check_ct_text_mirror, check_text_mirror_doc,
    check_glyph_mirror_doc, check_board_orientation_doc, check_text_break,
    check_text_break_doc, text_geometry, marker_centers, find_text_bands, circle_features,
    x_region_label,
)

__all__ = [
    "board_array", "connector", "duplicates", "dxf_io", "geom", "gerber_drill",
    "mirror_text",
    "check_board_dxf", "check_board_doc", "collect_pin", "pins_from_doc",
    "check_connector", "check_connector_doc",
    "check_duplicates", "check_duplicate_doc",
    "FILL_TYPES", "TransientReadError", "load_dxf", "sibling_dxf_names", "layer_tokens",
    "is_gko_name", "is_transient_io_error", "iter_entities", "visible_points", "bbox",
    "parse_error", "ensure_gerbonara_moire_support",
    "check_board_gerber", "check_drill", "is_fr4_drill", "parse_drill_ratio",
    "parse_gerber_ratio", "drill_ratio_factors", "pin_spans",
    "TEXT_CIRCLE_MIN", "check_solid", "check_solid_doc", "check_mirror", "check_ct_mirror",
    "check_position_mirror_doc", "check_ct_text_mirror", "check_text_mirror_doc",
    "check_glyph_mirror_doc", "check_board_orientation_doc", "check_text_break",
    "check_text_break_doc", "text_geometry", "marker_centers", "find_text_bands",
    "circle_features", "x_region_label",
]
