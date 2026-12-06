from __future__ import annotations

import json
import sqlite3
import stat
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from core.mi import MiError, MiStorage
from core.mi import storage as mi_storage
from core.mi.models import normalize_document, normalize_step, validate_library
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

    def test_param_category_edit_and_cascade_for_all_categories(self):
        categories = self.storage.library_snapshot()["param_dict_categories"]
        self.assertEqual([row["sort_order"] for row in categories], list(range(10, 101, 10)))
        self.assertTrue(all(row["is_builtin"] for row in categories))
        self.assertIn("油墨", categories[0]["keywords"])
        self.assertIn("沉镍金", categories[1]["keywords"])
        catalog = "param_dict_categories"
        edited = self.storage.save_record(catalog, {
            "key": "inks", "label": "丝印选项", "keywords": "丝印", "is_builtin": False,
        })
        self.assertTrue(edited["is_builtin"])
        custom = self.storage.save_record(catalog, {
            "label": " PI加工 ", "keywords": "裁剪，钻孔、冲切 ; 钻孔； 折弯,折弯",
        })
        self.assertRegex(custom["key"], r"^dict_[0-9a-f]{8}$")
        self.assertEqual(custom["keywords"], ["裁剪", "钻孔", "冲切", "折弯"])
        with self.assertRaisesRegex(MiError, "下拉选项种类名称重复"):
            self.storage.save_record(catalog, {"label": " pi加工 "})
        updated = self.storage.save_record(catalog, {
            **custom, "label": "加工方式", "keywords": [" 丝印 ", "", "丝印"],
        })
        self.assertEqual(updated["keywords"], ["丝印"])
        with self.assertRaisesRegex(MiError, "触发关键词必须为文本"):
            self.storage.save_record(catalog, {**updated, "keywords": [1]})
        for value in ("选项一", "选项二"):
            self.storage.save_record("param_dict_items", {"dict_key": custom["key"], "value": value})
        deleted = {custom["key"], "inks", "steel_spec_types"}
        for key in deleted:
            self.storage.delete_record(catalog, key)
        library = self.storage.library_snapshot()
        self.assertTrue(deleted.isdisjoint(library["param_dicts"]))
        self.assertTrue(deleted.isdisjoint(row["key"] for row in library[catalog]))
        self.assertTrue(library["param_dicts"]["immersion_gold"])

    def test_deleted_categories_stay_empty_after_restart_and_library_replacement(self):
        for item in self.storage.library_snapshot()["param_dict_categories"]:
            self.storage.delete_record("param_dict_categories", item["key"])
        with closing(MiStorage(self.db_path)) as reopened:
            snapshot = reopened.official_snapshot()
            self.assertEqual(snapshot["param_dict_categories"], [])
            self.assertEqual({i["dict_key"] for i in snapshot["param_dict_items"]}, {"stages", "batch_types"})
        with closing(sqlite3.connect(str(self.db_path))) as db, db:
            db.execute("DELETE FROM mi_settings WHERE key = 'param_categories_seeded'")
        self.storage.replace_official_library(snapshot, "空目录")
        with closing(MiStorage(self.db_path)) as reopened:
            self.assertEqual(reopened.official_snapshot(), snapshot)

    def test_missing_or_empty_category_table_recovers_legacy_items_and_keeps_history(self):
        saved = self.storage.save_document({"header": {"model_no": "迁移前"}})
        for key in ("legacy", "LEGACY", "油墨型号"):
            self.storage.save_record("param_dict_items", {"dict_key": key, "value": "原选项"})
        old_items = self.storage.official_snapshot()["param_dict_items"]
        for statement in ("DROP TABLE official_param_dict_categories", "DELETE FROM official_param_dict_categories"):
            with closing(sqlite3.connect(str(self.db_path))) as db, db:
                db.execute(statement)
                db.execute("DELETE FROM mi_settings WHERE key = 'param_categories_seeded'")
            with closing(MiStorage(self.db_path)) as reopened:
                library = reopened.library_snapshot()
                self.assertEqual(reopened.load_document(saved["id"]), saved)
                self.assertEqual(library["param_dict_items"], old_items)
                categories = library["param_dict_categories"]
                self.assertEqual(len(categories), 13)
                self.assertEqual(len({row["label"].casefold() for row in categories}), 13)
                self.assertEqual({row["key"] for row in categories if not row["is_builtin"]},
                                 {"legacy", "LEGACY", "油墨型号"})

    def test_module_segments_normalize_and_draft_has_independent_main_and_sub_rows(self):
        segments = [{"text": " 看图 ", "align": "left"}, {"text": "  "}, {"text": "定位"}]
        model = {"name": "裁切", "steps": [{"description": " ", "desc_segments": segments,
                                           "sub_rows": [{"description": " 看图  定位", "desc_segments": segments}]}]}
        expected = [{"text": " 看图 ", "align": "left"}, {"text": "定位", "align": "center"}]
        for catalog in ("local_modules", "official_modules"):
            module = self.storage.save_record(catalog, model)
            self.assertEqual(module["steps"][0]["description"], " 看图 \n定位")
            self.assertEqual(module["steps"][0]["sub_rows"][0]["description"], " 看图  定位")
            self.assertEqual(module["steps"][0]["desc_segments"], expected)
        self.storage.save_record("board_frameworks", {
            "board_type": "片段测试", "display_name": "片段测试", "module_ids": [module["id"]],
        })
        library = self.storage.library_snapshot()
        template = next(m["steps"][0] for m in library["process_modules"] if m["id"] == module["id"])
        doc = generate_draft(library, {"header": {"model_no": "T", "board_type": "片段测试"}, "material_counts": {}})
        step = next(s for s in doc["process_steps"] if s["source_module_id"] == module["id"])
        for original, copied in ((template, step), (template["sub_rows"][0], step["sub_rows"][0])):
            self.assertEqual(copied["desc_segments"], expected)
            copied["desc_segments"][0]["text"] = "已编辑"
            self.assertEqual(original["desc_segments"], expected)
        for value, error in (("left", "必须为列表"), ([1], "必须为对象"), ([{}], "必须为文本"),
                             ([{"text": 2}], "必须为文本"), ([{"text": "注", "align": []}], "对齐方式仅支持")):
            with self.subTest(value=value), self.assertRaisesRegex(MiError, error):
                self.storage.save_record("local_modules", {"name": "测试", "steps": [{"desc_segments": value}]})

    def test_segments_must_cover_current_description_on_main_and_sub_rows(self):
        segments = [{"text": "HBT-8100", "align": "left"}, {"text": "哑黑", "align": "right"}]
        for description, expected in (("PSM-800 深绿", []), ("HBT-8100 哑黑 新增", []),
                                      ("新增 HBT-8100 哑黑", []), ("HBT-8100 新增 哑黑", []),
                                      ("哑黑 HBT-8100", []), (" HBT-8100 \n 哑黑 ", segments)):
            with self.subTest(description=description):
                fields = {"description": description, "desc_segments": segments}
                raw = dict(fields, sub_rows=[fields])
                doc = normalize_document({"header": {"model_no": "T"}, "process_steps": [raw]})
                for step in (normalize_step(raw), doc["process_steps"][0]):
                    for row in (step, step["sub_rows"][0]):
                        self.assertEqual(row["description"], description)
                        self.assertEqual(row["desc_segments"], expected)

    def test_material_type_generated_key_unique_name_and_deletion(self):
        new = self.storage.save_record("material_types", {"key": " ", "name": " PI辅材 "})
        self.assertRegex(new["key"], r"^mat_[0-9a-f]{8}$")
        with self.assertRaisesRegex(MiError, "原物料种类名称重复"):
            self.storage.save_record("material_types", {"name": " pi辅材 "})
        with self.assertRaisesRegex(MiError, "「软板」是基础主材料种类，不能删除"):
            self.storage.delete_record("material_types", "soft_board")
        key = new["key"]
        for catalog, fields in (("material_groups", {"name": "组"}), ("official_materials", {"name": "材料"}),
                                ("material_bindings", {"module_id": "mod_cut"})):
            self.storage.save_record(catalog, {"material_type_key": key, **fields})
        self.storage.delete_record("material_types", key)
        snapshot = self.storage.library_snapshot()
        self.assertNotIn(new, snapshot["material_types"])
        for catalog in ("material_groups", "official_materials", "material_bindings"):
            self.assertFalse(any(row["material_type_key"] == key for row in snapshot[catalog]))

    def test_group_names_are_trimmed_and_unique_within_each_material_type(self):
        group = self.storage.save_record("material_groups", {
            "id": "group-a", "material_type_key": "soft_board", "name": " PI 组 ",
        })
        self.assertEqual(group["name"], "PI 组")
        self.storage.save_record("material_groups", {**group, "name": " 无胶 PI 组 "})
        with self.assertRaisesRegex(MiError, "已存在同名分组"):
            self.storage.save_record("material_groups", {
                "material_type_key": "soft_board", "name": "无胶 pi 组",
            })
        with self.assertRaisesRegex(MiError, "物料类型不存在"):
            self.storage.save_record("material_groups", {
                "material_type_key": "unknown", "name": "新组",
            })
        self.storage.save_record("material_groups", {
            "material_type_key": "pi_stiffener", "name": "无胶 pi 组",
        })
        self.assertEqual([row["name"] for row in self.storage.library_snapshot()["material_groups"]],
                         ["无胶 PI 组", "无胶 pi 组"])

    def test_assignment_is_atomic_and_supports_ungrouping(self):
        group = self.storage.save_record("material_groups", {"material_type_key": "soft_board", "name": "软板组"})
        materials = self.storage.library_snapshot()["official_materials"]
        first, second = [row for row in materials if row["material_type_key"] == "soft_board"][:2]
        other = next(row for row in materials if row["material_type_key"] == "emi_film")
        assigned = self.storage.save_record("official_materials", {**first, "group_id": f" {group['id']} "})
        self.assertEqual(assigned["group_id"], group["id"])
        with self.assertRaisesRegex(MiError, "不属于当前材料类型"):
            self.storage.save_record("official_materials", {**other, "group_id": group["id"]})
        for ids, message in (((second["id"], other["id"]), "不属于当前材料类型"),
                             ((second["id"], "missing"), "型号不存在")):
            with self.assertRaisesRegex(MiError, message):
                self.storage.batch_assign_material_group(list(ids), group["id"])
        options = {row["id"]: row["group_id"] for row in self.storage.library_snapshot()["official_materials"]}
        self.assertEqual(options[second["id"]], "")
        self.assertEqual(options[other["id"]], "")
        selected = [first["id"], second["id"]]
        self.assertEqual(self.storage.batch_assign_material_group(selected + [second["id"]], group["id"]), 2)
        self.assertEqual(self.storage.batch_assign_material_group([], group["id"]), 0)
        self.assertEqual(self.storage.batch_assign_material_group(selected), 2)
        options = {row["id"]: row["group_id"] for row in self.storage.library_snapshot()["official_materials"]}
        self.assertEqual([options[key] for key in selected], ["", ""])

    def test_scoped_bindings_validate_targets_and_delete_only_affected_rules(self):
        group = self.storage.save_record("material_groups", {
            "id": "shared-id", "material_type_key": "pi_stiffener", "name": "补强组",
        })
        member = self.storage.save_record("official_materials", {
            "id": group["id"], "material_type_key": "pi_stiffener", "name": "补强型号", "group_id": group["id"],
        })
        base = {"material_type_key": "pi_stiffener", "module_id": "mod_pi_stiffener"}
        default = self.storage.save_record("material_bindings", {**base, "scope_type": "", "target_id": "ignored"})
        self.assertEqual((default["scope_type"], default["target_id"]), ("type", ""))
        group_rule = self.storage.save_record("material_bindings", {**base, "scope_type": "group", "target_id": group["id"]})
        model_rule = self.storage.save_record("material_bindings", {**base, "scope_type": "material", "target_id": member["id"]})
        for scope, message in (("group", "绑定目标材料分组"), ("material", "绑定目标材料型号")):
            with self.assertRaisesRegex(MiError, message):
                self.storage.save_record("material_bindings", {
                    **base, "material_type_key": "soft_board", "scope_type": scope, "target_id": member["id"],
                })
        self.storage.delete_record("material_groups", group["id"])
        snapshot = self.storage.library_snapshot()
        self.assertIn({**member, "group_id": ""}, snapshot["official_materials"])
        self.assertNotIn(group_rule, snapshot["material_bindings"])
        self.assertIn(model_rule, snapshot["material_bindings"])
        self.assertIn(default, snapshot["material_bindings"])
        self.storage.delete_record("official_materials", member["id"])
        snapshot = self.storage.library_snapshot()
        self.assertNotIn(model_rule, snapshot["material_bindings"])
        self.assertIn(default, snapshot["material_bindings"])

        self.storage.save_record("material_groups", group)
        self.storage.save_record("official_materials", member)
        self.storage.save_record("material_bindings", group_rule)
        self.storage.save_record("material_bindings", model_rule)
        self.storage.delete_record("material_types", "pi_stiffener")
        snapshot = self.storage.library_snapshot()
        for catalog in ("material_groups", "official_materials", "material_bindings"):
            self.assertFalse(any(row["material_type_key"] == "pi_stiffener" for row in snapshot[catalog]))

    def test_binding_anchor_fields_normalize_and_enforce_limit(self):
        binding = {
            "id": "anchor-test", "material_type_key": "pi_stiffener", "module_id": "mod_pi_stiffener",
            "board_type": " 电池板 ", "insert_position": "before", "anchor_key": "fqc", "anchor_occurrence": " last ",
        }
        saved = self.storage.save_record("material_bindings", {
            **binding, "fallback_anchors": [
                {"anchor_key": " fqc ", "anchor_occurrence": "last"},
                {"anchor_key": "  ", "insert_position": "ignored"},
                {"anchor_key": " fqa "}, {"anchor_key": "fqa", "insert_position": "before"},
                {"anchor_key": "fqa", "insert_position": "after"},
                {"anchor_key": "fqa", "anchor_occurrence": "last"},
                {"anchor_key": "pack"}, {"anchor_key": "etest"},
            ],
        })
        self.assertEqual((saved["board_type"], saved["anchor_occurrence"]), ("电池板", "last"))
        self.assertEqual(saved["fallback_anchors"], [
            {"anchor_key": "fqa", "insert_position": "before", "anchor_occurrence": "first"},
            {"anchor_key": "fqa", "insert_position": "after", "anchor_occurrence": "first"},
            {"anchor_key": "fqa", "insert_position": "before", "anchor_occurrence": "last"},
            {"anchor_key": "pack", "insert_position": "before", "anchor_occurrence": "first"},
            {"anchor_key": "etest", "insert_position": "before", "anchor_occurrence": "first"},
        ])
        for changes, message in (
            ({"board_type": "未知模板"}, "绑定指定的板类模板不存在：未知模板"),
            ({"anchor_occurrence": "middle"}, "锚点命中顺序"),
            ({"fallback_anchors": {}}, "备选参照工序必须为列表"),
            ({"fallback_anchors": ["fqa"]}, "备选参照工序必须为对象"),
            ({"fallback_anchors": [{"anchor_key": "fqa", "insert_position": "middle"}]}, "备选插入位置"),
            ({"fallback_anchors": [{"anchor_key": "fqa", "anchor_occurrence": "middle"}]}, "备选锚点命中顺序"),
            ({"fallback_anchors": saved["fallback_anchors"] + [{"anchor_key": "laser"}]}, "备选参照工序最多支持 5 个"),
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(MiError, message):
                self.storage.save_record("material_bindings", {**binding, **changes})
        self.assertIn(saved, self.storage.official_snapshot()["material_bindings"])
        defaults = self.storage.save_record("material_bindings", {
            **binding, "board_type": "", "anchor_occurrence": "", "fallback_anchors": None,
        })
        self.assertEqual((defaults["board_type"], defaults["anchor_occurrence"], defaults["fallback_anchors"]),
                         ("", "first", []))

    def test_deleting_board_framework_removes_only_its_bindings(self):
        base = {"material_type_key": "pi_stiffener", "module_id": "mod_pi_stiffener"}
        battery = self.storage.save_record("material_bindings", {**base, "board_type": "电池板"})
        default = self.storage.save_record("material_bindings", {**base, "board_type": "通用基础"})
        generic = self.storage.save_record("material_bindings", base)
        with self.assertRaisesRegex(MiError, "不能删除默认板类框架"):
            self.storage.delete_record("board_frameworks", "通用基础")
        self.storage.delete_record("board_frameworks", "电池板")
        library = self.storage.official_snapshot()
        self.assertNotIn(battery, library["material_bindings"])
        self.assertIn(default, library["material_bindings"])
        self.assertIn(generic, library["material_bindings"])
        validate_library(library)

    def test_pack_remark_seed_and_existing_module_migration(self):
        module = next(row for row in self.storage.official_snapshot()["official_modules"]
                      if row["id"] == "mod_pack")
        step = module["steps"][0]
        note = "合格标签可手写"
        self.assertEqual((step["extra_param"], step["remark"]), ("", note))
        for extra, remark, expected in (
            (" " + note, " ", ("", note)), (note, "客户自定", (note, "客户自定")),
            ("自定参数", "", ("自定参数", "")),
        ):
            with self.subTest(extra=extra, remark=remark):
                first = {**step, "extra_param": extra, "remark": remark, "description": "自定包装"}
                original = {**module, "steps": [first, {**step, "extra_param": note, "remark": ""}]}
                self.storage.save_record("official_modules", original)
                for _ in range(2):
                    with closing(MiStorage(self.db_path)) as reopened:
                        stored = next(row for row in reopened.official_snapshot()["official_modules"]
                                      if row["id"] == "mod_pack")
                        self.assertEqual(stored, {**original, "steps": [
                            {**first, "extra_param": expected[0], "remark": expected[1]}, original["steps"][1],
                        ]})

    def test_reopen_legacy_db_without_group_table_or_scope_fields(self):
        snapshot = self.storage.library_snapshot()
        material = dict(snapshot["official_materials"][0])
        binding = next(row for row in snapshot["material_bindings"] if row["id"] == "bind-double_sided_tape")
        module = snapshot["process_modules"][0]
        old_module = {**module, "steps": [
            {key: value for key, value in step.items() if key != "source_binding_origin"}
            for step in module["steps"]
        ]}
        material.pop("group_id")
        missing = {"scope_type", "target_id", "board_type", "anchor_occurrence", "fallback_anchors"}
        old_binding = {key: value for key, value in binding.items() if key not in missing}
        old_binding.update(anchor_key="etest", insert_position="after")
        binding.update(anchor_key="etest", insert_position="after", anchor_occurrence="first", fallback_anchors=[])
        with closing(sqlite3.connect(str(self.db_path))) as connection, connection:
            connection.execute("DROP TABLE official_material_groups")
            connection.execute("UPDATE official_materials SET record_json = ? WHERE record_key = ?",
                               (json.dumps(material), material["id"]))
            connection.execute("UPDATE official_material_bindings SET record_json = ? WHERE record_key = ?",
                               (json.dumps(old_binding), binding["id"]))
            connection.execute("UPDATE official_process_modules SET record_json = ? WHERE record_key = ?",
                               (json.dumps(old_module), module["id"]))
        with closing(MiStorage(self.db_path)) as reopened:
            self.assertEqual(reopened.library_snapshot(), snapshot)

    def test_default_path_migrates_old_library_and_allows_writes(self):
        saved = self.storage.save_document({"header": {"model_no": "迁移前的历史单据"}})
        custom = self.storage.save_record("local_modules", {"name": "原有本地工序", "steps": [{}]})
        fallback = self.db_path.parent / "workspace" / "mi_data.db"
        open_temp = mi_storage.NamedTemporaryFile

        def open_probe(**kwargs):
            if Path(kwargs["dir"]) == self.db_path.parent:
                raise PermissionError("primary directory does not allow journal creation")
            return open_temp(**kwargs)

        with patch("config.config_dir", return_value=self.db_path.parent), \
                patch.object(mi_storage, "_fallback_db_paths", return_value=(fallback,)), \
                patch.object(mi_storage, "NamedTemporaryFile", side_effect=open_probe), \
                self.assertLogs(mi_storage.logger.name, level="WARNING") as logs:
            with closing(MiStorage()) as migrated:
                self.assertEqual(migrated.db_path, fallback)
                self.assertEqual(migrated.load_document(saved["id"]), saved)
                self.assertIn(custom, migrated.library_snapshot()["process_modules"])
                self.assertEqual(migrated._db.execute("PRAGMA busy_timeout").fetchone()[0], 5000)
                new = migrated.save_record("customer_rules", {"customer_code": "NEW"})
                self.assertIn(new, migrated.library_snapshot()["customer_rules"])
        self.assertIn(str(self.db_path), logs.output[-1])
        self.assertIn(str(fallback), logs.output[-1])
        self.assertEqual(self.storage.load_document(saved["id"]), saved)
        self.assertNotIn(new, self.storage.library_snapshot()["customer_rules"])

    def test_default_path_preserves_an_existing_fallback(self):
        fallback = self.db_path.parent / "workspace" / "mi_data.db"
        with closing(MiStorage(fallback)) as original:
            newer = original.save_document({"header": {"model_no": "备用库新增单据"}})

        with patch("config.config_dir", return_value=self.db_path.parent), \
                patch.object(mi_storage, "_fallback_db_paths", return_value=(fallback,)), \
                patch.object(mi_storage, "_can_write_sqlite", side_effect=[False, True]), \
                self.assertLogs(mi_storage.logger.name, level="WARNING"):
            with closing(MiStorage()) as reopened:
                self.assertEqual(reopened.db_path, fallback)
                self.assertEqual(reopened.load_document(newer["id"]), newer)

    def test_new_persistent_fallback_migrates_history_from_previous_fallback(self):
        root = self.db_path.parent
        new = root / "local" / "mi_data.db"
        old = root / "workspace" / "mi_data.db"
        with closing(MiStorage(old)) as previous:
            saved = previous.save_document({"header": {"model_no": "旧备用库最新单据"}})
        with patch("config.config_dir", return_value=root), \
                patch.object(mi_storage, "_fallback_db_paths", return_value=(new, old)), \
                patch.object(mi_storage, "_can_write_sqlite", side_effect=[False, True]), \
                self.assertLogs(mi_storage.logger.name, level="WARNING"):
            with closing(MiStorage()) as migrated:
                self.assertEqual(migrated.db_path, new)
                self.assertEqual(migrated.load_document(saved["id"]), saved)

    def test_default_path_tries_temp_when_primary_mkdir_and_workspace_probe_fail(self):
        root = self.db_path.parent
        workspace = root / "app" / "mi_data" / "mi_data.db"
        temp = root / "temp" / "FPCInspect" / "mi_data.db"
        local = root / "local" / "FPCInspect" / "mi_data.db"
        documents = root / "Documents" / "FPCInspect" / "mi_data.db"
        with patch("config.config_dir", side_effect=PermissionError("read-only")), \
                patch.dict("os.environ", {"APPDATA": str(root / "appdata"), "LOCALAPPDATA": str(root / "local")}), \
                patch.object(Path, "home", return_value=root), \
                patch.object(mi_storage, "__file__", str(root / "app" / "core" / "mi" / "storage.py")), \
                patch.object(mi_storage, "gettempdir", return_value=str(root / "temp")), \
                patch.object(mi_storage, "_can_write_sqlite", side_effect=lambda path: path == temp) as probe, \
                self.assertLogs(mi_storage.logger.name, level="WARNING"):
            with closing(MiStorage()) as storage:
                self.assertEqual(storage.db_path, temp)
                self.assertTrue(storage.using_temp_fallback)
                self.assertTrue(temp.is_file())
        self.assertEqual([call.args[0] for call in probe.call_args_list], [local, documents, workspace, temp])
        with closing(MiStorage(temp)) as explicit:
            self.assertFalse(explicit.using_temp_fallback)

    def test_persistent_fallback_precedes_temp_and_reports_persistent_storage(self):
        root = self.db_path.parent
        local = root / "local"
        with patch("config.config_dir", return_value=root / "preferred"), \
                patch.dict("os.environ", {"LOCALAPPDATA": str(local)}), \
                patch.object(mi_storage, "gettempdir", return_value=str(root / "temp")), \
                patch.object(mi_storage, "_can_write_sqlite", side_effect=[False, True]), \
                self.assertLogs(mi_storage.logger.name, level="WARNING"):
            with closing(MiStorage()) as storage:
                self.assertEqual(storage.db_path, local / "FPCInspect" / "mi_data.db")
                self.assertFalse(storage.using_temp_fallback)

    def test_no_writable_db_path_reports_chinese_error(self):
        fallback = self.db_path.parent / "workspace" / "mi_data.db"
        with patch("config.config_dir", return_value=self.db_path.parent), \
                patch.object(mi_storage, "_fallback_db_paths", return_value=(fallback,)), \
                patch.object(mi_storage, "_can_write_sqlite", return_value=False):
            with self.assertRaisesRegex(MiError, "找不到可写的 MI 数据库目录"):
                MiStorage()
        self.assertFalse(fallback.exists())

    def test_default_probe_clears_readonly_and_preserves_db_contents(self):
        original = self.storage.library_snapshot()
        self.db_path.chmod(stat.S_IREAD)
        self.addCleanup(self.db_path.chmod, stat.S_IREAD | stat.S_IWRITE)
        with patch("config.config_dir", return_value=self.db_path.parent), \
                patch.object(mi_storage, "_fallback_db_paths") as fallbacks:
            with closing(MiStorage()) as reopened:
                self.assertEqual(reopened.db_path, self.db_path)
                self.assertEqual(reopened.library_snapshot(), original)
        fallbacks.assert_not_called()
        self.assertTrue(self.db_path.stat().st_mode & stat.S_IWRITE)

    def test_migration_keeps_committed_wal_records(self):
        self.assertEqual(self.storage._db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        saved = self.storage.save_document({"header": {"model_no": "未写回主库的单据"}})
        self.assertTrue(self.db_path.with_suffix(".db-wal").is_file())
        fallback = self.db_path.parent / "workspace" / "mi_data.db"
        with patch("config.config_dir", return_value=self.db_path.parent), \
                patch.object(mi_storage, "_fallback_db_paths", return_value=(fallback,)), \
                patch.object(mi_storage, "_can_write_sqlite", side_effect=[False, True]), \
                self.assertLogs(mi_storage.logger.name, level="WARNING"):
            with closing(MiStorage()) as migrated:
                self.assertEqual(migrated.load_document(saved["id"]), saved)

    def test_saving_framework_adds_board_type_once_and_rolls_back_failed_saves(self):
        new = {"board_type": "测试新板", "display_name": "测试新板框架", "module_ids": ["mod_cut"]}
        original_options = self.storage.library_snapshot()["param_dicts"]["board_types"]
        self.storage.save_record("board_frameworks", new)
        self.storage.save_record("board_frameworks", {**new, "display_name": "改名框架"})
        self.assertEqual(self.storage.library_snapshot()["param_dicts"]["board_types"],
                         original_options + ["测试新板"])
        with patch.object(self.storage, "_ensure_board_type", side_effect=sqlite3.OperationalError):
            with self.assertRaises(sqlite3.OperationalError):
                self.storage.save_record("board_frameworks", {**new, "board_type": "失败的板类"})
        snapshot = self.storage.library_snapshot()
        self.assertNotIn("失败的板类", snapshot["param_dicts"]["board_types"])
        self.assertNotIn("失败的板类", {row["board_type"] for row in snapshot["board_frameworks"]})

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

    def test_shared_models_are_normalized_searchable_and_cleared_on_duplicate(self):
        header = {
            "model_no": " M1 ", "customer_name": "客户甲", "board_type": "双面板",
            "shared_models": [
                {"model_no": " M2 ", "customer_name": " 客户乙 "},
                {"model_no": "M1", "customer_name": "主型号重复"},
                {"model_no": "M2", "customer_name": "共用型号重复"},
                {"model_no": " ", "customer_name": ""},
                {"model_no": "M3", "customer_name": "客户甲"},
                {"model_no": "M4"},
            ],
        }
        saved = self.storage.save_document({"header": header})
        self.assertEqual(saved["header"]["model_no"], "M1")
        self.assertEqual(saved["header"]["customer_name"], "客户甲")
        self.assertEqual(saved["header"]["shared_models"], [
            {"model_no": "M2", "customer_name": "客户乙"},
            {"model_no": "M3", "customer_name": "客户甲"},
            {"model_no": "M4", "customer_name": ""},
        ])
        self.assertEqual(self.storage.load_document(saved["id"]), saved)
        for keyword in ("m2", "M3", "M4", "客户乙"):
            with self.subTest(keyword=keyword):
                summary, = self.storage.list_documents(keyword, "双面板")
                self.assertEqual(summary["id"], saved["id"])
                self.assertEqual(summary["model_no"], "M1 / M2 / M3 / M4")
                self.assertEqual(summary["customer_name"], "客户甲 / 客户乙")
        self.assertEqual(self.storage.list_documents("重复"), [])

        clone = self.storage.duplicate_document(saved["id"], "独立型号")
        self.assertEqual(clone["header"]["shared_models"], [])
        self.assertEqual(self.storage.load_document(clone["id"]), clone)
        summary, = self.storage.list_documents("独立型号")
        self.assertEqual((summary["model_no"], summary["customer_name"]), ("独立型号", "客户甲"))
        self.assertEqual([row["id"] for row in self.storage.list_documents("客户乙")], [saved["id"]])

    def test_shared_models_validation_rejects_missing_model_and_invalid_shapes(self):
        for models, error in (
            ([{"customer_name": "缺型号的客户"}], "共用型号的生产型号不能为空"),
            ({}, "共用型号列表必须为列表"),
            (["M2"], "共用型号必须为对象"),
        ):
            with self.subTest(models=models), self.assertRaisesRegex(MiError, error):
                self.storage.save_document({"header": {"model_no": "M1", "shared_models": models}})
        self.assertEqual(self.storage.list_documents(), [])

    def test_load_legacy_document_defaults_shared_models_to_empty(self):
        doc = self.storage.save_document({"header": {"model_no": "早期型号", "customer_name": "早期客户"}})
        doc["header"].pop("shared_models")
        with closing(sqlite3.connect(str(self.db_path))) as connection, connection:
            connection.execute("UPDATE mi_documents SET doc_json = ? WHERE id = ?", (json.dumps(doc), doc["id"]))
        result = self.storage.load_document(doc["id"])
        self.assertEqual(result, {**doc, "header": {**doc["header"], "shared_models": []}})
        summary, = self.storage.list_documents("早期型号")
        self.assertEqual(summary["customer_name"], "早期客户")

    def test_read_legacy_document_and_catalog_normalizes_missing_fields(self):
        doc = {"id": "legacy", "header": {"model_no": "T"}, "bom_items": [{"uid": "bom"}],
               "process_steps": [{"uid": "step", "sub_rows": [{"uid": "sub"}]}]}
        with closing(sqlite3.connect(str(self.db_path))) as db, db:
            db.execute("INSERT INTO mi_documents (id, model_no, board_type, customer_code, customer_name, "
                       "version, bom_count, step_count, aux_count, updated_at, doc_json) "
                       "VALUES ('legacy', 'T', '', '', '', 'A0', 1, 1, 0, '', ?)", (json.dumps(doc),))
            db.execute("UPDATE official_param_dict_categories SET record_json = ? WHERE record_key = 'inks'",
                       (json.dumps({"key": "inks", "label": "油墨", "keywords": "油墨，油墨"}),))
        loaded = self.storage.load_document("legacy")
        self.assertEqual(loaded["header"]["shared_models"], [])
        self.assertEqual(loaded["bom_items"][0]["material_id"], "")
        step, = loaded["process_steps"]
        self.assertNotIn("source_binding_origin", step)
        self.assertEqual(step["desc_segments"], [])
        self.assertEqual(step["sub_rows"][0]["desc_segments"], [])
        category = next(c for c in self.storage.library_snapshot()["param_dict_categories"] if c["key"] == "inks")
        self.assertEqual(category["keywords"], ["油墨"])
        self.assertFalse(category["is_builtin"])
