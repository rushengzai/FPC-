"""QML 版界面入口。

与 app.py（QWidget 入口）并存，互不影响：
    python app_qml.py          启动 QML 界面
两者共用 core/ 检查逻辑与 ui/scan_controller，可随时回退。
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide2.QtCore import Qt, QUrl
from PySide2.QtGui import QIcon
from PySide2.QtQml import QQmlApplicationEngine
from PySide2.QtWidgets import QApplication

from ui.qml_bridge import AppBridge

ROOT = Path(__file__).resolve().parent


def create_engine(bridge: AppBridge) -> QQmlApplicationEngine:
    engine = QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("bridge", bridge)
    ctx.setContextProperty("fileModel", bridge.files)
    ctx.setContextProperty("checkModel", bridge.checks)
    engine.load(QUrl.fromLocalFile(str(ROOT / "ui" / "qml" / "Main.qml")))
    return engine


def main() -> int:
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    qapp = QApplication(sys.argv)
    qapp.setApplicationName("FPCInspect")
    qapp.setQuitOnLastWindowClosed(False)

    icon = ROOT / "assets" / "app.ico"
    if icon.exists():
        qapp.setWindowIcon(QIcon(str(icon)))

    bridge = AppBridge()
    engine = create_engine(bridge)
    if not engine.rootObjects():
        print("QML 加载失败：ui/qml/Main.qml 未产生根对象", file=sys.stderr)
        return 2

    qapp.aboutToQuit.connect(bridge.shutdown)
    return qapp.exec_()


if __name__ == "__main__":
    sys.exit(main())
