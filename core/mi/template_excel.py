"""通用 MI 的 Excel 模板预览和填充。"""

from __future__ import annotations

import os
import re
from contextlib import closing
from copy import copy
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree.ElementTree import iterparse
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils.cell import column_index_from_string, coordinate_to_tuple, get_column_letter
from openpyxl.utils.exceptions import IllegalCharacterError
from openpyxl.worksheet.print_settings import PrintArea
from openpyxl.xml.constants import MAX_COLUMN, MAX_ROW

from app_common import MI_EDITION_GENERIC

from .models import MiError, format_models_inline, normalize_document, normalize_template_schema
from .seed_data import default_generic_template_schema


_MAX_TEMPLATE_BYTES = 10 * 1024 * 1024
_SUPPORTED_TEMPLATE_SUFFIXES = (".xlsx", ".xlsm")
_MAX_PREVIEW_SHEETS = 12
_MAX_PREVIEW_ROWS = 120
_MAX_PREVIEW_COLS = 40
_DRAWING_XML = re.compile(r"xl/drawings/drawing[^/]*\.xml", re.IGNORECASE)
_SHAPE_NAMES = {"sp", "cxnSp", "grpSp", "graphicFrame", "contentPart"}
_TABLE_NAMES = (("bom_table", "bom_items"), ("flow_table", "process_steps"))
_GRID_LINE = Side(style="thin", color="D1D5DB")
_GRID_BORDER = Border(left=_GRID_LINE, right=_GRID_LINE, top=_GRID_LINE, bottom=_GRID_LINE)
_LABEL_FILL = PatternFill(fill_type="solid", fgColor="F2F2F2")


def _read_source(source):
    if isinstance(source, bytes):
        data, name = source, ""
    elif isinstance(source, (str, Path)):
        path = Path(source)
        suffix = path.suffix.lower()
        if suffix == ".xls":
            raise MiError("请先使用 Excel 或 WPS 将 .xls 模板另存为 .xlsx 后再上传")
        if suffix not in _SUPPORTED_TEMPLATE_SUFFIXES:
            raise MiError("Excel 模板仅支持 .xlsx 或 .xlsm 文件")
        try:
            with path.open("rb") as file:
                data = file.read(_MAX_TEMPLATE_BYTES + 1)
        except OSError as exc:
            raise MiError(f"无法读取 Excel 模板：{exc}") from exc
        name = path.name
    else:
        raise MiError("Excel 模板必须为 Excel 文件路径或二进制内容")
    if len(data) > _MAX_TEMPLATE_BYTES:
        raise MiError("Excel 模板大小不能超过 10 MB")
    return data, name


def _open_workbook(data):
    try:
        book = load_workbook(BytesIO(data), data_only=False, keep_vba=False, rich_text=True)
    except Exception as exc:
        # openpyxl 可能因 ZIP、XML 或工作簿结构损坏而抛出不同类型的异常。
        raise MiError("无法读取 Excel 模板，文件损坏或工作簿格式无效") from exc
    if not book.worksheets:
        book.close()
        raise MiError("Excel 模板至少要包含一个工作表")
    return book


def _effective_bounds(ws):
    max_row = max_col = 0
    # 使用稀疏单元格，避免因空格式行列把工作表展开成完整矩形。
    for (row, col), cell in ws._cells.items():
        if cell.value is not None and cell.value != "":
            max_row = max(max_row, row)
            max_col = max(max_col, col)
    for region in ws.merged_cells.ranges:
        max_row = max(max_row, region.max_row)
        max_col = max(max_col, region.max_col)
    return max_row, max_col


def _column_widths(ws, cols):
    widths = [84] * cols
    for dim in ws.column_dimensions.values():
        first = dim.min or column_index_from_string(dim.index)
        last = min(dim.max or first, cols)
        width = round(max(48, min(220, dim.width * 8.2))) if dim.width is not None else 84
        for col in range(first, last + 1):
            widths[col - 1] = width
    return widths


def _row_heights(ws, rows):
    heights = [28] * rows
    for row, dim in ws.row_dimensions.items():
        if 1 <= row <= rows and dim.height is not None:
            heights[row - 1] = round(max(22, min(72, dim.height * 1.35)))
    return heights


def _cell_preview(cell):
    value = cell.value
    if cell.data_type == "f" and not isinstance(value, str):
        value = getattr(value, "text", "")
    text = "" if value is None else str(value)
    solid = cell.fill.patternType == "solid"
    if not text and not solid:
        return None
    color = cell.fill.fgColor
    return {
        "r": cell.row, "c": cell.column, "coord": cell.coordinate, "text": text,
        "bg": f"#{color.rgb[-6:].upper()}" if solid and color.type == "rgb" else "",
        "bold": bool(cell.font.bold), "align": cell.alignment.horizontal or "",
    }


def _sheet_preview(ws):
    effective_row, effective_col = _effective_bounds(ws)
    rows = min(_MAX_PREVIEW_ROWS, max(20, effective_row + 4))
    cols = min(_MAX_PREVIEW_COLS, max(10, effective_col + 2))
    merges = []
    for region in sorted(ws.merged_cells.ranges, key=lambda item: (item.min_row, item.min_col)):
        if region.min_row <= rows and region.min_col <= cols:
            merges.append({"r1": region.min_row, "c1": region.min_col,
                           "r2": min(region.max_row, rows), "c2": min(region.max_col, cols)})
    cells = []
    for row in ws.iter_rows(min_row=1, max_row=rows, min_col=1, max_col=cols):
        for cell in row:
            if isinstance(cell, MergedCell):
                continue
            entry = _cell_preview(cell)
            if entry is not None:
                cells.append(entry)
    return {"name": ws.title, "rows": rows, "cols": cols, "merges": merges, "cells": cells,
            "col_widths": _column_widths(ws, cols), "row_heights": _row_heights(ws, rows)}


def _has_non_picture_shape(archive, member):
    with archive.open(member) as file:
        return any(node.tag.rpartition("}")[2] in _SHAPE_NAMES for _, node in iterparse(file, events=("start",)))


def _template_warnings(book, data):
    warnings = []
    if any(cell.data_type == "f" for ws in book.worksheets for cell in ws._cells.values()):
        warnings.append("检测到工作簿包含公式，导出时将保留原始公式文本")
    with ZipFile(BytesIO(data)) as archive:
        members = archive.namelist()
        if any(name.casefold() == "xl/vbaproject.bin" for name in members):
            warnings.append("检测到 VBA 宏，导出的 .xlsx 不会保留宏")
        if any(_DRAWING_XML.fullmatch(name) and _has_non_picture_shape(archive, name) for name in members):
            warnings.append("检测到工作簿包含非图片形状，导出的 .xlsx 可能无法保留这些形状")
    return warnings


def _inspect_source(source, file_name="", *, for_upload=False):
    data, name = _read_source(source)
    with closing(_open_workbook(data)) as book:
        worksheets = book.worksheets
        # 取原始 ZIP 元数据，openpyxl 加载后可能已丢弃 VBA 或绘图形状。
        try:
            warnings = _template_warnings(book, data)
        except Exception as exc:
            raise MiError("无法读取 Excel 模板的工作簿附件，文件可能已损坏") from exc
        if for_upload and Path(name).suffix.lower() == ".xlsm":
            try:
                with BytesIO() as output:
                    book.save(output)
                    data = output.getvalue()
            except (OSError, ValueError) as exc:
                raise MiError("无法将 .xlsm 模板保存为不含宏的 .xlsx") from exc
            if len(data) > _MAX_TEMPLATE_BYTES:
                raise MiError("Excel 模板大小不能超过 10 MB")
        preview = {"file_name": file_name or name, "warnings": warnings,
                   "sheets": [_sheet_preview(ws) for ws in worksheets[:_MAX_PREVIEW_SHEETS]]}
        return data, preview, [ws.title for ws in worksheets]


def inspect_excel_template(source, *, file_name="") -> dict:
    _, preview, _ = _inspect_source(source, file_name)
    return preview


def prepare_excel_template_upload(path, schema):
    """读取上传文件，生成预览，并重新定位在新工作簿中缺失的表名。"""
    data, preview, sheet_names = _inspect_source(path, for_upload=True)
    schema = normalize_template_schema(schema)
    targets = [*schema["header_fields"], *(schema[key] for key, _ in _TABLE_NAMES)]
    for target in targets:
        if target["sheet"] not in sheet_names:
            target["sheet"] = sheet_names[0]
    schema["source_file_name"] = preview["file_name"]
    return data, schema, preview


def _header_position(field):
    row, col = coordinate_to_tuple(field["cell"])
    if row > MAX_ROW or col > MAX_COLUMN:
        raise MiError(f"表头单元格 {field['cell']} 超出 Excel 工作表范围")
    return row, col


def _check_table_dimensions(table, length):
    end = table["start_row"] + max(table["template_rows"], length) - 1
    if end > MAX_ROW or any(column["col"] > MAX_COLUMN for column in table["columns"]):
        raise MiError(f"工作表「{table['sheet']}」的动态表超出 Excel 行列范围")


def _set_cell_text(cell, text):
    cell.value = text
    cell.data_type = "s"


def _style_default_cell(cell, *, label=None):
    cell.border = _GRID_BORDER
    cell.alignment = Alignment(horizontal="left", vertical="center")
    if label is not None:
        _set_cell_text(cell, label)
        cell.font = Font(bold=True)
        cell.fill = _LABEL_FILL


def _build_default_sheet(ws, name, fields, tables):
    for field in fields:
        _style_default_cell(ws.cell(*_header_position(field)))
    for table in tables:
        _check_table_dimensions(table, 0)
        start = table["start_row"]
        for col in table["columns"]:
            for row in range(start, start + table["template_rows"]):
                _style_default_cell(ws.cell(row, col["col"]))

    for table in tables:
        heading = table["start_row"] - 1
        for col in table["columns"]:
            if heading > 0 and (heading, col["col"]) not in ws._cells:
                _style_default_cell(ws.cell(heading, col["col"]), label=col["label"])
    for field in fields:
        row, col = _header_position(field)
        for label_col in (col - 1, col + 1):
            if 1 <= label_col <= MAX_COLUMN and (row, label_col) not in ws._cells:
                _style_default_cell(ws.cell(row, label_col), label=field["label"])
                break

    rows_used = {row for row, _ in ws._cells}
    title_row = next((row for row in range(1, MAX_ROW + 1) if row not in rows_used), None)
    if title_row is not None:
        title = ws.cell(title_row, 1)
        _set_cell_text(title, name)
        title.font = Font(bold=True, size=16)
        title.alignment = Alignment(horizontal="center", vertical="center")
        ws.merge_cells(start_row=title_row, start_column=1, end_row=title_row, end_column=6)
        ws.row_dimensions[title_row].height = 30

    # 只为实际使用的列设置宽度，保留高列号模板的稀疏性。
    for col in {col for _, col in ws._cells}:
        ws.column_dimensions[get_column_letter(col)].width = 18
    end_row = min(MAX_ROW, ws.max_row + 1)
    ws.print_area = f"A1:{get_column_letter(ws.max_column)}{end_row}"


def build_default_template_workbook(schema=None) -> bytes:
    schema = normalize_template_schema(default_generic_template_schema() if schema is None else schema)
    fields = schema["header_fields"]
    tables = [schema[key] for key, _ in _TABLE_NAMES if schema[key]["enabled"]]
    sheet_names = list(dict.fromkeys(item["sheet"] for item in [*fields, *tables] if item["sheet"])) or ["MI"]
    try:
        with closing(Workbook()) as book, BytesIO() as buffer:
            book.remove(book.active)
            for name in sheet_names:
                if len(name) > 31 or book.create_sheet(name).title != name:
                    raise MiError(f"Excel 模板工作表名称无效或重复：{name}")
            first = sheet_names[0]
            for ws in book.worksheets:
                _build_default_sheet(ws, schema["name"],
                                     [field for field in fields if (field["sheet"] or first) == ws.title],
                                     [table for table in tables if (table["sheet"] or first) == ws.title])
            book.save(buffer)
            return buffer.getvalue()
    except IllegalCharacterError as exc:
        raise MiError("Excel 模板含有无法保存的控制字符") from exc
    except ValueError as exc:
        if isinstance(exc, MiError):
            raise
        raise MiError(f"无法生成默认 Excel 模板：{exc}") from exc


def _sample_custom_fields(fields, suffix=""):
    return {field["key"]: f"示例{field['label']}{suffix}" for field in fields if field["role"] == "custom"}


def build_sample_document(template_schema) -> dict:
    schema = normalize_template_schema(template_schema)
    return normalize_document({
        "header": {"model_no": "MI-示例001", "customer_code": "C001", "board_type": "示例产品",
                   "custom_fields": _sample_custom_fields(schema["header_fields"])},
        "bom_items": [
            {"material_name": name, "display_name": "示例物料", "material_type_key": "示例材料类型",
             "custom_fields": _sample_custom_fields(schema["bom_table"]["columns"], str(index))}
            for index, name in enumerate(("基材", "覆盖膜"), 1)
        ],
        "process_steps": [
            {"name": name, "custom_fields": _sample_custom_fields(schema["flow_table"]["columns"], str(index))}
            for index, name in enumerate(("来料检验", "加工", "成品检验"), 1)
        ],
    }, edition=MI_EDITION_GENERIC)


def _insert_rows_preserve_merges(ws, insert_at, extra):
    shifted_merges = [region for region in ws.merged_cells.ranges if region.max_row >= insert_at]
    shifted_dimensions = [row for row in ws.row_dimensions if row >= insert_at]
    areas = PrintArea.from_string(ws.print_area).sorted()
    last_row = max(ws.max_row, max(shifted_dimensions, default=0), max((area.max_row for area in areas), default=0))
    if last_row >= insert_at and last_row + extra > MAX_ROW:
        raise MiError(f"工作表「{ws.title}」插行后超出 Excel 行数上限")

    for region in shifted_merges:
        ws.unmerge_cells(str(region))
    ws.insert_rows(insert_at, amount=extra)

    for row in sorted(shifted_dimensions, reverse=True):
        dim = ws.row_dimensions.pop(row)
        dim.index = row + extra
        ws.row_dimensions[dim.index] = dim
    for region in shifted_merges:
        ws.merge_cells(start_row=region.min_row + (extra if region.min_row >= insert_at else 0),
                       start_column=region.min_col, end_row=region.max_row + extra, end_column=region.max_col)

    if any(area.max_row >= insert_at for area in areas):
        for area in areas:
            if area.min_row >= insert_at:
                area.shift(row_shift=extra)
            elif area.max_row >= insert_at:
                area.max_row += extra
        ws.print_area = [area.coord for area in areas]


def _clone_table_rows(ws, sample_row, first, last):
    sample_dim = ws.row_dimensions.get(sample_row)
    styles = [(col, cell._style) for (row, col), cell in ws._cells.items()
              if row == sample_row and not isinstance(cell, MergedCell) and cell.has_style]
    merges = [(region.min_col, region.max_col) for region in ws.merged_cells.ranges
              if region.min_row == region.max_row == sample_row]
    for row in range(first, last + 1):
        if sample_dim is not None:
            dim = copy(sample_dim)
            dim.index = row
            ws.row_dimensions[row] = dim
        for col, style in styles:
            # 复制完整 StyleArray，避免共享 StyleProxy，并保留数字格式和保护设置。
            ws.cell(row, col)._style = copy(style)
        for first_col, last_col in merges:
            ws.merge_cells(start_row=row, start_column=first_col, end_row=row, end_column=last_col)


def _merged_anchor(ws, row, col):
    cell = ws.cell(row, col)
    if isinstance(cell, MergedCell):
        for region in ws.merged_cells.ranges:
            if region.min_row <= row <= region.max_row and region.min_col <= col <= region.max_col:
                return ws.cell(region.min_row, region.min_col)
    return cell


def _write_cell_safe(ws, row, col, value, *, multiline=False):
    cell = _merged_anchor(ws, row, col)
    _set_cell_text(cell, value)
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    if multiline or "\n" in text:
        align = copy(cell.alignment)
        align.wrap_text = True
        cell.alignment = align
        dim = ws.row_dimensions[cell.row]
        original = dim.height if dim.height is not None else ws.sheet_format.defaultRowHeight
        dim.height = max(original, (text.count("\n") + 1) * 16 + 8)
    return cell


def _custom_or_existing(record, key):
    existing = record.get(key, "")
    return record["custom_fields"].get(key) or (existing if isinstance(existing, str) else "")


def _column_value(item, column, index):
    key, role = column["key"], column["role"]
    if role == "seq_no":
        return str(index + 1)
    if role == "material_name":
        return item["material_name"] or item["custom_fields"].get(key, "")
    if role == "material_type":
        return item["display_name"] or item["material_type_key"]
    if role == "step_name":
        return item["name"]
    return _custom_or_existing(item, key)


def _fill_table(ws, table, items):
    start = table["start_row"]
    columns = table["columns"]
    written = set()
    for index, item in enumerate(items):
        for column in columns:
            cell = _write_cell_safe(ws, start + index, column["col"], _column_value(item, column, index),
                                    multiline=column["input_type"] == "multiline")
            written.add((cell.row, cell.column))

    for row in range(start + len(items), start + table["template_rows"]):
        for column in columns:
            cell = _merged_anchor(ws, row, column["col"])
            if cell.row >= start and (cell.row, cell.column) not in written and cell.data_type != "f":
                cell.value = None


def _target_sheet(book, name):
    if not name:
        return book.worksheets[0]
    if name not in book.sheetnames or book[name] not in book.worksheets:
        raise MiError(f"Excel 模板中找不到工作表「{name}」")
    return book[name]


def _fill_workbook(book, schema, doc):
    targets = [(_target_sheet(book, field["sheet"]), _header_position(field), field)
               for field in schema["header_fields"]]
    tables = {}
    for key, items in _TABLE_NAMES:
        table = schema[key]
        if table["enabled"]:
            ws = _target_sheet(book, table["sheet"])
            _check_table_dimensions(table, len(doc[items]))
            tables.setdefault(ws, []).append((table, doc[items]))

    insertions = {}
    for ws, entries in tables.items():
        for table, items in sorted(entries, key=lambda entry: entry[0]["start_row"], reverse=True):
            start, reserved = table["start_row"], table["template_rows"]
            extra = len(items) - reserved
            if extra > 0:
                insert_at = start + reserved
                _insert_rows_preserve_merges(ws, insert_at, extra)
                _clone_table_rows(ws, start, insert_at, insert_at + extra - 1)
                insertions.setdefault(ws, []).append((insert_at, extra))
            _fill_table(ws, table, items)

    header = doc["header"]
    values = {"model_no": format_models_inline(header), "customer_code": header["customer_code"],
              "board_type": header["board_type"]}
    for ws, (row, col), field in targets:
        for insert_at, extra in insertions.get(ws, ()):
            if row >= insert_at:
                row += extra
        if row > MAX_ROW:
            raise MiError(f"工作表「{ws.title}」的表头单元格插行后超出 Excel 行数上限")
        role = field["role"]
        value = _custom_or_existing(header, field["key"]) if role == "custom" else values[role]
        _write_cell_safe(ws, row, col, value, multiline=field["input_type"] == "multiline")


def export_generic_excel(doc, template_schema, workbook_bytes, output_path) -> str:
    path = Path(output_path)
    if path.suffix.lower() != ".xlsx":
        raise MiError("Excel 导出文件名必须以 .xlsx 结尾")
    doc = normalize_document(doc, edition=MI_EDITION_GENERIC)
    schema = normalize_template_schema(template_schema)
    if workbook_bytes is None:
        data = build_default_template_workbook(schema)
    else:
        data, _ = _read_source(workbook_bytes)

    temp = None
    try:
        with closing(_open_workbook(data)) as book:
            _fill_workbook(book, schema, doc)
            with NamedTemporaryFile(dir=str(path.parent), suffix=".xlsx", delete=False) as file:
                temp = Path(file.name)
            book.save(temp)
        os.replace(temp, path)
    except IllegalCharacterError as exc:
        raise MiError("导出失败：单据包含 Excel 无法保存的控制字符") from exc
    except OSError as exc:
        if isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (32, 33):
            raise MiError("导出失败：目标文件正被其他程序占用，请关闭后重试") from exc
        raise MiError(f"导出 Excel 失败：{exc}") from exc
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return str(path)
