from __future__ import annotations

import base64
import json
import os
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import app_common
from core.mi import (
    GENERIC_EMPTY_LIBRARY, GENERIC_LIBRARY_VERSION, MiError, MiStorage,
    default_generic_template_schema, normalize_custom_fields, normalize_template_schema,
)
from core.mi import storage as mi_storage, synthesizer
from core.mi.models import HEADER_DEFAULTS, validate_library
from core.mi.pack_io import _checksum, export_pack, import_pack


class TestMiEditionResolution(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.program = self.root / "program"
        self.bundled = self.root / "bundled"
        self.program.mkdir()
        self.bundled.mkdir()
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("FPC_MI_EDITION", None)
        for patcher in (
            mock.patch.object(app_common, "__file__", str(self.root / "app_common.py")),
            mock.patch.object(sys, "_MEIPASS", str(self.bundled), create=True),
            mock.patch.object(sys, "frozen", True, create=True),
            mock.patch.object(sys, "executable", str(self.program / "FPCInspect.exe")),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _write_edition(self, directory, value):
        (directory / "mi_edition.json").write_text(json.dumps({"edition": value}), encoding="utf-8")

    def test_resolves_cli_environment_packaged_config_source_and_default(self):
        resolve = app_common.resolve_mi_edition
        self.assertEqual(resolve([]), "xytd")
        self._write_edition(self.root, "generic")
        self.assertEqual(resolve([]), "generic")
        self._write_edition(self.program, "xytd")
        self.assertEqual(resolve([]), "xytd")
        self._write_edition(self.bundled, "generic")
        self.assertEqual(resolve([]), "generic")

        os.environ["FPC_MI_EDITION"] = "xytd"
        self.assertEqual(resolve([]), "xytd")
        self.assertEqual(resolve(["--mi-edition=generic"]), "generic")
        with mock.patch.object(sys, "argv", ["app_qml.py", "--mi-edition", "generic"]):
            self.assertEqual(resolve(), "generic")

    def test_logs_invalid_values_and_falls_back(self):
        self._write_edition(self.root, "generic")
        self._write_edition(self.program, "unsupported")
        (self.bundled / "mi_edition.json").write_text("{invalid", encoding="utf-8")
        os.environ["FPC_MI_EDITION"] = "unsupported"
        with self.assertLogs(app_common.APP_NAME, level="WARNING") as logs:
            result = app_common.resolve_mi_edition(["--mi-edition=unsupported", "--mi-edition"])
        self.assertEqual(result, "generic")
        self.assertEqual(len(logs.output), 5)
        for source in ("--mi-edition", "FPC_MI_EDITION", str(self.bundled), str(self.program.resolve())):
            self.assertIn(source, "\n".join(logs.output))


class TestMiTemplateSchema(unittest.TestCase):
    def test_normalizes_example_and_generates_missing_keys(self):
        schema = default_generic_template_schema()
        self.assertEqual(normalize_template_schema(schema), schema)
        del schema["version"]
        del schema["header_fields"][0]["key"]
        del schema["bom_table"]["columns"][1]["key"]
        schema["header_fields"][0]["cell"] = "aa12"
        normalized = normalize_template_schema(schema)
        self.assertEqual(normalized["version"], 1)
        self.assertEqual(normalized["header_fields"][0]["cell"], "AA12")
        self.assertRegex(normalized["header_fields"][0]["key"], r"^hdr_[0-9a-f]{8}$")
        self.assertRegex(normalized["bom_table"]["columns"][1]["key"], r"^col_[0-9a-f]{8}$")

    def test_rejects_invalid_template_fields_and_required_roles(self):
        for path, value, error in (
            (("name",), " ", "模板名称"),
            (("version",), True, "版本"),
            (("source_file_name",), 42, "源文件名"),
            (("header_fields", 0, "cell"), "A0", "单元格坐标"),
            (("header_fields", 0, "sheet"), 1, "工作表"),
            (("header_fields", 1, "key"), " model_no ", "键重复"),
            (("header_fields", 1, "role"), "model_no", "角色重复"),
            (("header_fields", 1, "input_type"), "number", "输入类型"),
            (("bom_table", "enabled"), 1, "是否启用"),
            (("bom_table", "start_row"), 0, "起始行"),
            (("bom_table", "columns", 1, "col"), -1, "列号"),
            (("bom_table", "columns", 2, "dict_key"), None, "词典键"),
            (("bom_table", "columns", 3, "role"), "step_name", "角色"),
            (("flow_table", "columns", 2, "role"), "step_name", "角色重复"),
            (("flow_table", "columns", 1, "role"), "custom", "step_name"),
        ):
            with self.subTest(path=path):
                schema = default_generic_template_schema()
                row = schema
                for key in path[:-1]:
                    row = row[key]
                row[path[-1]] = value
                with self.assertRaisesRegex(MiError, error):
                    normalize_template_schema(schema)

        schema = default_generic_template_schema()
        schema["flow_table"].update(enabled=False, columns=[])
        self.assertEqual(normalize_template_schema(schema)["flow_table"], schema["flow_table"])

    def test_normalizes_custom_field_keys_and_preserves_text(self):
        self.assertEqual(normalize_custom_fields(None), {})
        self.assertEqual(normalize_custom_fields({" spec ": " 文字\n"}), {"spec": " 文字\n"})
        for value in ([], {" ": ""}, {"x": 1}, {" x ": "A", "x": "B"}):
            with self.subTest(value=value), self.assertRaises(MiError):
                normalize_custom_fields(value)


class TestMiGenericStorage(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def _open(self, filename, edition="generic"):
        storage = MiStorage(self.root / filename, edition=edition)
        self.addCleanup(storage.close)
        return storage

    def test_seeds_empty_library_default_template_and_generic_password(self):
        validate_library(GENERIC_EMPTY_LIBRARY)
        storage = self._open("generic.db")
        self.assertEqual(storage.official_snapshot(), GENERIC_EMPTY_LIBRARY)
        self.assertEqual(storage.library_snapshot()["process_modules"], [])
        self.assertEqual(storage.library_version(), GENERIC_LIBRARY_VERSION)
        self.assertTrue(storage.authenticate("admin", "admin1234"))
        self.assertFalse(storage.authenticate("admin", "xytd1234"))
        self.assertEqual(storage.get_excel_template()["schema"], default_generic_template_schema())
        self.assertTrue(storage.get_excel_template()["updated_at"])
        self.assertEqual(storage.get_excel_template_workbook(), ("", None))
        storage.save_record("material_types", {"key": "soft_board", "name": "自定义材料"})
        storage.delete_record("material_types", "soft_board")
        self.assertEqual(storage.official_snapshot(), GENERIC_EMPTY_LIBRARY)

    def test_default_database_filenames_and_rejects_cross_edition_open(self):
        with mock.patch.object(mi_storage.config, "config_dir", return_value=self.root):
            with closing(MiStorage()) as xytd, closing(MiStorage(edition="generic")) as generic:
                self.assertEqual(xytd.db_path, self.root / "mi_data.db")
                self.assertEqual(generic.db_path, self.root / "mi_generic.db")
                self.assertEqual((xytd.edition, generic.edition), ("xytd", "generic"))
                self.assertTrue(xytd.authenticate("admin", "xytd1234"))
                self.assertFalse(xytd.authenticate("admin", "admin1234"))
                self.assertTrue(xytd.official_snapshot()["material_types"])
                with self.assertRaisesRegex(MiError, "不能以 generic"):
                    MiStorage(xytd.db_path, edition="generic")
                with self.assertRaisesRegex(MiError, "不能以 xytd"):
                    MiStorage(generic.db_path)

    def test_generic_fallback_uses_generic_filename(self):
        fallback = self.root / "local" / mi_storage.config.APP_NAME / "mi_generic.db"
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.root / "local")}), \
                mock.patch.object(mi_storage.config, "config_dir", return_value=self.root / "roaming"), \
                mock.patch.object(mi_storage, "_can_write_sqlite", side_effect=lambda path: path == fallback), \
                self.assertLogs(mi_storage.logger.name, level="WARNING"):
            with closing(MiStorage(edition="generic")) as generic:
                self.assertEqual(generic.db_path, fallback)
                self.assertEqual(generic.official_snapshot(), GENERIC_EMPTY_LIBRARY)

    def test_legacy_unmarked_database_only_opens_and_backfills_as_xytd(self):
        path = self.root / "legacy.db"
        with closing(MiStorage(path)) as legacy:
            document = legacy.save_document({"header": {"model_no": "OLD"}})
        with closing(sqlite3.connect(str(path))) as connection, connection:
            connection.execute("DELETE FROM mi_settings WHERE key = 'edition'")
            connection.execute("DROP TABLE mi_excel_template")

        with self.assertRaisesRegex(MiError, "不能以 generic"):
            MiStorage(path, edition="generic")
        with closing(sqlite3.connect(str(path))) as connection:
            self.assertIsNone(connection.execute("SELECT value FROM mi_settings WHERE key = 'edition'").fetchone())
        with closing(MiStorage(path)) as legacy:
            self.assertEqual(legacy.load_document(document["id"]), document)
            self.assertTrue(legacy.authenticate("admin", "xytd1234"))
        with closing(sqlite3.connect(str(path))) as connection:
            self.assertEqual(connection.execute("SELECT value FROM mi_settings WHERE key = 'edition'").fetchone(),
                             ("xytd",))

    def test_schema_only_save_preserves_existing_workbook_and_filename(self):
        storage = self._open("generic.db")
        schema = default_generic_template_schema()
        workbook = b"PK\x03\x04\x00\xff"
        storage.save_excel_template(schema, file_name="工艺.xlsx", workbook_bytes=workbook)
        schema["name"] = "已更新的模板"
        updated = storage.save_excel_template(schema, file_name="忽略的名称.xlsx")
        self.assertEqual(updated["schema"], schema)
        self.assertTrue(updated["has_workbook"])
        self.assertEqual(updated["file_name"], "工艺.xlsx")
        with closing(MiStorage(storage.db_path, edition="generic")) as reopened:
            self.assertEqual(reopened.get_excel_template_workbook(), ("工艺.xlsx", workbook))
            self.assertEqual(reopened.get_excel_template(), updated)

    def test_pack_round_trip_and_cross_edition_rejection_leave_libraries_untouched(self):
        source = self._open("source.db")
        target = self._open("target.db")
        xytd = self._open("xytd.db", "xytd")
        pack_path = self.root / "generic.mipack.json"
        legacy_path = self.root / "legacy.mipack.json"
        schema = default_generic_template_schema()
        schema["name"] = "客户模板"
        workbook = b"PK\x03\x04\x00\xff"
        source.save_excel_template(schema, file_name="工艺.xlsx", workbook_bytes=workbook)
        source.save_record("material_types", {"name": "自定义材料"})
        export_pack(source, pack_path)
        export_pack(xytd, legacy_path)
        pack = json.loads(pack_path.read_text(encoding="utf-8"))
        self.assertEqual(pack["edition"], "generic")
        self.assertEqual(pack["payload"]["excel_template"], {
            "schema": schema, "file_name": "工艺.xlsx", "workbook_base64": base64.b64encode(workbook).decode("ascii"),
        })
        old_pack = json.loads(legacy_path.read_text(encoding="utf-8"))
        self.assertEqual(old_pack.pop("edition"), "xytd")
        self.assertNotIn("excel_template", old_pack["payload"])
        legacy_path.write_text(json.dumps(old_pack, ensure_ascii=False), encoding="utf-8")

        original_xytd = xytd.library_snapshot()
        original_target = target.library_snapshot()
        original_template = target.get_excel_template()
        with self.assertRaisesRegex(MiError, "不能导入到专版"):
            import_pack(xytd, pack_path)
        with self.assertRaisesRegex(MiError, "不能导入到通用版"):
            import_pack(target, legacy_path)
        self.assertEqual(xytd.library_snapshot(), original_xytd)
        self.assertEqual(target.library_snapshot(), original_target)
        self.assertEqual(target.get_excel_template(), original_template)
        self.assertFalse(target.db_path.with_suffix(".db.bak").exists())

        import_pack(target, pack_path)
        self.assertEqual(target.official_snapshot(), source.official_snapshot())
        self.assertEqual(target.get_excel_template()["schema"], schema)
        self.assertEqual(target.get_excel_template_workbook(), ("工艺.xlsx", workbook))
        import_pack(xytd, legacy_path)
        self.assertEqual(xytd.official_snapshot(), old_pack["payload"])

    def test_generic_pack_template_import_is_atomic_and_controls_workbook_replacement(self):
        source = self._open("source.db")
        target = self._open("target.db")
        source.save_record("material_types", {"name": "包内材料"})
        target.save_record("material_types", {"name": "本地材料"})
        target.save_excel_template(default_generic_template_schema(), file_name="本地.xlsx", workbook_bytes=b"local")
        pack_path = self.root / "generic.mipack.json"
        export_pack(source, pack_path)
        pack = json.loads(pack_path.read_text(encoding="utf-8"))
        self.assertEqual(pack["payload"]["excel_template"]["workbook_base64"], "")
        original = target.library_snapshot()
        template = target.get_excel_template()

        pack["payload"]["excel_template"]["workbook_base64"] = "not base64!"
        pack["sha256"] = _checksum(pack["payload"])
        pack_path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
        with self.assertRaisesRegex(MiError, "Base64"):
            import_pack(target, pack_path)
        self.assertFalse(target.db_path.with_suffix(".db.bak").exists())
        self.assertEqual(target.library_snapshot(), original)
        self.assertEqual(target.get_excel_template(), template)

        export_pack(source, pack_path)
        with closing(sqlite3.connect(str(target.db_path))) as connection, connection:
            connection.execute("""
                CREATE TRIGGER block_template BEFORE UPDATE ON mi_excel_template
                BEGIN SELECT RAISE(ABORT, 'test template write failure'); END
            """)
        with self.assertRaisesRegex(MiError, "原有库未更新"):
            import_pack(target, pack_path)
        self.assertEqual(target.library_snapshot(), original)
        self.assertEqual(target.get_excel_template(), template)
        self.assertEqual(target.get_excel_template_workbook(), ("本地.xlsx", b"local"))

        with closing(sqlite3.connect(str(target.db_path))) as connection, connection:
            connection.execute("DROP TRIGGER block_template")
        import_pack(target, pack_path)
        self.assertEqual(target.official_snapshot(), source.official_snapshot())
        self.assertEqual(target.get_excel_template_workbook(), ("", None))

    def test_generates_generic_draft_and_preserves_custom_fields_end_to_end(self):
        storage = self._open("generic.db")
        wizard = {"header": {"model_no": "G01", "customer_code": "X", "custom_fields": {" region ": "华南"}}}
        draft = synthesizer.generate_draft(storage.library_snapshot(), wizard, edition="generic")
        self.assertEqual(draft["bom_items"], [])
        self.assertEqual(draft["process_steps"], [])
        for key, value in HEADER_DEFAULTS.items():
            if value:
                self.assertEqual(draft["header"][key], "")
        self.assertEqual(draft["header"]["custom_fields"], {"region": "华南"})

        storage.save_record("material_types", {"key": "stock", "name": "材料", "default_count": 1})
        storage.save_record("material_types", {"key": "soft_board", "name": "通用自定义类型", "default_count": 0})
        storage.save_record("official_materials", {
            "material_type_key": "stock", "name": "G-材料", "custom_fields": {"batch": "A-01"},
        })
        module = storage.save_record("official_modules", {"name": "通用工序", "steps": [{
            "name": "检验", "anchor_key": "check", "description": "工艺说明",
            "desc_segments": [{"text": "工艺说明", "align": "left"}],
            "custom_fields": {"description": "原备注", "qc_spec": "原标准"},
            "sub_rows": [{"custom_fields": {"operator": "A"}}],
        }]})
        storage.save_record("board_frameworks", {**GENERIC_EMPTY_LIBRARY["board_frameworks"][0],
                                                 "module_ids": [module["id"]]})
        rules = [
            {"anchor_key": "check", "action": "append_note", "target_field": "custom: description ",
             "text_payload": "客户备注"},
            {"anchor_key": "check", "action": "override_param", "target_field": "custom:qc_spec",
             "text_payload": "客户标准"},
        ]
        storage.save_record("customer_rules", {"customer_code": "X", "rules": rules})
        with self.assertRaisesRegex(MiError, "自定义列键"):
            storage.save_record("customer_rules", {"customer_code": "Y", "rules": [
                {**rules[0], "target_field": "custom:  "},
            ]})
        library = storage.library_snapshot()
        draft = synthesizer.generate_draft(library, wizard, edition="generic")
        self.assertEqual(len(draft["bom_items"]), 1)
        self.assertEqual(draft["bom_items"][0]["custom_fields"], {"batch": "A-01"})
        step = draft["process_steps"][0]
        self.assertEqual(step["custom_fields"], {"description": "原备注\n客户备注", "qc_spec": "客户标准"})
        self.assertEqual(step["description"], "工艺说明")
        self.assertEqual(step["desc_segments"], [{"text": "工艺说明", "align": "left"}])
        self.assertEqual(step["sub_rows"][0]["custom_fields"], {"operator": "A"})
        self.assertTrue(step["is_customer_highlight"])

        original_draft = storage.save_document(draft)
        self.assertEqual(storage.load_document(original_draft["id"]), original_draft)
        direct_save = storage.save_document({"header": {"model_no": "G02"}})
        self.assertEqual(direct_save["header"]["company_name"], "")
        changes = synthesizer.synthesize_process(library, "默认流程", {}, "x", bom_items=draft["bom_items"])
        for field in ("description", "qc_spec"):
            self.assertTrue(any(f"自定义字段「{field}」" in message for message in changes["applied_rules"]))


class TestMiGenericBridge(unittest.TestCase):
    def test_exposes_properties_authorizes_schema_save_and_refreshes(self):
        try:
            from ui.qml_bridge.mi_bridge import MiBridge
        except ImportError as exc:
            self.skipTest(f"Qt 桥接不可用：{exc}")

        with TemporaryDirectory() as scratch:
            bridge = MiBridge(db_path=Path(scratch) / "mi_generic.db", edition="generic")
            try:
                self.assertEqual(bridge.miEdition, "generic")
                self.assertIs(bridge.isGenericEdition, True)
                initial = json.loads(bridge.excelTemplateJson)
                self.assertEqual(set(initial), {"schema", "file_name", "has_workbook", "updated_at"})
                self.assertFalse(initial["has_workbook"])
                meta = bridge.metaObject()
                self.assertTrue(meta.property(meta.indexOfProperty("miEdition")).isConstant())
                self.assertTrue(meta.property(meta.indexOfProperty("isGenericEdition")).isConstant())
                self.assertFalse(meta.property(meta.indexOfProperty("excelTemplateJson")).isWritable())
                self.assertGreaterEqual(meta.indexOfSlot("saveExcelTemplateSchema(QString)"), 0)

                changes = []
                bridge.libraryChanged.connect(lambda: changes.append(json.loads(bridge.excelTemplateJson)))
                schema = initial["schema"]
                schema["name"] = "已保存模板"
                schema_json = json.dumps(schema, ensure_ascii=False)
                denied = json.loads(bridge.saveExcelTemplateSchema(schema_json))
                self.assertFalse(denied["ok"])
                self.assertIn("仅管理端", denied["error"])
                self.assertFalse(changes)
                self.assertTrue(json.loads(bridge.loginAdmin("admin", "admin1234"))["ok"])
                saved = json.loads(bridge.saveExcelTemplateSchema(schema_json))
                self.assertTrue(saved["ok"])
                self.assertEqual(saved["data"]["schema"], schema)
                self.assertEqual(changes, [saved["data"]])
                self.assertEqual(json.loads(bridge.excelTemplateJson), saved["data"])

                draft = json.loads(bridge.generateDraft('{"header":{"model_no":"G-01"}}'))
                self.assertTrue(draft["ok"])
                self.assertEqual(draft["data"]["header"]["company_name"], "")
            finally:
                bridge.shutdown()
