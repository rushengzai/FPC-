from __future__ import annotations

import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from core.mi import MiError, MiStorage
from core.mi.pack_io import _checksum, export_pack, import_pack, inspect_pack


class TestMiPackIO(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = MiStorage(self.root / "admin.db")
        self.target = MiStorage(self.root / "mi_data.db")
        self.addCleanup(self.source.close)
        self.addCleanup(self.target.close)
        self.path = self.root / "official.mipack.json"

    def test_export_is_official_only_and_import_keeps_local_data_and_backup(self):
        self.source.change_password("xytd1234", "source-private-pwd")
        self.target.change_password("xytd1234", "target-private-pwd")
        self.source.save_record("local_modules", {"name": "来源机器本地工序", "steps": [{}]})
        local = self.target.save_record("local_modules", {"name": "用户本地工序", "steps": [{}]})
        saved = self.target.save_document({"header": {"model_no": "D1"}})
        original = self.target.library_snapshot()
        group = self.source.save_record("material_groups", {
            "material_type_key": "emi_film", "name": "电磁膜分组",
        })
        model = self.source.save_record("official_materials", {
            "material_type_key": "emi_film", "name": "新电磁膜", "sort_order": -1, "group_id": group["id"],
        })
        module = self.source.save_record("official_modules", {"name": "新官方工序", "steps": [{}]})
        self.source.save_record("board_frameworks", {
            "board_type": "新板类", "display_name": "新板类框架", "module_ids": [module["id"]],
        })
        for scope, target in (("type", ""), ("group", group["id"]), ("material", model["id"])):
            self.source.save_record("material_bindings", {
                "material_type_key": "emi_film", "scope_type": scope, "target_id": target, "module_id": module["id"],
            })
        scoped_binding = self.source.save_record("material_bindings", {
            "material_type_key": "emi_film", "module_id": module["id"], "board_type": "新板类",
            "anchor_key": "fqc", "anchor_occurrence": "last",
            "fallback_anchors": [{"anchor_key": "pack", "insert_position": "before"},
                                 {"anchor_key": "fqa", "insert_position": "after", "anchor_occurrence": "last"}],
        })
        self.source.save_record("customer_rules", {"customer_code": "111", "customer_label": "新客户"})
        self.source.save_record("param_dict_items", {"dict_key": "inks", "value": "新油墨"})
        category = self.source.save_record("param_dict_categories", {"label": "配色", "keywords": ["颜色"]})
        self.source.save_record("param_dict_items", {"dict_key": category["key"], "value": "蓝色"})
        custom_type = self.source.save_record("material_types", {"name": "导热片"})

        summary = export_pack(self.source, self.path)
        raw = self.path.read_text(encoding="utf-8")
        payload = json.loads(raw)["payload"]
        self.assertEqual(set(payload), set(self.source.official_snapshot()))
        self.assertEqual(payload["material_groups"], [group])
        self.assertIn(model, payload["official_materials"])
        self.assertIn(category, payload["param_dict_categories"])
        self.assertIn(custom_type, payload["material_types"])
        self.assertIn(scoped_binding, payload["material_bindings"])
        self.assertEqual({row["scope_type"] for row in payload["material_bindings"]}, {"type", "group", "material"})
        self.assertEqual(summary["counts"]["material_groups"], 1)
        for forbidden in ("来源机器本地工序", "admin_salt", "admin_hash", "source-private-pwd", "xytd1234"):
            self.assertNotIn(forbidden, raw)
        self.assertEqual(inspect_pack(self.path), summary)
        self.assertEqual(import_pack(self.target, self.path), summary)
        self.assertEqual(self.source.official_snapshot(), self.target.official_snapshot())
        current = self.target.library_snapshot()
        self.assertEqual(current["library_version"], summary["library_version"])
        self.assertTrue(current["imported_at"])
        self.assertEqual([row for row in current["process_modules"] if row["scope"] == "local"], [local])
        self.assertEqual(self.target.load_document(saved["id"]), saved)
        self.assertTrue(self.target.authenticate("admin", "target-private-pwd"))
        self.assertFalse(self.target.authenticate("admin", "source-private-pwd"))
        with closing(MiStorage(self.root / "mi_data.db.bak")) as backup:
            self.assertEqual(backup.library_snapshot(), original)
            self.assertEqual(backup.load_document(saved["id"]), saved)

    def test_import_legacy_v1_pack_checks_original_payload_and_fills_defaults(self):
        self.target.save_record("material_groups", {"material_type_key": "emi_film", "name": "将被官方包替换"})
        export_pack(self.source, self.path)
        pack = json.loads(self.path.read_text(encoding="utf-8"))
        payload = pack["payload"]
        payload.pop("material_groups")
        payload.pop("param_dict_categories")
        self.path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
        with self.assertRaisesRegex(MiError, "SHA256 校验失败"):
            import_pack(self.target, self.path)
        for model in payload["official_materials"]:
            model.pop("group_id")
        for binding in payload["material_bindings"]:
            for field in ("scope_type", "target_id", "board_type", "anchor_occurrence", "fallback_anchors"):
                binding.pop(field)
        for module in payload["official_modules"]:
            for step in module["steps"]:
                step.pop("source_binding_origin")
        pack["sha256"] = _checksum(payload)
        self.assertEqual(pack["schema_version"], 1)
        self.path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(inspect_pack(self.path)["counts"]["material_groups"], 0)
        import_pack(self.target, self.path)
        expected = self.source.official_snapshot()
        for binding in expected["material_bindings"]:
            binding.update(board_type="", anchor_occurrence="first", fallback_anchors=[])
        self.assertEqual(self.target.official_snapshot(), expected)

    def test_invalid_json_hash_version_and_missing_fallback_leave_database_untouched(self):
        export_pack(self.source, self.path)
        intact = self.path.read_text(encoding="utf-8")
        original = self.target.library_snapshot()
        bad_checksum = json.loads(intact)
        bad_checksum["payload"]["material_types"][0]["name"] = "被篡改"
        bad_schema = json.loads(intact)
        bad_schema["schema_version"] = 42
        missing_fallback = json.loads(intact)
        for framework in missing_fallback["payload"]["board_frameworks"]:
            framework["is_default"] = False
        missing_fallback["sha256"] = _checksum(missing_fallback["payload"])
        for raw, expected in (
            ("{bad", "JSON"), (json.dumps(bad_checksum), "SHA256"),
            (json.dumps(bad_schema), "版本"), (json.dumps(missing_fallback), "默认板类"),
        ):
            with self.subTest(expected=expected):
                self.path.write_text(raw, encoding="utf-8")
                with self.assertRaisesRegex(MiError, expected):
                    import_pack(self.target, self.path)
                self.assertEqual(self.target.library_snapshot(), original)
        self.assertFalse((self.root / "mi_data.db.bak").exists())

    def test_sqlite_failure_during_replacement_rolls_back_every_table(self):
        self.source.save_record("material_types", {"key": "extra_type", "name": "新类型"})
        export_pack(self.source, self.path)
        original = self.target.library_snapshot()
        with closing(sqlite3.connect(str(self.target.db_path))) as connection:
            connection.execute("""
                CREATE TRIGGER fail_customer_insert BEFORE INSERT ON official_customer_rules
                BEGIN SELECT RAISE(ABORT, 'test insert failure'); END
            """)
        with self.assertRaisesRegex(MiError, "原有库未更新"):
            import_pack(self.target, self.path)
        self.assertTrue((self.root / "mi_data.db.bak").is_file())
        self.assertEqual(self.target.library_snapshot(), original)
