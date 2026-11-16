"""表格委托：让说明列按换行绘制完整文本（Windows 样式默认单行 elide）。"""

from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtWidgets import QApplication, QStyle, QStyleOptionViewItem, QStyledItemDelegate


class WrapDelegate(QStyledItemDelegate):
    """关闭省略号，交给样式按 WrapText 绘制多行。"""

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.textElideMode = Qt.ElideNone
        style = opt.widget.style() if opt.widget is not None else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)
