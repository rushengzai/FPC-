"""QML 桥接层的数据模型：文件清单与检查项。

约束：
- 只做「领域对象 -> 角色字典」的投影，不持有业务状态；
- 业务动作由 bridge.AppBridge 承担；
- QML 视图层可整体替换，但不允许绕过本层直接访问 core。

角色名是 QML 与 Python 之间的契约，改动需同步 ui/qml 下的绑定。
"""

from __future__ import annotations

from PySide2.QtCore import QAbstractListModel, QModelIndex, Qt, Slot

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


def detail_summary(result: FileResult, round_label: str = "") -> str:
    """说明列文案，与 ui/result_store.py 的 _detail_summary 同一口径。"""
    checks = list(getattr(result, "checks", []) or [])
    if not checks:
        seen = []
        for issue in result.issues:
            if issue.message not in seen:
                seen.append(issue.message)
        text = "；".join(seen)
    else:
        fails = [c for c in checks if c.verdict in ("fail", "error")]
        passes = [c for c in checks if c.verdict == "pass"]
        file_text = status.file_status_text(result)
        if file_text in (status.READ_FAILED, status.REVIEW):
            text = (fails[0].evidence or fails[0].name) if fails else file_text
        elif fails:
            parts = ["%s ✗ %s" % (c.name, c.evidence) for c in fails[:2]]
            if passes:
                parts.append("其余 %d 项通过" % len(passes))
            text = "；".join(parts)
        elif passes:
            text = "已检 %d 项：" % len(passes) + " ".join("%s ✓" % c.name for c in passes)
        else:
            text = ""
    if round_label:
        text = "[%s] %s" % (round_label, text)
    return text


def check_counts(result: FileResult) -> tuple[int, int]:
    """返回文件行展示的（已执行检查数、异常数）。"""
    checks = list(getattr(result, "checks", []) or [])
    executed = [item for item in checks if item.verdict != "skip"]
    abnormal = [item for item in executed if item.verdict in ("fail", "error")]
    return len(executed), len(abnormal)


def check_details(result: FileResult) -> list[dict[str, str]]:
    """把文件已有检查结果投影成 QML 行内展开所需的字段。"""
    return [{
        "name": item.name,
        "verdict": VERDICT_TEXT.get(item.verdict, item.verdict),
        "verdictKind": VERDICT_KIND.get(item.verdict, "warn"),
        "evidence": item.evidence or item.reason or "",
    } for item in list(getattr(result, "checks", []) or [])]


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
        self._labels = {}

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
        result = self._rows[index.row()]
        if role == self.ModelRole:
            return result.model
        if role == self.VersionRole:
            return result.version
        if role == self.FileNameRole:
            return result.path.name
        if role == self.StatusTextRole:
            return status.file_status_text(result)
        if role == self.StatusKindRole:
            return status_kind(status.file_status_text(result))
        if role == self.SummaryRole:
            return detail_summary(result, self._labels.get(str(result.path), ""))
        if role == self.PathRole:
            return str(result.path)
        if role == self.PreviewRole:
            return str(result.preview) if result.preview else ""
        if role == self.KindRole:
            return getattr(result, "kind", "")
        if role == self.CheckTotalRole:
            return check_counts(result)[0]
        if role == self.IssueTotalRole:
            return check_counts(result)[1]
        if role == self.DetailsRole:
            return check_details(result)
        return None

    def set_results(self, results, labels=None):
        self.beginResetModel()
        self._rows = list(results or [])
        self._labels = dict(labels or {})
        self.endResetModel()

    def result_at(self, row):
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def results(self):
        return list(self._rows)

    @Slot(int, result="QVariantMap")
    def row_data(self, row):
        """返回卡片堆叠所需的单行展示数据。"""
        result = self.result_at(int(row))
        if result is None:
            return {}
        check_total, issue_total = check_counts(result)
        text = status.file_status_text(result)
        return {
            "partNo": result.model,
            "version": result.version,
            "fileName": result.path.name,
            "statusText": text,
            "statusKind": status_kind(text),
            "checkTotal": check_total,
            "issueTotal": issue_total,
        }


class CheckListModel(QAbstractListModel):
    """当前文件的检查项明细。"""

    NameRole = Qt.UserRole + 1
    VerdictRole = Qt.UserRole + 2
    VerdictKindRole = Qt.UserRole + 3
    EvidenceRole = Qt.UserRole + 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = []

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
        item = self._rows[index.row()]
        if role == self.NameRole:
            return item.name
        if role == self.VerdictRole:
            return VERDICT_TEXT.get(item.verdict, item.verdict)
        if role == self.VerdictKindRole:
            return VERDICT_KIND.get(item.verdict, "warn")
        if role == self.EvidenceRole:
            return item.evidence or item.reason or ""
        return None

    def set_checks(self, checks):
        self.beginResetModel()
        self._rows = list(checks or [])
        self.endResetModel()
