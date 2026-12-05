from __future__ import annotations

import hashlib
import json
import sqlite3
import unittest
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from core.mi import MiError, MiStorage, doc_io, pack_io
from core.mi.envelope_io import checksum
from core.mi.exporter import export_excel
from core.mi.synthesizer import generate_draft, plan_material_process_sync


class TestMiDocIO(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = MiStorage(self.root / "source.db")
        self.addCleanup(self.source.close)
        self.target = MiStorage(self.root / "target.db")
        self.addCleanup(self.target.close)
        self.path = self.root / "交接.MIDOC.JSON"
        self.doc = generate_draft(self.source.library_snapshot(), {
            "header": {"model_no": "FPC-01", "board_type": "双面板", "author": "工程师",
                       "customer_name": "客户甲", "shared_models": [{"model_no": "PCS-02", "customer_name": "客户乙"}]},
            "material_counts": {"emi_film": 2},
        })
        self.doc["bom_items"][0].update(spec_type="原规格", thickness="旧厚度", remark="历史备注")
        self.doc["revisions"].append({"version": "B1", "content": "保留历史工艺"})
        self.doc["feedback"]["items"][0]["description"] = "保留异常记录"
        self.doc["aux_cards"][1]["special_note"] = "保留 LOT 卡"
        self.doc = self.source.save_document(self.doc)

    def _export(self):
        return doc_io.export_document(self.source, self.doc, self.path)

    def _write(self, pack):
        self.path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")

    def _inspect_and_import(self):
        self._export()
        library = self.target.library_snapshot()
        history = self.target.list_documents()
        preview = doc_io.inspect_document_file(self.target, self.path)
        self.assertEqual(self.target.list_documents(), history)
        result = doc_io.import_document_file(self.target, self.path)
        for key in ("rebound_count", "missing_materials"):
            self.assertEqual(preview[key], result[key])
        self.assertEqual(self.target.library_snapshot(), library)
        self.assertEqual(self.target.load_document(result["document"]["id"]), result["document"])
        return result

    def test_export_reads_current_version_without_loading_library(self):
        self.source.replace_official_library(self.source.official_snapshot(), "工艺库第二版")
        with patch.object(self.source, "library_snapshot", side_effect=AssertionError("不应读取整库")):
            self.assertEqual(self.source.library_version(), "工艺库第二版")
            self.assertEqual(self._export()["source_library_version"], "工艺库第二版")
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["source_library_version"], "工艺库第二版")

    def test_complete_round_trip_and_private_metadata(self):
        step = next(step for step in self.doc["process_steps"] if step["sub_rows"])
        step["desc_segments"] = [{"text": step["description"], "align": "left"}]
        sub = step["sub_rows"][0]
        sub["desc_segments"] = [{"text": sub["description"], "align": "right"}]
        metadata = self._export()
        pack = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(pack["format"], "xytd-mi-doc")
        canonical = json.dumps(pack["payload"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.assertEqual(pack["sha256"], hashlib.sha256(canonical.encode("utf-8")).hexdigest())
        snapshot, = pack["payload"]["documents"]
        self.assertEqual(snapshot, {**self.doc, "id": "", "created_at": "", "updated_at": ""})
        self.assertEqual(len(snapshot["aux_cards"]), 2)
        self.assertTrue(any(step["sub_rows"] for step in snapshot["process_steps"]))
        self.assertEqual(metadata["model_no"], "FPC-01 / PCS-02")
        self.assertEqual(metadata["source_library_version"], self.source.library_snapshot()["library_version"])
        preview = doc_io.inspect_document_file(self.target, self.path)
        header = self.doc["header"]
        self.assertEqual(preview["document_summary"], {
            "model_no": metadata["model_no"], "primary_model_no": "FPC-01", "shared_models": header["shared_models"],
            "board_type": "双面板", "customer_code": "", "customer_name": "客户甲 / 客户乙",
            "version": self.doc["version"], "author": "工程师", "bom_count": len(self.doc["bom_items"]),
            "step_count": len(self.doc["process_steps"]), "aux_count": 2,
        })
        self.assertEqual(preview["conflicts"], [])
        result = doc_io.import_document_file(self.target, self.path)
        self.assertFalse(result["overwritten"])
        self.assertEqual((result["rebound_count"], result["missing_materials"]), (0, []))
        saved = result["document"]
        self.assertNotEqual(saved["id"], self.doc["id"])
        self.assertEqual(saved["created_at"], saved["updated_at"])
        self.assertEqual({**saved, "id": "", "created_at": "", "updated_at": ""}, snapshot)

    def test_legacy_doc_and_library_packs_default_missing_segments_after_checksum(self):
        self._export()
        library_path = self.root / "旧库.mipack.json"
        pack_io.export_pack(self.source, library_path)
        for path, catalog in ((self.path, "documents"), (library_path, "official_modules")):
            pack = json.loads(path.read_text(encoding="utf-8"))
            for record in pack["payload"][catalog]:
                for step in record["process_steps" if catalog == "documents" else "steps"]:
                    step.pop("desc_segments", None)
                    for sub in step["sub_rows"]:
                        sub.pop("desc_segments", None)
            pack["sha256"] = checksum(pack["payload"])
            path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
        pack_io.import_pack(self.target, library_path)
        doc = doc_io.import_document_file(self.target, self.path)["document"]
        modules = self.target.official_snapshot()["official_modules"]
        for step in doc["process_steps"] + [s for module in modules for s in module["steps"]]:
            self.assertEqual(step["desc_segments"], [])
            for sub in step["sub_rows"]:
                self.assertEqual(sub["desc_segments"], [])

    def test_invalid_interchange_files_and_atomic_export(self):
        with self.assertRaisesRegex(MiError, "必须以 .midoc.json 结尾"):
            doc_io.export_document(self.source, self.doc, self.root / "错误.json")
        self._export()
        original = self.path.read_bytes()
        with patch("core.mi.envelope_io.os.replace", side_effect=PermissionError("locked")):
            with self.assertRaisesRegex(MiError, "导出失败"):
                self._export()
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(list(self.root.glob("*.tmp")))
        with self.assertRaisesRegex(MiError, "请点击「导入 MI 文件」"):
            pack_io.inspect_pack(self.path)
        official = self.root / "官方.mipack.json"
        pack_io.export_pack(self.source, official)
        for read in (doc_io.inspect_document_file, doc_io.import_document_file):
            with self.assertRaisesRegex(MiError, "请点击「导入工艺库」"):
                read(self.target, official)
        original = json.loads(original)
        for fields, error in (({"format": "other"}, "不是鑫盈通达"), ({"format": []}, "不是鑫盈通达"),
                              ({"schema_version": True}, "版本"),
                              ({"exported_at": "昨天"}, "导出时间无效"), ({"sha256": "xyz"}, "校验值无效")):
            self._write({**original, **fields})
            with self.assertRaisesRegex(MiError, error):
                doc_io.inspect_document_file(self.target, self.path)
        for docs, error in (([], "不包含有效单据"), ([self.doc, self.doc], "仅支持导入单份")):
            payload = {"documents": docs}
            self._write({**original, "payload": payload, "sha256": checksum(payload)})
            with self.assertRaisesRegex(MiError, error):
                doc_io.import_document_file(self.target, self.path)
        self._write(original)
        doc_io.inspect_document_file(self.target, self.path)
        original["payload"]["documents"][0]["version"] = "预检后篡改"
        self._write(original)
        with self.assertRaisesRegex(MiError, "SHA256 校验失败"):
            doc_io.import_document_file(self.target, self.path)
        self.assertEqual(self.target.list_documents(), [])

    def test_rebind_same_name_after_id_changes_even_if_old_id_now_has_another_type(self):
        item = self.doc["bom_items"][0]
        self.target.delete_record("official_materials", item["material_id"])
        self.target.save_record("official_materials", {
            "id": item["material_id"], "material_type_key": "emi_film", "name": "其他种类",
        })
        material = self.target.save_record("official_materials", {
            "material_type_key": item["material_type_key"], "name": item["material_name"],
            "default_spec": "新规格", "default_thickness": "新厚度", "sort_order": -1,
        })
        result = self._inspect_and_import()
        self.assertEqual((result["rebound_count"], result["missing_materials"]), (1, []))
        self.assertEqual(result["document"]["bom_items"][0], {**item, "material_id": material["id"]})

    def test_missing_material_or_type_preserves_snapshot_and_lot_cards(self):
        for missing_type in (False, True):
            with self.subTest(missing_type=missing_type):
                if missing_type:
                    kind = self.source.save_record("material_types", {
                        "name": "旧辅料", "has_lot_card": True, "allow_multiple": True,
                    })
                    self.source.save_record("official_materials", {"name": "停产旧料", "material_type_key": kind["key"]})
                    self.target.save_record("material_types", kind)
                    self.target.delete_record("material_types", kind["key"])
                    type_key = kind["key"]
                    self.doc = generate_draft(self.source.library_snapshot(), {
                        "header": self.doc["header"], "material_counts": {type_key: 2},
                    })
                else:
                    type_key = "emi_film"
                items = [i for i in self.doc["bom_items"] if i["material_type_key"] == type_key]
                self.assertEqual(len(items), 2)
                if not missing_type:
                    self.target.delete_record("official_materials", items[0]["material_id"])
                result = self._inspect_and_import()
                reason = "missing_type" if missing_type else "missing_material"
                self.assertEqual(result["missing_materials"], [{
                    "bom_uid": i["uid"], "display_name": i["display_name"], "material_type_key": type_key,
                    "material_name": i["material_name"], "spec_type": i["spec_type"], "reason": reason,
                } for i in items])
                saved = result["document"]
                self.assertEqual(saved["bom_items"], [
                    {**i, "material_id": ""} if i in items else i for i in self.doc["bom_items"]
                ])
                for field in ("process_steps", "aux_cards", "revisions", "feedback"):
                    self.assertEqual(saved[field], self.doc[field])
                export_excel(saved, self.root / "保留快照.xlsx")
                self.assertTrue((self.root / "保留快照.xlsx").is_file())
                new_bom = deepcopy(saved["bom_items"])
                new_bom[0].update(is_custom_material=True, material_name="替换料", material_id="")
                plan_material_process_sync(self.target.library_snapshot(), saved, saved["bom_items"], new_bom)

    def test_import_rechecks_current_library_and_rolls_back_failed_overwrite(self):
        self._export()
        local = self.target.save_document({"header": {"model_no": "PCS-02"}, "version": "本地版本"})
        preview = doc_io.inspect_document_file(self.target, self.path)
        self.assertEqual(preview["missing_materials"], [])
        item = self.doc["bom_items"][0]
        self.target.delete_record("official_materials", item["material_id"])
        with closing(sqlite3.connect(str(self.target.db_path))) as db, db:
            db.execute("""CREATE TRIGGER fail_import AFTER UPDATE ON mi_documents
                          BEGIN SELECT RAISE(FAIL, 'write failed'); END""")
        with self.assertRaisesRegex(MiError, "MI 流程卡导入失败"):
            doc_io.import_document_file(self.target, self.path, "overwrite", local["id"])
        self.assertEqual(self.target.load_document(local["id"]), local)
        result = doc_io.import_document_file(self.target, self.path)
        self.assertEqual([m["bom_uid"] for m in result["missing_materials"]], [item["uid"]])

    def test_manual_and_unselected_materials_are_not_reported(self):
        manual, blank = self.doc["bom_items"][:2]
        manual.update(is_custom_material=True, material_type_key="旧分类", material_name="手填临时料")
        blank.update(material_id="", material_name=" ")
        result = self._inspect_and_import()
        self.assertEqual((result["missing_materials"], result["rebound_count"]), ([], 0))
        self.assertEqual(result["document"]["bom_items"][:2], [{**manual, "material_id": ""}, blank])

    def test_conflicts_and_explicit_overwrite_ignore_foreign_identity(self):
        first = self.target.save_document({"header": {"model_no": "fpc-01"}})
        other = self.target.save_document({"header": {"model_no": "FPC-010"}})
        shared = self.target.save_document({"header": {"model_no": "另一型号", "customer_name": "本地客户",
                                                      "shared_models": [{"model_no": "pcs-02"}]}})
        self._export()
        pack = json.loads(self.path.read_text(encoding="utf-8"))
        pack["payload"]["documents"][0].update(id=other["id"], created_at="外部时间", updated_at="外部时间")
        pack["sha256"] = checksum(pack["payload"])
        self._write(pack)
        conflicts = doc_io.inspect_document_file(self.target, self.path)["conflicts"]
        self.assertEqual([row["id"] for row in conflicts], [shared["id"], first["id"]])
        self.assertEqual([row["matched_models"] for row in conflicts], [["pcs-02"], ["fpc-01"]])
        self.assertEqual(conflicts[0]["customer_name"], "本地客户")
        self.assertEqual(conflicts[0]["updated_at"], shared["updated_at"][:19].replace("T", " "))
        added = doc_io.import_document_file(self.target, self.path, "keep_both", first["id"])["document"]
        self.assertNotIn(added["id"], (self.doc["id"], first["id"], other["id"], shared["id"]))
        self.assertEqual(len(self.target.list_documents()), 4)
        result = doc_io.import_document_file(self.target, self.path, "overwrite", " " + shared["id"] + " ")
        self.assertTrue(result["overwritten"])
        saved = result["document"]
        self.assertEqual((saved["id"], saved["created_at"]), (shared["id"], shared["created_at"]))
        self.assertGreater(saved["updated_at"], shared["updated_at"])
        self.assertEqual(saved["header"], self.doc["header"])
        history = self.target.list_documents()
        for mode, target, message in (("overwrite", "", "必须指定"), ("overwrite", "不存在", "找不到"),
                                      ("overwrite", other["id"], "没有相同型号"), ("other", "", "不支持")):
            with self.assertRaisesRegex(MiError, message):
                doc_io.import_document_file(self.target, self.path, mode, target)
        self.assertEqual(self.target.list_documents(), history)
        self.assertEqual(self.target.load_document(first["id"]), first)
        self.assertEqual(self.target.load_document(other["id"]), other)
