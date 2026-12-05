"""QML 视图桥接层。

ui/qml 下的界面通过 context property `bridge` 访问命令与状态，
通过 `fileModel` / `checkModel` 访问列表数据。
"""

from .bridge import AppBridge
from .mi_bridge import MiBridge
from .models import CheckListModel, FileListModel

__all__ = ["AppBridge", "DxfCanvas", "register_qml_types", "FileListModel", "CheckListModel", "MiBridge"]


def __getattr__(name):
    if name in ("DxfCanvas", "register_qml_types"):
        from . import dxf_canvas
        return getattr(dxf_canvas, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
