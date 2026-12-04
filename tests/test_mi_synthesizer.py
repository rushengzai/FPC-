from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from core.mi import MiError, MiStorage
from core.mi.models import normalize_bom, resequence_steps
from core.mi.synthesizer import generate_draft, render_model, sync_aux_cards, synthesize_process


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
