from __future__ import annotations

import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from core.mi import MiStorage

try:
    from PySide2.QtWidgets import QApplication, QFileDialog
    from ui.qml_bridge import MiBridge
    from ui.qml_bridge.mi_bridge import logger as bridge_logger
except Exception as exc:
    MiBridge = None
    IMPORT_ERROR = exc
else:
    IMPORT_ERROR = None


_ADMIN_RECORDS = (
    ("MaterialType", "test_type", {"key": "test_type", "name": "测试物料"}),
    ("OfficialMaterial", "test_material", {
        "id": "test_material", "material_type_key": "test_type", "name": "测试材料",
    }),
    ("ParamDictItem", "test_param", {"id": "test_param", "dict_key": "inks", "value": "测试油墨"}),
    ("OfficialModule", "test_module", {
        "id": "test_module", "name": "测试模块", "steps": [{"name": "测试工序"}], "scope": "local",
    }),
    ("MaterialBinding", "test_binding", {
        "id": "test_binding", "material_type_key": "test_type", "module_id": "test_module",
        "anchor_key": "etest",
    }),
    ("BoardFramework", "测试板类", {
        "board_type": "测试板类", "display_name": "测试框架", "module_ids": ["test_module"],
    }),
    ("CustomerRule", "TEST", {
        "customer_code": "TEST", "rules": [{
            "action": "insert_module", "anchor_key": "etest", "module_id": "test_module",
        }],
    }),
)


@unittest.skipUnless(MiBridge is not None, "MI 桥接层不可用：%s" % (IMPORT_ERROR,))
class TestMiBridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bridge = MiBridge(db_path=self.root / "mi_data.db")
        self.addCleanup(self.bridge.shutdown)
        self.pack = str(self.root / "official.mipack.json")

    def _call(self, name, *args):
        result = json.loads(getattr(self.bridge, name)(*args))
        self.assertEqual(set(result), {"ok", "error", "data"})
        if result["ok"]:
            self.assertEqual(result["error"], "")
        return result

    def _ok(self, name, *args):
        result = self._call(name, *args)
        self.assertTrue(result["ok"], result["error"])
        return result["data"]

    def _fail(self, name, *args, reason):
        result = self._call(name, *args)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["data"])
        self.assertIn(reason, result["error"])

    def test_permission_boundary_all_admin_actions(self):
        self.assertFalse(self.bridge.isAdmin)
        for kind, key, record in _ADMIN_RECORDS:
            self._fail(f"save{kind}", json.dumps(record), reason="仅管理端可执行此操作")
            self._fail(f"delete{kind}", key, reason="仅管理端可执行此操作")
        self._fail("exportPackToPath", self.pack, reason="仅管理端可执行此操作")
        self._fail("chooseAndExportPack", reason="仅管理端可执行此操作")
        self._fail("changeAdminPassword", "xytd1234", "new-pwd", reason="仅管理端可执行此操作")
        self._fail("saveMaterialGroup", "{}", reason="仅管理端可执行此操作")
        self._fail("deleteMaterialGroup", "test-group", reason="仅管理端可执行此操作")
        self._fail("batchAssignMaterialGroup", "[]", "test-group", reason="仅管理端可执行此操作")

    def test_custom_categories_admin_permissions_edits_and_change_signals(self):
        self._fail("saveParamDictCategory", "{}", reason="仅管理端可执行此操作")
        self._fail("deleteParamDictCategory", "inks", reason="仅管理端可执行此操作")
        self._ok("loginAdmin", "admin", "xytd1234")
        changes = []
        self.bridge.libraryChanged.connect(lambda: changes.append(json.loads(self.bridge.libraryJson)))
        category = self._ok("saveParamDictCategory", json.dumps({"label": "颜色"}))
        material = self._ok("saveMaterialType", json.dumps({"name": "自定义种类"}))
        updated = self._ok("saveParamDictCategory", json.dumps({**category, "label": "配色", "keywords": "颜色 配色"}))
        self.assertEqual(updated["keywords"], ["颜色", "配色"])
        self.assertIn(updated, changes[-1]["param_dict_categories"])
        self.assertIn(material, changes[-1]["material_types"])
        self.assertEqual(self._ok("deleteParamDictCategory", "inks"), {})
        self.assertNotIn("inks", {row["key"] for row in changes[-1]["param_dict_categories"]})
        self.assertNotIn("inks", changes[-1]["param_dicts"])
        self.assertEqual(self._ok("deleteParamDictCategory", category["key"]), {})
        self.assertEqual(self._ok("deleteMaterialType", material["key"]), {})
        self.assertEqual(len(changes), 6)
        self.assertNotIn(updated, changes[-1]["param_dict_categories"])
        self.assertNotIn(material, changes[-1]["material_types"])

    def test_group_and_scope_admin_flow_refreshes_library_once_per_change(self):
        self._ok("loginAdmin", "admin", "xytd1234")
        changes = []
        self.bridge.libraryChanged.connect(lambda: changes.append(self.bridge.libraryJson))
        group = self._ok("saveMaterialGroup", json.dumps({"material_type_key": "pi_stiffener", "name": "补强组"}))
        library = json.loads(self.bridge.libraryJson)
        material = next(row for row in library["official_materials"] if row["material_type_key"] == "pi_stiffener")
        key = material["id"]
        self.assertEqual(self._ok("batchAssignMaterialGroup", "[]", group["id"]), {"updated_count": 0})
        self.assertEqual(self._ok("batchAssignMaterialGroup", json.dumps([key]), group["id"]), {"updated_count": 1})
        for scope, target in (("type", ""), ("group", group["id"]), ("material", key)):
            self._ok("saveMaterialBinding", json.dumps({
                "material_type_key": "pi_stiffener", "scope_type": scope, "target_id": target,
                "module_id": "mod_clean_028",
            }))
        self._ok("deleteMaterialGroup", group["id"])
        self.assertEqual(len(changes), 6)
        library = json.loads(changes[-1])
        self.assertEqual(library["material_groups"], [])
        self.assertIn(material, library["official_materials"])
        self.assertEqual({row["scope_type"] for row in library["material_bindings"]
                          if row["module_id"] == "mod_clean_028"}, {"type", "material"})

    def test_draft_aux_and_material_sync_reuse_the_refreshed_library(self):
        self._ok("loginAdmin", "admin", "xytd1234")
        self._ok("saveCustomerRule", json.dumps({
            "customer_code": "CACHE", "rules": [{"anchor_key": "cut", "action": "append_note",
                                                 "target_field": "remark", "text_payload": "刷新后的要求"}],
        }))
        library = json.loads(self.bridge.libraryJson)
        wizard = {"header": {"model_no": "TEST", "customer_code": "CACHE"}, "material_counts": {"emi_film": 1}}
        with patch.object(MiStorage, "library_snapshot", side_effect=AssertionError("不应重复读取整库")):
            doc = self._ok("generateDraft", json.dumps(wizard))
            cut = next(step for step in doc["process_steps"] if step["anchor_key"] == "cut")
            self.assertIn("刷新后的要求", cut["remark"])
            self.assertEqual(self._ok("syncAuxCards", json.dumps(doc)), doc["aux_cards"])
            bom = json.dumps(doc["bom_items"])
            plan = self._ok("planMaterialProcessSync", json.dumps(doc), bom, bom)
            self.assertFalse(plan["has_changes"])
        self.assertEqual(self.bridge._library, library)

    def test_user_material_sync_slot_calculates_without_writing_document(self):
        wizard = {"header": {"model_no": "TEST-GROUP", "board_type": "双面板"},
                  "material_counts": {"pi_stiffener": 1}}
        draft = self._ok("generateDraft", json.dumps(wizard))
        saved = self._ok("saveDocument", json.dumps(draft))
        steps = []
        self.bridge.documentsChanged.connect(lambda: steps.append(self.bridge.documentsJson))
        old = saved["bom_items"]
        new = [item for item in old if item["material_type_key"] != "pi_stiffener"]
        result = self._ok("planMaterialProcessSync", json.dumps(saved), json.dumps(old), json.dumps(new))
        self.assertFalse(self.bridge.isAdmin)
        self.assertTrue(result["has_changes"])
        self.assertEqual(result["added_modules"], [])
        self.assertEqual([row["id"] for row in result["removed_modules"]], ["mod_pi_stiffener"])
        self.assertEqual([step["seq_no"] for step in result["process_steps"]],
                         list(range(1, len(result["process_steps"]) + 1)))
        self.assertFalse(steps)
        self.assertEqual(self._ok("loadDocument", saved["id"]), saved)

    def test_administrator_crud_and_signals(self):
        admin_states, library_changes = [], []
        self.bridge.adminStateChanged.connect(lambda: admin_states.append(self.bridge.isAdmin))
        self.bridge.libraryChanged.connect(lambda: library_changes.append(self.bridge.libraryVersion))
        self._fail("loginAdmin", "admin", "bad", reason="账号或密码不正确")
        self._ok("loginAdmin", "admin", "xytd1234")
        for kind, _, record in _ADMIN_RECORDS:
            saved = self._ok(f"save{kind}", json.dumps(record))
            if kind == "OfficialModule":
                self.assertEqual(saved["scope"], "official")
        self._fail("deleteBoardFramework", "通用基础", reason="默认板类")
        self.assertEqual(self._ok("exportPackToPath", self.pack)["counts"]["customer_rules"], 4)
        for kind, key, _ in reversed(_ADMIN_RECORDS):
            self._ok(f"delete{kind}", key)
        self._ok("changeAdminPassword", "xytd1234", "new-pwd")
        self._ok("logoutAdmin")
        self._fail("loginAdmin", "admin", "xytd1234", reason="账号或密码不正确")
        self._ok("loginAdmin", "admin", "new-pwd")
        self.assertEqual(admin_states, [True, False, True])
        self.assertEqual(len(library_changes), 14)

    def test_user_creation_edit_export_and_pack_import(self):
        documents_changes = []
        self.bridge.documentsChanged.connect(lambda: documents_changes.append(self.bridge.documentsJson))
        self._ok("loginAdmin", "admin", "xytd1234")
        self._ok("exportPackToPath", self.pack)
        self._ok("logoutAdmin")
        local = self._ok("saveLocalModule", json.dumps({
            "name": "本地模块", "scope": "official", "steps": [{"name": "本地工序"}],
        }))
        self.assertEqual(local["scope"], "local")
        self._fail("deleteLocalModule", "mod_cut", reason="找不到")

        wizard = {"header": {"model_no": "TEST-1", "board_type": "双面板", "customer_code": "206"},
                  "material_counts": {"emi_film": 2}}
        draft = self._ok("generateDraft", json.dumps(wizard))
        self.assertEqual(draft["id"], "")
        self.assertEqual(len(draft["aux_cards"]), 2)
        self.assertEqual(self._ok("syncAuxCards", json.dumps(draft)), draft["aux_cards"])
        saved = self._ok("saveDocument", json.dumps(draft))
        self.assertEqual(self._ok("loadDocument", saved["id"]), saved)
        self.assertEqual(self._ok("refreshDocuments", "206", "双面板")[0]["id"], saved["id"])
        duplicated = self._ok("duplicateDocument", saved["id"], "TEST-2")
        self._ok("deleteDocument", duplicated["id"])
        self.assertEqual(len(documents_changes), 4)
        self.assertEqual(json.loads(documents_changes[-1])[0]["id"], saved["id"])
        xlsx = self.root / "导出.xlsx"
        self.assertEqual(self._ok("exportExcelToPath", json.dumps(saved), str(xlsx))["file_path"], str(xlsx))
        self.assertTrue(xlsx.is_file())
        metadata = self._ok("inspectPackFile", self.pack)
        self.assertEqual(self._ok("importPackFromPath", self.pack), metadata)
        library = json.loads(self.bridge.libraryJson)
        self.assertIn(local, library["process_modules"])
        self.assertEqual(self.bridge.libraryVersion, metadata["library_version"])
        self.assertEqual(self._ok("loadDocument", saved["id"]), saved)
        self._ok("deleteLocalModule", local["id"])

    def test_failures_and_dialog_cancellation_cross_as_json(self):
        errors = []
        self.bridge.errorOccurred.connect(errors.append)
        self._fail("generateDraft", "[", reason="JSON")
        self.assertTrue(errors)
        self._ok("loginAdmin", "admin", "xytd1234")
        with patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as dialog:
            expected = {"ok": False, "error": "", "data": {"cancelled": True}}
            self.assertEqual(self._call("chooseAndExportPack"), expected)
            doc = json.dumps({"header": {"model_no": "M-1"}})
            self.assertEqual(self._call("chooseAndExportExcel", doc), expected)
            self.assertEqual(dialog.call_args.args[2], "M-1_MI流程卡.xlsx")
        with patch.object(QFileDialog, "getOpenFileName", return_value=("", "")):
            self.assertEqual(self._call("chooseAndInspectPack"), expected)

    def test_shared_models_pass_through_draft_and_save_dialog_uses_compact_filename(self):
        wizard = {"header": {"model_no": "M1", "shared_models": [
            {"model_no": " M2 ", "customer_name": " 客户乙 "},
            {"model_no": "M1", "customer_name": "重复项"},
        ]}, "material_counts": {}}
        draft = self._ok("generateDraft", json.dumps(wizard))
        self.assertEqual(draft["header"]["shared_models"], [{"model_no": "M2", "customer_name": "客户乙"}])
        cases = (
            ("M1", [], "M1_MI流程卡.xlsx"),
            ("M1", ["M2"], "M1_M2_MI流程卡.xlsx"),
            ("M1", ["M2", "M3", "M3", " "], "M1等3个型号_MI流程卡.xlsx"),
            ("M:1", ["M/2"], "M_1_M_2_MI流程卡.xlsx"),
        )
        with patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as dialog:
            for primary, shared, name in cases:
                with self.subTest(name=name):
                    doc = {"header": {"model_no": primary, "shared_models": [{"model_no": item} for item in shared]}}
                    result = self._call("chooseAndExportExcel", json.dumps(doc))
                    self.assertEqual(result, {"ok": False, "error": "", "data": {"cancelled": True}})
                    self.assertEqual(dialog.call_args.args[2], name)

    def test_user_document_handoff_and_refresh_signals(self):
        path = str(self.root / "转交.midoc.json")
        doc = {"header": {"model_no": "M:1", "shared_models": [{"model_no": "M/2"}]}}
        raw = json.dumps(doc)
        changes, notices = [], []
        self.bridge.documentsChanged.connect(lambda: changes.append(json.loads(self.bridge.documentsJson)))
        self.bridge.noticeOccurred.connect(notices.append)
        self.assertFalse(self.bridge.isAdmin)
        self.assertEqual(self._ok("exportDocumentToPath", raw, path)["model_no"], "M:1 / M/2")
        self.assertEqual(self._ok("inspectDocumentFile", path)["conflicts"], [])
        self.assertFalse(changes)
        saved = self._ok("importDocumentFromPath", path)["document"]
        self.assertEqual(changes[0][0]["id"], saved["id"])
        with patch.object(QFileDialog, "getOpenFileName", return_value=(path, "")):
            self.assertEqual(self._ok("chooseAndInspectDocument")["conflicts"][0]["id"], saved["id"])
        with patch.object(QFileDialog, "getSaveFileName",
                   return_value=(str(self.root / "副本"), "")) as dialog:
            self.assertEqual(self._ok("chooseAndExportDocumentById", saved["id"])["file_path"],
                             str(self.root / "副本.midoc.json"))
            self.assertEqual(dialog.call_args.args[2], "M_1_M_2_MI交接.midoc.json")
        self._fail("importDocumentFromPath", path, "overwrite", reason="必须指定")
        self.assertTrue(self._ok("importDocumentFromPath", path, "overwrite", saved["id"])["overwritten"])
        self.assertEqual(len(changes), 2)
        self.assertEqual(notices, ["MI 交接文件已导出", "MI 流程卡已导入", "MI 交接文件已导出", "已覆盖更新本地 MI 流程卡"])
        with patch.object(self.bridge._storage, "import_document",
                          side_effect=sqlite3.OperationalError("database is locked")), \
                self.assertLogs(bridge_logger.name, level="ERROR"):
            result = self._call("importDocumentFromPath", path)
        self.assertIn("MI 流程卡导入失败", result["error"])
        self.assertIn("数据库正被占用", result["error"])
        self.assertEqual(len(changes), 2)
        cancelled = {"ok": False, "error": "", "data": {"cancelled": True}}
        with patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as dialog:
            doc["header"]["shared_models"].append({"model_no": "第三型"})
            self.assertEqual(self._call("chooseAndExportDocument", json.dumps(doc)), cancelled)
            self.assertEqual(dialog.call_args.args[2], "M_1等3个型号_MI交接.midoc.json")
        with patch.object(QFileDialog, "getOpenFileName", return_value=("", "")):
            self.assertEqual(self._call("chooseAndInspectDocument"), cancelled)

    def test_database_properties_report_the_active_path_and_temp_warning(self):
        self.assertEqual(self.bridge.databasePath, str(self.root / "mi_data.db"))
        self.assertFalse(self.bridge.usingTempFallback)
        bridge = MiBridge()
        self.addCleanup(bridge.shutdown)
        path = self.root / "fallback" / "mi_data.db"
        with patch("core.mi.storage._resolve_default_db_path", return_value=path), \
                patch("core.mi.storage.gettempdir", return_value=str(self.root)), \
                self.assertLogs(bridge_logger.name, level="WARNING") as logs:
            self.assertTrue(bridge.usingTempFallback)
            self.assertEqual(bridge.databasePath, str(path))
        self.assertIn(str(path), logs.output[-1])
        bridge.shutdown()
        self.assertEqual(bridge.databasePath, "")
        self.assertFalse(bridge.usingTempFallback)

    def test_explicit_readonly_database_returns_chinese_error_without_fallback(self):
        path = self.root / "mi_data.db"
        with closing(MiStorage(path)):
            connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, isolation_level=None)
        with patch("core.mi.storage._resolve_default_db_path") as resolve, \
                patch("core.mi.storage.sqlite3.connect", return_value=connection) as connect:
            self._ok("loginAdmin", "admin", "xytd1234")
            with self.assertLogs(bridge_logger.name, level="ERROR"):
                result = self._call("saveBoardFramework", json.dumps(_ADMIN_RECORDS[5][2]))
        self.assertFalse(result["ok"])
        self.assertIsNone(result["data"])
        self.assertIn("MI 数据库无法写入", result["error"])
        self.assertIn(str(path), result["error"])
        self.assertNotIn("attempt to write a readonly database", result["error"])
        connect.assert_called_once_with(str(path), isolation_level=None)
        resolve.assert_not_called()

    def test_locked_save_and_readonly_pack_import_show_chinese_errors(self):
        self._ok("loginAdmin", "admin", "xytd1234")
        self._ok("exportPackToPath", self.pack)
        with patch.object(self.bridge._storage, "save_record",
                          side_effect=sqlite3.OperationalError("database is locked")), \
                self.assertLogs(bridge_logger.name, level="ERROR"):
            result = self._call("saveBoardFramework", json.dumps(_ADMIN_RECORDS[5][2]))
        self.assertEqual(result, {"ok": False, "error": "MI 数据库正被占用，请稍后重试", "data": None})
        with patch.object(self.bridge._storage, "replace_official_library",
                          side_effect=sqlite3.OperationalError("attempt to write a readonly database")), \
                self.assertLogs(bridge_logger.name, level="ERROR"):
            result = self._call("importPackFromPath", self.pack)
        self.assertFalse(result["ok"])
        self.assertIn("原有库未更新", result["error"])
        self.assertIn("MI 数据库无法写入", result["error"])
        self.assertNotIn("attempt to write a readonly database", result["error"])
        with patch.object(self.bridge._storage, "_backup", side_effect=PermissionError("Access denied")), \
                self.assertLogs("FPCInspect.core.mi.storage", level="WARNING"):
            result = self._call("importPackFromPath", self.pack)
        self.assertFalse(result["ok"])
        self.assertIn("无法备份旧库", result["error"])
        self.assertNotIn("Access denied", result["error"])

    def test_application_context_and_slot_metadata(self):
        try:
            from PySide2.QtQml import QQmlApplicationEngine
        except (ImportError, OSError) as exc:
            self.skipTest("QtQml 不可用：%s" % exc)
        from app_qml import create_engine
        from ui.qml_bridge import AppBridge

        db_path = self.root / "app_mi_data.db"
        with patch.object(AppBridge, "_load_last_root"), patch("config.config_dir", return_value=self.root):
            application = AppBridge(mi_db_path=db_path)
        self.addCleanup(application.shutdown)
        engine = QQmlApplicationEngine()
        with patch("app_qml.QQmlApplicationEngine", return_value=engine), patch.object(engine, "load"):
            with patch("app_qml.register_qml_types"):
                self.assertIs(create_engine(application).rootContext().contextProperty("miBridge"), application.mi)
        self.assertTrue(db_path.is_file())
        meta = application.mi.metaObject()
        for kind in ("LocalModule", "MaterialType", "MaterialGroup", "OfficialMaterial", "ParamDictCategory",
                     "ParamDictItem", "OfficialModule", "MaterialBinding", "BoardFramework", "CustomerRule"):
            for action in ("save", "delete"):
                signature = f"{action}{kind}(QString)"
                index = meta.indexOfSlot(signature)
                self.assertGreaterEqual(index, 0, signature)
                self.assertEqual(meta.method(index).typeName(), "QString", signature)
        for signature in ("refreshDocuments()", "refreshDocuments(QString)",
                          "refreshDocuments(QString,QString)", "generateDraft(QString)",
                          "exportExcelToPath(QString,QString)", "saveMaterialGroup(QString)",
                          "deleteMaterialGroup(QString)", "batchAssignMaterialGroup(QString,QString)",
                          "saveParamDictCategory(QString)", "deleteParamDictCategory(QString)",
                          "exportDocumentToPath(QString,QString)", "chooseAndExportDocument(QString)",
                          "chooseAndExportDocumentById(QString)", "inspectDocumentFile(QString)",
                          "chooseAndInspectDocument()", "importDocumentFromPath(QString)",
                          "importDocumentFromPath(QString,QString)", "importDocumentFromPath(QString,QString,QString)",
                          "planMaterialProcessSync(QString,QString,QString)"):
            self.assertGreaterEqual(meta.indexOfSlot(signature), 0, signature)
        for name in ("libraryVersion", "libraryJson", "documentsJson", "isAdmin", "usingTempFallback", "databasePath"):
            self.assertTrue(meta.property(meta.indexOfProperty(name)).hasNotifySignal())
        application.shutdown()
        self.assertFalse(json.loads(application.mi.loadDocument("missing"))["ok"])
