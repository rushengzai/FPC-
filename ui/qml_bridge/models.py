"""QML 桥接层的数据模型：文件清单与检查项。

约束：
- 只做「领域对象 -> 角色字典」的投影，不持有业务状态；
- 业务动作由 bridge.AppBridge 承担；
- QML 视图层可整体替换，但不允许绕过本层直接访问 core。

角色名是 QML 与 Python 之间的契约，改动需同步 ui/qml 下的绑定。
"""

from __future__ import annotations

from collections import Counter

from PySide2.QtCore import Property, QAbstractListModel, QModelIndex, QSortFilterProxyModel, Qt, Signal, Slot

from core.models import FileResult
from ui import status

VERDICT_TEXT = {
    "pass": "通过",
    "fail": "不通过",
    "error": "无法判定",
    "skip": "不适用",
}

VERDICT_KIND = {
    "pass": "ok",
    "fail": "bad",
    "error": "warn",
    "skip": "na",
}


def status_kind(text: str) -> str:
    """把中文状态文案压成 QML 可判定的语义色名。"""
    if text in (status.OK, status.FIXED):
        return "ok"
    if text in (status.BAD, status.STILL_BAD):
        return "bad"
    if text in (status.NA, status.MISSING):
        return "na"
    return "warn"


def check_counts(result: FileResult) -> tuple[int, int]:
    """返回文件行展示的（已执行检查数、异常数）。"""
    checks = list(getattr(result, "checks", []) or [])
    executed = [item for item in checks if item.verdict != "skip"]
    abnormal = [item for item in executed if item.verdict in ("fail", "error")]
    return len(executed), len(abnormal)


def project_check(item):
    return {
        "name": item.name,
        "verdict": VERDICT_TEXT.get(item.verdict, item.verdict),
        "verdictKind": VERDICT_KIND.get(item.verdict, "warn"),
        "evidence": item.evidence or item.reason or "",
    }


def check_details(result: FileResult) -> list[dict[str, str]]:
    return [project_check(item) for item in getattr(result, "checks", ()) or ()]


class FileListModel(QAbstractListModel):
    """文件清单：一行一个 FileResult，字段预先投影。"""

    ModelRole = Qt.UserRole + 1
    VersionRole = Qt.UserRole + 2
    FileNameRole = Qt.UserRole + 3
    StatusTextRole = Qt.UserRole + 4
    StatusKindRole = Qt.UserRole + 5
    SummaryRole = Qt.UserRole + 6
    PathRole = Qt.UserRole + 7
    PreviewRole = Qt.UserRole + 8
    KindRole = Qt.UserRole + 9
    CheckTotalRole = Qt.UserRole + 10
    IssueTotalRole = Qt.UserRole + 11
    DetailsRole = Qt.UserRole + 12

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = []
        self._snapshots = []
        self._roles = {role: name.decode("ascii") for role, name in self.roleNames().items()}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def roleNames(self):
        return {
            self.ModelRole: b"partNo",
            self.VersionRole: b"version",
            self.FileNameRole: b"fileName",
            self.StatusTextRole: b"statusText",
            self.StatusKindRole: b"statusKind",
            self.SummaryRole: b"summary",
            self.PathRole: b"path",
            self.PreviewRole: b"preview",
            self.KindRole: b"kind",
            self.CheckTotalRole: b"checkTotal",
            self.IssueTotalRole: b"issueTotal",
            self.DetailsRole: b"details",
        }

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        name = self._roles.get(role)
        if name is None:
            return None
        return self._snapshots[index.row()][name]

    def set_results(self, results, labels=None):
        rows = list(results or [])
        labels = labels or {}
        snapshots = []
        for result in rows:
            text = status.file_status_text(result)
            total, abnormal = check_counts(result)
            path = str(result.path)
            snapshots.append({
                "partNo": result.model, "version": result.version, "fileName": result.path.name,
                "statusText": text, "statusKind": status_kind(text),
                "summary": status.detail_summary(result, labels.get(path, "")),
                "path": path, "preview": str(result.preview) if result.preview else "",
                "kind": getattr(result, "kind", ""), "checkTotal": total,
                "issueTotal": abnormal, "details": check_details(result),
            })
        self.beginResetModel()
        self._rows = rows
        self._snapshots = snapshots
        self.endResetModel()

    def set_preview(self, row, preview):
        result = self.result_at(row)
        if result is not None and result.preview != preview:
            result.preview = preview
            self._snapshots[row]["preview"] = str(preview) if preview else ""
            index = self.index(row, 0)
            self.dataChanged.emit(index, index, [self.PreviewRole])

    def status_counts(self):
        return Counter(row["statusKind"] for row in self._snapshots)

    def result_at(self, row):
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def results(self):
        return list(self._rows)

    @Slot(int, result="QVariantMap")
    def row_data(self, row):
        """返回卡片堆叠所需的单行展示数据。"""
        if not 0 <= row < len(self._snapshots):
            return {}
        snapshot = self._snapshots[row]
        return {key: snapshot[key] for key in (
            "partNo", "version", "fileName", "statusText", "statusKind", "checkTotal", "issueTotal")}


class FileFilterProxyModel(QSortFilterProxyModel):
    statusFilterChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._status_filter = ""

    @Property(str, notify=statusFilterChanged)
    def statusFilter(self):
        return self._status_filter

    @statusFilter.setter
    def statusFilter(self, value):
        value = value if value in ("ok", "bad", "warn", "na") else ""
        if value != self._status_filter:
            self._status_filter = value
            self.invalidateFilter()
            self.statusFilterChanged.emit()

    def filterAcceptsRow(self, row, parent):
        if not self._status_filter:
            return True
        model = self.sourceModel()
        return model.data(model.index(row, 0, parent), model.StatusKindRole) == self._status_filter

    @Slot(int, result=int)
    def sourceRow(self, proxy_row):
        return self.mapToSource(self.index(proxy_row, 0)).row()

    @Slot(int, result=int)
    def proxyRow(self, source_row):
        model = self.sourceModel()
        return self.mapFromSource(model.index(source_row, 0)).row() if model is not None else -1

    @Slot(int, result="QVariantMap")
    def row_data(self, proxy_row):
        model = self.sourceModel()
        return model.row_data(self.sourceRow(proxy_row)) if model is not None else {}


class CheckListModel(QAbstractListModel):
    """当前文件的检查项明细。"""

    NameRole = Qt.UserRole + 1
    VerdictRole = Qt.UserRole + 2
    VerdictKindRole = Qt.UserRole + 3
    EvidenceRole = Qt.UserRole + 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = []
        self._roles = {role: name.decode("ascii") for role, name in self.roleNames().items()}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def roleNames(self):
        return {
            self.NameRole: b"name",
            self.VerdictRole: b"verdict",
            self.VerdictKindRole: b"verdictKind",
            self.EvidenceRole: b"evidence",
        }

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        return self._rows[index.row()].get(self._roles.get(role))

    def set_checks(self, checks):
        self.beginResetModel()
        self._rows = [project_check(item) for item in checks or []]
        self.endResetModel()
