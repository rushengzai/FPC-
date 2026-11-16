from __future__ import annotations

import time
from pathlib import Path

import config
from . import checks
from .models import FileResult, Issue
from .render import render_dxf
from .scanner import collect_models


def _filter_by_minutes(files: list[Path], minutes):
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


def _is_bottom(name: str) -> bool:
    n = name.lower()
    return ("cb" in n) or ("ym-2" in n) or ("ym2" in n)


def scan_and_check(root: str, connector_mode: bool = False, preview_dir: Path | None = None,
                   minutes=None) -> list[FileResult]:
    models = collect_models(Path(root))
    results: list[FileResult] = []
    for mf in models:
        jg_files = _filter_by_minutes(mf.jg, minutes)
        gerber_files = _filter_by_minutes(mf.gerber, minutes)
        drl_files = _filter_by_minutes(mf.drl, minutes)

        for p in jg_files:
            res = FileResult(model=mf.model, version=mf.version, path=p, kind="jg")
            issues = []
            issues += checks.check_solid(p)
            issues += checks.check_board_dxf(p)
            if _is_bottom(p.name):
                issues += checks.check_mirror(p)
            res.issues = issues
            res.status = "error" if any(i.rule == "error" for i in issues) else ("bad" if issues else "ok")
            if issues and preview_dir is not None:
                try:
                    preview_dir.mkdir(parents=True, exist_ok=True)
                    out = preview_dir / f"{mf.model}_{p.stem}.png"
                    res.preview = render_dxf(p, issues, out)
                except Exception:
                    res.preview = None
            results.append(res)

        for p in gerber_files:
            res = FileResult(model=mf.model, version=mf.version, path=p, kind="gerber")
            issues = checks.check_board_gerber(p)
            res.issues = issues
            res.status = "error" if any(i.rule == "error" for i in issues) else ("bad" if issues else "ok")
            results.append(res)

        for p in drl_files:
            res = FileResult(model=mf.model, version=mf.version, path=p, kind="drl")
            issues = checks.check_drill(p, mf.drl)
            res.issues = issues
            res.status = "error" if any(i.rule == "error" for i in issues) else ("bad" if issues else "ok")
            results.append(res)

        # 连片出货：检查 GKO 连接位
        if connector_mode and mf.jg:
            gko_files = [p for p in mf.jg if "gko" in p.stem.lower()]
            if gko_files:
                gko2 = [p for p in gko_files if "gko2" in p.stem.lower()]
                target = gko2[0] if gko2 else gko_files[0]
                res = FileResult(model=mf.model, version=mf.version, path=target, kind="jg")
                issues = checks.check_connector(target)
                res.issues = issues
                res.status = "error" if any(i.rule == "error" for i in issues) else ("bad" if issues else "ok")
                if issues and preview_dir is not None:
                    try:
                        preview_dir.mkdir(parents=True, exist_ok=True)
                        out = preview_dir / f"{mf.model}_{target.stem}_conn.png"
                        res.preview = render_dxf(target, issues, out)
                    except Exception:
                        res.preview = None
                results.append(res)
    return results
