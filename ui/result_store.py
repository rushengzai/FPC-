"""扫描结果表：当前结果 upsert、历史统计与表格渲染。

ResultStore 负责"结果列表 -> 表格/汇总/预览提示"的同步；预览图加载仍由
MainWindow 处理（只从 store 取结果对象）。
"""

from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtGui import QColor, QFontMetrics
from PySide2.QtWidgets import QTableWidgetItem

from core.models import FileResult

STATUS_TEXT = {"ok": "合格", "bad": "不合格", "error": "读取失败"}
STATUS_COLOR = {"ok": "#15803d", "bad": "#dc2626", "error": "#b45309"}


class ResultStore:
    def __init__(self, table, summary, preview, set_status):
        self._table = table
        self._summary = summary
        self._preview = preview
        self._set_status = set_status
        self.results: list[FileResult] = []

    # ------------------------------------------------------------ 读写
    def clear(self) -> None:
        self.results.clear()
        self._table.setRowCount(0)

    def set_results(self, results) -> None:
        self.results = list(results)
        self.fill_table()

    def result_at(self, row: int):
        if 0 <= row < len(self.results):
            return self.results[row]
        return None

    def append(self, results, incremental: bool = False) -> None:
        index = {str(r.path): i for i, r in enumerate(self.results)}
        for r in results:
            key = str(r.path)
            if key in index:
                row = index[key]
                self.results[row] = r
                self._fill_row(row, r)
            else:
                index[key] = len(self.results)
                self.results.append(r)
                self._insert_row(r)
        self._recalc_all_heights()
        self.update_summary(incremental)

    # ------------------------------------------------------------ 表格
    def fill_table(self) -> None:
        self._table.setRowCount(0)
        for r in self.results:
            self._insert_row(r)
        self._recalc_all_heights()
        self.update_summary()

    def _insert_row(self, r: FileResult) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._fill_row(row, r)

    def _fill_row(self, row: int, r: FileResult) -> None:
        self._table.setItem(row, 0, QTableWidgetItem(r.model))
        name_item = QTableWidgetItem(r.path.name)
        name_item.setToolTip(str(r.path))
        self._table.setItem(row, 1, name_item)
        status_item = QTableWidgetItem(STATUS_TEXT.get(r.status, r.status))
        font = status_item.font()
        font.setPointSize(12)
        font.setBold(True)
        status_item.setFont(font)
        status_item.setForeground(QColor(STATUS_COLOR.get(r.status, "#24292f")))
        self._table.setItem(row, 2, status_item)
        message = self._detail_summary(r)
        desc_item = QTableWidgetItem(message)
        desc_item.setToolTip(message)
        self._table.setItem(row, 3, desc_item)
        self._set_row_height(row, message)

    def _detail_summary(self, r: FileResult) -> str:
        """说明列：合格显示覆盖摘要，不合格问题项在前，无法判定保留错误文案。"""
        checks = list(getattr(r, "checks", []) or [])
        if not checks:
            seen = []
            for issue in r.issues:
                if issue.message not in seen:
                    seen.append(issue.message)
            return "；".join(seen)
        fails = [c for c in checks if c.verdict in ("fail", "error")]
        passes = [c for c in checks if c.verdict == "pass"]
        if r.status == "error":
            return (fails[0].evidence or fails[0].name) if fails else "读取失败"
        if fails:
            parts = [f"{c.name} ✗ {c.evidence}" for c in fails[:2]]
            if passes:
                parts.append(f"其余 {len(passes)} 项通过")
            return "；".join(parts)
        if passes:
            return f"已检 {len(passes)} 项：" + " ".join(f"{c.name} ✓" for c in passes)
        return ""

    def _recalc_all_heights(self) -> None:
        for row in range(self._table.rowCount()):
            item = self._table.item(row, 3)
            if item is not None:
                self._set_row_height(row, item.text())

    def _set_row_height(self, row: int, message: str) -> None:
        """按说明列实际宽度计算换行后的行高，完整显示错误信息。"""
        if not message:
            self._table.setRowHeight(row, 34)
            return
        import math

        fm = QFontMetrics(self._table.font())
        width = self._table.columnWidth(3)
        if width < 120:
            width = 380
        # 按文本总宽 / 可用宽估算行数：换行点会有损耗，向上取整并留一行余量更稳。
        available = max(120, width - 44)
        total_width = fm.horizontalAdvance(message)
        lines = max(1, math.ceil(total_width / available)) + 1
        self._table.setRowHeight(row, max(34, lines * (fm.height() + 2) + 12))

    # ------------------------------------------------------------ 统计
    def update_summary(self, incremental: bool = False) -> None:
        total = len(self.results)
        bad = sum(1 for r in self.results if r.status == "bad")
        err = sum(1 for r in self.results if r.status == "error")
        ok = total - bad - err
        if total == 0:
            self._summary.setText("未发现可检查资料")
            if not incremental:
                self._preview.setText("未发现可检查资料")
                self._set_status("扫描完成：未发现可检查资料")
            return
        self._summary.setText(f"共扫描 {total} 个文件：合格 {ok} 个，不合格 {bad} 个，读取失败 {err} 个")
        if incremental:
            # 监控增量：预览和状态栏由监控流程维护，不覆盖用户正在看的内容。
            return
        self._set_status("扫描完成")
        if err > 0:
            self._preview.setText(f"有 {err} 个文件读取失败，结果不完整，请检查")
        elif bad > 0:
            self._preview.setText(f"发现 {bad} 个不合格文件，点击对应行查看浏览图")
        else:
            self._preview.setText("全部合格")

    # ------------------------------------------------------------ 兼容旧脚本
    def __iter__(self):
        return iter(self.results)

    def __len__(self) -> int:
        return len(self.results)

    def __getitem__(self, index):
        return self.results[index]

    def __eq__(self, other) -> bool:
        if isinstance(other, ResultStore):
            return self.results == other.results
        return self.results == other
