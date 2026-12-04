from __future__ import annotations

import hashlib
import logging
import re
import time
from collections import Counter, OrderedDict
from pathlib import Path

from . import checks
from .models import CHECK_NAMES, CheckDetail, FileResult, Issue
from .render import PREVIEW_DPI, render_dxf
from .scanner import collect_models, is_gko_name as _is_gko, layer_tokens as _layer_tokens

logger = logging.getLogger(__name__)


class ScanCancelledError(Exception):
    """扫描被用户主动取消时抛出，用于立即中止后续文件检查。"""


def _is_bottom(name: str) -> bool:
    """底层文件：CB、YM-2 或反面 EMI 文件。"""
    return _has_layer_token(name, {"cb", "ym2", "emi-bottom", "emi2"})


def _is_top(name: str) -> bool:
    """顶层文件：CT、YM-1 或正面 EMI 文件。"""
    return _has_layer_token(name, {"ct", "ym1", "emi-top", "emi1"})


def _has_layer_token(name: str, expected: set[str]) -> bool:
    return bool(_layer_tokens(name) & expected)


def _jg_full_scope(path: Path) -> bool:
    """电磁膜、覆盖膜和 GKO 保留完整 JG 检查，其余 JG 只检查重线。"""
    return _is_gko(path.stem) or _is_bottom(path.name) or _is_top(path.stem)


def _is_text_target(name: str) -> bool:
    """文字打散只检查 CT/CB/YM 四类 JG 文件（ym 覆盖 ym-1/ym1/ym-2/ym2）。"""
    return _is_bottom(name) or _is_top(name)


def _is_connector_target(path: Path, siblings: tuple | None = None) -> bool:
    """连片出货时只检查 gko2（或唯一的一个 gko），gko1 不检查。

    siblings 是调用方传入的同目录 DXF 文件名集合；同一批次内由
    checks.sibling_dxf_names 的缓存保证每个目录只枚举一次。
    """
    stem = path.stem.lower()
    if not _is_gko(stem):
        return False
    if "gko2" in _layer_tokens(stem):
        return True
    if "gko1" in _layer_tokens(stem):
        names = checks.sibling_dxf_names(path.parent) if siblings is None else siblings
        return not any("gko2" in _layer_tokens(n) for n in names)
    return True


def _combine_ct_issues(pos_issues: list[Issue], text_issues: list[Issue]) -> list[Issue]:
    """顶层镜像两条口径并行：都合格才合格，任一条不合格即不合格。

    两条结论不一致时，说明里要写清楚哪条判了镜像、哪条判了正常。
    """
    errors = [i for i in pos_issues + text_issues if i.rule == "error"]
    if errors:
        return errors
    if not pos_issues and not text_issues:
        return []
    points = []
    for issue in (pos_issues + text_issues):
        points.extend(issue.points[:1])
    if pos_issues and text_issues:
        message = "顶层镜像（两条口径均判定为镜像）：位置判定 - " + pos_issues[0].message + "；文字判定 - " + text_issues[0].message
    elif text_issues:
        message = "顶层镜像（位置判定正常，但文字判定为镜像）：" + text_issues[0].message
    else:
        message = "顶层镜像（文字判定正常，但位置判定为镜像）：" + pos_issues[0].message
    return [Issue("ct_mirror", message, points[:2])]


def _combine_bottom_issues(pos_issues: list[Issue], text_issues: list[Issue],
                           glyph=None) -> list[Issue]:
    """底层镜像两条口径并行：位置和文字都正常才算合格，任一条判未镜像即不合格。

    glyph 为字形证据 (issues, evidence)：不为 None 时按方案 A 以字形为准——
    字形正确则通过（位置只作提示），字形错误则不通过，证据不足的 error 直接透传。
    两条结论不一致时，说明里要写清楚哪条判了正常、哪条判了未镜像。
    无法解析、没有可识别图形这类“判定不了”的原始错误直接透传，不包装成镜像结论。
    """
    if glyph is not None:
        glyph_issues, _glyph_evidence = glyph
        if glyph_issues:
            return glyph_issues
        return []
    errors = [i for i in pos_issues + text_issues if i.rule == "error"]
    if errors:
        return errors
    if not pos_issues and not text_issues:
        return []
    points = []
    for issue in (pos_issues + text_issues):
        points.extend(issue.points[:1])
    if pos_issues and text_issues:
        message = ("底层镜像（两条口径均判定为未镜像）：位置判定 - " + pos_issues[0].message
                   + "；文字判定 - " + text_issues[0].message)
    elif text_issues:
        message = "底层镜像（位置判定正常，但文字判定未镜像）：" + text_issues[0].message
    else:
        message = "底层镜像（位置判定未镜像）：" + pos_issues[0].message
    return [Issue("mirror", message, points[:2])]


def _detail(name: str, issues: list[Issue], evidence: str = "", skip_reason: str = "") -> CheckDetail:
    """按四态口径生成一条检查项明细。"""
    if skip_reason:
        return CheckDetail(name, "skip", reason=skip_reason)
    if not issues:
        return CheckDetail(name, "pass", evidence=evidence or "通过")
    if any(i.rule == "error" for i in issues):
        return CheckDetail(name, "error", evidence=issues[0].message)
    return CheckDetail(name, "fail", evidence=issues[0].message)


def _parse_failure_checks(dxf_error, kind: str, path: Path | None = None) -> list[CheckDetail]:
    """解析失败：一条 error + 其余项 skip，不显示任何通过。"""
    if kind == "jg":
        if path is not None and not _jg_full_scope(path):
            names = [CHECK_NAMES["dup"]]
        else:
            names = [CHECK_NAMES["solid"], CHECK_NAMES["board"], CHECK_NAMES["dup"],
                     CHECK_NAMES["mirror"], CHECK_NAMES["ct_mirror"], CHECK_NAMES["text_break"],
                     CHECK_NAMES["connector"]]
    elif kind == "gerber":
        names = [CHECK_NAMES["gerber"]]
    else:
        names = [CHECK_NAMES["drill"]]
    details = [CheckDetail("文件解析", "error", evidence=f"无法解析文件：{dxf_error}")]
    details.extend(CheckDetail(n, "skip", reason="文件解析失败，未执行") for n in names)
    return details


_pair_ref_cache = OrderedDict()
_board_ref_cache = OrderedDict()
_PAIR_LAYER = re.compile(r"(?<![a-z0-9])(ym-?2|ym-?1|cb|ct)(?![a-z0-9])", re.I)
_PAIR_NAMES = {"ct": "cb", "cb": "ct", "ym1": "ym2", "ym2": "ym1",
               "ym-1": "ym-2", "ym-2": "ym-1"}


def _reference_get(cache, key):
    if key in cache:
        cache.move_to_end(key)
        return cache[key]
    return None


def _reference_put(cache, key, value):
    cache[key] = value
    cache.move_to_end(key)
    if len(cache) > 128:
        cache.popitem(last=False)


def _paired_glyph_reference(path: Path, load=None):
    """底层文件找同目录同料号的顶层配对文件，返回 (参考点云, 缓存键)。

    配对规则：ym-2 -> ym-1，cb -> ct，文件名大小写不敏感；只接受可解析、
    且含足够 0.2mm 文字小圆的配对文件。参考点云缓存按文件指纹失效。
    """
    stem = path.stem
    candidates = [stem[:m.start()] + _PAIR_NAMES[m.group().lower()] + stem[m.end():]
                  for m in _PAIR_LAYER.finditer(stem)]
    for cand in candidates:
        cand_path = None
        try:
            for p in path.parent.iterdir():
                if p.is_file() and p.stem.lower() == cand.lower() and p.suffix.lower() == path.suffix.lower():
                    cand_path = p
                    break
        except OSError as exc:
            logger.warning("无法枚举字形参考目录 %s：%s", path.parent, exc)
            continue
        if cand_path is None:
            continue
        try:
            st = cand_path.stat()
        except OSError as exc:
            logger.warning("无法读取字形参考状态 %s：%s", cand_path, exc)
            continue
        cache_key = (str(cand_path), st.st_mtime_ns, st.st_size)
        cached = _reference_get(_pair_ref_cache, cache_key)
        if cached is not None:
            return cached, ("pair",) + cache_key
        doc, error = (load or checks.load_dxf)(cand_path)
        if error is not None or doc is None:
            logger.warning("无法解析字形参考 %s：%s", cand_path, error)
            continue
        pts = checks._marker_centers(doc)
        if len(pts) < checks.TEXT_CIRCLE_MIN:
            continue
        _reference_put(_pair_ref_cache, cache_key, pts)
        return pts, ("pair",) + cache_key
    return None, None


def _board_reference(path: Path, load=None):
    """同目录同料号唯一 GKO 的非文字圆特征。

    返回 (features, cache_key, reason)；找不到唯一基准时 features 为 None，
    reason 写明具体原因，供明细说明“板向无法定向”。
    """
    low = path.stem.lower()
    model = re.split(r"[-_ ](?:cb|ct|ym|gko)", low, maxsplit=1)[0].strip("-_ ")
    gkos = []
    try:
        for p in path.parent.iterdir():
            if not p.is_file() or p.suffix.lower() != ".dxf":
                continue
            name = p.name.lower()
            if _is_gko(p.stem) and model and model in name:
                gkos.append(p)
    except OSError:
        return None, None, "同目录不可读，板向无法定向"
    if not gkos:
        return None, None, "同目录没有可配对的 GKO，板向无法定向"
    if len(gkos) != 1:
        return None, None, f"同目录有 {len(gkos)} 个 GKO，无法唯一配对，板向无法定向"
    gko = gkos[0]
    try:
        st = gko.stat()
    except OSError:
        return None, None, "GKO 状态不可读，板向无法定向"
    cache_key = (str(gko), st.st_mtime_ns, st.st_size)
    cached = _reference_get(_board_ref_cache, cache_key)
    if cached is None:
        doc, error = (load or checks.load_dxf)(gko)
        if error is not None or doc is None:
            return None, None, "GKO 无法解析，板向无法定向"
        visible = checks._visible_points(doc)
        width = 0.0
        if visible:
            xs = [p[0] for p in visible]
            width = max(xs) - min(xs)
        if width < checks.config.BOARD_MIN_WIDTH:
            return None, None, "GKO 为单 PCS（宽度不足整板），板向不参与判定"
        cached = checks._circle_features(doc, checks._find_text_bands(doc, checks._bbox(visible)))
        _reference_put(_board_ref_cache, cache_key, cached)
    return cached, ("board",) + cache_key, ""


def _jg_checks(doc, path, connector_mode: bool,
              connector_target: bool | None = None,
              glyph_reference=None, board_ref=None,
              board_reason="", board_width=None, pins=None) -> tuple[list[Issue], list[CheckDetail]]:
    """DXF 的检查项明细：按触发条件执行，不执行的项写明原因。"""
    issues: list[Issue] = []
    details: list[CheckDetail] = []
    full_scope = _jg_full_scope(path)
    geometry = None
    if pins is None:
        pins = []
    if full_scope and _is_text_target(path.name):
        geometry = checks._text_geometry(doc, visit_all=lambda entity: checks._collect_pin(entity, pins))

    if full_scope:
        solid_issues, solid_ev = checks._solid_from_doc(doc)
        issues += solid_issues
        details.append(_detail(CHECK_NAMES["solid"], solid_issues, solid_ev))

        board_issues, board_ev = checks._board_from_doc(doc, None, board_width, geometry, pins)
        issues += board_issues
        details.append(_detail(CHECK_NAMES["board"], board_issues, board_ev))
    else:
        details.append(_detail(CHECK_NAMES["solid"], [], skip_reason="该 JG 类型只检查重线"))
        details.append(_detail(CHECK_NAMES["board"], [], skip_reason="该 JG 类型只检查重线"))

    if _is_gko(path.stem):
        details.append(_detail(CHECK_NAMES["dup"], [], skip_reason="GKO 文件不做重线检查"))
    else:
        dup_issues, dup_ev = checks._duplicate_from_doc(doc)
        issues += dup_issues
        details.append(_detail(CHECK_NAMES["dup"], dup_issues, dup_ev))

    if full_scope and _is_bottom(path.name):
        pos, pos_ev = checks._mirror_from_doc(doc, visible_points=geometry.points)
        text, text_ev = checks._bottom_text_mirror_from_doc(doc, geometry=geometry)
        glyph = checks._bottom_glyph_mirror_from_doc(
            doc, glyph_reference, visible_points=geometry.points, text_bands=geometry.bands)
        combined = _combine_bottom_issues(pos, text, glyph)
        issues += combined
        if glyph is not None:
            glyph_issues, glyph_ev = glyph
            if glyph_issues:
                evidence = ""
            else:
                evidence = f"{glyph_ev}；{checks._x_region_label(doc, visible_points=geometry.points)}"
        elif combined:
            evidence = ""
        elif text_ev.startswith("文字标记缺失"):
            evidence = f"{pos_ev}；{text_ev}"
        elif geometry.bands:
            evidence = f"{pos_ev}；{text_ev}"
        else:
            # 有图形但识别不出点阵字带时，不把位置判据描述成“文字方向正常”
            evidence = f"{pos_ev}；未识别到点阵字带，仅按位置判定"
        board_kind, board_ev = (checks._board_orientation_from_doc(doc, board_ref, geometry.bands)
                                if board_ref is not None else (None, board_reason))
        if board_ev:
            if combined:
                combined[0].message = combined[0].message + f"；{board_ev}"
            else:
                evidence = (evidence + "；" if evidence else "") + board_ev
        if board_kind is not None and board_kind != "镜像":
            extra = Issue("mirror", f"板向与工艺要求相反（{board_ev}）")
            combined.insert(0, extra)
            issues.append(extra)
        details.append(_detail(CHECK_NAMES["mirror"], combined, evidence))
    elif not full_scope:
        details.append(_detail(CHECK_NAMES["mirror"], [], skip_reason="该 JG 类型只检查重线"))
    else:
        details.append(_detail(CHECK_NAMES["mirror"], [], skip_reason="非底层文件，不检查底层镜像"))

    if full_scope and _is_top(path.stem):
        pos, pos_ev = checks._ct_mirror_from_doc(doc, visible_points=geometry.points)
        text, text_ev = checks._ct_text_mirror_from_doc(doc, geometry=geometry)
        glyph = checks._bottom_glyph_mirror_from_doc(
            doc, glyph_reference, "顶层", geometry.points, geometry.bands)
        if glyph is not None:
            glyph_issues, glyph_ev = glyph
            combined = glyph_issues
            evidence = "" if combined else f"{glyph_ev}；{checks._x_region_label(doc, visible_points=geometry.points)}"
        else:
            combined = _combine_ct_issues(pos, text)
            evidence = f"{pos_ev}；{text_ev}" if not combined else ""
        issues += combined
        board_kind, board_ev = (checks._board_orientation_from_doc(doc, board_ref, geometry.bands)
                                if board_ref is not None else (None, board_reason))
        if board_ev:
            if combined:
                combined[0].message = combined[0].message + f"；{board_ev}"
            else:
                evidence = (evidence + "；" if evidence else "") + board_ev
        if board_kind is not None and board_kind != "同向":
            extra = Issue("ct_mirror", f"板向与工艺要求相反（{board_ev}）")
            combined.insert(0, extra)
            issues.append(extra)
        details.append(_detail(CHECK_NAMES["ct_mirror"], combined, evidence))
    elif not full_scope:
        details.append(_detail(CHECK_NAMES["ct_mirror"], [], skip_reason="该 JG 类型只检查重线"))
    else:
        details.append(_detail(CHECK_NAMES["ct_mirror"], [],
                               skip_reason="非顶层文件（CT/YM-1），不检查顶层镜像"))

    if full_scope and _is_text_target(path.stem):
        text_break, text_break_ev = checks._text_break_from_doc(doc, geometry=geometry)
        issues += text_break
        details.append(_detail(CHECK_NAMES["text_break"], text_break, text_break_ev))
    else:
        details.append(_detail(CHECK_NAMES["text_break"], [],
                               skip_reason="非 CT/CB/YM 文件，不检查文字打散"))

    if not full_scope:
        details.append(_detail(CHECK_NAMES["connector"], [], skip_reason="该 JG 类型只检查重线"))
    elif not connector_mode:
        details.append(_detail(CHECK_NAMES["connector"], [], skip_reason="单 PCS 出货模式，不检查连接位"))
    else:
        target = _is_connector_target(path) if connector_target is None else connector_target
        if target:
            conn, conn_ev = checks._connector_from_doc(doc, None, path)
            issues += conn
            details.append(_detail(CHECK_NAMES["connector"], conn, conn_ev))
        else:
            details.append(_detail(CHECK_NAMES["connector"], [],
                                   skip_reason="该文件不是连接位检查目标（gko1 不检查）"))
    return issues, details


def _status(issues: list[Issue]) -> str:
    if any(i.rule == "error" for i in issues):
        return "error"
    return "bad" if issues else "ok"


def _render_preview(model: str, path: Path, issues: list[Issue], preview_dir: Path | None,
                    doc=None) -> Path | None:
    if not issues or preview_dir is None:
        return None
    try:
        preview_dir.mkdir(parents=True, exist_ok=True)
        # 完整路径哈希：不同版本/目录的同名文件不会互相覆盖预览图
        key = hashlib.md5(f"{model}|{path}".encode("utf-8")).hexdigest()[:8]
        out = preview_dir / f"{model}_{path.stem}_{key}.png"
        return render_dxf(path, issues, out, doc=doc)
    except Exception as exc:
        logger.warning("文件预览生成失败：%s", path, exc_info=True)
        return None


def _cached_doc(cache: dict, path: Path):
    """同一个 DXF 在一次扫描里只解析一次，供实心/整板/镜像等检查复用。"""
    hit = cache.get(path)
    if hit is None:
        hit = checks.load_dxf(path)
        cache[path] = hit
    return hit


def _validate_minutes(minutes):
    """minutes 只接受 None（全部）或正数；0、负数和其它类型明确报错，不再当成“全部”。"""
    if minutes is None:
        return None
    if isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or not (minutes > 0):
        raise ValueError("minutes 必须是 None 或正数，收到：{!r}".format(minutes))
    return minutes


def _filter_recent(files, cutoff, model: str, version: str, kind: str):
    """按 cutoff 过滤文件；stat 失败的文件生成 error 结果（诊断），不再静默丢弃。"""
    if cutoff is None:
        return list(files), []
    kept = []
    failed = []
    for path in files:
        try:
            mtime = path.stat().st_mtime
        except OSError as exc:
            failed.append(FileResult(
                model=model,
                version=version,
                path=path,
                kind=kind,
                status="error",
                issues=[Issue("error", f"无法读取文件状态：{exc}", error_kind="transient_io")],
            ))
            continue
        if mtime >= cutoff:
            kept.append(path)
    return kept, failed


_RESULT_CACHE_LIMIT = 256

# 进程级扫描结果缓存：重启即清，监控常驻进程长期受益。键覆盖“文件身份 + 影响该文件
# 结论的全部外部输入”（见 _result_cache_key）；只缓存 jg / gerber 的完整 FileResult。
#
# drl 刻意不进结果缓存：钻带比例判定依赖同目录 1:1 基准文件，这里只能拿到被扫文件
# 自身的 mtime/size；若按此键缓存，基准文件被修改后仍会命中旧结论。现有
# _drill_scan_cached 已按“被读取的每个文件自身”的 mtime+size 失效，机制正确且够快，
# 再包一层只会引入错误结果。
#
# 线程安全：ScanController 保证同一时间最多一个扫描线程（ui/scan_controller.py），
# 缓存的读写都在该线程内完成，所以普通 OrderedDict 即可，不需要加锁。
_result_cache = OrderedDict()


def _pin_board_size(pins):
    spans = checks._pin_spans(pins)
    if spans is not None and spans[0] >= 225.0:
        return round(spans[0] + 5.0, 3), round(spans[1] + 5.0, 3)
    return None


def _dxf_board_size_for_model(jg_paths, load=None, sizes=None) -> tuple[float, float] | None:
    """从同料号 JG 的四角定位孔还原整板尺寸（孔距加 5mm）。"""
    for path in jg_paths or []:
        try:
            if sizes is not None and path in sizes:
                if sizes[path] is not None:
                    return sizes[path]
                continue
            doc, error = (load or checks.load_dxf)(path)
            if error is not None or doc is None:
                logger.warning("无法读取 JG 基准尺寸：%s", path)
                continue
            size = _pin_board_size(checks._pins_from_doc(doc))
            if sizes is not None:
                sizes[path] = size
            if size is not None:
                return size
        except Exception as exc:
            logger.warning("读取 JG 基准尺寸失败：%s (%s)", path, exc)
    return None


def _related_jg_paths(path: Path) -> list[Path]:
    """按 GERBER/DRL 目录位置寻找同版本 JG 文件。"""
    for parent in path.parents:
        if parent.name.upper() in {"GERBER", "DRL"}:
            jg_dir = parent.parent / "JG"
            if jg_dir.is_dir():
                return sorted(p for p in jg_dir.iterdir()
                              if p.is_file() and p.suffix.lower() == ".dxf")
            break
    return []


def _result_cache_key(model, version, path, kind, connector_mode, preview_dir,
                      connector_target: bool | None = None, glyph_key=None,
                      board_key=None, board_width=None, ref_board_size=None):
    """构造结果缓存键；stat 失败返回 None（不读不写缓存，走完整流程）。

    键必须覆盖所有能让 FileResult 变化的输入：
    - jg：文件自身 mtime_ns/size；料号/版本（写进结果）；connector_mode（决定连接位
      检查是否执行）；connector_target（仅连片模式下 gko/gko1 计算，反映同目录 gko2
      是否存在，gko1 的结论随之变化）；preview_dir（预览图输出目录不同则 preview 路径不同）；
      glyph_key（本次调用的独立字形参考内容，None 表示无参考；参考改变时缓存必须失效）。
      普通 JG 与单 PCS 模式 connector_target 恒为 None，不枚举兄弟目录。
    - gerber：只有文件自身 mtime_ns/size 与料号/版本；该分支不产预览图，
      connector_mode / preview_dir 都不影响结论，不入键。
    """
    try:
        st = path.stat()
    except OSError:
        return None
    if kind == "gerber":
        ref_key = (None if ref_board_size is None else
                   tuple(round(float(value), 3) for value in ref_board_size))
        return (str(path), st.st_mtime_ns, st.st_size, model, version,
                None if board_width is None else round(float(board_width), 3),
                ref_key)
    return (str(path), st.st_mtime_ns, st.st_size, model, version, connector_mode,
            connector_target, glyph_key, board_key,
            None if board_width is None else round(float(board_width), 3), str(preview_dir),
            PREVIEW_DPI)


def _cacheable_result(result: FileResult) -> bool:
    """临时 I/O 错误不写缓存：文件被占用/权限暂缺/网络盘抖动时，同指纹下一轮必须重读。"""
    return not any(issue.error_kind in ("transient_io", "internal") for issue in result.issues)


def _cached_result(key):
    """命中返回缓存的 FileResult；preview 非空但文件已不在（用户清过输出目录）视为未命中。"""
    if key is None:
        return None
    hit = _result_cache.get(key)
    if hit is None:
        return None
    if hit.preview is not None and not hit.preview.exists():
        del _result_cache[key]
        return None
    if hit.kind == "jg" and hit.status == "bad" and hit.preview is None:
        del _result_cache[key]
        return None
    _result_cache.move_to_end(key)
    return hit


def _store_result(key, result):
    """写入结果缓存并按 LRU 淘汰最久未用的键；stat 失败（key 为 None）不写。"""
    if key is None:
        return
    _result_cache[key] = result
    _result_cache.move_to_end(key)
    while len(_result_cache) > _RESULT_CACHE_LIMIT:
        _result_cache.popitem(last=False)


def check_items(items, connector_mode: bool = False, preview_dir: Path | None = None,
                glyph_reference=None, board_width=None, progress_cb=None,
                cancel_check=None) -> list[FileResult]:
    """items: [(model, version, path, kind, all_drl)]

    jg / gerber 的结果走进程级 LRU 缓存：数据未变时直接返回上次的 FileResult，不重新
    解析、不重新判定、不重新渲染预览。临时 I/O 错误不写缓存，同指纹下一轮重新读取；
    格式损坏仍按确定结果缓存。drl 不进缓存的原因与键语义见 _result_cache 与
    _result_cache_key 的说明。
    """
    items = list(items)
    results: list[FileResult] = []
    total = len(items)
    done = 0
    if total > 0:
        if cancel_check and cancel_check():
            raise ScanCancelledError("扫描已取消")
        if progress_cb is not None:
            progress_cb(0, total, f"正在检查 0 / {total} 个文件")
    # 还剩下多少次会用到这个 DXF：用到最后一次就释放文档，整批扫描内存只占当前需要的
    pending = Counter(p for _m, _v, p, kind, _d in items if kind == "jg")
    docs: dict = {}
    def load_reference(path):
        if pending[path]:
            return _cached_doc(docs, path)
        return checks.load_dxf(path)

    # 同批同目录的 DXF 文件名集合最多枚举一次（只有连片模式下的 gko 文件需要）
    sibling_cache: dict = {}
    ref_board_cache = {}
    pin_sizes = {}
    reference_dirs = {parent.parent / "JG" for _, _, p, kind, _ in items
                      if kind in ("gerber", "drl") for parent in p.parents
                      if parent.name.upper() in {"GERBER", "DRL"}}
    for model, version, path, kind, all_drl in items:
        if cancel_check and cancel_check():
            raise ScanCancelledError("扫描已取消")
        connector_target = None
        # 只有 gko1 的判定依赖同目录 gko2；gko2、普通 gko 和单 PCS 都不枚举兄弟目录。
        if kind == "jg" and connector_mode and "gko1" in _layer_tokens(path.stem):
            connector_target = _is_connector_target(
                path, checks.sibling_dxf_names(path.parent, sibling_cache))
        board_ref = None
        board_key = None
        if glyph_reference is not None:
            reference = glyph_reference
            glyph_key = tuple((round(p[0], 6), round(p[1], 6)) for p in glyph_reference)
        elif kind == "jg" and (_is_bottom(path.name) or _is_top(path.stem)):
            reference, glyph_key = _paired_glyph_reference(path, load_reference)
        else:
            reference = None
            glyph_key = None
        board_reason = ""
        if kind == "jg" and (_is_bottom(path.name) or _is_top(path.stem)):
            board_ref, board_key, board_reason = _board_reference(path, load_reference)
        ref_board_size = None
        if kind in ("gerber", "drl"):
            ref_key = (model, version, str(path.parent))
            if ref_key not in ref_board_cache:
                ref_board_cache[ref_key] = _dxf_board_size_for_model(
                    _related_jg_paths(path), load_reference, pin_sizes)
            ref_board_size = ref_board_cache[ref_key]
        key = (_result_cache_key(model, version, path, kind, connector_mode, preview_dir,
                                 connector_target, glyph_key, board_key, board_width,
                                 ref_board_size)
               if kind in ("jg", "gerber") else None)
        hit = _cached_result(key)
        if hit is not None:
            results.append(hit)
            if kind == "jg":
                pending[path] -= 1
                if pending[path] <= 0:
                    docs.pop(path, None)
            done += 1
            if progress_cb is not None:
                progress_cb(done, total, f"正在检查 {done} / {total} 个文件")
            continue
        res = FileResult(model=model, version=version, path=path, kind=kind)
        try:
            if kind == "jg":
                doc, dxf_error = _cached_doc(docs, path)
                if dxf_error is not None:
                    # 解析失败只报一次：跳过全部规则和预览，避免重复 error 和二次解析
                    res.issues = checks._parse_error(dxf_error)
                    res.status = "error"
                    res.checks = _parse_failure_checks(dxf_error, "jg", path)
                else:
                    pins = []
                    issues, details = _jg_checks(doc, path, connector_mode, connector_target,
                                                 reference, board_ref, board_reason, board_width, pins)
                    if path.parent in reference_dirs and path not in pin_sizes:
                        # 只留下尺寸；完整 DXF 仍在最后一次 JG 检查后释放。
                        if not _jg_full_scope(path):
                            pins = checks._pins_from_doc(doc)
                        pin_sizes[path] = _pin_board_size(pins)
                    res.issues = issues
                    res.status = _status(issues)
                    res.checks = details
                    res.preview = _render_preview(model, path, issues, preview_dir, doc)
            elif kind == "gerber":
                if board_width is None and ref_board_size is None:
                    issues, evidence = checks.check_board_gerber(path)
                else:
                    issues, evidence = checks.check_board_gerber(
                        path, board_width=board_width, ref_board_size=ref_board_size)
                res.issues = issues
                res.status = _status(issues)
                res.checks = [_detail(CHECK_NAMES["gerber"], issues, evidence)]
            else:
                if "FR4" in path.name.upper():
                    res.status = "ok"
                    res.checks = [CheckDetail(CHECK_NAMES["drill"], "skip", reason="局部补强钻带不查比例")]
                else:
                    if board_width is None and ref_board_size is None:
                        issues, evidence = checks.check_drill(path, all_drl or [path])
                    else:
                        issues, evidence = checks.check_drill(
                            path, all_drl or [path], board_width=board_width,
                            ref_board_size=ref_board_size)
                    res.issues = issues
                    res.status = _status(issues)
                    res.checks = [_detail(CHECK_NAMES["drill"], issues, evidence)]
        except ScanCancelledError:
            raise
        except Exception as exc:
            # 单个文件的检查异常隔离在本文件：其余文件照常检查，不中断整批
            logger.exception("检查文件发生未预期异常：%s", path)
            res.issues = [Issue("error", f"检查失败：{exc}", error_kind="internal")]
            res.status = "error"
            res.checks = [CheckDetail("文件检查", "error", evidence=res.issues[0].message)]
        finally:
            if kind == "jg":
                pending[path] -= 1
                if pending[path] <= 0:
                    docs.pop(path, None)
        if kind in ("jg", "gerber") and _cacheable_result(res):
            _store_result(key, res)
        results.append(res)
        done += 1
        if progress_cb is not None:
            progress_cb(done, total, f"正在检查 {done} / {total} 个文件")
    return results


def scan_and_check(root: str, connector_mode: bool = False, preview_dir: Path | None = None,
                   minutes=None, board_width: float = 250.0, progress_cb=None,
                   cancel_check=None) -> list[FileResult]:
    minutes = _validate_minutes(minutes)
    cutoff = None if minutes is None else time.time() - minutes * 60
    if progress_cb is not None:
        progress_cb(0, 0, "正在扫描目录…")
    models = collect_models(Path(root))
    items = []
    diagnostics = []
    for mf in models:
        if cancel_check and cancel_check():
            raise ScanCancelledError("扫描已取消")
        for kind, files in (("jg", mf.jg), ("gerber", mf.gerber), ("drl", mf.drl)):
            recent, failed = _filter_recent(files, cutoff, mf.model, mf.version, kind)
            diagnostics.extend(failed)
            items.extend((mf.model, mf.version, path, kind, mf.drl) for path in recent)
    return diagnostics + check_items(items, connector_mode, preview_dir,
                                     board_width=board_width, progress_cb=progress_cb,
                                     cancel_check=cancel_check)
