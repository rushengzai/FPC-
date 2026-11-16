"""测试公用的临时 DXF 夹具。"""
from __future__ import annotations

from pathlib import Path

import ezdxf


def make_dxf(td, name: str, build):
    """build(modelspace) 里创建实体，返回临时 DXF 路径。"""
    doc = ezdxf.new()
    build(doc.modelspace())
    path = Path(td) / name
    doc.saveas(path)
    return path


def make_dxf_doc(td, name: str, build):
    """build(doc) 里可同时创建块定义和模型空间实体，返回临时 DXF 路径。"""
    doc = ezdxf.new()
    build(doc)
    path = Path(td) / name
    doc.saveas(path)
    return path
