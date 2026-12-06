from __future__ import annotations

import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from core.mi import MiError, MiStorage
from core.mi.models import normalize_bom, resequence_steps
from core.mi.synthesizer import (
    generate_draft, plan_material_process_sync, render_model, sync_aux_cards, synthesize_process,
)


class TestMiSynthesizer(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.storage = MiStorage(Path(directory.name) / "mi_data.db")
        self.addCleanup(self.storage.close)
        self.library = self.storage.library_snapshot()
        self.types = {row["key"]: row for row in self.library["material_types"]}

    def _preview(self, board, counts=None, code=""):
        return synthesize_process(self.library, board, counts or {}, code)

    def _draft(self, counts):
        return generate_draft(self.library, {
            "header": {"model_no": "TEST-1", "board_type": "双面板"},
            "material_counts": counts,
        })

    def _install_scoped_bindings(self):
        for group_id, name in (("group-a", "甲组"), ("group-b", "乙组")):
            self.storage.save_record("material_groups", {
                "id": group_id, "material_type_key": "pi_stiffener", "name": name,
            })
        for index, (material_id, group_id) in enumerate((
            ("special", "group-a"), ("ordinary", "group-a"), ("ordinary-2", "group-a"),
            ("different", "group-b"), ("ungrouped", ""),
        ), -10):
            self.storage.save_record("official_materials", {
                "id": material_id, "material_type_key": "pi_stiffener", "name": f"补强-{material_id}",
                "group_id": group_id, "sort_order": index,
            })
        for order, (module_id, scope, target, name) in enumerate((
            ("mod_group_a", "group", "group-a", "甲组工序"),
            ("mod_group_b", "group", "group-b", "乙组工序"),
            ("mod_item_a", "material", "special", "型号工序一"),
            ("mod_item_b", "material", "special", "型号工序二"),
        ), 100):
            self.storage.save_record("official_modules", {
                "id": module_id, "name": name, "steps": [{"anchor_key": module_id, "name": name}],
            })
            self.storage.save_record("material_bindings", {
                "material_type_key": "pi_stiffener", "module_id": module_id, "scope_type": scope,
                "target_id": target, "anchor_key": "etest", "sort_order": order,
            })
        self.library = self.storage.library_snapshot()

    def _part(self, selected_id, index=1, **changes):
        return normalize_bom({
            "material_type_key": "pi_stiffener", "material_name": f"补强-{selected_id}",
            "material_id": selected_id, "display_name": f"PI补强{index}", **changes,
        })

    def _steps_for(self, bom, code="", board="双面板"):
        return synthesize_process(self.library, board, {}, code, bom_items=bom)["process_steps"]

    def _injected(self, steps):
        return [step for step in steps if step["source_binding_origin"] == "material"]

    def _set_template_anchors(self, board, anchors):
        module = self.storage.save_record("official_modules", {
            "id": "template-anchor-test", "name": "锚点测试流程",
            "steps": [{"anchor_key": key, "name": f"{key}-{index}"} for index, key in enumerate(anchors)],
        })
        framework = next(row for row in self.library["board_frameworks"] if row["board_type"] == board)
        self.storage.save_record("board_frameworks", {**framework, "module_ids": [module["id"]]})
        self.library = self.storage.library_snapshot()

    def test_repeated_anchors_use_requested_occurrence_and_keep_binding_sort_order(self):
        self._set_template_anchors("双面板", ["fqc", "etest", "fqc", "fqa", "fqc"])
        counts = {"double_sided_tape": 1, "high_temp_tape": 1}
        tape_keys = ("double_sided_tape", "high_temp_tape")
        # 将原流程节点与自动加入的模块映射为可直接比较的完整顺序。
        def order():
            steps = self._preview("双面板", counts)["process_steps"]
            return [step["anchor_key"] if step["source_binding_origin"] == "material" else step["name"]
                    for step in steps]

        self.library["material_bindings"].reverse()
        self.assertEqual(order(), ["fqc-0", "etest-1", "fqc-2", "fqa-3", *tape_keys, "fqc-4"])
        for occurrence, expected in (
            ("first", ["fqc-0", *tape_keys, "etest-1", "fqc-2", "fqa-3", "fqc-4"]),
            ("last", ["fqc-0", "etest-1", "fqc-2", "fqa-3", "fqc-4", *tape_keys]),
        ):
            with self.subTest(occurrence=occurrence):
                for row in self.library["material_bindings"]:
                    if row["material_type_key"] in tape_keys:
                        self.storage.save_record("material_bindings", {
                            **row, "insert_position": "after", "anchor_occurrence": occurrence,
                        })
                self.library = self.storage.library_snapshot()
                self.library["material_bindings"].reverse()
                self.assertEqual(order(), expected)

    def test_missing_primary_uses_ordered_alternatives_and_final_chain(self):
        for anchors, expected_index in (
            (["pack", "fqa", "etest", "fqa", "pack"], 3),
            (["pack", "etest", "pack"], 2),
            (["etest"], 1),
        ):
            with self.subTest(anchors=anchors):
                self._set_template_anchors("双面板", anchors)
                result = self._preview("双面板", {"double_sided_tape": 1})
                self.assertEqual(result["process_steps"][expected_index]["anchor_key"], "double_sided_tape")
                self.assertTrue(any("已使用备用插入位置" in line for line in result["applied_rules"]))

        row = next(row for row in self.library["material_bindings"] if row["id"] == "bind-double_sided_tape")
        self.storage.save_record("material_bindings", {
            **row, "anchor_key": "missing", "fallback_anchors": [{"anchor_key": "also_missing"}],
        })
        for anchors, expected_index in (
            (["fqa", "fqc", "fqc", "pack"], 2),
            (["pack", "fqa", "fqa", "pack"], 2),
            (["pack", "etest", "pack"], 2),
            (["etest"], 1),
        ):
            with self.subTest(system_fallback=anchors):
                self._set_template_anchors("双面板", anchors)
                result = self._preview("双面板", {"double_sided_tape": 1})
                self.assertEqual(result["process_steps"][expected_index]["anchor_key"], "double_sided_tape")

    def test_board_binding_precedence_compares_material_scope_before_board(self):
        self._install_scoped_bindings()
        for scope, target in (("type", ""), ("group", "group-a"), ("material", "special")):
            module = self.storage.save_record("official_modules", {
                "id": f"battery-{scope}", "name": f"电池板 {scope} 工序", "steps": [{}],
            })
            self.storage.save_record("material_bindings", {
                "material_type_key": "pi_stiffener", "scope_type": scope, "target_id": target,
                "module_id": module["id"], "board_type": "电池板", "anchor_key": "etest",
            })
        self.library = self.storage.library_snapshot()
        for board, part, expected in (
            ("双面板", "ungrouped", ["mod_pi_stiffener"] * 4),
            ("电池板", "ungrouped", ["battery-type"]),
            ("电池板", "different", ["mod_group_b"]),
            ("电池板", "ordinary", ["battery-group"]),
            ("双面板", "special", ["mod_item_a", "mod_item_b"]),
            ("电池板", "special", ["battery-material"]),
        ):
            with self.subTest(board=board, part=part):
                steps = self._injected(self._steps_for([self._part(part)], board=board))
                self.assertEqual([step["source_module_id"] for step in steps], expected)
        battery_material = next(row for row in self.library["material_bindings"]
                                if row["module_id"] == "battery-material")
        self.storage.delete_record("material_bindings", battery_material["id"])
        self.library = self.storage.library_snapshot()
        steps = self._injected(self._steps_for([self._part("special")], board="电池板"))
        self.assertEqual([step["source_module_id"] for step in steps], ["mod_item_a", "mod_item_b"])

    def test_swap_uses_effective_board_and_last_alternative_anchor(self):
        self._install_scoped_bindings()
        self._set_template_anchors("通用基础", ["fqa", "etest", "fqa", "pack"])
        for target, module_id in (("ungrouped", "mod_item_a"), ("ordinary", "mod_group_b")):
            self.storage.save_record("material_bindings", {
                "material_type_key": "pi_stiffener", "scope_type": "material", "target_id": target,
                "module_id": module_id, "board_type": "通用基础", "anchor_key": "fqc", "anchor_occurrence": "last",
                "fallback_anchors": [{"anchor_key": "fqa", "insert_position": "after", "anchor_occurrence": "last"}],
            })
        self.library = self.storage.library_snapshot()
        old_bom = [self._part("ungrouped")]
        new_bom = [self._part("ordinary")]
        board = "未知板类"
        original = self._steps_for(old_bom, board=board)
        doc = {"header": {"board_type": board}, "process_steps": original}
        plan = plan_material_process_sync(self.library, doc, old_bom, new_bom)
        self.assertEqual([row["id"] for row in plan["removed_modules"]], ["mod_item_a"])
        self.assertEqual([row["id"] for row in plan["added_modules"]], ["mod_group_b"])
        expected = ["fqa-0", "etest-1", "fqa-2", "乙组工序", "pack-3"]
        self.assertEqual([step["name"] for step in plan["process_steps"]], expected)
        self.assertEqual([step["name"] for step in self._steps_for(new_bom, board=board)], expected)

    def test_binding_scope_uses_only_most_specific_matching_level(self):
        self._install_scoped_bindings()
        for part, expected in (
            (self._part("special", material_name="旧单据上的型号文本"), ["mod_item_a", "mod_item_b"]),
            (self._part("ordinary"), ["mod_group_a"]),
            (self._part("ordinary", material_id="missing"), ["mod_group_a"]),
            (self._part("ungrouped"), ["mod_pi_stiffener"]),
            (self._part("special", is_custom_material=True), ["mod_pi_stiffener"]),
        ):
            with self.subTest(part=part):
                stages = self._injected(self._steps_for([part]))
                self.assertEqual(list(dict.fromkeys(step["source_module_id"] for step in stages)), expected)

        draft = self._draft({"pi_stiffener": 1})
        self.assertEqual(draft["bom_items"][-1]["material_id"], "special")
        self.assertEqual([step["source_module_id"] for step in self._injected(draft["process_steps"])],
                         ["mod_item_a", "mod_item_b"])

    def test_multiple_parts_resolve_separately_and_same_module_is_inserted_once(self):
        self._install_scoped_bindings()
        different = self._injected(self._steps_for([self._part("ordinary"), self._part("different", 2)]))
        self.assertEqual([step["source_module_id"] for step in different], ["mod_group_a", "mod_group_b"])
        same = self._injected(self._steps_for([self._part("ordinary"), self._part("ordinary-2", 2)]))
        self.assertEqual([step["source_module_id"] for step in same], ["mod_group_a"])
        self.assertIn("涉及：PI补强1、PI补强2", same[0]["remark"])

    def test_material_swap_plan_keeps_framework_customer_and_manual_steps(self):
        self._install_scoped_bindings()
        old = [self._part("ungrouped")]
        new = [self._part("ordinary")]
        manual = {"uid": "step_1720000000000_2", "source_module_id": "mod_pi_stiffener", "name": "手工插入工序"}
        marked_manual = {"uid": "custom-uid", "source_module_id": "mod_pi_stiffener", "name": "手工模板",
                         "source_binding_origin": ""}
        doc = {"header": {"board_type": "双面板"}, "process_steps": self._steps_for(old, "028")
               + [manual, marked_manual]}
        automatic = next(step for step in doc["process_steps"] if step.get("source_binding_origin") == "material"
                         and step["source_module_id"] == "mod_pi_stiffener")
        automatic["uid"] = "step_automatic"
        original = deepcopy(doc)
        plan = plan_material_process_sync(self.library, doc, old, new)
        self.assertTrue(plan["has_changes"])
        self.assertEqual(plan["removed_modules"], [{"id": "mod_pi_stiffener", "name": "贴PI补强套装"}])
        self.assertEqual(plan["added_modules"], [{"id": "mod_group_a", "name": "甲组工序"}])
        self.assertEqual(plan["summary"], "将新增「甲组工序」；移除「贴PI补强套装」")
        result = {step["uid"]: step for step in plan["process_steps"]}
        self.assertNotIn(automatic["uid"], result)
        self.assertIn(manual["uid"], result)
        self.assertIn(marked_manual["uid"], result)
        framework = next(step for step in doc["process_steps"] if step["anchor_key"] == "cut")
        client = next(step for step in doc["process_steps"] if step["anchor_key"] == "clean_028")
        for step in (framework, client):
            self.assertEqual(result[step["uid"]], {**step, "seq_no": result[step["uid"]]["seq_no"]})
        self.assertEqual([step["seq_no"] for step in plan["process_steps"]],
                         list(range(1, len(plan["process_steps"]) + 1)))
        self.assertEqual(doc, original)

    def test_material_swap_refreshes_notes_and_retains_module_needed_by_other_part(self):
        self._install_scoped_bindings()
        old = [self._part("ordinary"), self._part("ordinary-2", 2)]
        doc = {"header": {"board_type": "双面板"}, "process_steps": self._steps_for(old)}
        lead = self._injected(doc["process_steps"])[0]
        lead["remark"] += "\n手写备注保留"
        same_group = plan_material_process_sync(self.library, doc, old, [old[0], self._part("ordinary", 2)])
        self.assertFalse(same_group["has_changes"])
        self.assertEqual(self._injected(same_group["process_steps"])[0]["remark"],
                         "手写备注保留\n涉及：PI补强1、PI补强2")
        plan = plan_material_process_sync(self.library, doc, old, [old[0], self._part("different", 2)])
        self.assertEqual(plan["removed_modules"], [])
        self.assertEqual([row["id"] for row in plan["added_modules"]], ["mod_group_b"])
        retained = next(step for step in plan["process_steps"] if step["source_module_id"] == "mod_group_a")
        self.assertEqual(retained["uid"], lead["uid"])
        self.assertEqual(retained["remark"], "手写备注保留")
        self.assertEqual([step["uid"] for step in plan["process_steps"] if step["source_module_id"] != "mod_group_b"],
                         [step["uid"] for step in doc["process_steps"]])

    def test_legacy_origin_fallback_keeps_framework_customer_and_editor_module(self):
        self._install_scoped_bindings()
        self.storage.save_record("material_bindings", {
            "material_type_key": "pi_stiffener", "module_id": "mod_cut",
        })
        self.library = self.storage.library_snapshot()
        old = [self._part("ungrouped", material_id="")]
        doc = {"header": {"board_type": "未知板类"}, "process_steps": self._steps_for(old)}
        for step in doc["process_steps"]:
            step.pop("source_binding_origin")
        doc["process_steps"] += [
            {"uid": "legacy-customer", "name": "客户特批", "is_customer_highlight": True,
             "source_module_id": "mod_pi_stiffener"},
            {"uid": "step_1720000000000_9", "name": "原有手工追加", "source_module_id": "mod_pi_stiffener"},
        ]
        doc["header"]["model_no"] = "LEGACY"
        doc = self.storage.save_document(doc)
        doc = self.storage.load_document(doc["id"])
        self.assertTrue(all("source_binding_origin" not in step for step in doc["process_steps"]))
        plan = plan_material_process_sync(self.library, doc, old, [self._part("ordinary")])
        self.assertEqual([module["id"] for module in plan["removed_modules"]], ["mod_pi_stiffener"])
        self.assertEqual([module["id"] for module in plan["added_modules"]], ["mod_group_a"])
        names = {step["name"] for step in plan["process_steps"]}
        self.assertTrue({"开料", "客户特批", "原有手工追加", "甲组工序"}.issubset(names))
        self.assertNotIn("贴PI补强", names)

    def test_known_single_and_double_sided_framework_and_fallback(self):
        double = self._preview("双面板")
        single = self._preview("单面板")
        fallback = self._preview("其他板类")
        self.assertFalse(double["used_fallback"])
        self.assertFalse(single["used_fallback"])
        self.assertTrue(fallback["used_fallback"])
        anchors = lambda result: [step["anchor_key"] for step in result["process_steps"]]
        self.assertIn("vcp", anchors(double))
        self.assertNotIn("vcp", anchors(single))
        self.assertEqual(anchors(fallback), anchors(self._preview("通用基础")))

    def test_multi_materials_have_individual_cards_and_one_process_bundle(self):
        draft = self._draft({"emi_film": 2, "pi_stiffener": 3})
        names = ["PI补强1", "PI补强2", "PI补强3", "电磁膜1", "电磁膜2"]
        self.assertEqual([row["display_name"] for row in draft["bom_items"]], ["软板"] + names)
        cards = draft["aux_cards"]
        self.assertEqual([row["title"] for row in cards], names)
        self.assertEqual(len({row["uid"] for row in cards}), 5)
        self.assertEqual([row["third_steps"][0]["file_or_mold"] for row in cards],
                         ["PI-1.DXF", "PI-2.DXF", "PI-3.DXF", "YM-1", "YM-2"])
        steps = [step for step in draft["process_steps"] if step["anchor_key"] in ("pi_stiffener", "emi_film")]
        self.assertEqual([step["anchor_key"] for step in steps], ["pi_stiffener", "emi_film"])
        self.assertIn("涉及：PI补强1、PI补强2、PI补强3", steps[0]["remark"])
        self.assertIn("涉及：电磁膜1、电磁膜2", steps[1]["remark"])
        self.assertEqual(self._draft({"emi_film": 1})["aux_cards"][0]["third_steps"][0]["file_or_mold"], "YM")
        with self.assertRaisesRegex(MiError, "仅允许"):
            self._draft({"soft_board": 2})

    def test_customer_notes_insertion_override_and_unmatched_code(self):
        steps = self._preview("双面板", code=" 206 ")["process_steps"]
        enig = next(step for step in steps if step["anchor_key"] == "enig")
        self.assertEqual(enig["remark"], "206客户发鼎盛")
        self.assertTrue(enig["is_customer_highlight"])
        steps = self._preview("双面板", {"pi_stiffener": 1}, "028")["process_steps"]
        index = next(index for index, step in enumerate(steps) if step["anchor_key"] == "pi_stiffener")
        self.assertEqual(steps[index + 1]["anchor_key"], "clean_028")
        self.assertTrue(steps[index + 1]["is_customer_highlight"])
        self.assertEqual(self._preview("双面板", code="028")["process_steps"][-1]["anchor_key"], "clean_028")
        steps = self._preview("双面板", code="213")["process_steps"]
        self.assertIn("213客户连片出货的要涨缩", next(step["remark"] for step in steps
                                                      if step["anchor_key"] == "fqa"))
        self.storage.save_record("customer_rules", {
            "customer_code": "aBc", "rules": [
                {"action": "override_param", "anchor_key": "drill",
                 "target_field": "extra_param", "text_payload": "仅使用 {{MODEL}} 钻带"},
            ],
        })
        self.library = self.storage.library_snapshot()
        steps = self._preview("双面板", code="ABC")["process_steps"]
        drill = next(step for step in steps if step["anchor_key"] == "drill")
        self.assertEqual(drill["extra_param"], "仅使用 {{MODEL}} 钻带")
        self.assertEqual(render_model(drill["extra_param"], "NEW"), "仅使用 NEW 钻带")
        self.assertTrue(drill["is_customer_highlight"])
        self.assertFalse(any(step["is_customer_highlight"] for step in
                             self._preview("双面板", code="404")["process_steps"]))

    def test_preview_log_uses_board_material_and_process_names(self):
        self.storage.save_record("customer_rules", {
            "customer_code": "206", "rules": [
                {"action": "append_note", "anchor_key": "enig", "text_payload": "客户提醒"},
                {"action": "override_param", "anchor_key": "drill", "target_field": "extra_param",
                 "text_payload": "客户参数"},
            ],
        })
        self.library = self.storage.library_snapshot()
        applied = self._preview("双面板", {"pi_stiffener": 1}, "206")["applied_rules"]
        self.assertEqual(applied, [
            "使用板类默认流程：双面板",
            "勾选「PI补强」自动加入「贴PI补强套装」",
            "客户 206 在「沉镍金」备注栏追加提醒",
            "客户 206 更新了「钻孔」的附加参数栏",
        ])
        inserted = self._preview("双面板", {"pi_stiffener": 1}, "028")["applied_rules"]
        self.assertIn("客户 028 在「贴PI补强」后插入「清洁」", inserted)
        missing = self._preview("不存在的板类", code="028")["applied_rules"]
        self.assertIn("未找到匹配的板类流程，已使用默认流程：通用基础", missing)
        self.assertIn("客户 028 指定的工序不在流程中，已在末尾插入「清洁」", missing)
        for internal in ("append_note", "override_param", "insert_module", "drill", "enig", "pi_stiffener"):
            self.assertNotIn(internal, "\n".join(applied + inserted + missing))

    def test_sync_keeps_user_edits_and_supports_multistep_fr4(self):
        draft = self._draft({"emi_film": 2, "fr4_stiffener": 1})
        first, second, fr4 = draft["aux_cards"]
        self.assertEqual([step["op_type"] for step in fr4["third_steps"]], ["钻孔", "激光", "锣板"])
        first["code"] = "CUSTOM"
        first["special_note"] = "现场复核方向"
        first["third_steps"][0]["orientation"] = "易撕面向上"
        parts = [item for item in draft["bom_items"] if item["uid"] != second["bom_uid"]]
        parts[1]["display_name"] = "定制电磁膜"
        parts.append(normalize_bom({"display_name": "双面胶", "material_type_key": "double_sided_tape",
                                    "has_lot_card": True}))
        cards = sync_aux_cards(parts, draft["aux_cards"], self.types)
        self.assertEqual(cards[0], {**first, "title": "定制电磁膜"})
        self.assertEqual(cards[1], fr4)
        self.assertEqual(cards[2]["third_steps"][0]["file_or_mold"], "A")
        self.assertNotIn(second["uid"], {row["uid"] for row in cards})

    def test_reordering_preserves_nested_rows_and_ids(self):
        draft = self._draft({})
        ink = next(step for step in draft["process_steps"] if step["anchor_key"] == "silkscreen_ink_top")
        reordered = resequence_steps([ink, draft["process_steps"][0]])
        self.assertEqual([step["seq_no"] for step in reordered], [1, 2])
        self.assertEqual(reordered[0]["uid"], ink["uid"])
        self.assertEqual(reordered[0]["sub_rows"], ink["sub_rows"])
        self.assertNotIn("seq_no", reordered[0]["sub_rows"][0])
