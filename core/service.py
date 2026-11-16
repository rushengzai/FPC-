from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from . import checks
from .models import FileResult, Issue
from .render import render_dxf
from .scanner import collect_models


_BOTTOM_RE = re.compile(r"(?:^|[^a-z0-9])(cb|ym-2|ym2)(?:[^a-z0-9]|$)")
_CT_RE = re.compile(r"(?:^|[^a-z0-9])ct\d*(?=[^a-z0-9]|$)")


def _is_bottom(name: str) -> bool:
    """按分隔符 token 识别底层文件，避免 Scb 之类的子串误匹配。"""
    return bool(_BOTTOM_RE.search(name.lower()))


def _is_ct(name: str) -> bool:
    return bool(_CT_RE.search(name.lower()))


def _is_connector_target(path: Path) -> bool:
    """连片出货时只检查 gko2（或唯一的一个 gko），gko1 不检查。"""
    stem = path.stem.lower()
    if "gko" not in stem:
        return False
    if "gko2" in stem:
        return True
    if "gko1" in stem:
        try:
            return not any("gko2" in p.stem.lower() for p in path.parent.glob("*.dxf"))
        except OSError:
            return True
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
            issues = checks._solid_from_doc(doc, dxf_error) + checks._board_from_doc(doc, dxf_error)
            if _is_bottom(path.name):
                pos_issues = checks._mirror_from_doc(doc, dxf_error)
                text_issues = checks._bottom_text_mirror_from_doc(doc, dxf_error)
                issues += _combine_bottom_issues(pos_issues, text_issues)
            if _is_ct(path.stem):
                pos_issues = checks._ct_mirror_from_doc(doc, dxf_error)
                text_issues = checks._ct_text_mirror_from_doc(doc, dxf_error)
                issues += _combine_ct_issues(pos_issues, text_issues)
            if connector_mode and _is_connector_target(path):
                issues += checks._connector_from_doc(doc, dxf_error, path)
        elif kind == "gerber":
            issues = checks.check_board_gerber(path)
        else:
            issues = checks.check_drill(path, all_drl or [path])
        res.issues = issues
        res.status = _status(issues)
        if kind == "jg":
            res.preview = _render_preview(model, path, issues, preview_dir, doc)
            pending[path] -= 1
            if pending[path] <= 0:
                docs.pop(path, None)
        results.append(res)
    return results


def scan_and_check(root: str, connector_mode: bool = False, preview_dir: Path | None = None,
                   minutes=None) -> list[FileResult]:
    import time

    def _filter(files):
        if not minutes:
            return files
        cutoff = time.time() - minutes * 60
        out = []
        for f in files:
            try:
                if f.stat().st_mtime >= cutoff:
                    out.append(f)
            except OSError:
                pass
        return out

    models = collect_models(Path(root))
    items = []
    for mf in models:
        for p in _filter(mf.jg):
            items.append((mf.model, mf.version, p, "jg", mf.drl))
        for p in _filter(mf.gerber):
            items.append((mf.model, mf.version, p, "gerber", mf.drl))
        for p in _filter(mf.drl):
            items.append((mf.model, mf.version, p, "drl", mf.drl))
    return check_items(items, connector_mode, preview_dir)
