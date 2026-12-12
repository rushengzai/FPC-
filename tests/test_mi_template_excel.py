from __future__ import annotations

import json
import os
import subprocess
import unittest
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText
from openpyxl.styles import Alignment, Border, Color, Font, PatternFill, Side

from core.mi import (
    MiError, build_default_template_workbook, build_sample_document, default_generic_template_schema,
    export_generic_excel, inspect_excel_template, template_excel,
)


def _workbook_bytes(book):
    with BytesIO() as stream:
        book.save(stream)
        return stream.getvalue()


def _write_macro_template(path):
    standard_type = b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
    macro_type = b"application/vnd.ms-excel.sheet.macroEnabled.main+xml"
    with ZipFile(BytesIO(build_default_template_workbook())) as source, ZipFile(path, "w") as target:
        for item in source.infolist():
            data = source.read(item)
            if item.filename == "[Content_Types].xml":
                data = data.replace(standard_type, macro_type).replace(
                    b"</Types>", b'<Override PartName="/xl/vbaProject.bin" '
                    b'ContentType="application/vnd.ms-office.vbaProject"/></Types>',
                )
            elif item.filename == "xl/_rels/workbook.xml.rels":
                data = data.replace(b"</Relationships>", b'<Relationship Id="rIdMacro" '
                                    b'Type="http://schemas.microsoft.com/office/2006/relationships/vbaProject" '
                                    b'Target="vbaProject.bin"/></Relationships>')
            target.writestr(item, data)
        target.writestr("xl/vbaProject.bin", b"macro fixture")


def _assert_standard_workbook(test, raw):
    with ZipFile(BytesIO(raw)) as archive:
        test.assertNotIn("xl/vbaProject.bin", archive.namelist())
        manifest = archive.read("[Content_Types].xml")
        test.assertNotIn(b"macroEnabled", manifest)
        test.assertIn(b"spreadsheetml.sheet.main+xml", manifest)


class TestExcelTemplate(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def test_inspects_sparse_grid_merges_widths_heights_fonts_and_formulas(self):
        with closing(Workbook()) as book:
            sheet = book.active
            sheet.title = "MI"
            sheet.merge_cells("A1:D2")
            sheet["A1"] = "生产模板"
            sheet["B3"] = "产品型号："
            sheet["B3"].font = Font(bold=True)
            sheet["B3"].fill = PatternFill("solid", fgColor="F2F2F2")
            sheet["B3"].alignment = Alignment(horizontal="center")
            sheet["C3"].fill = PatternFill("solid", fgColor=Color(theme=4))
            sheet["C4"].fill = PatternFill("solid", fgColor="FF0000")
            sheet["D4"] = "=1+1"
            sheet.column_dimensions.group("B", "C")
            sheet.column_dimensions["B"].width = 13.4
            sheet.column_dimensions["D"].width = 50
            sheet.row_dimensions[3].height = 22
            sheet.row_dimensions[4].height = 90
            sheet["AZ20000"].font = Font(bold=True)
            path = self.root / "某厂MI模板.XLSX"
            book.save(path)

        preview = inspect_excel_template(path)
        self.assertEqual(preview["file_name"], path.name)
        self.assertIn("公式", preview["warnings"][0])
        self.assertEqual(len(preview["sheets"]), 1)
        grid = preview["sheets"][0]
        self.assertEqual((grid["name"], grid["rows"], grid["cols"]), ("MI", 20, 10))
        self.assertEqual(grid["merges"], [{"r1": 1, "c1": 1, "r2": 2, "c2": 4}])
        self.assertEqual(grid["col_widths"][:4], [84, 110, 110, 220])
        self.assertEqual(grid["row_heights"][:4], [28, 28, 30, 72])
        cells = {item["coord"]: item for item in grid["cells"]}
        self.assertEqual(set(cells), {"A1", "B3", "C3", "C4", "D4"})
        self.assertEqual(cells["B3"], {"r": 3, "c": 2, "coord": "B3", "text": "产品型号：",
                                       "bg": "#F2F2F2", "bold": True, "align": "center"})
        self.assertEqual(cells["C3"]["bg"], "")
        self.assertEqual(cells["C4"]["bg"], "#FF0000")
        self.assertEqual(cells["D4"]["text"], "=1+1")

    def test_merges_contribute_to_bounds_and_large_grids_are_cropped(self):
        with closing(Workbook()) as book:
            book.active.title = "截断"
            book.active.merge_cells("AM119:AP122")
            book.active["AM119"] = "边缘"
            book.active["A121"] = "超出可见范围"
            other = book.create_sheet("空合并")
            other.merge_cells("H21:K24")
            for index in range(11):
                book.create_sheet(f"附页{index}")
            raw = _workbook_bytes(book)

        preview = inspect_excel_template(raw, file_name="预览.xlsx")
        self.assertEqual(preview["file_name"], "预览.xlsx")
        self.assertEqual(len(preview["sheets"]), 12)
        first, second = preview["sheets"][:2]
        self.assertEqual((first["rows"], first["cols"]), (120, 40))
        self.assertEqual(first["merges"], [{"r1": 119, "c1": 39, "r2": 120, "c2": 40}])
        self.assertEqual([cell["coord"] for cell in first["cells"]], ["AM119"])
        self.assertEqual((second["rows"], second["cols"]), (28, 13))

    def test_reports_macros_and_non_picture_drawing_parts(self):
        with closing(Workbook()) as book:
            raw = _workbook_bytes(book)
        with BytesIO(raw) as stream:
            with ZipFile(stream, "a") as archive:
                archive.writestr("xl/vbaProject.bin", b"macro example")
                archive.writestr("xl/drawings/drawing1.xml", '<xdr:wsDr xmlns:xdr="urn:xdr"><xdr:pic/></xdr:wsDr>')
            picture = inspect_excel_template(stream.getvalue())
            with ZipFile(stream, "a") as archive:
                archive.writestr("xl/drawings/drawing2.xml", '<xdr:wsDr xmlns:xdr="urn:xdr"><xdr:sp/></xdr:wsDr>')
            preview = inspect_excel_template(stream.getvalue())
        self.assertEqual(len(picture["warnings"]), 1)
        self.assertIn("VBA", picture["warnings"][0])
        self.assertEqual(len(preview["warnings"]), 2)
        self.assertIn("非图片形状", preview["warnings"][1])

    def test_rejects_bad_path_size_and_workbook(self):
        for suffix in (".txt", ".csv"):
            with self.subTest(suffix=suffix), self.assertRaisesRegex(MiError, "仅支持 .xlsx、.xlsm 或 .xls"):
                inspect_excel_template(self.root / ("not-an-excel-template" + suffix))
        with self.assertRaisesRegex(MiError, "无法读取"):
            inspect_excel_template(self.root / "missing.xlsx")
        damaged = self.root / "damaged.xlsx"
        damaged.write_bytes(b"PK\x03\x04")
        with self.assertRaisesRegex(MiError, "损坏"):
            inspect_excel_template(damaged)
        with self.assertRaisesRegex(MiError, "10 MB"):
            inspect_excel_template(b"x" * (10 * 1024 * 1024 + 1))
        with mock.patch.object(template_excel, "_MAX_TEMPLATE_BYTES", 3):
            with self.assertRaisesRegex(MiError, "10 MB"):
                inspect_excel_template(damaged)

    def test_macro_template_preview_and_upload_store_standard_xlsx(self):
        path = self.root / "企业.XLSM"
        _write_macro_template(path)
        preview = inspect_excel_template(path)
        self.assertEqual(preview["file_name"], path.name)
        self.assertTrue(any("VBA" in warning and "不会保留" in warning for warning in preview["warnings"]))
        raw, schema, uploaded = template_excel.prepare_excel_template_upload(path, default_generic_template_schema())
        self.assertEqual(uploaded, preview)
        self.assertEqual(schema["source_file_name"], path.name)
        _assert_standard_workbook(self, raw)
        doc = build_sample_document(schema)
        out = self.root / "无宏.xlsx"
        export_generic_excel(doc, schema, raw, out)
        _assert_standard_workbook(self, out.read_bytes())
        with closing(load_workbook(out)) as book:
            self.assertEqual(book["MI"]["C3"].value, doc["header"]["model_no"])

    def test_legacy_upload_checks_size_and_reuses_converted_workbook(self):
        path = self.root / "企业.XLS"
        path.write_bytes(b"legacy fixture")
        workbook = build_default_template_workbook()
        with mock.patch.object(template_excel, "_convert_xls_to_xlsx", return_value=workbook) as convert:
            data, schema, preview = template_excel.prepare_excel_template_upload(path, default_generic_template_schema())
            convert.assert_called_once_with(path)
            self.assertEqual(data, workbook)
            self.assertEqual(schema["source_file_name"], path.name)
            self.assertTrue(preview["warnings"][0].startswith(template_excel._XLS_CONVERTED_WARNING))
            dest = self.root / "xlsx-export.xlsx"
            export_generic_excel(build_sample_document(schema), schema, data, dest)
            _assert_standard_workbook(self, dest.read_bytes())
            convert.assert_called_once_with(path)

            convert.reset_mock()
            with mock.patch.object(template_excel, "_MAX_TEMPLATE_BYTES", path.stat().st_size - 1):
                with self.assertRaisesRegex(MiError, "10 MB"):
                    inspect_excel_template(path)
            convert.assert_not_called()

            with mock.patch.object(template_excel, "_MAX_TEMPLATE_BYTES", len(workbook) - 1):
                with self.assertRaisesRegex(MiError, "10 MB"):
                    inspect_excel_template(path)
            convert.assert_called_once_with(path)

    @unittest.skipUnless(os.name == "nt", "Windows Office 转换")
    def test_legacy_conversion_fallback_and_timeout_remove_private_directories(self):
        source = self.root / "source.xls"
        excel, wps = ("Excel.exe", "/x", "/s"), ("et.exe",)
        scratch_paths = []

        def convert(office, path, directory, _):
            self.assertEqual(path, source.resolve())
            scratch_paths.append(directory)
            (directory / "office-profile").mkdir()
            if office == excel:
                raise OSError("Excel is unavailable")
            raise subprocess.TimeoutExpired("Office automation", 30)

        with mock.patch.object(template_excel, "_office_paths", return_value=(excel, wps)), \
                mock.patch.object(template_excel, "_run_xls_conversion", side_effect=convert):
            with self.assertRaisesRegex(MiError, "转换 .xls 模板超时"):
                template_excel._convert_xls_to_xlsx(source)
        self.assertEqual(len(scratch_paths), 2)
        self.assertTrue(all(not folder.exists() for folder in scratch_paths))
        with mock.patch.object(template_excel, "_office_paths", return_value=()):
            with self.assertRaisesRegex(MiError, "未检测到可用的 Excel 或 WPS"):
                template_excel._convert_xls_to_xlsx(source)

    def test_generic_export_preserves_rich_text_runs(self):
        with closing(Workbook()) as book:
            book.active.title = "MI"
            book.active["H24"] = "RICH-TEMPLATE-NOTE"
            raw = _workbook_bytes(book)
        with BytesIO() as fixture:
            with ZipFile(BytesIO(raw)) as source, ZipFile(fixture, "w") as target:
                for member in source.infolist():
                    value = source.read(member)
                    if member.filename == "xl/worksheets/sheet1.xml":
                        value = value.replace(b"<t>RICH-TEMPLATE-NOTE</t>",
                                              b'<r><rPr><b val="1"/></rPr><t>First</t></r>'
                                              b'<r><t xml:space="preserve"> second </t></r>')
                    target.writestr(member, value)
            rich_workbook = fixture.getvalue()
        schema = default_generic_template_schema()
        output = self.root / "styled.xlsx"
        export_generic_excel(build_sample_document(schema), schema, rich_workbook, output)
        with closing(load_workbook(output, rich_text=True)) as book:
            rich = book["MI"]["H24"].value
            self.assertIsInstance(rich, CellRichText)
            self.assertEqual(str(rich), "First second ")
            self.assertTrue(rich[0].font.b)

    def test_default_template_and_export_match_the_schema(self):
        schema = default_generic_template_schema()
        with closing(load_workbook(BytesIO(build_default_template_workbook()))) as book:
            sheet = book["MI"]
            self.assertEqual(sheet["A1"].value, schema["name"])
            self.assertEqual(sheet["B3"].value, "产品型号")
            self.assertEqual(sheet["B7"].value, "物料名称")
            self.assertEqual(sheet["B14"].value, "工序名称")
            self.assertEqual(sheet["B7"].fill.fgColor.rgb[-6:], "F2F2F2")
            self.assertIsNone(sheet["C3"].value)
            self.assertEqual(sheet["B8"].border.bottom.style, "thin")

        doc = build_sample_document(schema)
        dest = self.root / "sample.xlsx"
        self.assertEqual(export_generic_excel(doc, schema, None, dest), str(dest))
        with closing(load_workbook(dest)) as book:
            sheet = book["MI"]
            self.assertEqual(sheet["C3"].value, doc["header"]["model_no"])
            self.assertEqual(sheet["F3"].value, doc["header"]["customer_code"])
            self.assertEqual(sheet["C4"].value, doc["header"]["board_type"])
            self.assertEqual([sheet[f"B{r}"].value for r in (8, 9)], [item["material_name"] for item in doc["bom_items"]])
            self.assertEqual([sheet[f"B{r}"].value for r in (15, 16, 17)], [step["name"] for step in doc["process_steps"]])
            self.assertIsNone(sheet["B10"].value)
            self.assertTrue(sheet["C15"].alignment.wrap_text)

        schema["name"] = "=标题"
        schema["header_fields"][0]["label"] = "=产品型号"
        with closing(load_workbook(BytesIO(build_default_template_workbook(schema)))) as book:
            self.assertEqual((book["MI"]["A1"].value, book["MI"]["A1"].data_type), ("=标题", "s"))
            self.assertEqual((book["MI"]["B3"].value, book["MI"]["B3"].data_type), ("=产品型号", "s"))

    def test_same_sheet_expands_both_tables_and_shifts_footer_and_print_area(self):
        schema = default_generic_template_schema()
        model = schema["header_fields"][0]
        schema["header_fields"] = [
            {**model, "cell": "B2"}, {**model, "key": "reviewer", "role": "custom", "cell": "D14"},
        ]
        bom, flow = schema["bom_table"], schema["flow_table"]
        bom.update(start_row=5, template_rows=2)
        bom["columns"][1]["col"] = 3
        bom["columns"][2]["col"] = 4
        bom["columns"][3].update(col=5, role="material_type")
        flow.update(start_row=10, template_rows=2)
        flow["columns"][2]["col"] = 4
        flow["columns"][3]["col"] = 5

        with closing(Workbook()) as book:
            sheet = book.active
            sheet.title = "MI"
            sheet.merge_cells("A2:B2")
            sheet.merge_cells("C14:E14")
            sheet.merge_cells("F6:F7")
            sheet["G14"] = "=SUM(A5:A6)"
            sheet.row_dimensions[14].height = 44
            sheet.print_area = "A1:H16"
            fill = PatternFill("solid", fgColor="CCEEDD")
            line = Side(style="thin", color="112233")
            for row, col in ((5, 2), (6, 2), (10, 3), (11, 3)):
                cell = sheet.cell(row, col)
                cell.fill = fill
                cell.border = Border(top=line, bottom=line, left=line, right=line)
                cell.font = Font(name="Arial", bold=True)
                cell.alignment = Alignment(vertical="center")
                cell.number_format = "@"
                sheet.merge_cells(start_row=row, start_column=col, end_row=row, end_column=col + 1)
                sheet.row_dimensions[row].height = 33
            raw = _workbook_bytes(book)

        doc = {
            "header": {"model_no": "G1", "shared_models": [{"model_no": "G2"}], "reviewer": "签核人"},
            "bom_items": [
                {"material_name": f"物料{i}" if i != 4 else "", "spec_type": f"规格{i}",
                 "display_name": "物料类型", "custom_fields": {"material_name": "扩展物料"}}
                for i in range(1, 5)
            ],
            "process_steps": [
                {"name": f"工序{i}", "custom_fields": {"work_desc": f"作业{i}\n继续\n复核"}, "remark": "说明"}
                for i in range(1, 6)
            ],
        }
        out = self.root / "expanded.xlsx"
        export_generic_excel(doc, schema, raw, out)
        with closing(load_workbook(out)) as book:
            sheet = book["MI"]
            self.assertEqual(sheet["A2"].value, "G1 / G2")
            self.assertEqual([sheet[f"A{r}"].value for r in range(5, 9)], ["1", "2", "3", "4"])
            self.assertEqual([sheet[f"B{r}"].value for r in range(5, 9)], ["物料1", "物料2", "物料3", "扩展物料"])
            self.assertEqual([sheet[f"D{r}"].value for r in range(5, 9)], [f"规格{i}" for i in range(1, 5)])
            self.assertEqual(sheet["E8"].value, "物料类型")
            self.assertEqual([sheet[f"A{r}"].value for r in range(12, 17)], ["1", "2", "3", "4", "5"])
            self.assertEqual([sheet[f"B{r}"].value for r in range(12, 17)], [f"工序{i}" for i in range(1, 6)])
            self.assertEqual([sheet[f"C{r}"].value for r in range(12, 17)],
                             [f"作业{i}\n继续\n复核" for i in range(1, 6)])
            self.assertEqual(sheet["E16"].value, "说明")
            merges = {str(region) for region in sheet.merged_cells.ranges}
            self.assertEqual(merges, {"A2:B2", "C19:E19", "F6:F9"} |
                             {f"B{r}:C{r}" for r in range(5, 9)} | {f"C{r}:D{r}" for r in range(12, 17)})
            self.assertEqual(sheet["C19"].value, "签核人")
            self.assertEqual(sheet["G19"].value, "=SUM(A5:A6)")
            self.assertEqual(sheet.row_dimensions[19].height, 44)
            self.assertEqual(sheet.print_area, "'MI'!$A$1:$H$21")
            for coord, source in (("B7", "B5"), ("B8", "B5"), ("C14", "C12"), ("C16", "C12")):
                self.assertEqual(sheet[coord]._style, sheet[source]._style)
            for row in (7, 8):
                self.assertEqual(sheet.row_dimensions[row].height, 33)
            for row in range(12, 17):
                self.assertEqual(sheet.row_dimensions[row].height, 56)
                self.assertTrue(sheet[f"C{row}"].alignment.wrap_text)

    def test_multisheet_targets_default_first_sheet_and_missing_sheet_error(self):
        schema = default_generic_template_schema()
        schema["header_fields"][0]["sheet"] = ""
        schema["flow_table"]["sheet"] = "流程"
        raw = build_default_template_workbook(schema)
        doc = build_sample_document(schema)
        out = self.root / "multi.xlsx"
        export_generic_excel(doc, schema, raw, out)
        with closing(load_workbook(out)) as book:
            self.assertEqual(book.sheetnames, ["MI", "流程"])
            self.assertEqual(book["MI"]["C3"].value, doc["header"]["model_no"])
            self.assertEqual(book["MI"]["B8"].value, doc["bom_items"][0]["material_name"])
            self.assertEqual(book["流程"]["B15"].value, doc["process_steps"][0]["name"])
        valid_output = out.read_bytes()
        schema["flow_table"]["sheet"] = "没有这个工作表"
        with self.assertRaisesRegex(MiError, "找不到工作表「没有这个工作表」"):
            export_generic_excel(doc, schema, raw, out)
        self.assertEqual(out.read_bytes(), valid_output)

    def test_clears_unused_bound_placeholders_and_treats_document_values_as_text(self):
        schema = default_generic_template_schema()
        with closing(Workbook()) as book:
            sheet = book.active
            sheet.title = "MI"
            sheet["B8"] = "占位物料"
            sheet["B8"].fill = PatternFill("solid", fgColor="FFFF00")
            sheet["C8"] = "=1+1"
            sheet["E8"] = "模板固有内容"
            sheet["B15"] = "占位流程"
            raw = _workbook_bytes(book)
        dest = self.root / "empty.xlsx"
        export_generic_excel({"header": {"model_no": "=2+3"}}, schema, raw, dest)
        with closing(load_workbook(dest)) as book:
            sheet = book["MI"]
            self.assertEqual((sheet["C3"].value, sheet["C3"].data_type), ("=2+3", "s"))
            self.assertIsNone(sheet["B8"].value)
            self.assertEqual(sheet["B8"].fill.fgColor.rgb[-6:], "FFFF00")
            self.assertEqual((sheet["C8"].value, sheet["C8"].data_type), ("=1+1", "f"))
            self.assertEqual(sheet["E8"].value, "模板固有内容")
            self.assertIsNone(sheet["B15"].value)

    def test_export_reports_control_characters_and_locked_destination_without_overwrite(self):
        schema = default_generic_template_schema()
        doc = build_sample_document(schema)
        path = self.root / "existing.xlsx"
        path.write_bytes(b"old data")
        with self.assertRaisesRegex(MiError, "控制字符"):
            export_generic_excel({"header": {"model_no": "坏\x01字符"}}, schema, None, path)
        self.assertEqual(path.read_bytes(), b"old data")
        with mock.patch.object(template_excel.os, "replace", side_effect=PermissionError("busy")):
            with self.assertRaisesRegex(MiError, "占用"):
                export_generic_excel(doc, schema, None, path)
        self.assertEqual(list(self.root.iterdir()), [path])
        self.assertEqual(path.read_bytes(), b"old data")
        with self.assertRaisesRegex(MiError, r"\.xlsx"):
            export_generic_excel(doc, schema, None, self.root / "not-xlsx.txt")


class TestMiExcelTemplateBridge(unittest.TestCase):
    def setUp(self):
        try:
            from PySide2.QtWidgets import QFileDialog
            from ui.qml_bridge.mi_bridge import MiBridge
        except ImportError as exc:
            self.skipTest(f"Qt 桥接不可用：{exc}")
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.bridge = MiBridge(db_path=self.root / "generic.db", edition="generic")
        self.addCleanup(self.bridge.shutdown)
        self.dialog = QFileDialog

    def _call(self, name, *args):
        return json.loads(getattr(self.bridge, name)(*args))

    def _ok(self, name, *args):
        result = self._call(name, *args)
        self.assertTrue(result["ok"], result["error"])
        return result["data"]

    def test_upload_macro_template_stores_and_exports_without_macros(self):
        path = self.root / "宏模板.xlsm"
        _write_macro_template(path)
        self._ok("loginAdmin", "admin", "admin1234")
        result = self._ok("uploadExcelTemplateFromPath", str(path))
        self.assertEqual(result["template"]["file_name"], path.name)
        self.assertTrue(any("VBA" in warning for warning in result["preview"]["warnings"]))
        file_name, data = self.bridge._database().get_excel_template_workbook()
        self.assertEqual(file_name, path.name)
        _assert_standard_workbook(self, data)
        self.assertEqual(self._ok("inspectActiveExcelTemplate")["preview"]["warnings"], [])
        destination = self.root / "无宏导出.xlsx"
        self._ok("exportExcelToPath", '{"header":{"model_no":"MACRO-FREE"}}', str(destination))
        _assert_standard_workbook(self, destination.read_bytes())
        with closing(load_workbook(destination)) as book:
            self.assertEqual(book["MI"]["C3"].value, "MACRO-FREE")

    def test_legacy_template_imports_converted_workbook_and_preserves_it_on_failure(self):
        path = self.root / "旧式模板.xls"
        path.write_bytes(b"legacy fixture")
        self._ok("loginAdmin", "admin", "admin1234")
        raw = build_default_template_workbook()
        with mock.patch.object(self.dialog, "getOpenFileName", return_value=(str(path), "")) as dialog, \
                mock.patch.object(template_excel, "_convert_xls_to_xlsx", return_value=raw) as convert:
            uploaded = self._ok("chooseAndUploadExcelTemplate")
        self.assertEqual(dialog.call_args.args[3], "Excel 模板 (*.xlsx *.xlsm *.xls)")
        convert.assert_called_once_with(path)
        self.assertTrue(uploaded["preview"]["warnings"][0].startswith(template_excel._XLS_CONVERTED_WARNING))
        self.assertEqual(self.bridge._database().get_excel_template_workbook(), (path.name, raw))
        before = self._ok("inspectActiveExcelTemplate")
        with mock.patch.object(template_excel, "_convert_xls_to_xlsx",
                               side_effect=MiError(template_excel._XLS_OFFICE_UNAVAILABLE)):
            result = self._call("uploadExcelTemplateFromPath", str(path))
        self.assertFalse(result["ok"])
        self.assertIn("未检测到可用的 Excel 或 WPS", result["error"])
        self.assertEqual(self._ok("inspectActiveExcelTemplate"), before)

    def test_upload_preview_sample_export_and_normal_generic_export(self):
        template = self.root / "上传模板.xlsx"
        with closing(Workbook()) as book:
            book.active.title = "企业工单"
            book.active["A2"] = "企业标识"
            book.save(template)
        sample = self.root / "试导出.xlsx"
        for name, args in (("uploadExcelTemplateFromPath", (str(template),)),
                           ("exportTemplateSampleToPath", (str(sample),)),
                           ("chooseAndUploadExcelTemplate", ()), ("chooseAndExportTemplateSample", ())):
            with self.subTest(slot=name):
                reply = self._call(name, *args)
                self.assertFalse(reply["ok"])
                self.assertIn("仅管理端", reply["error"])

        before = self._ok("inspectActiveExcelTemplate")
        self.assertFalse(before["template"]["has_workbook"])
        self.assertEqual(before["preview"]["sheets"][0]["name"], "MI")
        self._ok("loginAdmin", "admin", "admin1234")
        changes = []
        self.bridge.libraryChanged.connect(lambda: changes.append(True))
        uploaded = self._ok("uploadExcelTemplateFromPath", str(template))
        self.assertEqual(uploaded, self._ok("inspectActiveExcelTemplate"))
        self.assertEqual(changes, [True])
        info = uploaded["template"]
        self.assertTrue(info["has_workbook"])
        self.assertEqual(info["file_name"], template.name)
        self.assertEqual(info["schema"]["source_file_name"], template.name)
        schema = info["schema"]
        for target in [*schema["header_fields"], schema["bom_table"], schema["flow_table"]]:
            self.assertEqual(target["sheet"], "企业工单")
        self.assertEqual(self._ok("exportTemplateSampleToPath", str(sample)), {"file_path": str(sample)})

        dest = self.root / "正常导出.xlsx"
        doc_json = json.dumps({"header": {"model_no": "DEMO"}, "bom_items": [{"material_name": "测试材料"}]})
        self._ok("logoutAdmin")
        self.assertEqual(self._ok("exportExcelToPath", doc_json, str(dest)), {"file_path": str(dest)})
        with closing(load_workbook(sample)) as book:
            self.assertEqual(book["企业工单"]["C3"].value, "MI-示例001")
        with closing(load_workbook(dest)) as book:
            self.assertEqual(book.sheetnames, ["企业工单"])
            self.assertEqual(book["企业工单"]["A2"].value, "企业标识")
            self.assertEqual(book["企业工单"]["C3"].value, "DEMO")
            self.assertEqual(book["企业工单"]["B8"].value, "测试材料")

    def test_dialogs_cancel_or_export_and_upload_keeps_valid_sheets_beyond_preview(self):
        self._ok("loginAdmin", "admin", "admin1234")
        with mock.patch.object(self.dialog, "getOpenFileName", return_value=("", "")):
            self.assertEqual(self._call("chooseAndUploadExcelTemplate")["data"], {"cancelled": True})
        with mock.patch.object(self.dialog, "getSaveFileName", return_value=("", "")):
            self.assertEqual(self._call("chooseAndExportTemplateSample")["data"], {"cancelled": True})

        path = self.root / "many.xlsx"
        with closing(Workbook()) as book:
            book.active.title = "表头"
            for i in range(11):
                book.create_sheet(f"附页{i}")
            book.create_sheet("MI")
            book.save(path)
        with mock.patch.object(self.dialog, "getOpenFileName", return_value=(str(path), "")):
            result = self._ok("chooseAndUploadExcelTemplate")
        self.assertEqual(len(result["preview"]["sheets"]), 12)
        self.assertEqual(result["template"]["schema"]["flow_table"]["sheet"], "MI")

        dest = self.root / "对话框导出"
        with mock.patch.object(self.dialog, "getSaveFileName", return_value=(str(dest), "")):
            result = self._ok("chooseAndExportExcel", '{"header":{"model_no":"DIALOG"}}')
        self.assertEqual(result["file_path"], str(dest.with_suffix(".xlsx")))
        with closing(load_workbook(result["file_path"])) as book:
            self.assertEqual(book["MI"]["C3"].value, "DIALOG")
