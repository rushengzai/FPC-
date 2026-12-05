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
            self.assertEqual(sheet["C10"].value, "=车间临时材料")
            self.assertEqual(sheet["C10"].data_type, "s")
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

    def test_font_hierarchy_compact_rows_and_print_settings(self):
        doc = self._document({"top_coverlay": 1})
        doc["header"].update(customer_level="A类客户", delivery_date="2026.12.20")
        doc["bom_items"][0].update(spec_type="卷料", thickness="0.1MM")
        export_excel(doc, self.path)

        with closing(load_workbook(self.path)) as book:
            mi = book["MI"]
            first_step = next(row[0].row for row in mi.iter_rows() if type(row[0].value) is int)
            for address, size in (("A1", 22), ("A3", 16), ("D3", 20), ("M3", 13), ("C4", 18),
                                  ("O4", 22), ("A10", 11), (f"B{first_step}", 12)):
                with self.subTest(address=address):
                    self.assertEqual(mi[address].font.sz, size)
                    self.assertTrue(mi[address].font.bold)
            self.assertEqual(mi["A3"].font.name, "黑体")
            self.assertEqual(mi["C10"].font.sz, 10)
            self.assertFalse(mi["C10"].font.bold)
            self.assertEqual(mi["G10"].value, "卷料 0.1MM")
            self.assertEqual(mi["L6"].value, "交货日期")
            self.assertEqual(mi["M6"].value, "2026.12.20")
            self.assertIn("O4:O6", mi.merged_cells)
            self.assertIn("M6:N6", mi.merged_cells)
            self.assertEqual([mi.row_dimensions[row].height for row in (1, 2, 3, 5, 6, 7, 8, 9)],
                             [18.5, 18.5, 26, 22, 22, 7, 22, 20])
            self.assertGreaterEqual(mi.row_dimensions[4].height, 26)
            self.assertEqual([mi.column_dimensions[col].width for col in "GHIJKLMNO"],
                             [15, 11, 12, 12, 12, 12, 12, 12, 16])
            self.assertEqual(mi["C4"].font.color.rgb, "FFC00000")
            for address, color in (("A4", "FFF2F4F7"), ("O4", "FFFFF2CC"), ("A8", "FFDCE6F1"),
                                   ("M8", "FFDCE6F1"), ("A9", "FFF2F4F7")):
                self.assertEqual(mi[address].fill.fgColor.rgb, color)
            note = next(cell for (cell,) in mi.iter_rows(min_col=15, max_col=15)
                        if cell.value == "206客户发鼎盛")
            self.assertEqual(note.font.sz, 11)
            self.assertTrue(note.font.bold)
            self.assertEqual(note.font.color.rgb[-6:], "C00000")
            self.assertEqual(note.fill.fgColor.rgb[-6:], "FFF2CC")

            revisions = book["变更履历表"]
            self.assertEqual(revisions["A1"].font.sz, 32)
            self.assertTrue(revisions["A1"].font.bold)
            self.assertEqual(revisions["A5"].font.sz, 18)
            self.assertTrue(revisions["A5"].font.bold)
            self.assertEqual(revisions["A5"].fill.fgColor.rgb, "FFDCE6F1")
            self.assertEqual(revisions["A4"].fill.fgColor.rgb, "FFF2F4F7")
            self.assertEqual(revisions.row_dimensions[1].height, 62)
            self.assertEqual(revisions.row_dimensions[6].height, 34)
            self.assertEqual(revisions.max_row, 18)

            aux = book["辅料"]
            self.assertEqual(aux["A1"].font.sz, 24)
            self.assertTrue(aux["A1"].font.bold)
            self.assertEqual(aux["D3"].font.sz, 14)
            self.assertTrue(aux["D3"].font.bold)
            self.assertEqual(aux["D3"].fill.fgColor.rgb, "FFDCE6F1")
            self.assertEqual(aux["A7"].fill.fgColor.rgb, "FFF2F4F7")
            self.assertEqual(aux["E11"].font.sz, 13)
            self.assertTrue(aux["E11"].font.bold)
            self.assertEqual(aux["E11"].font.color.rgb[-6:], "C00000")
            self.assertEqual(aux.print_title_rows, "$1:$2")
            self.assertEqual(aux.row_dimensions[14].height, 10)
            self.assertEqual(aux.column_dimensions["N"].width, 13)

            feedback = book["异常反馈单"]
            self.assertEqual(feedback["A2"].font.sz, 24)
            self.assertTrue(feedback["A2"].font.bold)
            self.assertEqual(feedback["A4"].font.sz, 15)
            self.assertTrue(feedback["A4"].font.bold)
            self.assertEqual(feedback["A4"].fill.fgColor.rgb, "FFDCE6F1")
            self.assertEqual(feedback["A5"].fill.fgColor.rgb, "FFF2F4F7")
            self.assertIn("B3:C3", feedback.merged_cells)
            self.assertEqual(feedback.row_dimensions[5].height, 38)
            self.assertEqual([revisions.column_dimensions[col].width for col in "ABCDEF"], [12, 18, 18, 18, 14, 18])
            self.assertEqual([feedback.column_dimensions[col].width for col in "ABCD"], [13.5, 18, 52, 21])
            for row in (14, 15):
                self.assertGreaterEqual(feedback.row_dimensions[row].height, 44)
            for sheet, scale, fit_height, margins in (
                (revisions, 75, 1, (0.35, 0.35, 0.45, 0.45, 0.2, 0.2)),
                (mi, 50, 0, (0.25, 0.25, 0.25, 0.25, 0.15, 0.15)),
                (aux, 58, 0, (0.25, 0.25, 0.30, 0.30, 0.15, 0.15)),
                (feedback, 75, 1, (0.35, 0.35, 0.40, 0.40, 0.2, 0.2)),
            ):
                self.assertEqual(sheet.page_setup.scale, scale)
                self.assertEqual(sheet.page_setup.paperSize, 9)
                self.assertEqual(sheet.page_setup.orientation, "portrait")
                self.assertIs(sheet.sheet_properties.pageSetUpPr.fitToPage, True)
                self.assertIs(sheet.print_options.horizontalCentered, True)
                self.assertEqual((sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight), (1, fit_height))
                self.assertEqual(tuple(getattr(sheet.page_margins, name) for name in
                                       ("left", "right", "top", "bottom", "header", "footer")), margins)

    def test_handwriting_fields_left_aligned_body_centered_and_standard_params_fit_one_line(self):
        doc = self._document({"top_coverlay": 1})
        doc["header"].update(customer_name="测试客户", lot_no="L1", card_no="C1")
        export_excel(doc, self.path)
        with closing(load_workbook(self.path)) as book:
            mi = book["MI"]
            self.assertEqual(mi["A3"].alignment.horizontal, "left")
            self.assertEqual(mi["M3"].alignment.horizontal, "right")
            handwriting = {"异常反馈单": {"D3", "B14", "B15", "C16", "C17", "D16", "D17"},
                           "辅料": {"J5", "A13"}}
            self.assertEqual(book["异常反馈单"]["A18"].value, "结案签名")
            self.assertEqual(book["异常反馈单"]["A18"].alignment.horizontal, "center")
            for name, addresses in handwriting.items():
                for address in addresses:
                    alignment = book[name][address].alignment
                    self.assertEqual((alignment.horizontal, alignment.vertical), ("left", "center"), address)
            for sheet in book:
                for row in sheet.iter_rows():
                    for cell in row:
                        if cell.value is None and cell.alignment.horizontal is None:
                            continue
                        if sheet == mi and cell.coordinate in ("A3", "M3"):
                            continue
                        if sheet.title != "辅料" and cell.row == sheet.max_row:
                            continue  # 无框签核行
                        if cell.coordinate in handwriting.get(sheet.title, ()):
                            continue
                        self.assertEqual((cell.alignment.horizontal, cell.alignment.vertical),
                                         ("center", "center"), f"{sheet.title} {cell.coordinate}")
            ink = next(cell for (cell,) in mi.iter_rows(min_col=7, max_col=7)
                       if cell.value == "油墨厚度:15+/-5UM")
            self.assertLessEqual(mi.row_dimensions[ink.row].height, 21)
            packaging = next(cell.row for (cell,) in mi.iter_rows(min_col=2, max_col=2)
                             if cell.value == "包装入库")
            self.assertEqual(mi.cell(packaging, 3).value, "连片出货+真空")
            self.assertEqual(mi.cell(packaging, 15).value, "合格标签可手写")

    def test_old_pack_note_moves_only_on_matching_main_rows_with_empty_remarks(self):
        note = "合格标签可手写"
        doc = self._document({})
        doc["process_steps"] = [
            {"anchor_key": "pack", "name": "出货", "description": "主工序",
             "extra_param": " " + note, "remark": " ", "sub_rows": [{"extra_param": note}]},
            {"name": " 包装入库 ", "model_placeholder": True, "file_suffix": "包装文件", "extra_param": note},
            {"name": "包装入库", "extra_param": note, "remark": "客户自定"},
            {"name": "包装入库", "extra_param": "自定参数"},
            {"name": "其他工序", "extra_param": note},
        ]
        export_excel(doc, self.path)
        self.assertEqual(doc["process_steps"][0]["extra_param"], " " + note)
        with closing(load_workbook(self.path)) as book:
            mi = book["MI"]
            start = next(cell.row for (cell,) in mi.iter_rows(min_col=2, max_col=2) if cell.value == "出货")
            for offset, content, remark in ((0, "主工序", note), (1, note, None), (2, None, note),
                                            (3, note, "客户自定"), (4, "自定参数", None), (5, note, None)):
                row = start + offset
                self.assertEqual(mi.cell(row, 3).value, content)
                cell = mi.cell(row, 15)
                self.assertEqual(cell.value, remark)
                self.assertEqual((cell.alignment.horizontal, cell.alignment.vertical), ("center", "center"))
            self.assertIn(f"F{start + 2}:G{start + 2}", mi.merged_cells)
            self.assertEqual(mi.cell(start + 2, 6).value, "包装文件")

    def test_shared_models_are_printed_in_all_sheets_with_inline_and_stacked_layouts(self):
        doc = self._document({"top_coverlay": 1, "pi_stiffener": 2, "fr4_stiffener": 1})
        primary, second, third = ("2S43462A0", "2S43463A0", "2S43464A0")
        customer = "不同客户名称" * 15
        doc["header"].update(model_no=primary, customer_name="客户甲", shared_models=[
            {"model_no": second, "customer_name": customer},
            {"model_no": third, "customer_name": "客户甲"},
        ])
        inline = " / ".join((primary, second, third))
        stacked = "\n".join((primary, second, third))
        ink = next(step for step in doc["process_steps"] if step["anchor_key"] == "silkscreen_ink_top")
        ink["description"] = "正面使用 {{MODEL}}"
        ink["remark"] = "适用 {{MODEL}}"
        ink["sub_rows"][0]["description"] = "检查 {{MODEL}}"
        export_excel(doc, self.path)

        with closing(load_workbook(self.path)) as book:
            mi, aux = book["MI"], book["辅料"]
            self.assertEqual(book["变更履历表"]["B4"].value, inline)
            self.assertEqual(book["异常反馈单"]["B3"].value, inline)
            self.assertEqual(mi["C4"].value, inline)
            self.assertEqual(mi["C5"].value, f"客户甲 / {customer}")
            self.assertIn("C5:I5", mi.merged_cells)
            self.assertTrue(mi["C5"].alignment.wrap_text)
            self.assertEqual(mi["C4"].font.sz, 13)
            self.assertGreaterEqual(mi.row_dimensions[4].height, 26)
            self.assertGreater(mi.row_dimensions[5].height, 22)
            ink_row = next(cell.row for (cell,) in mi.iter_rows(min_col=3, max_col=3)
                           if cell.value == "正面使用 " + inline)
            self.assertEqual(mi.cell(ink_row, 15).value, "适用 " + inline)
            self.assertEqual(mi.cell(ink_row + 1, 3).value, "检查 " + inline)
            self.assertEqual(mi.cell(ink_row, 5).value, stacked)
            self.assertEqual(mi.cell(ink_row, 5).font.sz, 10)
            self.assertGreaterEqual(mi.row_dimensions[ink_row].height, 48)
            card_starts = [cell.row for (cell,) in aux.iter_rows(max_col=1) if cell.value == stacked]
            card_ends = [cell.row for (cell,) in aux.iter_rows(max_col=1)
                         if str(cell.value).startswith("其它特别注意事项")]
            self.assertEqual(len(card_starts), 4)
            for row in card_starts:
                self.assertEqual(aux.cell(row, 1).font.sz, 11)
                self.assertEqual(aux.cell(row + 8, 5).value, stacked)
                self.assertEqual(aux.cell(row + 8, 5).font.sz, 11)
                self.assertTrue(aux.cell(row + 8, 5).font.bold)
                self.assertEqual(aux.cell(row + 8, 5).font.color.rgb[-6:], "C00000")
            breaks = {item.id for item in aux.row_breaks.brk}
            self.assertTrue(breaks)
            self.assertTrue(breaks.issubset(card_ends))

    def test_long_shared_models_expand_headers_and_fit_one_model_per_narrow_line(self):
        doc = self._document({"top_coverlay": 1, "fr4_stiffener": 1})
        models = [f"LONG-MODEL-{index:02d}-SERIES-REV" for index in range(1, 5)]
        doc["header"].update(model_no=models[0], shared_models=[{"model_no": model} for model in models[1:]])
        export_excel(doc, self.path)

        with closing(load_workbook(self.path)) as book:
            mi, aux = book["MI"], book["辅料"]
            for sheet, row, base in ((book["变更履历表"], 4, 38), (mi, 4, 28.5),
                                     (book["异常反馈单"], 3, 32)):
                self.assertGreater(sheet.row_dimensions[row].height, base)
            narrow = next(cell for (cell,) in mi.iter_rows(min_col=5, max_col=5)
                          if cell.alignment.wrap_text and cell.value == "\n".join(models))
            for cell, width in ((narrow, 10.38), (aux["A3"], 16), (aux["E11"], 12.63)):
                self.assertEqual(cell.value.split("\n"), models)
                self.assertTrue(cell.alignment.wrap_text)
                self.assertLess(cell.font.sz, 10)
                self.assertLessEqual(cell.font.sz * max(map(len, models)), (width - 0.5) * 10)
                self.assertGreaterEqual(cell.parent.row_dimensions[cell.row].height,
                                        len(models) * (cell.font.sz * 1.25 + 2.5) + 3)

    def test_customer_description_rules_export_current_text_and_preserve_module(self):
        template = next(m for m in self.library["process_modules"] if m["id"] == "mod_cut")["steps"][0]
        template.update(description="模板说明", desc_segments=[{"align": "left", "text": "模板说明"}])
        for action in ("append_note", "override_param"):
            with self.subTest(action=action):
                rule = {"anchor_key": "cut", "target_field": "description", "action": action, "text_payload": "客户要求"}
                self.library["customer_rules"] = [{"customer_code": "206", "rules": [rule, rule]}]
                doc = self._document({})
                step = next(s for s in doc["process_steps"] if s["anchor_key"] == "cut")
                append = action == "append_note"
                self.assertEqual(step["description"], "模板说明\n客户要求" if append else "客户要求")
                self.assertEqual(template["desc_segments"], [{"align": "left", "text": "模板说明"}])
                export_excel(doc, self.path)
                with closing(load_workbook(self.path)) as book:
                    sheet = book["MI"]
                    row = next(c.row for (c,) in sheet.iter_rows(min_col=2, max_col=2) if c.value == "开料")
                    expected = ["模板说明", None, "客户要求", None, None] if append else ["客户要求", None, None, None, None]
                    self.assertEqual([sheet.cell(row, col).value for col in range(3, 8)], expected)
                    self.assertEqual(sheet.cell(row, 3).alignment.horizontal, "left" if append else "center")

    def test_export_writes_updated_and_appended_descriptions_with_stale_segments(self):
        doc = self._document({})
        old = "HBT-8100 哑黑"
        segments = [{"text": old, "align": "left"}]
        doc["process_steps"] = [
            {"name": "油墨替换", "description": "PSM-800 深绿", "desc_segments": segments},
            {"name": "油墨追加", "description": old + "\n二次固化", "desc_segments": segments},
        ]
        export_excel(doc, self.path)
        with closing(load_workbook(self.path)) as book:
            sheet = book["MI"]
            for step in doc["process_steps"]:
                row = next(c.row for (c,) in sheet.iter_rows(min_col=2, max_col=2) if c.value == step["name"])
                self.assertEqual([sheet.cell(row, col).value for col in range(3, 8)],
                                 [step["description"], None, None, None, None])

    def test_segment_groups_use_seamless_columns_on_main_and_linked_rows(self):
        doc = self._document({})
        left, center, right = "参照图纸，对准\n外形正面贴", "FPC+钢片总厚：", "检查 {{MODEL}}"
        texts = {"left": left, "center": center, "right": right}

        def segments(*alignments):
            return [{"text": texts[align], "align": align} for align in alignments]

        cases = (
            (["left", "center"], [(3, 4, "left"), (5, 7, "center")]),
            (["right", "left"], [(3, 4, "left"), (5, 7, "right")]),
            (["center", "right"], [(3, 5, "center"), (6, 7, "right")]),
            (["left", "center", "right"], [(3, 4, "left"), (5, 6, "center"), (7, 7, "right")]),
            (["left"], [(3, 7, "left")]), (["right"], [(3, 7, "right")]),
            (["center"], [(3, 7, "center")]),
        )
        doc["process_steps"] = [{"name": "贴钢片补强", "desc_segments": segments(*aligns)} for aligns, _ in cases]
        doc["process_steps"] += [
            {"name": "带型号", "model_placeholder": True, "desc_segments": segments("left", "center", "right"),
             "file_suffix": "图纸", "extra_param": "工艺参数",
             "sub_rows": [{"desc_segments": segments("left", "right"), "file_suffix": "子图", "extra_param": "子参数"}]},
            {"name": "旧版", "description": "原有说明"},
        ]
        export_excel(doc, self.path)
        with closing(load_workbook(self.path)) as book:
            sheet = book["MI"]
            start = next(c.row for (c,) in sheet.iter_rows(min_col=2, max_col=2) if c.value == "贴钢片补强")
            merged = {str(r) for r in sheet.merged_cells.ranges}

            def check_group(row, first, last, align, text, outer_right=7):
                cell = sheet.cell(row, first)
                edge = sheet.cell(row, last)
                self.assertEqual((cell.alignment.horizontal, cell.value), (align, text))
                if first < last:
                    self.assertIn(f"{cell.coordinate}:{edge.coordinate}", merged)
                self.assertEqual(getattr(cell.border.left, "style", None), "thin" if first == 3 else None)
                self.assertEqual(getattr(edge.border.right, "style", None), "thin" if last == outer_right else None)

            for row, (_, groups) in enumerate(cases, start):
                for first, last, align in groups:
                    check_group(row, first, last, align, texts[align].replace("{{MODEL}}", "TEST-A0"))
            self.assertGreater(sheet.row_dimensions[start].height, 32)
            main = start + len(cases)
            check_group(main, 3, 3, "left", left, 4)
            check_group(main, 4, 4, "right", center + "\n检查 TEST-A0", 4)
            self.assertEqual([sheet.cell(main, col).value for col in (5, 6, 7)], ["TEST-A0", "图纸", "工艺参数"])
            check_group(main + 1, 3, 4, "left", left)
            check_group(main + 1, 5, 6, "center", "子图\n子参数")
            check_group(main + 1, 7, 7, "right", "检查 TEST-A0")
            for col in range(3, 8):
                self.assertEqual(sheet.cell(main, col).border.bottom.style, "dotted")
                self.assertEqual(sheet.cell(main + 1, col).border.top.style, "dotted")
            check_group(main + 2, 3, 7, "center", "原有说明")

    def test_print_blocks_dividers_and_merged_process_fields(self):
        doc = self._document({"top_coverlay": 1})
        drill = next(step for step in doc["process_steps"] if step["anchor_key"] == "drill")
        drill.update(model_placeholder=True, file_suffix="主文件", extra_param="指定参数")
        drill["sub_rows"] = [{"description": "子行", "model_placeholder": True,
                              "file_suffix": "子文件", "extra_param": " "}]
        export_excel(doc, self.path)

        def style(cell, side):
            return getattr(getattr(cell.border, side), "style", None)

        with closing(load_workbook(self.path)) as book:
            mi = book["MI"]
            process_start = next(cell.row for (cell,) in mi.iter_rows(max_col=1)
                                 if str(cell.value).startswith("主件流程"))
            process_end = mi.max_row - 2
            bom_end = process_start - 2
            for sheet, addresses in (
                (mi, ("A1", "D3", f"N{mi.max_row}")),
                (book["变更履历表"], ("A18", "D18")),
                (book["辅料"], ("A1", "P2")),
                (book["异常反馈单"], ("A2", "C3", "A18")),
            ):
                for address in addresses:
                    self.assertTrue(all(style(sheet[address], side) is None
                                        for side in ("top", "bottom", "left", "right")), address)
            for row, height in ((7, 7), (bom_end + 1, 7), (process_end + 1, 6)):
                self.assertEqual(mi.row_dimensions[row].height, height)
                for cell in mi[row]:
                    self.assertIsNone(cell.value)
                    self.assertFalse(cell.has_style)
            for row, side in ((4, "top"), (6, "bottom"), (8, "top"), (bom_end, "bottom"),
                              (process_start, "top"), (process_end, "bottom")):
                self.assertEqual(style(mi.cell(row, 1), "left"), "medium")
                self.assertEqual(style(mi.cell(row, 15), "right"), "medium")
                self.assertEqual(style(mi.cell(row, 1), side), "medium")
                self.assertEqual(style(mi.cell(row, 15), side), "medium")
            for row in range(8, bom_end + 1):
                self.assertEqual(style(mi.cell(row, 12), "right"), "medium")
                self.assertEqual(style(mi.cell(row, 13), "left"), "medium")
            for address, side in (("A5", "right"), ("C5", "right"), ("I5", "right"),
                                  ("J5", "left"), ("O4", "left"), ("C4", "bottom")):
                self.assertEqual(style(mi[address], side), "thin")
            for cell in (mi["F9"], mi.cell(process_start + 3, 7)):
                self.assertEqual(style(cell, "right"), "thin")
                self.assertEqual(style(cell, "bottom"), "thin")
            self.assertEqual(style(mi["D9"], "bottom"), "thin")

            drill_row = next(cell.row for (cell,) in mi.iter_rows(min_col=2, max_col=2)
                             if cell.value == "钻孔")
            for col, side in ((4, "right"), (5, "left"), (5, "right"), (6, "left"),
                              (6, "right"), (7, "left")):
                self.assertEqual(style(mi.cell(drill_row, col), side), "thin")
            self.assertEqual(style(mi.cell(drill_row, 7), "right"), "thin")
            sub = drill_row + 1
            self.assertIn(f"F{sub}:G{sub}", mi.merged_cells)
            self.assertEqual(mi.cell(sub, 6).value, "子文件")
            self.assertEqual(mi.cell(drill_row, 7).value, "指定参数")
            for col in range(3, 16):
                self.assertEqual(style(mi.cell(drill_row, col), "bottom"), "dotted")
                self.assertEqual(style(mi.cell(sub, col), "top"), "dotted")
                self.assertEqual(mi.cell(sub, col).border.top.color.rgb, "FF666666")
                self.assertEqual(style(mi.cell(sub, col), "bottom"), "thin")
                self.assertEqual(style(mi.cell(sub + 1, col), "top"), "thin")

            aux = book["辅料"]
            self.assertEqual(style(aux["P3"], "top"), "medium")
            self.assertEqual(style(aux["A13"], "left"), "medium")
            self.assertEqual(style(aux["P13"], "bottom"), "medium")
            for address in ("D11", "E11", "G11", "H11"):
                for side in ("left", "right"):
                    self.assertEqual(style(aux[address], side), "thin")
            self.assertEqual(style(aux["F11"], "right"), "thin")

    def test_blank_sub_rows_are_removed_and_text_sub_rows_remain(self):
        doc = self._document({})
        drill = next(step for step in doc["process_steps"] if step["anchor_key"] == "drill")
        drill["sub_rows"] = [{}, {"description": "  ", "remark": "\t", "model_placeholder": True}]
        ink = next(step for step in doc["process_steps"] if step["anchor_key"] == "silkscreen_ink_top")
        ink["sub_rows"].insert(0, {"file_suffix": "  "})
        export_excel(doc, self.path)

        with closing(load_workbook(self.path)) as book:
            mi = book["MI"]
            drill_row = next(cell.row for (cell,) in mi.iter_rows(min_col=2, max_col=2)
                             if cell.value == "钻孔")
            self.assertEqual(mi.cell(drill_row + 1, 1).value, drill["seq_no"] + 1)
            ink_row = next(cell.row for (cell,) in mi.iter_rows(min_col=3, max_col=3)
                           if cell.value == ink["description"])
            self.assertEqual(mi.cell(ink_row + 1, 3).value, ink["sub_rows"][1]["description"])
            self.assertIn(f"A{ink_row}:A{ink_row + 1}", mi.merged_cells)

    def test_coverlay_inherits_only_blank_fields_from_soft_board(self):
        doc = self._document({"top_coverlay": 1, "bottom_coverlay": 1})
        soft, top, bottom = doc["bom_items"]
        soft.update(panel_size="250*300mm", unit_usage="216PCS/PNL")
        top.update(panel_size="", unit_usage=" ")
        bottom.update(panel_size="220*280mm", unit_usage="")
        export_excel(doc, self.path)

        self.assertEqual((top["panel_size"], top["unit_usage"]), ("", " "))
        with closing(load_workbook(self.path)) as book:
            mi, aux = book["MI"], book["辅料"]
            self.assertEqual((mi["H11"].value, mi["J11"].value), ("250*300mm", "216PCS/PNL"))
            self.assertEqual((mi["H12"].value, mi["J12"].value), ("220*280mm", "216PCS/PNL"))
            self.assertEqual(aux["D4"].value, "216PCS/PNL")
            self.assertEqual((aux["D10"].value, aux["G10"].value), ("开料尺寸：250*300mm", "216PCS/PNL"))
            self.assertEqual((aux["D22"].value, aux["G22"].value), ("开料尺寸：220*280mm", "216PCS/PNL"))

    def test_three_standard_lot_cards_per_page(self):
        doc = self._document({"emi_film": 5})
        export_excel(doc, self.path)
        with closing(load_workbook(self.path)) as book:
            aux = book["辅料"]
            ends = [cell.row for (cell,) in aux.iter_rows(max_col=1)
                    if str(cell.value).startswith("其它特别注意事项")]
            self.assertEqual(len(ends), 5)
            self.assertEqual([br.id for br in aux.row_breaks.brk], [ends[2]])
            self.assertEqual(aux.print_area,
                             f"'辅料'!$A$1:$P${ends[2]},'辅料'!$A${ends[2] + 2}:$P${ends[-1]}")

    def test_tall_lot_cards_break_before_three_cards(self):
        doc = self._document({"emi_film": 3})
        for card in doc["aux_cards"][:2]:
            card["special_note"] = "复核" * 625
        for copies, cards_on_first_page in ((1, 2), (9, 1)):
            with self.subTest(copies=copies):
                for card in doc["aux_cards"][:2]:
                    card["third_steps"] = [card["third_steps"][0]] * copies
                export_excel(doc, self.path)
                with closing(load_workbook(self.path)) as book:
                    aux = book["辅料"]
                    ends = [cell.row for (cell,) in aux.iter_rows(max_col=1)
                            if str(cell.value).startswith("其它特别注意事项")]
                    breaks = [br.id for br in aux.row_breaks.brk]
                    self.assertEqual(breaks[0], ends[cards_on_first_page - 1])
                    self.assertTrue(set(breaks).issubset(ends))
                    self.assertGreater(aux.row_dimensions[ends[0]].height, 300)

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
