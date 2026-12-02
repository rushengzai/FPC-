# -*- coding: utf-8 -*-
"""花枝进度条独立演示入口：python examples/flower_progress/app_progress_demo.py"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide2.QtCore import Qt, QUrl
from PySide2.QtGui import QIcon
from PySide2.QtQml import QQmlApplicationEngine
from PySide2.QtWidgets import QApplication

DEMO_DIR = Path(__file__).resolve().parent
ROOT = DEMO_DIR.parents[1]
DEMO_QML = DEMO_DIR / "FlowerProgressDemo.qml"


def main() -> int:
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv)
    app.setApplicationName("FPCInspect")
    icon = ROOT / "assets" / "app.ico"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    engine = QQmlApplicationEngine()
    engine.load(QUrl.fromLocalFile(str(DEMO_QML)))
    if not engine.rootObjects():
        print("QML 加载失败：%s" % DEMO_QML, file=sys.stderr)
        return 2
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())