from __future__ import annotations

import math
import os
import re
import unicodedata
from copy import copy
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import IllegalCharacterError
from openpyxl.worksheet.pagebreak import Break
from openpyxl.worksheet.page import PageMargins

from .models import (
    STEP_FIELDS, MiError, format_customers_inline, format_models_inline,
    format_models_stacked, header_models, normalize_document,
)
from .seed_data import PACK_LABEL_REMARK
from .synthesizer import render_model


_MI_WIDTHS = (5, 14.88, 14.63, 6.13, 10.38, 8.88, 15.0, 11.0) + (12.0,) * 6 + (16.0,)
_AUX_WIDTHS = (6.75, 5.75, 3.5, 10, 7.75, 4.88, 13.0, 7.5) + (13.0,) * 6 + (6.62, 7.38)
_AUX_MARGINS = PageMargins(left=0.25, right=0.25, top=0.30, bottom=0.30,
                           header=0.15, footer=0.15)
_AUX_SCALE = 58
_AUX_GAP = 10
_AUX_ROW_HEIGHT = 21
_PROCESS_ROW_HEIGHT = 20.25
# 在模板比例下预留页内余量，减少打印机非打印区和取整对分页的影响。
_AUX_PAGE_HEIGHT = (297 / 25.4 - _AUX_MARGINS.top - _AUX_MARGINS.bottom) * 7200 / _AUX_SCALE - 36
_BLACK = "FF000000"
_RED = "FFC00000"
_SECTION_FILL = PatternFill("solid", fgColor="FFDCE6F1")
_LABEL_FILL = PatternFill("solid", fgColor="FFF2F4F7")
_BATCH_FILL = PatternFill("solid", fgColor="FFFFF2CC")
_SUB_DIVIDER = Side(style="dotted", color="FF666666")
_GAP_ROW_HEIGHT = 7
_CUSTOMER_FILL = PatternFill("solid", fgColor="FFFFF2CC")
_THIN = Side(style="thin", color=_BLACK)
_MEDIUM = Side(style="medium", color=_BLACK)
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_NO_BORDER = Border()


def _text_units(text):
    return sum(2 if unicodedata.east_asian_width(char) in ("W", "F", "A") else 1 for char in text)


def _word_wrapped_lines(line, limit):
    lines, used = 1, 0
    for part in re.findall(r"\s+|\S+", line):
        units = _text_units(part)
        if part.isspace():
            used += units
            continue
        if used and used + units > limit:
            lines, used = lines + 1, 0
        extra, remainder = divmod(units - 1, limit)
        lines += extra
        used += remainder + 1
    return lines


def _fitted_font_size(text, width, size):
    longest = max(map(_text_units, text.split("\n")))
    return min(size, math.floor((width - 0.5) * 10 / max(1, longest)))


def _text_height(value, width, font_size, min_height, *, wrap_words=False):
    limit = max(2, (width - 0.5) * (11.5 / font_size))
    lines = 0
    for line in str(value).splitlines() or [""]:
        lines += max(1, math.ceil(_text_units(line) / limit),
                     _word_wrapped_lines(line, int(limit)) if wrap_words else 0)
    return max(min_height, lines * (font_size * 1.25 + 2.5) + 3)


class _Sheet:
    def __init__(self, sheet, widths, scale, margins=None, *, fit_width=1, fit_height=0):
        self.sheet = sheet
        self.widths = widths
        self.height = {}
        for column, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(column)].width = width
        sheet.sheet_view.showGridLines = False
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.page_setup.orientation = sheet.ORIENTATION_PORTRAIT
        sheet.page_setup.fitToWidth = fit_width
        sheet.page_setup.fitToHeight = fit_height
        sheet.page_setup.scale = scale
        sheet.print_options.horizontalCentered = True
        if margins is not None:
            sheet.page_margins = margins

    def field(self, row, first, last, value="", *, end_row=None, align="center",
              bold=False, size=10, font="宋体", color=_BLACK, fill=None,
              border=_BORDER, min_height=None, fit_lines=False, wrap_words=False):
        width = sum(self.widths[first - 1:last])
        if fit_lines:
            # 给列边距和加粗字形留出余量，单个型号保持在同一行。
            size = _fitted_font_size(value, width, size)
            if size < 1:
                raise MiError(f"{self.sheet.title} 第 {row} 行的型号过长，无法在单行内完整打印")
        cell = self.sheet.cell(row, first)
        if isinstance(value, str):
            if len(value) > 32767:
                raise MiError(f"{self.sheet.title} 第 {row} 行文字超过 Excel 单元格容量")
            cell.value = value
            cell.data_type = "s"
        else:
            cell.value = value
        cell.font = Font(name=font, size=size, bold=bold, color=color)
        cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=True)
        end_row = end_row or row
        if first != last or end_row != row:
            self.sheet.merge_cells(start_row=row, start_column=first,
                                   end_row=end_row, end_column=last)
        self._fill_border(row, first, end_row, last, border)
        if fill is not None:
            for index in range(row, end_row + 1):
                for col in range(first, last + 1):
                    self.sheet.cell(index, col).fill = fill
        if min_height is not None:
            span = end_row - row + 1
            needed = _text_height(value, width, size, min_height * span, wrap_words=wrap_words)
            per_row = needed / span
            if per_row > 409.5:
                raise MiError(f"{self.sheet.title} 第 {row} 行文字过长，无法完整打印")
            for index in range(row, end_row + 1):
                self.set_height(index, max(self.height.get(index, 0), per_row))

    def _fill_border(self, row1, col1, row2, col2, border):
        for row in range(row1, row2 + 1):
            for col in range(col1, col2 + 1):
                if (row, col) == (row1, col1):
                    self.sheet.cell(row, col).border = border
                else:
                    self.sheet.cell(row, col).border = Border(
                        left=border.left if col == col1 else None,
                        right=border.right if col == col2 else None,
                        top=border.top if row == row1 else None,
                        bottom=border.bottom if row == row2 else None,
                    )

    def _outline(self, row1, col1, row2, col2, style="medium"):
        edge = _MEDIUM if style == "medium" else Side(style=style, color=_BLACK)

        def update(row, col, *sides):
            cell = self.sheet.cell(row, col)
            border = copy(cell.border)
            for side in sides:
                setattr(border, side, edge)
            cell.border = border
            return border

        for col in range(col1, col2 + 1):
            update(row1, col, "top")
            update(row2, col, "bottom")
        for row in range(row1, row2 + 1):
            update(row, col1, "left")
            update(row, col2, "right")
        # Excel 还会从合并区左上角单元格读取整个合并区的四条边。
        for merged in self.sheet.merged_cells.ranges:
            if not (row1 <= merged.min_row <= merged.max_row <= row2
                    and col1 <= merged.min_col <= merged.max_col <= col2):
                continue
            sides = [name for name, match in (
                ("top", merged.min_row == row1), ("bottom", merged.max_row == row2),
                ("left", merged.min_col == col1), ("right", merged.max_col == col2),
            ) if match]
            if sides:
                border = update(merged.min_row, merged.min_col, *sides)
                self._fill_border(merged.min_row, merged.min_col, merged.max_row, merged.max_col, border)

    def set_height(self, row, height):
        self.height[row] = height
        self.sheet.row_dimensions[row].height = height

    def set_heights(self, start, *heights):
        for row, height in enumerate(heights, start):
            self.set_height(row, height)

    def print_area(self, end):
        last = get_column_letter(len(self.widths))
        self.sheet.print_area = f"A1:{last}{end}"


def _label(name, value):
    return f"{name}：{value}"


def _joined(*values):
    return "\n".join(value for value in values if value)


def _revision_sheet(sheet, doc):
    layout = _Sheet(sheet, (12, 18, 18, 18, 14, 18), 75,
                    PageMargins(left=0.35, right=0.35, top=0.45, bottom=0.45, header=0.2, footer=0.2),
                    fit_height=1)
    header = doc["header"]
    model_count = len(header_models(header))
    layout.set_heights(1, 62, 24, 24, 38, 36)
    layout.field(1, 1, 6, header["company_name"], size=32, bold=True)
    layout.field(2, 1, 6, "变更履历表", end_row=3, size=28, bold=True)
    layout.field(4, 1, 1, "厂内料号:", size=20, bold=True, fill=_LABEL_FILL, fit_lines=True)
    layout.field(4, 2, 6, format_models_inline(header), size=16 if model_count >= 3 else 20,
                 bold=True, min_height=38, wrap_words=True)
    for first, last, label in ((1, 1, "版本"), (2, 4, "变更内容"),
                               (5, 5, "设计"), (6, 6, "备注")):
        layout.field(5, first, last, label, size=18, bold=True, fill=_SECTION_FILL)
    revisions = doc["revisions"]
    end = 6 + max(12, len(revisions))
    for row in range(6, end):
        revision = revisions[row - 6] if row - 6 < len(revisions) else {}
        for first, last, key in ((1, 1, "version"), (2, 4, "content"),
                                 (5, 5, "designer"), (6, 6, "remark")):
            layout.field(row, first, last, revision.get(key, ""), size=16, bold=key == "version",
                         min_height=34)
    layout._outline(1, 1, end - 1, 6)
    layout.set_height(end, 38)
    layout.field(end, 1, 3, _label("拟制", header["author"]), size=18, bold=True,
                 align="left", border=_NO_BORDER)
    layout.field(end, 4, 6, _label("审核", header["reviewer"]), size=18, bold=True,
                 align="left", border=_NO_BORDER)
    layout.print_area(end)


def _mi_header(layout, header, inline_models, model_count):
    layout.set_heights(1, 18.5, 18.5, 26, 26, 22, 22, _GAP_ROW_HEIGHT)
    layout.field(1, 1, 15, header["company_name"], end_row=2, size=22, bold=True, border=_NO_BORDER)
    layout.field(3, 1, 3, header["customer_level"], size=16, font="黑体", bold=True,
                 align="left", border=_NO_BORDER)
    stage = header["stage"].strip()
    layout.field(3, 4, 12, f"{stage}   流 程 卡" if stage else "流 程 卡",
                 size=20, bold=True, border=_NO_BORDER)
    layout.field(3, 13, 15, header["rohs_hf"], size=13, font="黑体", bold=True,
                 align="right", border=_NO_BORDER, min_height=26)

    for row, first, last, label in (
        (4, 1, 2, "生产型号"), (4, 9, 9, "板类"), (4, 12, 12, "批号"),
        (5, 1, 2, "客户名称"), (5, 10, 10, "客户编码"), (5, 12, 12, "卡号"),
        (6, 1, 2, "订单数量"), (6, 5, 5, "下料数量"), (6, 8, 8, "交货数量"),
        (6, 10, 10, "下单日期"), (6, 12, 12, "交货日期"),
    ):
        layout.field(row, first, last, label, size=11, bold=True, fill=_LABEL_FILL)
    layout.field(4, 3, 8, inline_models, size={1: 18, 2: 15}.get(model_count, 13),
                 color=_RED, bold=True, min_height=26, wrap_words=True)
    layout.field(4, 10, 11, header["board_type"], size=13, bold=True, min_height=26)
    layout.field(4, 13, 14, header["lot_no"], size=11, min_height=26)
    layout.field(4, 15, 15, header["batch_type"], end_row=6, size=22, bold=True, fill=_BATCH_FILL,
                 min_height=22)
    layout.field(5, 3, 9, format_customers_inline(header), size=12,
                 min_height=22, wrap_words=True)
    layout.field(5, 11, 11, header["customer_code"], size=12, bold=True, min_height=22)
    layout.field(5, 13, 14, header["card_no"], size=11, min_height=22)
    for first, last, key in ((3, 4, "order_qty"), (6, 7, "cut_qty"), (9, 9, "delivery_qty"),
                             (11, 11, "order_date"), (13, 14, "delivery_date")):
        layout.field(6, first, last, header[key], size=11, min_height=22)
    layout._outline(4, 1, 6, 15)


def _mi_bom(layout, doc):
    layout.set_heights(8, 22, 20)
    layout.field(8, 1, 12, "原物料清单（BOM）", size=12, bold=True, fill=_SECTION_FILL)
    layout.field(8, 13, 15, "变更履历", size=12, bold=True, fill=_SECTION_FILL)
    for first, last, label in (
        (1, 2, "物料类别"), (3, 6, "材料名称"), (7, 7, "规格/厚度"), (8, 9, "生产板尺寸"),
        (10, 11, "单元数/PNL"), (12, 12, "备注"), (13, 13, "版本"), (14, 15, "变更内容"),
    ):
        layout.field(9, first, last, label, size=11, bold=True, fill=_LABEL_FILL)
    bom, revisions = doc["bom_items"], doc["revisions"]
    rows = max(len(bom), len(revisions), 3)
    for index in range(rows):
        item = bom[index] if index < len(bom) else {}
        revision = revisions[index] if index < len(revisions) else {}
        spec = " ".join(filter(None, (item.get("spec_type", ""), item.get("thickness", ""))))
        for first, last, value, size in (
            (1, 2, item.get("display_name", ""), 11), (3, 6, item.get("material_name", ""), 10),
            (7, 7, spec, 10), (8, 9, item.get("panel_size", ""), 10.5),
            (10, 11, item.get("unit_usage", ""), 10.5), (12, 12, item.get("remark", ""), 9.5),
            (13, 13, revision.get("version", ""), 11), (14, 15, revision.get("content", ""), 10.5),
        ):
            layout.field(10 + index, first, last, value, size=size, bold=first in (1, 13),
                         min_height=20)
    end = 9 + rows
    layout._outline(8, 1, end, 12)
    layout._outline(8, 13, end, 15)
    layout.set_height(end + 1, _GAP_ROW_HEIGHT)
    return end + 2


def _process_header(layout, row):
    layout.set_heights(row, 22, 17.5, 16.5)
    layout.field(row, 1, 15, "主件流程（以下软板为主件）", size=12, bold=True,
                 fill=_SECTION_FILL)
    top, bottom = row + 1, row + 2
    for first, last, label in (
        (1, 1, "序号"), (2, 2, "工艺流程"), (3, 7, "工艺说明"), (12, 12, "日期"),
        (13, 13, "操作员"), (14, 14, "首件确认"), (15, 15, "备注"),
    ):
        layout.field(top, first, last, label, end_row=bottom, size=11, bold=True, fill=_LABEL_FILL)
    layout.field(top, 8, 9, "交接数量", size=11, bold=True, fill=_LABEL_FILL)
    layout.field(top, 10, 11, "交接时间", size=11, bold=True, fill=_LABEL_FILL)
    for col, label in enumerate(("接收", "转出", "接收", "转出"), 8):
        layout.field(bottom, col, col, label, size=11, bold=True, fill=_LABEL_FILL)


def _description_cells(step, inline_models, description, suffix, extra):
    # 说明分组间不画竖线；无型号占位时共用 C:G，有占位时说明限于 C:D，E:G 留给型号、后缀和参数。
    has_model = step["model_placeholder"]
    last = 4 if has_model else 7
    if not step["desc_segments"]:
        return [(3, last, "center", description if has_model else _joined(description, suffix, extra))]

    groups = {"left": [], "center": [], "right": []}
    for segment in step["desc_segments"]:
        groups[segment["align"]].append(render_model(segment["text"], inline_models))
    if not has_model:
        groups["center"].extend(value for value in (suffix, extra) if value.strip())
    parts = [(align, "\n".join(lines)) for align, lines in groups.items() if lines]
    if len(parts) == 1:
        return [(3, last, *parts[0])]
    if has_model:
        # C:D 只有两列，剩余各组在 D 分行，按最右一组对齐。
        return [(3, 3, *parts[0]), (4, 4, parts[-1][0], "\n".join(text for _, text in parts[1:]))]
    if len(parts) == 3:
        return [(3, 4, *parts[0]), (5, 6, *parts[1]), (7, 7, *parts[2])]
    split = 4 if parts[0][0] == "left" else 5
    return [(3, split, *parts[0]), (split + 1, 7, *parts[1])]


def _process_row(layout, row, step, inline_models, highlight, *,
                 stacked_models=None, sub_row=False, next_is_sub_row=False):
    description, suffix, extra, remark = (render_model(step[key], inline_models) for key in STEP_FIELDS)
    # 官方模板在数据库中迁移；旧单据保留原始快照，打印时才将包装标签移入备注。
    if (not sub_row and (step["anchor_key"] == "pack" or step["name"].strip() == "包装入库")
            and extra.strip() == PACK_LABEL_REMARK and not remark.strip()):
        extra, remark = "", PACK_LABEL_REMARK
    multiple = stacked_models is not None
    border = Border(left=_THIN, right=_THIN, top=_SUB_DIVIDER if sub_row else _THIN,
                    bottom=_SUB_DIVIDER if next_is_sub_row else _THIN)
    text_size = 10 if sub_row else 11
    last_desc_col = 4 if step["model_placeholder"] else 7
    for first, last, align, text in _description_cells(step, inline_models, description, suffix, extra):
        desc_border = Border(left=_THIN if first == 3 else None, right=_THIN if last == last_desc_col else None,
                             top=border.top, bottom=border.bottom)
        layout.field(row, first, last, text, size=text_size, align=align, border=desc_border,
                     min_height=_PROCESS_ROW_HEIGHT, wrap_words=multiple)
    if step["model_placeholder"]:
        layout.field(row, 5, 5, stacked_models if multiple else inline_models, size=10 if multiple else 11,
                     bold=True, color=_RED, border=border, min_height=_PROCESS_ROW_HEIGHT, fit_lines=True)
        has_extra = bool(extra.strip())
        layout.field(row, 6, 6 if has_extra else 7, suffix, size=11, bold=True, border=border,
                     min_height=_PROCESS_ROW_HEIGHT, wrap_words=multiple)
        if has_extra:
            # 短参数尽量保持一行。需要小于 8 磅才能放下的长说明仍按原字号换行。
            size = _fitted_font_size(extra, layout.widths[6], 10.5)
            layout.field(row, 7, 7, extra, size=size if size >= 8 and "\n" not in extra else 10.5,
                         bold=True, border=border,
                         min_height=_PROCESS_ROW_HEIGHT, wrap_words=multiple)
    # MI 主表 A:B 为序号和工序，C:G 为工艺说明，H:N 留给现场填写交接、日期和签认，O 为备注。
    for column in range(8, 15):
        layout.field(row, column, column, border=border)
    layout.field(row, 15, 15, remark, size=11 if highlight else 10, bold=highlight,
                 color=_RED if highlight else _BLACK, fill=_CUSTOMER_FILL if highlight else None,
                 border=border, min_height=_PROCESS_ROW_HEIGHT, wrap_words=multiple)


def _mi_sheet(sheet, doc):
    layout = _Sheet(sheet, _MI_WIDTHS, 50,
                    PageMargins(left=0.25, right=0.25, top=0.25, bottom=0.25, header=0.15, footer=0.15))
    header = doc["header"]
    model_count = len(header_models(header))
    inline_models = format_models_inline(header)
    stacked_models = format_models_stacked(header) if model_count > 1 else None
    _mi_header(layout, header, inline_models, model_count)
    process_start = _mi_bom(layout, doc)
    _process_header(layout, process_start)
    row = process_start + 3
    for step in doc["process_steps"]:
        sub_rows = [sub for sub in step["sub_rows"] if any(sub[key].strip() for key in STEP_FIELDS)]
        end_row = row + len(sub_rows)
        layout.field(row, 1, 1, step["seq_no"], end_row=end_row, size=12, min_height=_PROCESS_ROW_HEIGHT)
        layout.field(row, 2, 2, step["name"], end_row=end_row, size=12, bold=True, min_height=_PROCESS_ROW_HEIGHT)
        _process_row(layout, row, step, inline_models, step["is_customer_highlight"],
                     stacked_models=stacked_models, next_is_sub_row=bool(sub_rows))
        for index, sub in enumerate(sub_rows, 1):
            _process_row(layout, row + index, sub, inline_models, step["is_customer_highlight"],
                         stacked_models=stacked_models, sub_row=True, next_is_sub_row=index < len(sub_rows))
        row = end_row + 1
    layout._outline(process_start, 1, row - 1, 15)
    layout.set_height(row, 6)
    row += 1
    layout.set_height(row, 24)
    for first, last, label, key in (
        (1, 3, "编制", "author"), (4, 8, "日期", "author_date"), (9, 11, "审核", "reviewer"),
        (12, 13, "核准", "approver"), (14, 15, "文件编号", "doc_code"),
    ):
        layout.field(row, first, last, _label(label, header[key]), size=11, bold=True,
                     align="right" if key == "doc_code" else "left", border=_NO_BORDER)
    layout.print_area(row)


def _aux_card(layout, row, card, bom, header, stacked_models, model_count):
    start = row
    multiple = model_count > 1
    shared_size = 10 if model_count >= 4 else 11
    for offset, fields in (
        (0, ((1, 3, stacked_models), (4, 5, card["title"]), (6, 7, "LOT卡"),
             (8, 10, _label("编制", header["author"])), (11, 14, _label("审核", header["reviewer"])),
             (15, 16, _label("批准", header["approver"])))),
        (1, ((1, 3, "拼板数"), (4, 7, bom["unit_usage"]), (8, 9, ""),
             (10, 13, "下料数量/PNL"), (14, 16, header["cut_qty"]))),
        (2, ((1, 3, "代码"), (4, 5, card["code"]), (6, 7, "PI/AD"),
             (8, 9, card["pi_ad_spec"]), (10, 16, _label("备注", bom["remark"])))),
        (3, ((1, 3, "生效日期："), (4, 5, header["author_date"]),
             (6, 16, "生产批次：    第        批；第        LOT 共        LOT"))),
    ):
        for first, last, value in fields:
            is_title = offset == 0 and first < 8
            is_label = ((offset, first) in ((1, 1), (1, 10), (2, 1), (2, 6), (3, 1), (3, 6)))
            is_shared_model = multiple and offset == 0 and first == 1
            size = shared_size if is_shared_model else (14 if is_title else 13)
            layout.field(row + offset, first, last, value, size=size,
                         align="left" if (offset, first) == (2, 10) else "center",
                         bold=is_title or is_label, fill=_SECTION_FILL if offset == 0 else None,
                         min_height=_AUX_ROW_HEIGHT, fit_lines=is_shared_model)
    top, bottom = row + 4, row + 5
    for first, last, label in (
        (1, 1, "NO."), (2, 3, "工序"), (4, 8, "特指工艺条件"),
        (13, 13, "日期"), (14, 14, "操作员"), (15, 15, "检验员"), (16, 16, "备注"),
    ):
        layout.field(top, first, last, label, end_row=bottom, size=13, bold=True,
                     fill=_LABEL_FILL, min_height=_AUX_ROW_HEIGHT)
    layout.field(top, 9, 10, "交接数量", size=13, bold=True, fill=_LABEL_FILL, min_height=_AUX_ROW_HEIGHT)
    layout.field(top, 11, 12, "交接时间", size=13, bold=True, fill=_LABEL_FILL, min_height=_AUX_ROW_HEIGHT)
    for column, label in enumerate(("接受", "转出", "接受", "转出"), 9):
        layout.field(bottom, column, column, label, size=13, bold=True,
                     fill=_LABEL_FILL, min_height=_AUX_ROW_HEIGHT)

    def line(number, name):
        layout.field(row, 1, 1, number, size=13, bold=True, min_height=_AUX_ROW_HEIGHT)
        layout.field(row, 2, 3, name, size=13, bold=True, min_height=_AUX_ROW_HEIGHT)
        for column in range(9, 17):
            layout.field(row, column, column)

    row += 6
    material = _joined(bom["material_name"], " ".join(filter(None, (bom["spec_type"], bom["thickness"]))))
    line(1, "备料")
    layout.field(row, 4, 8, material, size=12, min_height=_AUX_ROW_HEIGHT)
    row += 1
    line(2, "开料")
    layout.field(row, 4, 6, _label("开料尺寸", bom["panel_size"]), size=12,
                 min_height=_AUX_ROW_HEIGHT)
    layout.field(row, 7, 8, bom["unit_usage"], size=12, min_height=_AUX_ROW_HEIGHT)
    row += 1
    for third in card["third_steps"] or [{"op_type": "", "file_or_mold": "", "orientation": ""}]:
        line(3, third["op_type"])
        layout.field(row, 4, 4, "使用：", size=13,
                     min_height=_AUX_ROW_HEIGHT)
        layout.field(row, 5, 6, stacked_models, size=shared_size if multiple else 13, bold=True, color=_RED,
                     min_height=_AUX_ROW_HEIGHT, fit_lines=True)
        layout.field(row, 7, 7, third["file_or_mold"], size=13, bold=True,
                     min_height=_AUX_ROW_HEIGHT)
        layout.field(row, 8, 8, third["orientation"], size=13,
                     min_height=_AUX_ROW_HEIGHT)
        row += 1
    assembly = "装配" if bom["material_type_key"] in ("pi_stiffener", "fr4_stiffener") else "贴合"
    line(4, assembly)
    layout.field(row, 4, 8, size=13, min_height=_AUX_ROW_HEIGHT)
    row += 1
    layout.field(row, 1, 16, _label("其它特别注意事项", card["special_note"]), size=13,
                 align="left", min_height=_AUX_ROW_HEIGHT)
    layout._outline(start, 1, row, 16)
    return row


def _aux_sheet(sheet, doc):
    layout = _Sheet(sheet, _AUX_WIDTHS, _AUX_SCALE, _AUX_MARGINS)
    header = doc["header"]
    layout.set_heights(1, 18, 18)
    layout.field(1, 1, 16, header["company_name"], end_row=2, size=24, bold=True, border=_NO_BORDER)
    sheet.print_title_rows = "1:2"
    heading_height = sum(layout.height.values())
    bom_by_uid = {item["uid"]: item for item in doc["bom_items"] if item["has_lot_card"]}
    cards = [card for card in doc["aux_cards"] if card["bom_uid"] in bom_by_uid]
    if not cards:
        layout.field(3, 1, 16, "本次产品无辅料 LOT 卡", size=13, border=_NO_BORDER,
                     min_height=_AUX_ROW_HEIGHT)
        layout.print_area(3)
        return
    row, previous_end = 3, 2
    page_start, print_areas = 1, []
    page_height, page_count = heading_height, 0
    stacked_models = format_models_stacked(header)
    model_count = len(header_models(header))
    for card in cards:
        end = _aux_card(layout, row, card, bom_by_uid[card["bom_uid"]], header, stacked_models, model_count)
        height = sum(layout.height[index] for index in range(row, end + 1))
        if heading_height + height > _AUX_PAGE_HEIGHT:
            raise MiError(f"辅料卡「{card['title']}」内容超出一页，请精简加工工序或注意事项")
        if page_count == 3 or page_height + height > _AUX_PAGE_HEIGHT:
            sheet.row_breaks.append(Break(id=previous_end, max=15))
            # 按完整卡片分打印区域，使按页宽缩放时也保留页边界。
            print_areas.append(f"A{page_start}:P{previous_end}")
            page_start = row
            page_height, page_count = heading_height, 0
        layout.set_height(end + 1, _AUX_GAP)
        page_count += 1
        page_height += height + _AUX_GAP
        row, previous_end = end + 2, end
    sheet.print_area = print_areas + [f"A{page_start}:P{previous_end}"]


def _feedback_sheet(sheet, doc):
    layout = _Sheet(sheet, (13.5, 18, 52, 21), 75,
                    PageMargins(left=0.35, right=0.35, top=0.40, bottom=0.40, header=0.2, footer=0.2),
                    fit_height=1)
    header, feedback = doc["header"], doc["feedback"]
    multiple = len(header_models(header)) > 1
    layout.set_heights(1, 38, 34, 32, 30)
    layout.field(1, 1, 4, header["company_name"], size=20, bold=True, border=_NO_BORDER)
    layout.field(2, 1, 4, "设计与开发异常确认及改进记录表", size=24, bold=True, border=_NO_BORDER)
    layout.field(3, 1, 1, "产品型号：", size=16, bold=True, border=_NO_BORDER)
    layout.field(3, 2, 3, format_models_inline(header), size=14 if multiple else 16,
                 bold=True, border=_NO_BORDER, min_height=32 if multiple else None, wrap_words=True)
    layout.field(3, 4, 4, _label("日期", feedback["date"]), size=16, bold=True,
                 align="left", border=_NO_BORDER, min_height=32)
    for column, label in enumerate(("序号", "工序", "异常描述", "签名"), 1):
        layout.field(4, column, column, label, size=15, bold=True, fill=_SECTION_FILL)
    layout.field(5, 1, 1, "1.生产部异常反馈", end_row=13, size=18, bold=True, fill=_LABEL_FILL)
    for row, item in enumerate(feedback["items"], 5):
        layout.field(row, 2, 2, item["process"], size=14, bold=True, fill=_LABEL_FILL, min_height=38)
        layout.field(row, 3, 3, item["description"], size=13, min_height=38)
        layout.field(row, 4, 4, item["signature"], size=13, min_height=38)
    for row, label, field, date in (
        (14, "样品组分析对策", "sample_countermeasure", ""),
        (15, "工艺组分析对策", "process_countermeasure", ""),
        (16, "设计工程师回复改善对策", "design_countermeasure", "design_date"),
        (17, "结论", "conclusion", "conclusion_date"),
    ):
        layout.field(row, 1, 1, row - 12, size=14, bold=True, fill=_LABEL_FILL, min_height=40)
        if date:
            layout.field(row, 2, 2, label, size=14, bold=True, fill=_LABEL_FILL, min_height=40)
            layout.field(row, 3, 3, feedback[field], size=14, bold=True, align="left", min_height=40)
            layout.field(row, 4, 4, _label("改善日期", feedback[date]), size=14, bold=True,
                         align="left", min_height=40)
        else:
            layout.field(row, 2, 3, _label(label, feedback[field]), size=14, bold=True, fill=_LABEL_FILL,
                         align="left", min_height=44)
            layout.field(row, 4, 4)
    layout._outline(4, 1, 17, 4)
    layout.set_height(18, 34)
    layout.field(18, 1, 1, "结案签名", size=14, bold=True, border=_NO_BORDER)
    for column, label, field in ((2, "设计", "sign_design"), (3, "工艺", "sign_process"),
                                 (4, "审核", "sign_review")):
        layout.field(18, column, column, _label(label, feedback[field]), size=14, bold=True,
                     align="left", border=_NO_BORDER)
    layout.print_area(18)


def _inherit_coverlay_dimensions(bom_items):
    soft_bom = next((item for item in bom_items if item["material_type_key"] == "soft_board"), None)
    if soft_bom is None:
        return
    for item in bom_items:
        if item["material_type_key"] in ("top_coverlay", "bottom_coverlay"):
            for key in ("panel_size", "unit_usage"):
                if not item[key].strip():
                    item[key] = soft_bom[key]


def export_excel(value, file_path):
    doc = normalize_document(value)
    _inherit_coverlay_dimensions(doc["bom_items"])
    path = Path(file_path)
    if path.suffix.lower() != ".xlsx":
        raise MiError("Excel 导出文件名必须以 .xlsx 结尾")
    book = Workbook()
    temp = None
    try:
        book.active.title = "变更履历表"
        _revision_sheet(book.active, doc)
        _mi_sheet(book.create_sheet("MI"), doc)
        _aux_sheet(book.create_sheet("辅料"), doc)
        _feedback_sheet(book.create_sheet("异常反馈单"), doc)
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
        book.close()
        if temp is not None:
            temp.unlink(missing_ok=True)
    return str(path)
