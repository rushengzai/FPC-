from __future__ import annotations

import math
import os
import unicodedata
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import IllegalCharacterError
from openpyxl.worksheet.pagebreak import Break
from openpyxl.worksheet.page import PageMargins

from .models import MiError, normalize_document
from .synthesizer import render_model


_MI_WIDTHS = (5, 14.88, 14.63, 6.13, 10.38, 8.88, 12.5) + (11.5,) * 8
_AUX_WIDTHS = (6.75, 5.75, 3.5, 10, 7.75, 4.875, 9, 7.5, 9, 9, 9, 9, 9, 9, 6.625, 7.375)
_AUX_MARGINS = PageMargins(left=0.34, right=0.20, top=0.98, bottom=0.98,
                           header=0.51, footer=0.51)
_AUX_SCALE = 66
# 在模板比例下预留页内余量，减少打印机非打印区和取整对分页的影响。
_AUX_PAGE_HEIGHT = (297 / 25.4 - _AUX_MARGINS.top - _AUX_MARGINS.bottom) * 72 / 0.66 - 36
_THIN = Side(style="thin", color="000000")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _text_height(value, width, font_size):
    limit = max(1, (width - 1) * 10 / font_size)
    lines = 0
    for line in str(value).splitlines() or [""]:
        units = sum(2 if unicodedata.east_asian_width(char) in ("W", "F", "A") else 1
                    for char in line)
        lines += max(1, math.ceil(units / limit))
    return max(18, lines * (font_size + 4) + 4)


class _Sheet:
    def __init__(self, sheet, widths, scale, margins=None):
        self.sheet = sheet
        self.widths = widths
        self.height = {}
        for column, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(column)].width = width
        sheet.sheet_view.showGridLines = False
        sheet.sheet_properties.pageSetUpPr.fitToPage = False
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.page_setup.orientation = sheet.ORIENTATION_PORTRAIT
        sheet.page_setup.scale = scale
        if margins is not None:
            sheet.page_margins = margins

    def field(self, row, first, last, value="", *, end_row=None, left=False,
              bold=False, size=10, highlight=False):
        cell = self.sheet.cell(row, first)
        if isinstance(value, str):
            if len(value) > 32767:
                raise MiError(f"{self.sheet.title} 第 {row} 行文字超过 Excel 单元格容量")
            cell.value = value
            cell.data_type = "s"
        else:
            cell.value = value
        cell.font = Font(name="宋体", size=size, bold=bold or highlight,
                         color="9C0006" if highlight else "000000")
        cell.alignment = Alignment(horizontal="left" if left else "center",
                                   vertical="center", wrap_text=True)
        cell.border = _BORDER
        end_row = end_row or row
        if first != last or end_row != row:
            self.sheet.merge_cells(start_row=row, start_column=first,
                                   end_row=end_row, end_column=last)
        needed = _text_height(value, sum(self.widths[first - 1:last]), size)
        per_row = needed / (end_row - row + 1)
        if per_row > 409.5:
            raise MiError(f"{self.sheet.title} 第 {row} 行文字过长，无法完整打印")
        for index in range(row, end_row + 1):
            self.set_height(index, max(self.height.get(index, 0), per_row))

    def set_height(self, row, height):
        self.height[row] = height
        self.sheet.row_dimensions[row].height = height

    def print_area(self, end):
        last = get_column_letter(len(self.widths))
        self.sheet.print_area = f"A1:{last}{end}"


def _label(name, value):
    return f"{name}：{value}"


def _joined(*values):
    return "\n".join(value for value in values if value)


def _revision_sheet(sheet, doc):
    layout = _Sheet(sheet, (22.5,) * 6, 59)
    header = doc["header"]
    layout.field(1, 1, 6, header["company_name"], size=16, bold=True)
    layout.field(2, 1, 6, "变更履历表", end_row=3, size=16, bold=True)
    layout.field(4, 1, 1, "厂内料号:")
    layout.field(4, 2, 6, header["model_no"], bold=True)
    for first, last, label in ((1, 1, "版本"), (2, 4, "变更内容"),
                               (5, 5, "设计"), (6, 6, "备注")):
        layout.field(5, first, last, label, bold=True)
    revisions = doc["revisions"]
    end = 6 + max(15, len(revisions))
    for row in range(6, end):
        revision = revisions[row - 6] if row - 6 < len(revisions) else {}
        for first, last, key in ((1, 1, "version"), (2, 4, "content"),
                                 (5, 5, "designer"), (6, 6, "remark")):
            layout.field(row, first, last, revision.get(key, ""), left=first in (2, 6))
    layout.field(end, 1, 3, _label("拟制", header["author"]), left=True)
    layout.field(end, 4, 6, _label("审核", header["reviewer"]), left=True)
    layout.print_area(end)


def _mi_header(layout, header):
    layout.field(1, 1, 15, header["company_name"], end_row=2, size=18, bold=True)
    for first, last, value in (
        (1, 2, header["customer_level"]), (3, 7, ""), (8, 8, header["stage"]),
        (9, 12, "流  程  卡"), (13, 14, header["board_type"]), (15, 15, header["rohs_hf"]),
    ):
        layout.field(3, first, last, value, bold=True)
    for row, fields in (
        (4, ((1, 2, "生产型号："), (3, 8, header["model_no"]),
             (9, 11, _label("批号", header["lot_no"])), (12, 15, _label("卡号", header["card_no"])))),
        (5, ((1, 5, _label("订单数量", header["order_qty"])),
             (6, 11, _label("客户名称", header["customer_name"])),
             (12, 14, _label("客户编码", header["customer_code"])), (15, 15, header["batch_type"]))),
        (6, ((1, 5, _label("下料数量", header["cut_qty"])),
             (6, 8, _label("交货数量", header["delivery_qty"])),
             (9, 11, _label("下单日期", header["order_date"])),
             (12, 15, _label("交货日期", header["delivery_date"])))),
    ):
        for first, last, value in fields:
            layout.field(row, first, last, value, left=True, bold=(row == 4 and first == 3))


def _mi_bom(layout, doc):
    layout.field(7, 1, 15, "原物料清单（BOM）", bold=True)
    for first, last, label in (
        (1, 2, ""), (3, 6, "材料名称"), (7, 7, "型  号"), (8, 9, "生产板尺寸"),
        (10, 11, "单元数/PNL"), (12, 12, "备注"), (13, 15, "变更履历"),
    ):
        layout.field(8, first, last, label, bold=True)
    bom, revisions = doc["bom_items"], doc["revisions"]
    rows = max(len(bom), len(revisions) + 1, 4)
    for index in range(rows):
        row = 9 + index
        item = bom[index] if index < len(bom) else {}
        for first, last, value in (
            (1, 2, item.get("display_name", "")), (3, 6, item.get("material_name", "")),
            (7, 7, _joined(item.get("spec_type", ""), item.get("thickness", ""))),
            (8, 9, item.get("panel_size", "")), (10, 11, item.get("unit_usage", "")),
            (12, 12, item.get("remark", "")),
        ):
            layout.field(row, first, last, value, left=first in (3, 12))
        if index == 0:
            layout.field(row, 13, 13, "版本", bold=True)
            layout.field(row, 14, 15, "变更内容", bold=True)
        else:
            revision = revisions[index - 1] if index <= len(revisions) else {}
            layout.field(row, 13, 13, revision.get("version", ""))
            layout.field(row, 14, 15, revision.get("content", ""), left=True)
    return 9 + rows


def _process_header(layout, row):
    layout.field(row, 1, 15, "主件流程（以下软板为主件）", bold=True)
    top, bottom = row + 1, row + 2
    for first, last, label in (
        (1, 1, "序号"), (2, 2, "工艺流程"), (3, 7, "工艺说明"), (12, 12, "日期"),
        (13, 13, "操作员"), (14, 14, "首件确认"), (15, 15, "备注"),
    ):
        layout.field(top, first, last, label, end_row=bottom, bold=True)
    layout.field(top, 8, 9, "交接数量", bold=True)
    layout.field(top, 10, 11, "交接时间", bold=True)
    for col, label in enumerate(("接收", "转出", "接收", "转出"), 8):
        layout.field(bottom, col, col, label)


def _process_row(layout, row, step, model_no, highlight):
    description, suffix, extra, remark = (
        render_model(step[key], model_no) for key in ("description", "file_suffix", "extra_param", "remark")
    )
    if step["model_placeholder"]:
        layout.field(row, 3, 4, description, left=True, highlight=highlight)
        layout.field(row, 5, 5, model_no)
        layout.field(row, 6, 6, suffix)
        layout.field(row, 7, 7, extra, highlight=highlight)
    else:
        layout.field(row, 3, 7, _joined(description, suffix, extra), left=True, highlight=highlight)
    for column in range(8, 15):
        layout.field(row, column, column)
    layout.field(row, 15, 15, remark, left=True, highlight=highlight)


def _mi_sheet(sheet, doc):
    layout = _Sheet(sheet, _MI_WIDTHS, 59,
                    PageMargins(left=0.15, right=0.15, top=0.15, bottom=0.15, header=0, footer=0))
    header = doc["header"]
    _mi_header(layout, header)
    row = _mi_bom(layout, doc)
    _process_header(layout, row)
    row += 3
    for step in doc["process_steps"]:
        sub_rows = step["sub_rows"]
        end_row = row + len(sub_rows)
        layout.field(row, 1, 1, step["seq_no"], end_row=end_row)
        layout.field(row, 2, 2, step["name"], end_row=end_row)
        _process_row(layout, row, step, header["model_no"], step["is_customer_highlight"])
        for index, sub in enumerate(sub_rows, 1):
            _process_row(layout, row + index, sub, header["model_no"], step["is_customer_highlight"])
        row = end_row + 1
    for first, last, label, key in (
        (1, 3, "编制", "author"), (4, 8, "日期", "author_date"), (9, 11, "审核", "reviewer"),
        (12, 13, "核准", "approver"), (14, 15, "文件编号", "doc_code"),
    ):
        layout.field(row, first, last, _label(label, header[key]), left=True)
    layout.print_area(row)


def _aux_card(layout, row, card, bom, header):
    for offset, fields in (
        (0, ((1, 3, header["model_no"]), (4, 5, card["title"]), (6, 7, "LOT卡"),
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
            layout.field(row + offset, first, last, value, bold=offset == 0 and first < 8)
    top, bottom = row + 4, row + 5
    for first, last, label in (
        (1, 1, "NO."), (2, 3, "工序"), (4, 8, "特指工艺条件"),
        (13, 13, "日期"), (14, 14, "操作员"), (15, 15, "检验员"), (16, 16, "备注"),
    ):
        layout.field(top, first, last, label, end_row=bottom, bold=True)
    layout.field(top, 9, 10, "交接数量", bold=True)
    layout.field(top, 11, 12, "交接时间", bold=True)
    for column, label in enumerate(("接受", "转出", "接受", "转出"), 9):
        layout.field(bottom, column, column, label)

    def line(number, name, conditions):
        layout.field(row, 1, 1, number)
        layout.field(row, 2, 3, name)
        for first, last, value in conditions:
            layout.field(row, first, last, value, left=True)
        for column in range(9, 17):
            layout.field(row, column, column)

    row += 6
    material = _joined(bom["material_name"], " ".join(filter(None, (bom["spec_type"], bom["thickness"]))))
    line(1, "备料", ((4, 8, material),))
    row += 1
    line(2, "开料", ((4, 6, _label("开料尺寸", bom["panel_size"])), (7, 8, bom["unit_usage"])))
    row += 1
    for third in card["third_steps"] or [{"op_type": "", "file_or_mold": "", "orientation": ""}]:
        line(3, third["op_type"], ((4, 4, "使用："), (5, 6, header["model_no"]),
                                   (7, 7, third["file_or_mold"]), (8, 8, third["orientation"])))
        row += 1
    assembly = "装配" if bom["material_type_key"] in ("pi_stiffener", "fr4_stiffener") else "贴合"
    line(4, assembly, ((4, 8, ""),))
    row += 1
    layout.field(row, 1, 16, _label("其它特别注意事项", card["special_note"]), left=True)
    return row


def _aux_sheet(sheet, doc):
    layout = _Sheet(sheet, _AUX_WIDTHS, _AUX_SCALE, _AUX_MARGINS)
    header = doc["header"]
    layout.field(1, 1, 16, header["company_name"], end_row=2, size=16, bold=True)
    heading_height = sum(layout.height.values())
    bom_by_uid = {item["uid"]: item for item in doc["bom_items"] if item["has_lot_card"]}
    cards = [card for card in doc["aux_cards"] if card["bom_uid"] in bom_by_uid]
    if not cards:
        layout.field(3, 1, 16, "本次产品无辅料 LOT 卡")
        layout.print_area(3)
        return
    sheet.print_title_rows = "1:2"
    row, previous_end = 3, 2
    page_height, page_count = heading_height, 0
    for card in cards:
        end = _aux_card(layout, row, card, bom_by_uid[card["bom_uid"]], header)
        height = sum(layout.height[index] for index in range(row, end + 1))
        if heading_height + 8 + height > _AUX_PAGE_HEIGHT:
            raise MiError(f"辅料卡「{card['title']}」内容超出一页，请精简加工工序或注意事项")
        if page_count == 3 or page_height + height > _AUX_PAGE_HEIGHT:
            sheet.row_breaks.append(Break(id=previous_end, max=15))
            page_height, page_count = heading_height + 8, 0
        layout.set_height(end + 1, 8)
        page_count += 1
        page_height += height + 8
        row, previous_end = end + 2, end
    layout.print_area(previous_end)


def _feedback_sheet(sheet, doc):
    layout = _Sheet(sheet, (10.5, 16.88, 54.63, 19.13), 79)
    header, feedback = doc["header"], doc["feedback"]
    layout.field(1, 1, 4, header["company_name"], size=16, bold=True)
    layout.field(2, 1, 4, "设计与开发异常确认及改进记录表", size=14, bold=True)
    layout.field(3, 1, 1, "产品型号：")
    layout.field(3, 2, 2, header["model_no"])
    layout.field(3, 3, 3)
    layout.field(3, 4, 4, _label("日期", feedback["date"]))
    for column, label in enumerate(("序号", "工序", "异常描述", "签名"), 1):
        layout.field(4, column, column, label, bold=True)
    layout.field(5, 1, 1, "1.生产部异常反馈", end_row=13, bold=True)
    for row, item in enumerate(feedback["items"], 5):
        for column, key in enumerate(("process", "description", "signature"), 2):
            layout.field(row, column, column, item[key], left=column == 3)
        layout.set_height(row, max(24, layout.height[row]))
    for row, label, field, date in (
        (14, "样品组分析对策", "sample_countermeasure", ""),
        (15, "工艺组分析对策", "process_countermeasure", ""),
        (16, "设计工程师回复改善对策", "design_countermeasure", "design_date"),
        (17, "结论", "conclusion", "conclusion_date"),
    ):
        layout.field(row, 1, 1, row - 12)
        if date:
            layout.field(row, 2, 2, label)
            layout.field(row, 3, 3, feedback[field], left=True)
            layout.field(row, 4, 4, _label("改善日期", feedback[date]), left=True)
        else:
            layout.field(row, 2, 3, _label(label, feedback[field]), left=True)
            layout.field(row, 4, 4)
        layout.set_height(row, max(32, layout.height[row]))
    layout.field(18, 1, 1, "结案签名")
    for column, label, field in ((2, "设计", "sign_design"), (3, "工艺", "sign_process"),
                                 (4, "审核", "sign_review")):
        layout.field(18, column, column, _label(label, feedback[field]), left=True)
    layout.print_area(18)


def export_excel(value, file_path):
    doc = normalize_document(value)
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
