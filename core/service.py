from __future__ import annotations

import time
from collections import Counter
from pathlib import Path

from . import checks
from .models import FileResult, Issue
from .render import render_dxf
from .scanner import collect_models


def _is_bottom(name: str) -> bool:
    """底层文件：文件名含 cb / ym-2 / ym2（料号以 S 结尾时形如 Scb，也属于底层）。"""
    n = name.lower()
    return ("cb" in n) or ("ym-2" in n) or ("ym2" in n)


def _is_ct(name: str) -> bool:
    return "ct" in name.lower()


def _is_connector_target(path: Path) -> bool:
    """连片出货时只检查 gko2（或唯一的一个 gko），gko1 不检查。"""
    stem = path.stem.lower()
    if "gko" not in stem:
        return False
    if "gko2" in stem:
        return True
    if "gko1" in stem:
        # Path.glob 内部已吞掉 OSError（目录不可读/不存在时返回空），无需回退分支
        return not any("gko2" in p.stem.lower() for p in path.parent.glob("*.dxf"))
    return True


def _combine_ct_issues(pos_issues: list[Issue], text_issues: list[Issue]) -> list[Issue]:
    """CT 镜像两条口径并行：都合格才合格，任一条不合格即不合格。

    两条结论不一致时，说明里要写清楚哪条判了镜像、哪条判了正常。
    """
    if not pos_issues and not text_issues:
        return []
    points = []
    for issue in (pos_issues + text_issues):
        points.extend(issue.points[:1])
    if pos_issues and text_issues:
        message = "CT 镜像（两条口径均判定为镜像）：位置判定 - " + pos_issues[0].message + "；文字判定 - " + text_issues[0].message
    elif text_issues:
        message = "CT 镜像（位置判定正常，但文字判定为镜像）：" + text_issues[0].message
    else:
        message = "CT 镜像（文字判定正常，但位置判定为镜像）：" + pos_issues[0].message
    return [Issue("ct_mirror", message, points[:2])]


def _combine_bottom_issues(pos_issues: list[Issue], text_issues: list[Issue]) -> list[Issue]:
    """底层镜像两条口径并行：位置和文字都正常才算合格，任一条判未镜像即不合格。

    两条结论不一致时，说明里要写清楚哪条判了正常、哪条判了未镜像。
    无法解析、没有可识别图形这类“判定不了”的原始错误直接透传，不包装成镜像结论。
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
        message = ("底层镜像（两条口径均判定为未镜像）：位置判定 - " + pos_issues[0].message
                   + "；文字判定 - " + text_issues[0].message)
    elif text_issues:
        message = "底层镜像（位置判定正常，但文字判定未镜像）：" + text_issues[0].message
    else:
        message = "底层镜像（文字判定正常，但位置判定未镜像）：" + pos_issues[0].message
    return [Issue("mirror", message, points[:2])]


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
        out = preview_dir / f"{model}_{path.stem}.png"
        return render_dxf(path, issues, out, doc=doc)
    except Exception:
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
                issues=[Issue("error", f"无法读取文件状态：{exc}")],
            ))
            continue
        if mtime >= cutoff:
            kept.append(path)
    return kept, failed


def check_items(items, connector_mode: bool = False, preview_dir: Path | None = None) -> list[FileResult]:
    """items: [(model, version, path, kind, all_drl)]"""
    items = list(items)
    results: list[FileResult] = []
    # 还剩下多少次会用到这个 DXF：用到最后一次就释放文档，整批扫描内存只占当前需要的
    pending = Counter(p for _m, _v, p, kind, _d in items if kind == "jg")
    docs: dict = {}
    for model, version, path, kind, all_drl in items:
        res = FileResult(model=model, version=version, path=path, kind=kind)
        if kind == "jg":
            doc, dxf_error = _cached_doc(docs, path)
            if dxf_error is not None:
                # 解析失败只报一次：跳过全部规则和预览，避免重复 error 和二次解析
                res.issues = checks._parse_error(dxf_error)
                res.status = "error"
            else:
                issues = checks._solid_from_doc(doc) + checks._board_from_doc(doc)
                if _is_bottom(path.name):
                    issues += _combine_bottom_issues(
                        checks._mirror_from_doc(doc),
                        checks._bottom_text_mirror_from_doc(doc))
                if _is_ct(path.stem):
                    issues += _combine_ct_issues(
                        checks._ct_mirror_from_doc(doc),
                        checks._ct_text_mirror_from_doc(doc))
                if connector_mode and _is_connector_target(path):
                    issues += checks._connector_from_doc(doc, None, path)
                res.issues = issues
                res.status = _status(issues)
                res.preview = _render_preview(model, path, issues, preview_dir, doc)
            pending[path] -= 1
            if pending[path] <= 0:
                docs.pop(path, None)
        elif kind == "gerber":
            res.issues = checks.check_board_gerber(path)
            res.status = _status(res.issues)
        else:
            res.issues = checks.check_drill(path, all_drl or [path])
            res.status = _status(res.issues)
        results.append(res)
    return results


def scan_and_check(root: str, connector_mode: bool = False, preview_dir: Path | None = None,
                   minutes=None) -> list[FileResult]:
    minutes = _validate_minutes(minutes)
    cutoff = None if minutes is None else time.time() - minutes * 60
    models = collect_models(Path(root))
    items = []
    diagnostics = []
    for mf in models:
        for kind, files in (("jg", mf.jg), ("gerber", mf.gerber), ("drl", mf.drl)):
            recent, failed = _filter_recent(files, cutoff, mf.model, mf.version, kind)
            diagnostics.extend(failed)
            items.extend((mf.model, mf.version, path, kind, mf.drl) for path in recent)
    return diagnostics + check_items(items, connector_mode, preview_dir)
