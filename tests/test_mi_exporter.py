from __future__ import annotations

import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import load_workbook

from core.mi import MiError, MiStorage
from core.mi.exporter import export_excel
from core.mi.synthesizer import generate_draft


class TestMiExporter(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        storage = MiStorage(self.root / "mi_data.db")
        self.addCleanup(storage.close)
        self.library = storage.library_snapshot()
        self.path = self.root / "test.xlsx"

    def _document(self, counts):
        return generate_draft(self.library, {
            "header": {
                "model_no": "TEST-A0", "board_type": "双面板", "customer_code": "206",
                "author": "张工", "author_date": "2026.12.04",
            },
            "material_counts": counts,
        })

    def test_four_sheets_synced_static_values_and_card_page_breaks(self):
        doc = self._document({"emi_film": 2, "pi_stiffener": 2, "fr4_stiffener": 1})
        doc["bom_items"][0].update(material_name="=车间临时材料", is_custom_material=True)
        ink = next(step for step in doc["process_steps"] if step["anchor_key"] == "silkscreen_ink_top")
        ink["description"] = "正面使用 {{MODEL}}"
        ink["remark"] = "工艺说明应完整显示，且换行适配纸张宽度。\n" * 5
        doc["aux_cards"][0]["third_steps"][0]["orientation"] = "易撕面向上"
        doc["aux_cards"][0]["special_note"] = "复核模具"
        doc["revisions"].append({"version": "A1", "content": "调整参数"})
        doc["feedback"].update(date="2026.12.04", sign_review="审核人")
        export_excel(doc, self.path)

        with ZipFile(self.path) as zipped:
            self.assertFalse(any("vba" in name.casefold() for name in zipped.namelist()))
        with closing(load_workbook(self.path)) as book:
            self.assertEqual(book.sheetnames, ["变更履历表", "MI", "辅料", "异常反馈单"])
            sheet = book["MI"]
            self.assertEqual(sheet["C4"].value, "TEST-A0")
            self.assertEqual(sheet["C9"].value, "=车间临时材料")
            self.assertEqual(sheet["C9"].data_type, "s")
            self.assertEqual(sheet["B2"].value, None)
            self.assertIn("A1:O2", sheet.merged_cells)
            self.assertIn("C4:H4", sheet.merged_cells)
            rows = [row for row in sheet.iter_rows() if type(row[0].value) is int]
            self.assertEqual([row[0].value for row in rows], list(range(1, len(rows) + 1)))
            self.assertEqual(len(rows), len(doc["process_steps"]))
            ink_row = next(row for row in rows if row[2].value == "正面使用 TEST-A0")
            self.assertEqual(ink_row[4].value, "TEST-A0")
            self.assertEqual(ink_row[5].value, "GTSO")
            self.assertGreater(sheet.row_dimensions[ink_row[0].row].height, 18)
            self.assertEqual(sheet.cell(ink_row[0].row + 1, 3).value, ink["sub_rows"][0]["description"])
            self.assertIn(f"A{ink_row[0].row}:A{ink_row[0].row + 1}", sheet.merged_cells)
            enig_note = next(cell for (cell,) in sheet.iter_rows(min_col=15, max_col=15)
                             if cell.value == "206客户发鼎盛")
            self.assertTrue(enig_note.font.bold)
            self.assertEqual(sheet.page_setup.scale, 59)

            aux = book["辅料"]
            expected_names = {card["title"] for card in doc["aux_cards"]}
            titles = {cell.row: cell.value for (cell,) in aux.iter_rows(min_col=4, max_col=4)
                      if cell.value in expected_names}
            self.assertEqual(set(titles.values()), expected_names)
            notes = [cell.row for (cell,) in aux.iter_rows(min_col=1, max_col=1)
                     if str(cell.value).startswith("其它特别注意事项")]
            breaks = [item.id for item in aux.row_breaks.brk]
            self.assertTrue(breaks)
            self.assertTrue(set(breaks).issubset(notes))
            for start, end in zip(titles, notes):
                self.assertFalse(any(start <= page_break < end for page_break in breaks))
            aux_text = {cell.value for row in aux.iter_rows() for cell in row}
            self.assertTrue({"易撕面向上", "其它特别注意事项：复核模具", "FR4.DRL", "锣板"} <= aux_text)
            self.assertEqual(aux.page_setup.scale, 66)
            self.assertEqual(book["变更履历表"]["B4"].value, "TEST-A0")
            self.assertEqual(book["变更履历表"]["B7"].value, "调整参数")
            self.assertEqual(book["异常反馈单"]["B3"].value, "TEST-A0")
            self.assertEqual(book["异常反馈单"]["D3"].value, "日期：2026.12.04")
            self.assertEqual(book["异常反馈单"]["D18"].value, "审核：审核人")
            for worksheet in book:
                self.assertLess(worksheet.max_row, 100)
                for row in worksheet.iter_rows():
                    for cell in row:
                        self.assertNotIn(cell.data_type, ("f", "e"))
                        self.assertNotIn("#REF!", str(cell.value))
                        self.assertNotIn("{{MODEL}}", str(cell.value))

    def test_zero_cards_and_atomic_locked_file(self):
        doc = self._document({})
        self.path.write_bytes(b"existing")
        with patch("core.mi.exporter.os.replace", side_effect=PermissionError("locked")):
            with self.assertRaisesRegex(MiError, "目标文件正被其他程序占用"):
                export_excel(doc, self.path)
        self.assertEqual(self.path.read_bytes(), b"existing")
        self.assertEqual(list(self.root.glob("*.xlsx")), [self.path])
        export_excel(doc, self.path)
        with closing(load_workbook(self.path)) as book:
            self.assertEqual(book["辅料"]["A3"].value, "本次产品无辅料 LOT 卡")
            self.assertEqual(book["辅料"].row_breaks.count, 0)
