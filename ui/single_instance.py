"""单实例保护：QLocalServer 监听 + QLocalSocket 通知已有实例。

第二个实例启动时连接第一个实例的本地套接字，通知它把主窗口带到前台，
随后本进程直接退出，避免重复启动和重复覆盖浏览图。
"""

from __future__ import annotations

from PySide2.QtCore import QObject, Signal
from PySide2.QtNetwork import QLocalServer, QLocalSocket

DEFAULT_KEY = "FPCInspect-single-instance"
_ACTIVATE_MESSAGE = b"activate"
_CONNECT_TIMEOUT_MS = 500


class SingleInstanceGuard(QObject):
    """持有本地监听套接字；第二个实例不会创建监听。"""

    activated = Signal()

    def __init__(self, key: str = DEFAULT_KEY, parent: QObject | None = None, *, server_name=None):
        super().__init__(parent)
        self._key = key if server_name is None else server_name
        self._server: QLocalServer | None = None

    # ------------------------------------------------------------ public
    def try_acquire(self) -> bool:
        """抢到单实例返回 True；已有实例时通知它并返回 False。"""
        if self._notify_existing():
            return False
        # 上次进程异常退出可能留下失效的命名管道，先清理再监听。
        QLocalServer.removeServer(self._key)
        server = QLocalServer(self)
        server.newConnection.connect(self._accept_connections)
        if server.listen(self._key):
            self._server = server
            return True
        # removeServer 与 listen 之间被另一个实例抢先：再通知一次并让位。
        if self._notify_existing():
            server.deleteLater()
            return False
        # 命名管道不可用（系统限制/权限）时降级为不加保护，但不能阻止程序启动。
        server.deleteLater()
        return True

    def close(self) -> None:
        if self._server is None:
            return
        self._server.close()
        QLocalServer.removeServer(self._key)
        self._server.deleteLater()
        self._server = None

    # ----------------------------------------------------------- private
    def _notify_existing(self) -> bool:
        socket = QLocalSocket()
        socket.connectToServer(self._key)
        if not socket.waitForConnected(_CONNECT_TIMEOUT_MS):
            return False
        socket.write(_ACTIVATE_MESSAGE)
        socket.waitForBytesWritten(_CONNECT_TIMEOUT_MS)
        socket.disconnectFromServer()
        if socket.state() != QLocalSocket.UnconnectedState:
            socket.waitForDisconnected(_CONNECT_TIMEOUT_MS)
        socket.deleteLater()
        return True

    def _accept_connections(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            if conn is None:
                return
            conn.setParent(self)
            conn.readyRead.connect(lambda c=conn: self._read_activate(c))
            conn.disconnected.connect(lambda c=conn: self._close_connection(c))
            if conn.bytesAvailable() > 0:
                self._read_activate(conn)

    def _close_connection(self, conn: QLocalSocket) -> None:
        # 客户端写完就断开时，先读完缓冲区再删除，避免漏掉激活消息。
        self._read_activate(conn)
        conn.deleteLater()

    def _read_activate(self, conn: QLocalSocket) -> None:
        data = bytes(conn.readAll())
        if not data or conn.property("dshActivated"):
            return
        conn.setProperty("dshActivated", True)
        self.activated.emit()
