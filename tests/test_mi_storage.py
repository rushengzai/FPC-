from __future__ import annotations

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from core.mi import MiError, MiStorage
from core.mi.synthesizer import generate_draft


class TestMiStorage(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db_path = Path(directory.name) / "mi_data.db"
        self.storage = MiStorage(self.db_path)
        self.addCleanup(self.storage.close)

    def test_initial_seed_is_persisted_and_uses_template_data(self):
        library = self.storage.library_snapshot()
        self.assertEqual(library["library_version"], "seed-1.0")
        self.assertEqual(library["imported_at"], "")
        for key in ("material_types", "official_materials", "param_dict_items",
                    "process_modules", "board_frameworks", "material_bindings", "customer_rules"):
            self.assertTrue(library[key], key)
        self.assertEqual([row["board_type"] for row in library["board_frameworks"] if row["is_default"]],
                         ["通用基础"])
        self.assertIn("西陆 PC800L 18um", {row["name"] for row in library["official_materials"]})
        self.assertIn("PI-1.DXF", library["param_dicts"]["aux_files"])
        with closing(MiStorage(self.db_path)) as reopened:
            self.assertEqual(reopened.library_snapshot(), library)

    def test_authentication_and_salted_password_change(self):
        self.assertTrue(self.storage.authenticate("admin", "xytd1234"))
        self.assertFalse(self.storage.authenticate("staff", "xytd1234"))
        self.assertFalse(self.storage.authenticate("admin", "wrong"))
        with self.assertRaisesRegex(MiError, "至少"):
            self.storage.change_password("xytd1234", "abc")
        with self.assertRaisesRegex(MiError, "原密码"):
            self.storage.change_password("wrong", "new-pass")
        with closing(sqlite3.connect(str(self.db_path))) as connection:
            original_salt = connection.execute(
                "SELECT value FROM mi_settings WHERE key = 'admin_salt'"
            ).fetchone()[0]
            self.storage.change_password("xytd1234", "new-pass")
            settings = dict(connection.execute("SELECT key, value FROM mi_settings"))
        self.assertNotEqual(settings["admin_salt"], original_salt)
        self.assertEqual(len(settings["admin_hash"]), 64)
        self.assertNotIn("new-pass", settings.values())
        with closing(MiStorage(self.db_path)) as reopened:
            self.assertFalse(reopened.authenticate("admin", "xytd1234"))
            self.assertTrue(reopened.authenticate("admin", "new-pass"))

    def _draft(self):
        return generate_draft(self.storage.library_snapshot(), {
            "header": {
                "model_no": "1S0001A0", "customer_code": "206", "customer_name": "B3702 天线",
                "board_type": "双面板",
            },
            "material_counts": {"emi_film": 2},
        })

    def test_document_crud_search_duplicate_and_renumber(self):
        with self.assertRaisesRegex(MiError, "生产型号"):
            self.storage.save_document({"header": {"model_no": " "}})
        draft = self._draft()
        draft["process_steps"][0]["seq_no"] = 99
        saved = self.storage.save_document(draft)
        self.assertTrue(saved["id"])
        self.assertEqual(saved["process_steps"][0]["seq_no"], 1)
        self.assertEqual(self.storage.load_document(saved["id"]), saved)
        for keyword in ("1s0001", "206", "天线", "b3702"):
            self.assertEqual(self.storage.list_documents(keyword, "双面板")[0]["id"], saved["id"])
        self.assertEqual(self.storage.list_documents("206", "单面板"), [])
        self.assertEqual(self.storage.list_documents("%"), [])
        saved["header"]["customer_name"] = "修改后的客户名"
        saved["version"] = "A1"
        updated = self.storage.save_document(saved)
        self.assertEqual(updated["created_at"], saved["created_at"])
        self.assertGreater(updated["updated_at"], saved["updated_at"])
        self.assertEqual(self.storage.list_documents("修改")[0]["version"], "A1")
        copy = self.storage.duplicate_document(saved["id"], "1S0002A0")
        self.assertNotEqual(copy["id"], saved["id"])
        self.assertEqual(copy["header"]["model_no"], "1S0002A0")
        self.assertEqual(copy["bom_items"], saved["bom_items"])
        self.storage.delete_document(saved["id"])
        with self.assertRaisesRegex(MiError, "找不到"):
            self.storage.load_document(saved["id"])
        self.assertEqual(len(self.storage.list_documents()), 1)

    def test_saved_history_survives_material_and_referenced_module_removal(self):
        saved = self.storage.save_document(self._draft())
        material = next(row for row in self.storage.official_snapshot()["official_materials"]
                        if row["name"] == saved["bom_items"][0]["material_name"])
        self.storage.delete_record("official_materials", material["id"])
        self.storage.delete_record("official_modules", "mod_cut")
        self.assertEqual(self.storage.load_document(saved["id"]), saved)
        frameworks = self.storage.official_snapshot()["board_frameworks"]
        self.assertTrue(all("mod_cut" not in row["module_ids"] for row in frameworks))
        with self.assertRaisesRegex(MiError, "默认板类"):
            self.storage.delete_record("board_frameworks", "通用基础")
