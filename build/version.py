# -*- coding: utf-8 -*-
"""版本唯一来源。

发版只改这里的 VERSION，然后执行 build/build_all.bat：
  - build/build.py 从这里读取版本，生成 build/version.iss 供 installer.iss 使用；
  - 打包后把同一版本写入 dist/FPCInspect/version.json，程序启动时读取显示。
README、安装包、程序三者因此始终一致。
"""

from __future__ import annotations

VERSION = "1.2.0"

# 供其他模块以 __version__ 形式引用，避免重复维护字符串
__version__ = VERSION


def version_tuple():
    """返回 (major, minor, patch) 形式的元组，解析失败时返回空元组。"""
    try:
        return tuple(int(part) for part in VERSION.split("."))
    except (TypeError, ValueError):
        return tuple()
