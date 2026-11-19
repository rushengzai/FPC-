"""UI 状态命名与复扫对比（纯逻辑，不依赖 Qt）。"""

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
    READ_FAILED: "#b45309",
    BAD: "#dc2626",
    REVIEW: "#b45309",
    NA: "#6b7280",
    OK: "#15803d",
    MISSING: "#6b7280",
    UNVERIFIED: "#b45309",
    FIXED: "#15803d",
    STILL_BAD: "#dc2626",
}


def status_color(text: str) -> str:
    return STATUS_COLOR.get(text, "#24292f")


def is_read_failure(result) -> bool:
    """读取/解析失败：结构化 error_kind 或明确的读取类文案。"""
    if result.status != "error":
        return False
    for issue in result.issues:
        if getattr(issue, "error_kind", ""):
            return True
        text = issue.message or ""
        if any(key in text for key in ("读取", "解析", "打开", "文件")):
            return True
    return False


def file_status_text(result) -> str:
    """文件级状态：合格 / 不合格 / 读取失败 / 无法判定 · 需人工复核 / 不适用。"""
    if result.status == "ok":
        checks = list(getattr(result, "checks", []) or [])
        if checks and all(c.verdict == "skip" for c in checks):
            return NA
        return OK
    if result.status == "bad":
        return BAD
    return READ_FAILED if is_read_failure(result) else REVIEW


def first_actionable_row(results) -> int:
    """第一份需要处理的文件下标；全部合格返回 -1。"""
    for index, result in enumerate(results):
        if file_status_text(result) != OK:
            return index
    return -1


def _connector_skipped(previous, current) -> bool:
    """上轮执行过连接位、本轮因出货方式变化跳过：不能算已修复。"""
    old = {c.name: c.verdict for c in getattr(previous, "checks", []) or []}
    for check in getattr(current, "checks", []) or []:
        if check.name == "连接位检查" and check.verdict == "skip" and old.get(check.name) in ("pass", "fail"):
            return True
    return False


def _bad_or_review(text: str) -> bool:
    return text in (BAD, REVIEW, READ_FAILED)


def compare_rounds(previous, current) -> dict:
    """复扫对比：{路径: 已修复 / 仍不合格 / 本轮未扫到 / 本轮未验证}。"""
    prev_map = {str(r.path): r for r in previous}
    cur_map = {str(r.path): r for r in current}
    labels = {}
    for path, old in prev_map.items():
        new = cur_map.get(path)
        if new is None:
            labels[path] = MISSING
            continue
        old_text = file_status_text(old)
        new_text = file_status_text(new)
        if _bad_or_review(old_text) and new_text == OK:
            labels[path] = UNVERIFIED if _connector_skipped(old, new) else FIXED
        elif new_text != OK:
            labels[path] = STILL_BAD
    return labels
