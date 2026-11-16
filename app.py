from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path

from PySide2.QtWidgets import QApplication

from ui.main_window import MainWindow


def _install_excepthook() -> None:
    def hook(exc_type, exc, tb):
        try:
            log = Path(tempfile.gettempdir()) / "fpc_inspect_error.log"
            with open(log, "a", encoding="utf-8") as fh:
                fh.write("\n---\n")
                traceback.print_exception(exc_type, exc, tb, file=fh)
        except Exception:
            pass
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = hook


def main() -> int:
    _install_excepthook()
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("XYTD.FPCInspect")
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("FPCInspect")
    win = MainWindow()
    win.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
