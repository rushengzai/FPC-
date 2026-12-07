from __future__ import annotations

import json
import re
from datetime import datetime
from string import Formatter
from typing import TypedDict
from uuid import uuid4

from app_common import MI_EDITION_GENERIC, MI_EDITION_XYTD, MI_EDITIONS


class MiError(ValueError):
    """可直接显示在界面上的 MI 业务错误。"""


class TemplateSchema(TypedDict):
    version: int
    name: str
    source_file_name: str
    header_fields: list
    bom_table: dict
    flow_table: dict


HEADER_DEFAULTS = {
    "company_name": "深圳市鑫盈通达电子科技有限公司",
    "model_no": "", "board_type": "", "customer_code": "", "customer_name": "",
    "customer_level": "", "stage": "样  品", "batch_type": "首批",
    "rohs_hf": "RoHS         HF无卤", "lot_no": "", "card_no": "",
    "order_qty": "", "cut_qty": "", "delivery_qty": "", "order_date": "",
    "delivery_date": "", "author": "", "author_date": "", "reviewer": "",
    "approver": "", "doc_code": "XYTD-QW-BD-68",
}
_GENERIC_HEADER_DEFAULTS = dict.fromkeys(HEADER_DEFAULTS, "")
FEEDBACK_PROCESSES = ("钻孔", "电镀", "曝光+蚀刻", "贴合+压合", "丝印",
                      "冲切", "装配", "电测", "品检")
FEEDBACK_FIELDS = (
    "date", "sample_countermeasure", "process_countermeasure",
    "design_countermeasure", "design_date", "conclusion", "conclusion_date",
    "sign_design", "sign_process", "sign_review",
)
STEP_FIELDS = ("description", "file_suffix", "extra_param", "remark")
_DESC_ALIGNS = ("left", "center", "right")
THIRD_STEP_FIELDS = ("op_type", "file_or_mold", "orientation")
RULE_FIELDS = {"description", "extra_param", "remark"}
_TEMPLATE_INPUT_TYPES = ("text", "multiline", "auto_seq", "dict")
_HEADER_ROLES = ("custom", "model_no", "customer_code", "board_type")
_BOM_ROLES = ("custom", "seq_no", "material_name", "material_type")
_FLOW_ROLES = ("custom", "seq_no", "step_name")
_CELL_ADDRESS = re.compile(r"[A-Za-z]{1,3}[1-9][0-9]*")


def new_id():
    return str(uuid4())


def timestamp():
    return datetime.now().isoformat(timespec="microseconds")


def json_text(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def parse_json(raw, label):
    try:
        def invalid_constant(value):
            raise ValueError(value)
        return json.loads(raw, parse_constant=invalid_constant)
    except (TypeError, ValueError, RecursionError) as exc:
        raise MiError(f"{label}不是有效的 JSON") from exc


def mapping(value, label):
    if not isinstance(value, dict):
        raise MiError(f"{label}必须为对象")
    return value


def array(value, label):
    if not isinstance(value, list):
        raise MiError(f"{label}必须为列表")
    return value


def string(value, label):
    if not isinstance(value, str):
        raise MiError(f"{label}必须为文本")
    return value


def required(value, label):
    value = string(value, label).strip()
    if not value:
        raise MiError(f"{label}不能为空")
    return value


def integer(value, label):
    if type(value) is not int or not -(2 ** 63) <= value < 2 ** 63:
        raise MiError(f"{label}必须为整数")
    return value


def boolean(value, label):
    if type(value) is not bool:
        raise MiError(f"{label}必须为是或否")
    return value


def text_fields(row, fields):
    return {key: string(row.get(key, ""), key) for key in fields}


def rows(row, key, normalize):
    return [normalize(item) for item in array(row.get(key, []), key)]


def identifier(row, key="id"):
    value = string(row.get(key, ""), key).strip()
    return value or new_id()


def normalize_custom_fields(value, label="自定义字段") -> dict:
    if value is None:
        return {}
    fields = {}
    for raw_key, raw_value in mapping(value, label).items():
        key = required(raw_key, f"{label}键")
        if key in fields:
            raise MiError(f"{label}键重复：{key}")
        fields[key] = string(raw_value, f"{label}「{key}」的值")
    return fields


def normalize_header(value, *, edition=MI_EDITION_XYTD):
    row = mapping(value, "单据表头")
    defaults = _GENERIC_HEADER_DEFAULTS if edition == MI_EDITION_GENERIC else HEADER_DEFAULTS
    result = {key: string(row.get(key, default), key) for key, default in defaults.items()}
    result["model_no"] = result["model_no"].strip()
    result["customer_code"] = result["customer_code"].strip()
    result["board_type"] = result["board_type"].strip()
    shared_models = []
    seen = {result["model_no"]}
    for raw in array(row.get("shared_models", []), "共用型号列表"):
        item = mapping(raw, "共用型号")
        model = string(item.get("model_no", ""), "共用生产型号").strip()
        customer = string(item.get("customer_name", ""), "共用客户名称").strip()
        if not model:
            if customer:
                raise MiError("共用型号的生产型号不能为空")
            continue
        if model not in seen:
            shared_models.append({"model_no": model, "customer_name": customer})
            seen.add(model)
    result["shared_models"] = shared_models
    result["custom_fields"] = normalize_custom_fields(row.get("custom_fields"))
    return result


def _header_values(header, field):
    values = [row.get(field, "").strip() for row in [header, *header.get("shared_models", [])]]
    return list(dict.fromkeys(filter(None, values)))


def header_models(header):
    return _header_values(header, "model_no")


def header_customers(header):
    return _header_values(header, "customer_name")


def format_models_inline(header):
    return " / ".join(header_models(header))


def format_models_stacked(header):
    return "\n".join(header_models(header))


def format_customers_inline(header):
    return " / ".join(header_customers(header))


def normalize_bom(value):
    row = mapping(value, "BOM 物料")
    result = text_fields(row, (
        "material_type_key", "display_name", "material_name", "spec_type",
        "thickness", "panel_size", "unit_usage", "remark", "material_id",
    ))
    result["material_id"] = result["material_id"].strip()
    result["uid"] = identifier(row, "uid")
    for key in ("is_custom_material", "has_lot_card"):
        result[key] = boolean(row.get(key, False), key)
    index = integer(row.get("instance_index", 1), "物料份数序号")
    if index < 1:
        raise MiError("物料份数序号必须大于零")
    result["instance_index"] = index
    result["custom_fields"] = normalize_custom_fields(row.get("custom_fields"))
    return result


def normalize_bom_items(value):
    items = [normalize_bom(row) for row in array(value, "BOM 物料列表")]
    if len({item["uid"] for item in items}) != len(items):
        raise MiError("BOM 物料标识重复")
    return items


def normalize_desc_segments(value):
    if value is None:
        return []
    result = []
    for entry in array(value, "工艺说明对齐片段"):
        segment = mapping(entry, "工艺说明对齐片段")
        text = string(segment.get("text"), "工艺说明片段文字")
        align = segment.get("align", "center")
        if align not in _DESC_ALIGNS:
            raise MiError("工艺说明对齐方式仅支持左对齐、居中或右对齐")
        if text.strip():
            result.append({"text": text, "align": align})
    return result


def _segments_cover_description(description, segments):
    cursor = 0
    for segment in segments:
        text = segment["text"]
        pos = description.find(text, cursor)
        if pos == -1 or description[cursor:pos].strip():
            return False
        cursor = pos + len(text)
    return not description[cursor:].strip()


def _step_fields(value):
    row = mapping(value, "工序")
    result = {
        **text_fields(row, STEP_FIELDS),
        "desc_segments": normalize_desc_segments(row.get("desc_segments")),
        "model_placeholder": boolean(row.get("model_placeholder", False), "型号占位"),
        "custom_fields": normalize_custom_fields(row.get("custom_fields")),
    }
    segments = result["desc_segments"]
    if segments:
        if not result["description"].strip():
            result["description"] = "\n".join(segment["text"] for segment in segments)
        elif not _segments_cover_description(result["description"], segments):
            result["desc_segments"] = []
    return result


def normalize_step(value, template=False, preserve_legacy_origin=False):
    row = mapping(value, "主工序")
    sub_rows = []
    for sub in array(row.get("sub_rows", []), "工序子行"):
        normalized = _step_fields(sub)
        if not template:
            normalized["uid"] = identifier(sub, "uid")
        sub_rows.append(normalized)

    result = {
        **_step_fields(row),
        **text_fields(row, ("name", "anchor_key", "source_module_id", "source_binding_origin")),
        "is_customer_highlight": boolean(row.get("is_customer_highlight", False), "客户高亮"),
        "sub_rows": sub_rows,
    }
    if not template:
        result["uid"] = identifier(row, "uid")
        # 旧单据缺少来源字段，换料预检依靠该标记识别历史工序。
        if preserve_legacy_origin and "source_binding_origin" not in row:
            del result["source_binding_origin"]
    return result


def normalize_third_step(value):
    return text_fields(mapping(value, "辅料加工工序"), THIRD_STEP_FIELDS)


def normalize_aux(value):
    row = mapping(value, "辅料 LOT 卡")
    return {
        **text_fields(row, ("bom_uid", "title", "code", "pi_ad_spec", "special_note")),
        "uid": identifier(row, "uid"),
        "third_steps": rows(row, "third_steps", normalize_third_step),
    }


def normalize_feedback(value):
    row = mapping(value, "异常反馈单")
    items = rows(row, "items", lambda item: text_fields(
        mapping(item, "异常反馈工序"), ("process", "description", "signature")))
    by_process = {item["process"]: item for item in items}
    return {
        **text_fields(row, FEEDBACK_FIELDS),
        "items": [by_process.get(name, {"process": name, "description": "", "signature": ""})
                  for name in FEEDBACK_PROCESSES],
    }


def resequence_steps(value, preserve_legacy_origin=True):
    result = []
    for seq_no, raw in enumerate(array(value, "主工序列表"), 1):
        step = normalize_step(raw, preserve_legacy_origin=preserve_legacy_origin)
        step["seq_no"] = seq_no
        result.append(step)
    return result


def normalize_document(value, preserve_legacy_origin=False, *, edition=MI_EDITION_XYTD):
    row = mapping(value, "MI 单据")
    header = normalize_header(row.get("header", {}), edition=edition)
    required(header["model_no"], "生产型号")
    return {
        **text_fields(row, ("id", "created_at", "updated_at")),
        "header": header,
        "bom_items": normalize_bom_items(row.get("bom_items", [])),
        "process_steps": resequence_steps(row.get("process_steps", []), preserve_legacy_origin),
        "aux_cards": rows(row, "aux_cards", normalize_aux),
        "revisions": rows(row, "revisions", lambda item: text_fields(
            mapping(item, "变更履历"), ("version", "content", "designer", "remark"))),
        "feedback": normalize_feedback(row.get("feedback", {})),
        "version": string(row.get("version", "A0"), "版本"),
    }


def one_of(value, choices, label):
    value = string(value, label)
    if value not in choices:
        raise MiError(f"{label}无效")
    return value


def normalize_mi_edition(value):
    return one_of(value, MI_EDITIONS, "MI 版本")


def _positive_integer(value, label):
    value = integer(value, label)
    if value < 1:
        raise MiError(f"{label}必须大于零")
    return value


def _template_fields(value, label, roles, *, header=False):
    keys, seen_roles = set(), set()
    result = []
    for item in array(value, label):
        row = mapping(item, label)
        key = string(row.get("key", ""), f"{label}键").strip()
        if not key:
            prefix = "hdr" if header else "col"
            key = f"{prefix}_{new_id()[:8]}"
        role = one_of(row.get("role"), roles, f"{label}角色")
        if key in keys:
            raise MiError(f"{label}键重复：{key}")
        if role != "custom" and role in seen_roles:
            raise MiError(f"{label}角色重复：{role}")
        keys.add(key)
        seen_roles.add(role)
        field = {
            "key": key,
            "label": required(row.get("label", ""), f"{label}名称"),
            "role": role,
            "input_type": one_of(row.get("input_type"), _TEMPLATE_INPUT_TYPES, f"{label}输入类型"),
            "dict_key": string(row.get("dict_key", ""), f"{label}词典键"),
        }
        if header:
            cell = string(row.get("cell"), "表头单元格")
            if not _CELL_ADDRESS.fullmatch(cell):
                raise MiError(f"无效的表头单元格坐标：{cell}")
            field.update(sheet=string(row.get("sheet", ""), "表头工作表"), cell=cell.upper())
        else:
            field["col"] = _positive_integer(row.get("col"), f"{label}列号")
        result.append(field)
    return result


def _template_table(value, label, roles):
    row = mapping(value, label)
    return {
        "enabled": boolean(row.get("enabled"), f"{label}是否启用"),
        "sheet": string(row.get("sheet", ""), f"{label}工作表"),
        "start_row": _positive_integer(row.get("start_row"), f"{label}起始行"),
        "template_rows": _positive_integer(row.get("template_rows"), f"{label}模板行数"),
        "columns": _template_fields(row.get("columns", []), f"{label}列", roles),
    }


def normalize_template_schema(value) -> TemplateSchema:
    row = mapping(value, "Excel 模板契约")
    flow_table = _template_table(row.get("flow_table"), "流程表", _FLOW_ROLES)
    if flow_table["enabled"] and not any(col["role"] == "step_name" for col in flow_table["columns"]):
        raise MiError("启用的流程表必须包含 step_name（工序名称）列")
    return {
        "version": _positive_integer(row.get("version", 1), "模板契约版本"),
        "name": required(row.get("name", ""), "模板名称"),
        "source_file_name": string(row.get("source_file_name", ""), "模板源文件名"),
        "header_fields": _template_fields(row.get("header_fields", []), "表头字段", _HEADER_ROLES, header=True),
        "bom_table": _template_table(row.get("bom_table"), "BOM 表", _BOM_ROLES),
        "flow_table": flow_table,
    }


def _sorted_record(row):
    return {"sort_order": integer(row.get("sort_order", 0), "排序号")}


def _material_type(row):
    allow_multiple = boolean(row.get("allow_multiple", False), "允许多份")
    count = integer(row.get("default_count", 0), "默认份数")
    if count < 0 or (count > 1 and not allow_multiple):
        raise MiError("默认份数超出物料类型允许范围")
    record = {
        "key": string(row.get("key", ""), "物料类型键").strip() or f"mat_{new_id()[:8]}",
        "name": required(row.get("name", ""), "物料类型名称"),
        "allow_multiple": allow_multiple,
        "default_count": count,
        "has_lot_card": boolean(row.get("has_lot_card", False), "生成 LOT 卡"),
        **text_fields(row, (
            "default_third_op", "default_file_pattern", "default_single_file",
            "default_orientation", "default_pi_ad", "default_panel_size", "default_unit_usage",
        )),
        "default_third_steps": rows(row, "default_third_steps", normalize_third_step),
        **_sorted_record(row),
    }
    for pattern in [record["default_file_pattern"]] + [
            step["file_or_mold"] for step in record["default_third_steps"]]:
        try:
            fields = list(Formatter().parse(pattern))
        except ValueError as exc:
            raise MiError("默认加工文件模板无效，请使用 {n} 表示份数序号") from exc
        if any(field not in (None, "n") or spec or conversion
               for _, field, spec, conversion in fields):
            raise MiError("默认加工文件模板无效，请使用 {n} 表示份数序号")
    return record


def _material_group(row):
    return {
        "id": identifier(row),
        "material_type_key": required(row.get("material_type_key", ""), "物料类型键"),
        "name": required(row.get("name", ""), "材料分组名称"),
        **_sorted_record(row),
    }


def _material(row):
    return {
        "id": identifier(row),
        "material_type_key": required(row.get("material_type_key", ""), "物料类型键"),
        "name": required(row.get("name", ""), "材料名称"),
        "group_id": string(row.get("group_id", ""), "材料分组标识").strip(),
        **text_fields(row, ("default_spec", "default_thickness")),
        **_sorted_record(row),
        "custom_fields": normalize_custom_fields(row.get("custom_fields")),
    }


def _param_category(row):
    keywords = row.get("keywords", [])
    if isinstance(keywords, str):
        keywords = re.split(r"[\s,，、;；]+", keywords)
    words = (string(word, "触发关键词").strip() for word in array(keywords, "触发关键词"))
    return {
        "key": string(row.get("key", ""), "下拉种类标识").strip() or f"dict_{new_id()[:8]}",
        "label": required(row.get("label", ""), "下拉种类名称"),
        "keywords": list(dict.fromkeys(word for word in words if word)),
        "is_builtin": boolean(row.get("is_builtin", False), "系统内置标记"),
        **_sorted_record(row),
    }


def _param(row):
    return {
        "id": identifier(row),
        "dict_key": required(row.get("dict_key", ""), "参数字典键"),
        "value": required(row.get("value", ""), "参数值"),
        **_sorted_record(row),
    }


def _module(row, scope):
    steps = rows(row, "steps", lambda step: normalize_step(step, template=True))
    if not steps:
        raise MiError("工艺模块至少需要一道工序")
    anchor = string(row.get("anchor_key", ""), "模块锚点")
    if anchor and not steps[0]["anchor_key"]:
        steps[0]["anchor_key"] = anchor
    return {
        "id": identifier(row),
        "name": required(row.get("name", ""), "工艺模块名称"),
        "category": string(row.get("category", ""), "工艺模块分类"),
        "anchor_key": anchor,
        "steps": steps,
        "scope": scope,
        **_sorted_record(row),
    }


def _fallback_anchors(value, primary):
    candidates = array([] if value is None else value, "备选参照工序")
    seen = {primary}
    anchors = []
    for item in candidates:
        row = mapping(item, "备选参照工序")
        key = string(row.get("anchor_key", ""), "备选参照工序").strip()
        if not key:
            continue
        position = one_of(string(row.get("insert_position", ""), "备选插入位置").strip() or "before",
                          ("before", "after"), "备选插入位置")
        occurrence = one_of(string(row.get("anchor_occurrence", ""), "备选锚点命中顺序").strip() or "first",
                            ("first", "last"), "备选锚点命中顺序")
        anchor = (key, position, occurrence)
        if anchor not in seen:
            seen.add(anchor)
            anchors.append({"anchor_key": key, "insert_position": position, "anchor_occurrence": occurrence})
            if len(anchors) > 5:
                raise MiError("备选参照工序最多支持 5 个")
    return anchors


def _binding(row):
    scope = string(row.get("scope_type", ""), "工序绑定范围").strip() or "type"
    scope = one_of(scope, ("type", "group", "material"), "工序绑定范围")
    target = string(row.get("target_id", ""), "绑定目标标识").strip()
    if scope != "type":
        required(target, "绑定目标标识")
    position = one_of(row.get("insert_position", "after"), ("before", "after"), "物料插入位置")
    anchor_key = string(row.get("anchor_key", ""), "物料插入锚点")
    occurrence = one_of(string(row.get("anchor_occurrence", ""), "锚点命中顺序").strip() or "first",
                        ("first", "last"), "锚点命中顺序")
    return {
        "id": identifier(row),
        "material_type_key": required(row.get("material_type_key", ""), "物料类型键"),
        "module_id": required(row.get("module_id", ""), "工艺模块标识"),
        "scope_type": scope,
        "target_id": "" if scope == "type" else target,
        "board_type": string(row.get("board_type", ""), "适用板类").strip(),
        "insert_position": position,
        "anchor_key": anchor_key,
        "anchor_occurrence": occurrence,
        "fallback_anchors": _fallback_anchors(row.get("fallback_anchors"), (anchor_key, position, occurrence)),
        **_sorted_record(row),
    }


def _framework(row):
    return {
        "board_type": required(row.get("board_type", ""), "板类"),
        "display_name": required(row.get("display_name", ""), "框架名称"),
        "is_default": boolean(row.get("is_default", False), "默认框架"),
        "module_ids": rows(row, "module_ids", lambda item: required(item, "工艺模块标识")),
    }


def _rule_action(value):
    row = mapping(value, "客户规则动作")
    action = one_of(row.get("action", ""), ("insert_module", "append_note", "override_param"),
                    "客户规则动作")
    result = {
        "uid": identifier(row, "uid"),
        "action": action,
        "anchor_key": required(row.get("anchor_key", ""), "客户规则锚点"),
        "position": one_of(row.get("position", "after"), ("before", "after"), "客户规则插入位置"),
        "module_id": string(row.get("module_id", ""), "工艺模块标识"),
        "target_field": string(row.get("target_field", ""), "客户规则目标字段") or "remark",
        "text_payload": string(row.get("text_payload", ""), "客户规则内容"),
    }
    if action == "insert_module":
        required(result["module_id"], "工艺模块标识")
    elif result["target_field"].startswith("custom:"):
        col_key = required(result["target_field"].partition(":")[2], "客户规则自定义列键")
        result["target_field"] = f"custom:{col_key}"
    else:
        one_of(result["target_field"], RULE_FIELDS, "客户规则目标字段")
    return result


def _customer(row):
    return {
        "id": identifier(row),
        "customer_code": required(row.get("customer_code", ""), "客户编码"),
        "customer_label": string(row.get("customer_label", ""), "客户名称"),
        "rules": rows(row, "rules", _rule_action),
    }


# 存储与交接文件共用目录约定，每项依次指定 SQLite 表名、记录键字段、归一化函数。
CATALOGS = {
    "material_types": ("official_material_types", "key", _material_type),
    "material_groups": ("official_material_groups", "id", _material_group),
    "official_materials": ("official_materials", "id", _material),
    "param_dict_categories": ("official_param_dict_categories", "key", _param_category),
    "param_dict_items": ("official_param_dicts", "id", _param),
    "official_modules": ("official_process_modules", "id", lambda row: _module(row, "official")),
    "material_bindings": ("official_material_bindings", "id", _binding),
    "board_frameworks": ("official_board_frameworks", "board_type", _framework),
    "customer_rules": ("official_customer_rules", "customer_code", _customer),
    "local_modules": ("local_process_modules", "id", lambda row: _module(row, "local")),
}
OFFICIAL_CATALOGS = tuple(key for key in CATALOGS if key != "local_modules")


def normalize_record(catalog, value):
    return CATALOGS[catalog][2](mapping(value, "库记录"))


def record_key(catalog, row):
    key = row[CATALOGS[catalog][1]]
    # 客户代码按大小写无关的方式匹配规则，存储也须以同一把键去重；其他目录保留原标识。
    return key.casefold() if catalog == "customer_rules" else key


def validate_library(library):
    for catalog, field, label in (("material_types", "name", "原物料种类"),
                                  ("param_dict_categories", "label", "下拉选项种类")):
        names = set()
        for row in library[catalog]:
            name = row[field].strip()
            if name.casefold() in names:
                raise MiError(f"{label}名称重复：{name}")
            names.add(name.casefold())
    types = {row["key"] for row in library["material_types"]}
    modules = {row["id"] for row in library["official_modules"]}
    if sum(row["is_default"] for row in library["board_frameworks"]) != 1:
        raise MiError("官方库必须保留一个默认板类框架")
    groups = {row["id"]: row for row in library.get("material_groups", [])}
    materials = {row["id"]: row for row in library["official_materials"]}
    for records in (groups.values(), materials.values(), library["material_bindings"]):
        for row in records:
            if row["material_type_key"] not in types:
                raise MiError(f"物料类型不存在：{row['material_type_key']}")

    group_names = set()
    for group in groups.values():
        name = group["name"].strip()
        key = group["material_type_key"], name.casefold()
        if key in group_names:
            raise MiError(f"该材料类型下已存在同名分组：{name}")
        group_names.add(key)
    for row in materials.values():
        group_id = row.get("group_id", "")
        if group_id and groups.get(group_id, {}).get("material_type_key") != row["material_type_key"]:
            raise MiError("材料所属分组不存在或不属于当前材料类型")
    targets = {"group": (groups, "分组"), "material": (materials, "型号")}
    board_types = {row["board_type"] for row in library["board_frameworks"]}
    for row in library["material_bindings"]:
        board_type = row.get("board_type", "")
        if board_type and board_type not in board_types:
            raise MiError(f"绑定指定的板类模板不存在：{board_type}")
        target = targets.get(row.get("scope_type", "type"))
        if target is not None:
            records, label = target
            if records.get(row.get("target_id"), {}).get("material_type_key") != row["material_type_key"]:
                raise MiError(f"绑定目标材料{label}不存在或与材料类型不匹配")

    referenced = {row["module_id"] for row in library["material_bindings"]}
    for row in library["board_frameworks"]:
        referenced.update(row["module_ids"])
    for row in library["customer_rules"]:
        referenced.update(rule["module_id"] for rule in row["rules"]
                          if rule["action"] == "insert_module")
    missing = sorted(referenced - modules)
    if missing:
        raise MiError(f"官方工艺模块不存在：{', '.join(missing)}")
