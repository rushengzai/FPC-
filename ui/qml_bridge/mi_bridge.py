from __future__ import annotations

import logging
import re
import sqlite3
from functools import wraps

from PySide2.QtCore import QObject, Property, Signal, Slot
from PySide2.QtWidgets import QFileDialog

from app_common import MI_EDITION_GENERIC, MI_EDITION_XYTD
from config import APP_NAME
from core.mi import MiError, MiStorage, doc_io, pack_io, synthesizer, template_excel
from core.mi.models import (
    array, header_models, json_text, mapping, normalize_aux, normalize_bom_items, normalize_document,
    normalize_mi_edition, parse_json, required, rows,
)


logger = logging.getLogger(f"{APP_NAME}.{__name__}")
_CANCELLED = {"ok": False, "error": "", "data": {"cancelled": True}}
_DOC_FILTER = "MI 流程卡文件 (*.midoc.json)"
_EXCEL_FILTER = "Excel 工作簿 (*.xlsx)"


def _default_doc_stem(doc):
    models = [re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", model) for model in header_models(doc["header"])]
    return "_".join(models) if len(models) <= 2 else f"{models[0]}等{len(models)}个型号"


def _sqlite_error_message(exc, path):
    detail = str(exc).lower()
    location = f"（路径：{path}）" if path is not None else ""
    if "readonly" in detail or "read-only" in detail:
        return (f"MI 数据库无法写入{location}。文件可能为只读或被安全软件拦截，"
                "请检查文件和目录的权限后重试")
    if "locked" in detail or "busy" in detail:
        return "MI 数据库正被占用，请稍后重试"
    if "unable to open" in detail:
        return f"MI 数据库无法打开{location}，请检查文件和目录的权限后重试"
    if "disk is full" in detail:
        return f"MI 数据库所在磁盘空间不足{location}，请释放空间后重试"
    if "disk i/o error" in detail:
        return f"MI 数据库读写失败{location}，请检查磁盘和目录权限后重试"
    if "malformed" in detail or "not a database" in detail:
        return f"MI 数据库文件无法读取{location}，请检查文件是否损坏"
    return f"MI 数据库操作失败{location}，请查看应用日志"


def _action(method):
    @wraps(method)
    def run(self, *args):
        try:
            data = method(self, *args)
            if data is _CANCELLED:
                return json_text(data)
            return json_text({"ok": True, "error": "", "data": data})
        except Exception as exc:
            message = self._report_error(exc)
            return json_text({"ok": False, "error": message, "data": None})
    return run


def _make_catalog_slot(catalog, action):
    handler = "_save_record" if action.startswith("save") else "_delete_record"

    def method(self, value):
        return getattr(self, handler)(catalog, value)

    method.__name__ = action
    return Slot(str, result=str)(_action(method))


class MiBridge(QObject):
    adminStateChanged = Signal()
    libraryChanged = Signal()
    documentsChanged = Signal()
    errorOccurred = Signal(str)
    noticeOccurred = Signal(str)

    def __init__(self, parent=None, *, db_path=None, edition=MI_EDITION_XYTD):
        super().__init__(parent)
        self._edition = normalize_mi_edition(edition)
        self._db_path = db_path
        self._storage = None
        self._closed = False
        self._is_admin = False
        self._library = {}
        self._library_json = "{}"
        self._documents_json = "[]"
        self._document_filters = ("", "")

    def _report_error(self, exc):
        sqlite_error = exc.__cause__ if isinstance(exc, MiError) else exc
        if isinstance(sqlite_error, sqlite3.Error):
            logger.exception("MI 数据库操作失败")
            path = self._storage.db_path if self._storage is not None else self._db_path
            message = _sqlite_error_message(sqlite_error, path)
            if sqlite_error is not exc:
                message = f"{exc}。{message}"
        elif isinstance(exc, MiError):
            message = str(exc)
        else:
            logger.exception("MI 流程卡操作失败")
            if isinstance(exc, OSError):
                message = "MI 文件操作失败，请检查文件和目录权限，或查看应用日志"
            else:
                message = "MI 操作失败，请查看应用日志"
        self.errorOccurred.emit(message)
        return message

    def _database(self):
        if self._closed:
            raise MiError("MI 数据库已关闭")
        if self._storage is None:
            storage = MiStorage(self._db_path, edition=self._edition)
            try:
                library = storage.library_snapshot()
                library_json = json_text(library)
                documents_json = json_text(storage.list_documents(*self._document_filters))
            except BaseException:
                storage.close()
                raise
            self._storage = storage
            self._library = library
            self._library_json = library_json
            self._documents_json = documents_json
            if storage.using_temp_fallback:
                logger.warning("MI 数据库位于系统临时目录，清理临时文件可能导致数据丢失：%s", storage.db_path)
        return self._storage

    def initialize(self):
        try:
            self._database()
        except Exception as exc:
            self._report_error(exc)

    def shutdown(self):
        self._closed = True
        if self._storage is not None:
            try:
                self._storage.close()
            except sqlite3.Error as exc:
                self._report_error(exc)
            finally:
                self._storage = None

    miEdition = Property(str, lambda self: self._edition, constant=True)
    isGenericEdition = Property(bool, lambda self: self._edition == MI_EDITION_GENERIC, constant=True)

    def _excel_template_json(self):
        if not self._closed:
            try:
                return json_text(self._database().get_excel_template())
            except Exception as exc:
                self._report_error(exc)
        return "{}"

    excelTemplateJson = Property(str, _excel_template_json, notify=libraryChanged)

    @Property(bool, notify=adminStateChanged)
    def isAdmin(self):
        return self._is_admin

    @Property(bool, notify=libraryChanged)
    def usingTempFallback(self):
        if self._storage is None and not self._closed:
            self.initialize()
        return bool(self._storage is not None and self._storage.using_temp_fallback)

    @Property(str, notify=libraryChanged)
    def databasePath(self):
        if self._storage is None and not self._closed:
            self.initialize()
        return str(self._storage.db_path.absolute()) if self._storage is not None else ""

    @Property(str, notify=libraryChanged)
    def libraryVersion(self):
        if self._storage is None and not self._closed:
            self.initialize()
        return self._library.get("library_version", "")

    @Property(str, notify=libraryChanged)
    def libraryJson(self):
        if self._storage is None and not self._closed:
            self.initialize()
        return self._library_json

    @Property(str, notify=documentsChanged)
    def documentsJson(self):
        if self._storage is None and not self._closed:
            self.initialize()
        return self._documents_json

    def _require_admin(self):
        if not self._is_admin:
            raise MiError("仅管理端可执行此操作")

    def _current_library(self):
        self._database()
        return self._library

    def _refresh_library(self):
        self._library = self._database().library_snapshot()
        self._library_json = json_text(self._library)
        self.libraryChanged.emit()

    def _refresh_documents(self):
        documents = self._database().list_documents(*self._document_filters)
        self._documents_json = json_text(documents)
        self.documentsChanged.emit()
        return documents

    @Slot(str, str, result=str)
    @_action
    def loginAdmin(self, username, password):
        if not self._database().authenticate(username.strip(), password):
            raise MiError("管理员账号或密码不正确")
        self._is_admin = True
        self.adminStateChanged.emit()
        return {"isAdmin": True}

    @Slot(result=str)
    @_action
    def logoutAdmin(self):
        self._is_admin = False
        self.adminStateChanged.emit()
        return {"isAdmin": False}

    @Slot(str, str, result=str)
    @_action
    def changeAdminPassword(self, old_pwd, new_pwd):
        self._require_admin()
        self._database().change_password(old_pwd, new_pwd)
        self.noticeOccurred.emit("管理员密码已更新")
        return {}

    @Slot(str, result=str)
    @_action
    def saveExcelTemplateSchema(self, schema_json):
        self._require_admin()
        template = self._database().save_excel_template(parse_json(schema_json, "Excel 模板契约"))
        self._refresh_library()
        return template

    def _active_excel_template(self):
        storage = self._database()
        _, workbook = storage.get_excel_template_workbook()
        return storage.get_excel_template(), workbook

    @Slot(result=str)
    @_action
    def inspectActiveExcelTemplate(self):
        template, workbook = self._active_excel_template()
        if workbook is None:
            workbook = template_excel.build_default_template_workbook(template["schema"])
        preview = template_excel.inspect_excel_template(workbook, file_name=template["file_name"])
        return {"template": template, "preview": preview}

    def _upload_excel_template(self, file_path):
        storage = self._database()
        schema = storage.get_excel_template()["schema"]
        workbook, schema, preview = template_excel.prepare_excel_template_upload(
            required(file_path, "Excel 模板路径"), schema,
        )
        saved = storage.save_excel_template(schema, file_name=preview["file_name"], workbook_bytes=workbook)
        self._refresh_library()
        return {"template": saved, "preview": preview}

    @Slot(str, result=str)
    @_action
    def uploadExcelTemplateFromPath(self, file_path):
        self._require_admin()
        return self._upload_excel_template(file_path)

    @Slot(result=str)
    @_action
    def chooseAndUploadExcelTemplate(self):
        self._require_admin()
        path, _ = QFileDialog.getOpenFileName(None, "选择 Excel 模板文件", "", "Excel 模板 (*.xlsx *.xlsm *.xls)")
        return self._upload_excel_template(path) if path else _CANCELLED

    def _export_template_sample(self, file_path):
        template, workbook = self._active_excel_template()
        schema = template["schema"]
        sample = template_excel.build_sample_document(schema)
        path = template_excel.export_generic_excel(sample, schema, workbook, required(file_path, "Excel 文件路径"))
        return {"file_path": path}

    @Slot(str, result=str)
    @_action
    def exportTemplateSampleToPath(self, file_path):
        self._require_admin()
        return self._export_template_sample(file_path)

    @Slot(result=str)
    @_action
    def chooseAndExportTemplateSample(self):
        self._require_admin()
        path, _ = QFileDialog.getSaveFileName(None, "导出模板测试样例", "MI模板测试样例.xlsx", _EXCEL_FILTER)
        if not path:
            return _CANCELLED
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        return self._export_template_sample(path)

    @Slot(result=str)
    @Slot(str, result=str)
    @Slot(str, str, result=str)
    @_action
    def refreshDocuments(self, keyword="", board_type=""):
        self._document_filters = (keyword, board_type)
        return self._refresh_documents()

    @Slot(str, result=str)
    @_action
    def loadDocument(self, doc_id):
        return self._database().load_document(doc_id)

    @Slot(str, result=str)
    @_action
    def saveDocument(self, doc_json):
        doc = self._database().save_document(parse_json(doc_json, "MI 单据"))
        self._refresh_documents()
        return doc

    @Slot(str, result=str)
    @_action
    def deleteDocument(self, doc_id):
        self._database().delete_document(doc_id)
        self._refresh_documents()
        return {}

    @Slot(str, str, result=str)
    @_action
    def duplicateDocument(self, doc_id, new_model_no):
        doc = self._database().duplicate_document(doc_id, new_model_no)
        self._refresh_documents()
        return doc

    @Slot(str, result=str)
    @_action
    def generateDraft(self, wizard_json):
        return synthesizer.generate_draft(
            self._current_library(), parse_json(wizard_json, "新建向导"), edition=self._edition
        )

    @Slot(str, result=str)
    @_action
    def syncAuxCards(self, doc_json):
        doc = mapping(parse_json(doc_json, "MI 单据"), "MI 单据")
        types = {row["key"]: row for row in self._current_library()["material_types"]}
        return synthesizer.sync_aux_cards(
            normalize_bom_items(doc.get("bom_items", [])), rows(doc, "aux_cards", normalize_aux), types
        )

    @Slot(str, str, str, result=str)
    @_action
    def planMaterialProcessSync(self, doc_json, old_bom_json, new_bom_json):
        doc = parse_json(doc_json, "MI 单据")
        old_bom = parse_json(old_bom_json, "原物料列表")
        new_bom = parse_json(new_bom_json, "新物料列表")
        return synthesizer.plan_material_process_sync(
            self._current_library(), doc, old_bom, new_bom
        )

    def _save_record(self, catalog, raw):
        if catalog != "local_modules":
            self._require_admin()
        row = self._database().save_record(catalog, parse_json(raw, "库记录"))
        self._refresh_library()
        return row

    def _delete_record(self, catalog, key):
        if catalog != "local_modules":
            self._require_admin()
        self._database().delete_record(catalog, key)
        self._refresh_library()
        return {}

    saveLocalModule = _make_catalog_slot("local_modules", "saveLocalModule")
    deleteLocalModule = _make_catalog_slot("local_modules", "deleteLocalModule")
    saveMaterialType = _make_catalog_slot("material_types", "saveMaterialType")
    deleteMaterialType = _make_catalog_slot("material_types", "deleteMaterialType")
    saveMaterialGroup = _make_catalog_slot("material_groups", "saveMaterialGroup")
    deleteMaterialGroup = _make_catalog_slot("material_groups", "deleteMaterialGroup")

    @Slot(str, str, result=str)
    @_action
    def batchAssignMaterialGroup(self, material_ids_json, group_id):
        self._require_admin()
        ids = array(parse_json(material_ids_json, "材料型号标识列表"), "材料型号标识列表")
        if not ids:
            return {"updated_count": 0}
        count = self._database().batch_assign_material_group(ids, group_id)
        self._refresh_library()
        return {"updated_count": count}

    saveOfficialMaterial = _make_catalog_slot("official_materials", "saveOfficialMaterial")
    deleteOfficialMaterial = _make_catalog_slot("official_materials", "deleteOfficialMaterial")
    saveParamDictCategory = _make_catalog_slot("param_dict_categories", "saveParamDictCategory")
    deleteParamDictCategory = _make_catalog_slot("param_dict_categories", "deleteParamDictCategory")
    saveParamDictItem = _make_catalog_slot("param_dict_items", "saveParamDictItem")
    deleteParamDictItem = _make_catalog_slot("param_dict_items", "deleteParamDictItem")
    saveOfficialModule = _make_catalog_slot("official_modules", "saveOfficialModule")
    deleteOfficialModule = _make_catalog_slot("official_modules", "deleteOfficialModule")
    saveMaterialBinding = _make_catalog_slot("material_bindings", "saveMaterialBinding")
    deleteMaterialBinding = _make_catalog_slot("material_bindings", "deleteMaterialBinding")
    saveBoardFramework = _make_catalog_slot("board_frameworks", "saveBoardFramework")
    deleteBoardFramework = _make_catalog_slot("board_frameworks", "deleteBoardFramework")
    saveCustomerRule = _make_catalog_slot("customer_rules", "saveCustomerRule")
    deleteCustomerRule = _make_catalog_slot("customer_rules", "deleteCustomerRule")

    def _export_pack(self, file_path):
        result = pack_io.export_pack(self._database(), required(file_path, "数据包路径"))
        self.noticeOccurred.emit("官方数据包已导出")
        return result

    @Slot(str, result=str)
    @_action
    def exportPackToPath(self, file_path):
        self._require_admin()
        return self._export_pack(file_path)

    @Slot(result=str)
    @_action
    def chooseAndExportPack(self):
        self._require_admin()
        path, _ = QFileDialog.getSaveFileName(
            None, "导出 MI 官方数据包", "xytd_mi_library.mipack.json", "MI 数据包 (*.mipack.json)"
        )
        if not path:
            return _CANCELLED
        if not path.lower().endswith(".mipack.json"):
            path += ".mipack.json"
        return self._export_pack(path)

    @Slot(str, result=str)
    @_action
    def inspectPackFile(self, file_path):
        return pack_io.inspect_pack(required(file_path, "数据包路径"))

    @Slot(result=str)
    @_action
    def chooseAndInspectPack(self):
        path, _ = QFileDialog.getOpenFileName(None, "选择 MI 官方数据包", "", "MI 数据包 (*.mipack.json)")
        if not path:
            return _CANCELLED
        return pack_io.inspect_pack(path)

    @Slot(str, result=str)
    @_action
    def importPackFromPath(self, file_path):
        result = pack_io.import_pack(self._database(), required(file_path, "数据包路径"))
        self._refresh_library()
        self.noticeOccurred.emit("官方库已更新")
        return result

    def _export_document(self, doc, file_path):
        result = doc_io.export_document(self._database(), doc, required(file_path, "交接文件路径"))
        self.noticeOccurred.emit("MI 交接文件已导出")
        return result

    def _choose_export_document(self, doc):
        path, _ = QFileDialog.getSaveFileName(
            None, "导出 MI 流程卡文件", f"{_default_doc_stem(doc)}_MI交接.midoc.json", _DOC_FILTER
        )
        if not path:
            return _CANCELLED
        if not path.lower().endswith(".midoc.json"):
            path += ".midoc.json"
        return self._export_document(doc, path)

    @Slot(str, str, result=str)
    @_action
    def exportDocumentToPath(self, doc_json, file_path):
        return self._export_document(parse_json(doc_json, "MI 单据"), file_path)

    @Slot(str, result=str)
    @_action
    def chooseAndExportDocument(self, doc_json):
        return self._choose_export_document(normalize_document(parse_json(doc_json, "MI 单据")))

    @Slot(str, result=str)
    @_action
    def chooseAndExportDocumentById(self, doc_id):
        return self._choose_export_document(self._database().load_document(doc_id))

    @Slot(str, result=str)
    @_action
    def inspectDocumentFile(self, file_path):
        return doc_io.inspect_document_file(self._database(), required(file_path, "交接文件路径"))

    @Slot(result=str)
    @_action
    def chooseAndInspectDocument(self):
        path, _ = QFileDialog.getOpenFileName(None, "选择 MI 流程卡文件", "", _DOC_FILTER)
        if not path:
            return _CANCELLED
        return doc_io.inspect_document_file(self._database(), path)

    @Slot(str, result=str)
    @Slot(str, str, result=str)
    @Slot(str, str, str, result=str)
    @_action
    def importDocumentFromPath(self, file_path, conflict_mode="keep_both", target_doc_id=""):
        result = doc_io.import_document_file(self._database(), required(file_path, "交接文件路径"),
                                             conflict_mode, target_doc_id)
        self._refresh_documents()
        self.noticeOccurred.emit("已覆盖更新本地 MI 流程卡" if result["overwritten"] else "MI 流程卡已导入")
        return result

    def _export_excel(self, doc, file_path):
        file_path = required(file_path, "Excel 文件路径")
        if self._edition == MI_EDITION_GENERIC:
            template, workbook = self._active_excel_template()
            path = template_excel.export_generic_excel(doc, template["schema"], workbook, file_path)
        else:
            from core.mi.exporter import export_excel

            path = export_excel(doc, file_path)
        self.noticeOccurred.emit("MI 流程卡已导出")
        return {"file_path": path}

    @Slot(str, str, result=str)
    @_action
    def exportExcelToPath(self, doc_json, file_path):
        return self._export_excel(parse_json(doc_json, "MI 单据"), file_path)

    @Slot(str, result=str)
    @_action
    def chooseAndExportExcel(self, doc_json):
        doc = normalize_document(parse_json(doc_json, "MI 单据"), edition=self._edition)
        name = _default_doc_stem(doc)
        path, _ = QFileDialog.getSaveFileName(
            None, "导出 MI 流程卡", f"{name}_MI流程卡.xlsx", _EXCEL_FILTER
        )
        if not path:
            return _CANCELLED
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        return self._export_excel(doc, path)
