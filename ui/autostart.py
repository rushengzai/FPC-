"""Windows 注册表开机自启读写。

只负责 HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run 下的一个值：
启用时写入带 --background 的启动命令，禁用时删除该值；返回是否真正
写入/删除成功，供界面显示真实结果。
"""

from __future__ import annotations

import sys
from pathlib import Path

AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_NAME = "FPCInspect"


def set_autostart(enabled: bool) -> bool:
    """设置开机自启；返回注册表是否真正写入成功。"""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                # 登录自启只进托盘，不把主窗口弹到桌面上。
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}" --background'
                else:
                    cmd = f'"{sys.executable}" "{Path(sys.argv[0]).resolve()}" --background'
                winreg.SetValueEx(key, AUTOSTART_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False
