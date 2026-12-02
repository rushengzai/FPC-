"""工程检查规则子包。

按领域拆分为 6 个模块（dxf_io、mirror_text、board_array、gerber_drill、connector、duplicates），
本文件重导出全部公开与兼容符号，保持 `core.checks.*` 导入与测试 monkeypatch 行为不变。
"""
from __future__ import annotations

import sys
import types

import config
from ..models import Issue
from . import board_array, connector, duplicates, dxf_io, gerber_drill, mirror_text

_SUBMODULES = (dxf_io, mirror_text, board_array, gerber_drill, connector, duplicates)

for _mod in _SUBMODULES:
    for _name, _value in vars(_mod).items():
        if _name.startswith("__"):
            continue
        globals()[_name] = _value


class _ChecksPackage(types.ModuleType):
    """把测试对 `core.checks.<name>` 的 mock.patch 同步到持有该绑定的子模块。"""

    def __setattr__(self, name, value):
        super().__setattr__(name, value)
        if name.startswith("__") or name in {m.__name__.rsplit(".", 1)[-1] for m in _SUBMODULES}:
            return
        for mod in _SUBMODULES:
            if name in mod.__dict__:
                setattr(mod, name, value)


sys.modules[__name__].__class__ = _ChecksPackage
