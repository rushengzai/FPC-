"""扫描结果表：当前结果 upsert、历史统计与表格渲染。

ResultStore 负责"结果列表 -> 表格/汇总/预览提示"的同步；预览图加载仍由
MainWindow 处理（只从 store 取结果对象）。
"""

from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtGui import QColor, QFontMetrics
from PySide2.QtWidgets import QTableWidgetItem

from core.models import FileResult
from ui import status


class ResultStore:
    def __init__(self, table, summary, preview, set_status):
        self._table = table
        self._summary = summary
        self._preview = preview
        self._set_status = set_status
        self.results: list[FileResult] = []
        self.previous: list[FileResult] = []
        self.round_labels: dict = {}

    # ------------------------------------------------------------ 读写
    def clear(self) -> None:
        self.results.clear()
        self._table.setRowCount(0)

    def set_results(self, results, previous=None) -> None:
        self.previous = list(previous or [])
        self.results = list(results)
        self.round_labels = status.compare_rounds(self.previous, self.results)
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
        self._table.setItem(row, 1, QTableWidgetItem(r.version))
        name_item = QTableWidgetItem(r.path.name)
        name_item.setToolTip(str(r.path))
        self._table.setItem(row, 2, name_item)
        status_text = status.file_status_text(r)
        status_item = QTableWidgetItem(status_text)
        font = status_item.font()
        font.setPointSize(12)
        font.setBold(True)
        status_item.setFont(font)
        status_item.setForeground(QColor(status.status_color(status_text)))
        self._table.setItem(row, 3, status_item)
        message = self._detail_summary(r)
        label = self.round_labels.get(str(r.path), "")
        if label:
            message = f"[{label}] {message}"
        desc_item = QTableWidgetItem(message)
        desc_item.setToolTip(message)
        self._table.setItem(row, 4, desc_item)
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
        if status.file_status_text(r) in (status.READ_FAILED, status.REVIEW):
            return (fails[0].evidence or fails[0].name) if fails else status.file_status_text(r)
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
            item = self._table.item(row, 4)
            if item is not None:
                self._set_row_height(row, item.text())

    def _set_row_height(self, row: int, message: str) -> None:
        """按说明列实际宽度计算换行后的行高，完整显示错误信息。"""
        if not message:
            self._table.setRowHeight(row, 34)
            return
        import math

        fm = QFontMetrics(self._table.font())
        width = self._table.columnWidth(4)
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
        counts = {}
        for result in self.results:
            text = status.file_status_text(result)
            counts[text] = counts.get(text, 0) + 1
        bad = counts.get(status.BAD, 0)
        failed = counts.get(status.READ_FAILED, 0)
        review = counts.get(status.REVIEW, 0)
        na = counts.get(status.NA, 0)
        ok = counts.get(status.OK, 0)
        if total == 0:
            self._summary.setText("未发现可检查资料")
            if not incremental:
                self._preview.setText("未发现可检查资料")
                self._set_status("扫描完成：未发现可检查资料")
            return
        parts = [f"共扫描 {total} 个文件", f"合格 {ok} 个"]
        if bad:
            parts.append(f"不合格 {bad} 个")
        if failed:
            parts.append(f"读取失败 {failed} 个")
        if review:
            parts.append(f"需人工复核 {review} 个")
        if na:
            parts.append(f"不适用 {na} 个")
        self._summary.setText("，".join(parts))
        if incremental:
            # 监控增量：预览和状态栏由监控流程维护，不覆盖用户正在看的内容。
            return
        self._set_status("扫描完成")
        if failed > 0:
            self._preview.setText(f"有 {failed} 个文件读取失败，结果不完整，请检查")
        elif bad > 0:
            self._preview.setText(f"发现 {bad} 个不合格文件，点击对应行查看浏览图")
        elif review > 0:
            self._preview.setText(f"有 {review} 个文件需要人工复核")
        else:
            self._preview.setText("全部合格")

    def first_actionable_row(self) -> int:
        return status.first_actionable_row(self.results)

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
