"""文件级 UI 状态与复扫对比。"""

from __future__ import annotations

READ_FAILED = "读取失败"
BAD = "不合格"
REVIEW = "无法判定 · 需人工复核"
NA = "不适用"
OK = "合格"
MISSING = "本轮未扫到"
UNVERIFIED = "本轮未验证"
FIXED = "已修复"
STILL_BAD = "仍不合格"

STATUS_COLOR = {
    READ_FAILED: "#b45309", BAD: "#dc2626", REVIEW: "#b45309",
    NA: "#6b7280", OK: "#15803d", MISSING: "#6b7280",
    UNVERIFIED: "#b45309", FIXED: "#15803d", STILL_BAD: "#dc2626",
}


def status_color(text: str) -> str:
    return STATUS_COLOR.get(text, "#24292f")


def is_read_failure(result) -> bool:
    """只把解析或 I/O 错误标成读取失败，规则无法确认归入人工复核。"""
    if result.status != "error":
        return False
    for issue in result.issues:
        if getattr(issue, "error_kind", "") in ("parse", "transient_io"):
            return True
        message = issue.message or ""
        if any(word in message for word in ("无法解析", "无法打开", "读取失败")):
            return True
    return False


def file_status_text(result) -> str:
    if result.status == "ok":
        checks = list(getattr(result, "checks", []) or [])
        if checks and all(check.verdict == "skip" for check in checks):
            return NA
        return OK
    if result.status == "bad":
        return BAD
    return READ_FAILED if is_read_failure(result) else REVIEW


def is_actionable(result) -> bool:
    return file_status_text(result) not in (OK, NA)


def first_actionable_row(results) -> int:
    for index, result in enumerate(results):
        if is_actionable(result):
            return index
    return -1


def detail_summary(result, round_label: str = "") -> str:
    """生成文件列表和 QML 使用的问题摘要，统一文案口径。"""
    checks = list(getattr(result, "checks", []) or [])
    if not checks:
        seen = []
        for issue in result.issues:
            if issue.message not in seen:
                seen.append(issue.message)
        text = "；".join(seen)
    else:
        fails = [item for item in checks if item.verdict in ("fail", "error")]
        passes = [item for item in checks if item.verdict == "pass"]
        file_text = file_status_text(result)
        if file_text in (READ_FAILED, REVIEW):
            text = (fails[0].evidence or fails[0].name) if fails else file_text
        elif fails:
            parts = [f"{item.name} ✗ {item.evidence}" for item in fails[:2]]
            if passes:
                parts.append(f"其余 {len(passes)} 项通过")
            text = "；".join(parts)
        elif passes:
            text = f"已检 {len(passes)} 项：" + " ".join(
                f"{item.name} ✓" for item in passes
            )
        else:
            text = ""
    return f"[{round_label}] {text}" if round_label else text


def _connector_skipped(previous, current) -> bool:
    old = {check.name: check.verdict for check in getattr(previous, "checks", []) or []}
    return any(
        check.name == "连接位检查"
        and check.verdict == "skip"
        and old.get(check.name) in ("pass", "fail")
        for check in getattr(current, "checks", []) or []
    )


def compare_rounds(previous, current) -> dict[str, str]:
    """按完整路径比较两轮结果，避免同名文件误配。"""
    old_by_path = {str(result.path): result for result in previous}
    new_by_path = {str(result.path): result for result in current}
    labels = {}
    for path, old in old_by_path.items():
        new = new_by_path.get(path)
        if new is None:
            labels[path] = MISSING
            continue
        old_status = file_status_text(old)
        new_status = file_status_text(new)
        if is_actionable(old) and new_status == OK:
            labels[path] = UNVERIFIED if _connector_skipped(old, new) else FIXED
        elif new_status not in (OK, NA):
            labels[path] = STILL_BAD
    return labels
