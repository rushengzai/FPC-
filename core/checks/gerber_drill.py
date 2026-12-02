"""Gerber 整板检查与钻孔比例检查。"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import config
from ..models import Issue
from .dxf_io import (
    RATIO_RE,
    _as_transient,
    _ensure_readable,
    _parse_error,
    _unsupported_detail,
)


# ------------------------------------------------------------------ 4 整板（Gerber）
def _gerber_fast_bbox(g):
    """在对象本地单位下直接聚合 Gerber 包围盒，避免 gerbonara 的逐对象单位换算。

    为什么这样算：gerbonara.bounding_box(unit=MM) 会把每个对象展开成 primitive 再逐个
    换算成 MM，47 万个对象要 4.9s；本函数按对象类型用 O(1) 标量公式在 native 单位下
    求并集，最后只对 4 个标量各换算一次，12 个真实 gerber 实测与 gerbonara 完全一致。

    语义必须与 gerbonara 完全一致，否则整板宽度判定口径会变：
    - 对全部对象求并集，包含 clear 极性对象；gerbonara 的 bounding_box 本来就忽略极性，
      这里同样不区分。
    - 只有“恰好一个非 None 单位”时才走快速路径；空文件、混合单位、无单位一律返回
      None，由调用方回退原算法（现有 try/except 与错误文案保持不变）。
    - 表外组合（旋转矩形、obround、polygon、宏光圈、ExcellonTool、未知类型等）逐个
      回退 obj.bounding_box()（native 单位）参与并集；回退是内部安全网，不产生用户
      可见错误。
    - Arc 必须复现 gerbonara.graphic_primitives.Arc.bounding_box 的实际算法：两端点
      先沿半径外扩 r 得到两个端点圆，再对外扩后的端点调用 arc_bounds，最后取并集。
      直接对原始端点 arc_bounds 后四边各 ±r 会比 gerbonara 大出至多 r——弧线单独
      决定板宽时会把“单 PCS”误判成整板，所以这里照抄其外扩方式，保证 1e-6 等价。

    返回 ((xmin, ymin), (xmax, ymax))（MM），或 None 表示走原路径。
    """
    from gerbonara import graphic_primitives as gp
    from gerbonara.utils import MM, arc_bounds

    units = {obj.unit for obj in g.objects}
    if len(units) != 1:
        return None
    unit = units.pop()
    if unit is None:
        return None

    xmin = ymin = xmax = ymax = None
    for obj in g.objects:
        kind = type(obj).__name__
        aperture = getattr(obj, "aperture", None)
        ap_kind = type(aperture).__name__ if aperture is not None else ""
        box = None
        if kind == "Flash" and ap_kind == "CircleAperture":
            # 中心孔（hole_dia）只挖空内部，不影响外包围盒，忽略
            r = aperture.diameter / 2
            box = ((obj.x - r, obj.y - r), (obj.x + r, obj.y + r))
        elif kind == "Flash" and ap_kind == "RectangleAperture" and not aperture.rotation:
            w, h = aperture.w / 2, aperture.h / 2
            box = ((obj.x - w, obj.y - h), (obj.x + w, obj.y + h))
        elif kind == "Line" and ap_kind == "CircleAperture":
            r = aperture.diameter / 2
            box = ((min(obj.x1, obj.x2) - r, min(obj.y1, obj.y2) - r),
                   (max(obj.x1, obj.x2) + r, max(obj.y1, obj.y2) + r))
        elif kind == "Arc" and ap_kind == "CircleAperture":
            r = aperture.diameter / 2
            # gerbonara 的 Arc.cx/cy 是“圆心相对起点”的偏移，不是绝对圆心：
            # 半径 = 偏移模长；外扩沿“端点→绝对圆心”方向；arc_bounds 仍按相对圆心调用。
            arc_r = math.hypot(obj.cx, obj.cy)
            if arc_r <= 1e-12:
                box = obj.bounding_box()  # 退化弧：回退库自身算法
            elif math.hypot(obj.x2 - obj.x1, obj.y2 - obj.y1) <= 1e-9:
                # 起点与终点重合即整圆：G02/G03 都画完整圆环，
                # 范围 = 绝对圆心 ±（弧半径 + 光圈半径），不能按弧段端点算。
                cx_abs = obj.x1 + obj.cx
                cy_abs = obj.y1 + obj.cy
                box = ((cx_abs - arc_r - r, cy_abs - arc_r - r),
                       (cx_abs + arc_r + r, cy_abs + arc_r + r))
            else:
                ax1 = obj.x1 - obj.cx / arc_r * r
                ay1 = obj.y1 - obj.cy / arc_r * r
                dx = obj.x2 - (obj.x1 + obj.cx)
                dy = obj.y2 - (obj.y1 + obj.cy)
                ax2 = obj.x2 + dx / arc_r * r
                ay2 = obj.y2 + dy / arc_r * r
                # arc_bounds 的圆心是“相对起点”的偏移；起点已沿径向外扩 r，圆心偏移要
                # 跟着修正，否则绝对圆心会偏一个光圈半径，弧段极值点算错。
                cx_abs = obj.x1 + obj.cx
                cy_abs = obj.y1 + obj.cy
                (bx0, by0), (bx1, by1) = arc_bounds(
                    ax1, ay1, ax2, ay2, cx_abs - ax1, cy_abs - ay1, obj.clockwise)
                box = ((min(obj.x1 - r, obj.x2 - r, bx0), min(obj.y1 - r, obj.y2 - r, by0)),
                       (max(obj.x1 + r, obj.x2 + r, bx1), max(obj.y1 + r, obj.y2 + r, by1)))
        elif kind == "Region":
            box = gp.ArcPoly(obj.outline, obj.arc_centers).bounding_box()
        if box is None or box[0][0] is None:
            box = obj.bounding_box()  # 表外组合：native 单位回退
        bx0, by0 = box[0]
        bx1, by1 = box[1]
        xmin = bx0 if xmin is None else min(xmin, bx0)
        ymin = by0 if ymin is None else min(ymin, by0)
        xmax = bx1 if xmax is None else max(xmax, bx1)
        ymax = by1 if ymax is None else max(ymax, by1)

    if xmin is None:
        return None
    return ((MM.convert_from(unit, xmin), MM.convert_from(unit, ymin)),
            (MM.convert_from(unit, xmax), MM.convert_from(unit, ymax)))


def check_board_gerber(path: Path) -> tuple[list[Issue], str]:
    try:
        _ensure_readable(path)
    except OSError as exc:
        # 打开阶段的失败：临时 I/O，结果不写缓存，下一轮重试
        return [Issue("error", f"无法解析 Gerber：{exc}", error_kind="transient_io")], ""
    try:
        import gerbonara
        from gerbonara.utils import MM
        g = gerbonara.GerberFile.open(str(path))
        box = _gerber_fast_bbox(g)
        if box is None:
            box = g.bounding_box(unit=MM)
        (xmin, _ymin), (xmax, _ymax) = box
    except Exception as exc:
        return _parse_error(_as_transient(exc), "无法解析 Gerber"), ""
    width = xmax - xmin
    if width >= config.BOARD_MIN_WIDTH:
        return [], f"宽度 {width:.1f}mm，满足整板 {config.BOARD_MIN_WIDTH:.0f}mm 要求"
    return [Issue("board", f"只导出了单个 PCS（宽度 {width:.1f}mm）")], ""


# ------------------------------------------------------------------ 5 钻带比例
DRILL_HOLE_TOL = 0.02       # 逐孔比对：单孔允许偏差（mm），方案 A 由工艺确认
DRILL_MATCH_RADIUS = 0.20   # 逐孔配对搜索半径（mm），超出即视为无法配对


@lru_cache(maxsize=64)
def _drill_scan_cached(path_str: str, _mtime_ns: int, _size: int):
    """读取一次钻孔文件，返回 (孔位, 包围盒, 无法提取坐标的对象统计)。

    孔位按 gerbonara 对象顺序返回，单位统一为 mm；包围盒仍由 gerbonara 按全部
    对象计算，保留 1:1 文件原有的 x 跨度判定口径。缓存键为路径 + mtime + size，
    比例文件或其 1:1 基准被修改后会自动失效。
    """
    import gerbonara
    from gerbonara.utils import MM
    g = gerbonara.ExcellonFile.open(path_str)
    holes = []
    unsupported = Counter()
    for obj in g.objects:
        cls = type(obj).__name__
        if cls == "Flash" and hasattr(obj, "x") and hasattr(obj, "y"):
            try:
                unit = getattr(obj, "unit", None)
                holes.append((float(MM.convert_from(unit, obj.x)),
                              float(MM.convert_from(unit, obj.y))))
            except Exception:
                unsupported[f"{cls}(坐标读取失败)"] += 1
            continue
        # 槽孔等非 Flash 对象无法作为圆孔参与逐孔比对，明确记账而不是静默跳过
        unsupported[cls] += 1
    bbox = g.bounding_box(unit=MM)
    if bbox is not None:
        (xmin, ymin), (xmax, ymax) = bbox
        bbox = (float(xmin), float(ymin), float(xmax), float(ymax))
    return tuple(holes), bbox, tuple(sorted(unsupported.items()))


def _drill_scan(path: Path):
    st = path.stat()
    return _drill_scan_cached(str(path), st.st_mtime_ns, st.st_size)


def _is_ratio_file(name: str) -> bool:
    return bool(RATIO_RE.search(name))


def _drill_lot(name: str) -> str:
    """取料号：去掉比例标记后、第一个空格前的部分（大小写不敏感）。"""
    stem = RATIO_RE.sub("", Path(name).stem).strip()
    m = re.match(r"(\S+)", stem)
    return (m.group(1) if m else stem).upper()


def _drill_base_stem(name: str) -> str:
    """去掉比例标记后的文件名主干，用于优先选择同名 1:1 文件。"""
    return RATIO_RE.sub("", Path(name).stem).strip().lower()


def _drl_root(path: Path) -> Path:
    """返回文件所属的 DRL 目录树根；文件名里没有 DRL 目录时退回所在目录。"""
    for parent in path.parents:
        if parent.name.lower() == "drl":
            return parent
    return path.parent


def _same_path(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return a == b


def _find_drill_base(path: Path, all_drill: list[Path]) -> Path | None:
    """在同一个 DRL 目录树里找同料号、非比例、非 FR4 的 1:1 钻带。"""
    lot = _drill_lot(path.name)
    stem = _drill_base_stem(path.name)
    root = _drl_root(path)
    candidates = []
    for other in all_drill or []:
        if _same_path(other, path):
            continue
        if _is_ratio_file(other.name) or "FR4" in other.name.upper():
            continue
        if _drill_lot(other.name) != lot:
            continue
        if _drl_root(other) != root:
            continue
        candidates.append(other)
    if not candidates:
        return None
    # 优先同目录、同名主干；再按路径排序，保证同一批文件里结果稳定
    candidates.sort(key=lambda p: (p.parent != path.parent,
                                   _drill_base_stem(p.name) != stem,
                                   str(p).lower()))
    return candidates[0]


def is_ratio_drill(name: str) -> bool:
    """文件名是否为涨缩比例钻带（X+2.0Y+5.0 形式）。"""
    return _is_ratio_file(name)


def drill_base_for(path: Path, all_drill) -> Path | None:
    """监控依赖用：比例钻带返回实际选中的 1:1 基准；非比例文件返回 None。"""
    if not _is_ratio_file(path.name):
        return None
    return _find_drill_base(path, list(all_drill))


def _unsupported_message(label: str, unsupported) -> str:
    total = sum(count for _kind, count in unsupported)
    return (f"无法判定：{label}含 {total} 个无法提取孔位坐标的对象"
            f"（{_unsupported_detail(unsupported)}），逐孔比对无法覆盖，需人工确认")


def _match_drill_holes(base_holes, ratio_holes, fx: float, fy: float):
    """把比例文件孔位与“1:1 孔位 × 涨缩系数”的期望坐标做一对一配对。

    匹配策略（方案 A）：
    1. 期望坐标以原点为基准：expected = (base_x * fx, base_y * fy)，不做平移/旋转；
       这与文件名 X+1.0Y+3.0（万分之一涨缩）的定义一致。
    2. 同序快速路径：两文件孔数相同且逐孔同序偏差都 ≤ DRILL_HOLE_TOL 时直接通过；
       真实 CAM 输出通常保持孔序，可避免不必要的匹配开销。
    3. 否则用 DRILL_MATCH_RADIUS 网格索引比例文件孔位，对每个期望点只取附近
       3×3 网格的候选，所有候选边按距离升序做全局贪心，一孔只配一次；这样
       孔序变化或局部重排也能正确配对。
    4. 配对半径内找不到的孔返回为“无法配对”，绝不静默丢弃。

    返回 (配对列表[(base_idx, ratio_idx, 偏差)], 无法配对的期望点列表,
          未使用的比例孔索引)。
    """
    expected = [(x * fx, y * fy) for x, y in base_holes]
    pairs = []
    if len(expected) == len(ratio_holes):
        same_order = [(i, i, math.hypot(ratio_holes[i][0] - expected[i][0],
                                        ratio_holes[i][1] - expected[i][1]))
                      for i in range(len(expected))]
        if all(d <= DRILL_HOLE_TOL for _bi, _ri, d in same_order):
            return same_order, [], []

    cell = DRILL_MATCH_RADIUS
    grid = defaultdict(list)
    for ri, (rx, ry) in enumerate(ratio_holes):
        grid[(int(math.floor(rx / cell)), int(math.floor(ry / cell)))].append(ri)

    edges = []
    for bi, (ex, ey) in enumerate(expected):
        gx = int(math.floor(ex / cell))
        gy = int(math.floor(ey / cell))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for ri in grid.get((gx + dx, gy + dy), ()):
                    rx, ry = ratio_holes[ri]
                    d = math.hypot(rx - ex, ry - ey)
                    if d <= DRILL_MATCH_RADIUS:
                        edges.append((d, bi, ri))
    edges.sort()
    used_base = set()
    used_ratio = set()
    for d, bi, ri in edges:
        if bi in used_base or ri in used_ratio:
            continue
        used_base.add(bi)
        used_ratio.add(ri)
        pairs.append((bi, ri, d))
    unpaired = [expected[i] for i in range(len(expected)) if i not in used_base]
    leftover = [i for i in range(len(ratio_holes)) if i not in used_ratio]
    return pairs, unpaired, leftover


def drill_ratio_factors(name: str) -> tuple[float, float] | None:
    """文件名里的涨缩比例：X+2.0Y+5.0 表示万分比 2.0 / 5.0，即 ×1.0002 / ×1.0005。"""
    m = RATIO_RE.search(name)
    if not m:
        return None
    try:
        return 1.0 + float(m.group(1)) / 10000.0, 1.0 + float(m.group(2)) / 10000.0
    except ValueError:
        return None


def check_drill(path: Path, all_drill: list[Path]) -> tuple[list[Issue], str]:
    name = path.name
    if "FR4" in name.upper():
        return [], ""  # 局部补强钻带不查比例（明细里标记为不适用）
    try:
        holes, bbox, unsupported = _drill_scan(path)
    except Exception as exc:
        return _parse_error(exc, "无法解析钻孔文件"), ""

    m = RATIO_RE.search(name)
    factors = drill_ratio_factors(name)
    if m and factors is None:
        return [Issue("error", f"无法判定：文件名里的涨缩比例无法解析（{m.group(0)}），需人工确认")], ""
    if not m:
        # 1:1 文件保留原规则：x 跨度必须在 244~250mm
        if bbox is None:
            return [Issue("error", "无法判定：钻孔文件里没有可识别的图形")], ""
        xmin, _ymin, xmax, _ymax = bbox
        w = xmax - xmin
        lo, hi = config.DRILL_1TO1_RANGE
        if lo <= w <= hi:
            return [], f"x 跨度 {w:.1f}mm，在 {lo:.0f}~{hi:.0f}mm 范围内"
        return [Issue("ratio", f"1:1 钻带比例不对（x 跨度 {w:.1f}mm，应在 {lo:.0f}~{hi:.0f}mm）")], ""

    # 比例文件：逐孔比对，任何不能完成比对的情况都必须明确报“无法判定”
    if unsupported:
        return [Issue("error", _unsupported_message("比例文件", unsupported))], ""
    if not holes:
        return [Issue("error", "无法判定：比例文件里没有可提取的孔位，需人工确认")], ""
    base = _find_drill_base(path, all_drill)
    if base is None:
        return [Issue("error",
                      f"无法判定：找不到同料号（{_drill_lot(name)}）的 1:1 钻带作基准，需人工确认")], ""
    try:
        base_holes, _base_bbox, base_unsupported = _drill_scan(base)
    except Exception as exc:
        return [Issue("error", f"无法判定：1:1 基准文件无法解析（{base.name}）：{exc}")], ""
    if base_unsupported:
        return [Issue("error", _unsupported_message(f"1:1 基准文件（{base.name}）", base_unsupported))], ""
    if not base_holes:
        return [Issue("error", f"无法判定：1:1 基准文件（{base.name}）里没有可提取的孔位")], ""
    if len(holes) != len(base_holes):
        return [Issue("error",
                      f"无法判定：孔数不一致（比例文件 {len(holes)}，1:1 基准 {len(base_holes)}），"
                      f"不能逐孔比对，需人工确认")], ""

    fx, fy = factors
    pairs, unpaired, leftover = _match_drill_holes(base_holes, holes, fx, fy)
    if unpaired or leftover:
        point = unpaired[0] if unpaired else holes[leftover[0]]
        return [Issue("error",
                      f"无法判定：有 {len(unpaired)} 个孔无法与 1:1 基准配对"
                      f"（比例文件多余 {len(leftover)} 个；配对半径 {DRILL_MATCH_RADIUS:.2f}mm），"
                      f"需人工确认（示例坐标 {point[0]:.3f},{point[1]:.3f}）",
                      [point])], ""

    ratio_text = f"符合 {m.group(0)} 比例（×{fx:.4f} / ×{fy:.4f}）"
    bad = [(bi, ri, d) for bi, ri, d in pairs if d > DRILL_HOLE_TOL]
    if not bad:
        return [], f"{ratio_text}，与全套钻带逐孔比对一致"
    bi, ri, d = max(bad, key=lambda t: t[2])
    bx, by = base_holes[bi]
    ex, ey = bx * config.DRILL_X_FACTOR, by * config.DRILL_Y_FACTOR
    rx, ry = holes[ri]
    return [Issue(
        "ratio",
        f"{ratio_text}；比例错误：逐孔比对 {len(bad)} 个孔偏差超过 {DRILL_HOLE_TOL:.2f}mm"
        f"（最大 {d:.3f}mm）；首个超差孔 基准({bx:.3f},{by:.3f}) "
        f"期望({ex:.3f},{ey:.3f}) 实际({rx:.3f},{ry:.3f})",
        [(rx, ry)])], ""
