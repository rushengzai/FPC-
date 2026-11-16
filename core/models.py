from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Issue:
    rule: str                 # solid / mirror / board / ratio / connector / error
    message: str              # 给用户看的错误说明
    points: list[tuple[float, float]] = field(default_factory=list)  # 浏览图圈注点


@dataclass
class FileResult:
    model: str                # 料号
    version: str              # 版本目录 A0/B0/C0
    path: Path
    kind: str                 # jg / gerber / drl
    status: str = "ok"        # ok / bad / error
    issues: list[Issue] = field(default_factory=list)
    preview: Path | None = None

    @property
    def ok(self) -> bool:
        return self.status == "ok"
