from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


CHECK_NAMES = {
    "solid": "实心检查",
    "board": "整板检查",
    "mirror": "底层镜像",
    "ct_mirror": "顶层镜像",
    "text_break": "文字打散检查",
    "dup": "重线检查",
    "connector": "连接位检查",
    "gerber": "整板检查",
    "drill": "钻带逐孔比对",
}

CHECK_VERDICTS = ("pass", "fail", "error", "skip")


@dataclass
class Issue:
    rule: str                 # solid / mirror / board / ratio / connector / error
    message: str              # 给用户看的错误说明
    points: list[tuple[float, float]] = field(default_factory=list)  # 浏览图圈注点
    # 结构化错误分类："" / parse（格式损坏，可缓存） / transient_io（临时 I/O，允许同指纹重试）
    error_kind: str = ""


@dataclass
class CheckDetail:
    """单个检查项的执行明细（四态：通过/不通过/无法判定/不适用）。"""
    name: str                 # 检查项名称
    verdict: str              # pass / fail / error / skip
    evidence: str = ""        # 判定依据（pass / fail / error）
    reason: str = ""          # 不适用原因（仅 skip）


@dataclass
class FileResult:
    model: str                # 料号
    version: str              # 版本目录 A0/B0/C0
    path: Path
    kind: str                 # jg / gerber / drl
    status: str = "ok"        # ok / bad / error
    issues: list[Issue] = field(default_factory=list)
    preview: Path | None = None
    checks: list[CheckDetail] = field(default_factory=list)
