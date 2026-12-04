from __future__ import annotations

from collections import Counter

from .models import (
    MiError, integer, mapping, new_id, normalize_aux, normalize_bom, normalize_document,
    normalize_header, required, resequence_steps, timestamp,
)


_RULE_FIELD_NAMES = {"description": "工艺说明栏", "extra_param": "附加参数栏", "remark": "备注栏"}


def _material_counts(value, material_types):
    selected = mapping(value, "物料份数")
    for key in selected:
        if key not in material_types:
            raise MiError(f"未知物料类型：{key}")
    counts = {}
    for key, material in material_types.items():
        count = integer(selected.get(key, material["default_count"]), f"{material['name']}份数")
        if key == "soft_board":
            count = max(count, 1)
        if count > 1 and not material["allow_multiple"]:
            raise MiError(f"{material['name']}仅允许选择一份")
        if count > 0:
            counts[key] = count
    return counts


def _display_name(material, index, count):
    return f"{material['name']}{index}" if count > 1 else material["name"]


def _make_bom(library, material_types, counts):
    first_material = {}
    for entry in library["official_materials"]:
        first_material.setdefault(entry["material_type_key"], entry)

    parts = []
    for key, count in counts.items():
        material = material_types[key]
        default = first_material.get(key, {})
        for index in range(1, count + 1):
            parts.append(normalize_bom({
                "material_type_key": key,
                "display_name": _display_name(material, index, count),
                "material_name": default.get("name", ""),
                "spec_type": default.get("default_spec", ""),
                "thickness": default.get("default_thickness", ""),
                "panel_size": material["default_panel_size"],
                "unit_usage": material["default_unit_usage"],
                "has_lot_card": material["has_lot_card"],
                "instance_index": index,
            }))
    return parts


def sync_aux_cards(bom_items, existing_aux_cards, material_types_map):
    counts = Counter(item["material_type_key"] for item in bom_items)
    existing = {card["bom_uid"]: card for card in existing_aux_cards}
    cards = []
    for item in bom_items:
        if not item["has_lot_card"]:
            continue
        link = {"bom_uid": item["uid"], "title": item["display_name"]}
        if item["uid"] in existing:
            cards.append(normalize_aux({**existing[item["uid"]], **link}))
            continue

        material = material_types_map.get(item["material_type_key"], {})
        index = item["instance_index"]
        steps = material.get("default_third_steps", [])
        if steps:
            steps = [{**step, "file_or_mold": step["file_or_mold"].format(n=index)} for step in steps]
        else:
            pattern = material.get("default_file_pattern", "")
            single = material.get("default_single_file", "")
            is_single = counts[item["material_type_key"]] == 1 and index == 1
            file = single if is_single and single else pattern.format(n=index)
            steps = [{
                "op_type": material.get("default_third_op", ""),
                "file_or_mold": file,
                "orientation": material.get("default_orientation", ""),
            }]
        cards.append(normalize_aux({
            **link,
            "pi_ad_spec": material.get("default_pi_ad", ""),
            "third_steps": steps,
        }))
    return cards


def _module_steps(module, highlight=False):
    return [
        {
            **step,
            "uid": new_id(),
            "sub_rows": [{**sub, "uid": new_id()} for sub in step["sub_rows"]],
            "source_module_id": module["id"],
            "is_customer_highlight": highlight or step["is_customer_highlight"],
        }
        for step in module["steps"]
    ]


def _anchor_index(steps, key):
    if key:
        return next((index for index, step in enumerate(steps) if step["anchor_key"] == key), None)
    return None


def _insert(steps, new_steps, index, position, tails):
    if position == "after":
        anchor_uid = steps[index]["uid"]
        tail_uid = tails.get(anchor_uid, anchor_uid)
        index = next(i for i, step in enumerate(steps) if step["uid"] == tail_uid) + 1
        tails[anchor_uid] = new_steps[-1]["uid"]
    steps[index:index] = new_steps


def _append_note(step, field, text):
    current = step[field]
    if text and text not in current:
        step[field] = "\n".join(value for value in (current, text) if value)


def _inject_materials(library, material_types, counts, modules, steps, log):
    first_by_module = {}
    for step in steps:
        first_by_module.setdefault(step["source_module_id"], step)
    tails = {}
    for binding in library["material_bindings"]:
        key = binding["material_type_key"]
        count = counts.get(key, 0)
        if not count:
            continue
        module = modules[binding["module_id"]]
        material = material_types[key]
        module_id = module["id"]
        lead = first_by_module.get(module_id)
        if lead is None:
            new_steps = _module_steps(module)
            index = _anchor_index(steps, binding["anchor_key"])
            if index is None:
                index = _anchor_index(steps, "fqc")
                if index is None:
                    index = len(steps)
                steps[index:index] = new_steps
                log.append(f"勾选「{material['name']}」自动加入「{module['name']}」，已使用备用插入位置")
            else:
                _insert(steps, new_steps, index, binding["insert_position"], tails)
                log.append(f"勾选「{material['name']}」自动加入「{module['name']}」")
            lead = first_by_module[module_id] = new_steps[0]
        else:
            log.append(f"已勾选「{material['name']}」，继续使用流程中已有的「{module['name']}」")
        if count > 1:
            names = "、".join(_display_name(material, index, count) for index in range(1, count + 1))
            _append_note(lead, "remark", f"涉及：{names}")


def _apply_customer(library, customer_code, modules, steps, log):
    code = customer_code.strip().casefold()
    customer = next((row for row in library["customer_rules"]
                     if row["customer_code"].casefold() == code), None)
    if customer is None:
        return
    tails = {}
    for rule in customer["rules"]:
        index = _anchor_index(steps, rule["anchor_key"])
        action = rule["action"]
        label = f"客户 {customer['customer_code']}"
        if action == "insert_module":
            module = modules[rule["module_id"]]
            new_steps = _module_steps(module, highlight=True)
            if index is None:
                steps.extend(new_steps)
                log.append(f"{label} 指定的工序不在流程中，已在末尾插入「{module['name']}」")
            else:
                name = steps[index]["name"] or "指定工序"
                position = rule["position"]
                _insert(steps, new_steps, index, position, tails)
                direction = "前" if position == "before" else "后"
                log.append(f"{label} 在「{name}」{direction}插入「{module['name']}」")
        elif index is None:
            log.append(f"{label} 指定的工序不在流程中，已跳过这条规则")
        else:
            step = steps[index]
            field = rule["target_field"]
            name = step["name"] or "指定工序"
            field_name = _RULE_FIELD_NAMES[field]
            if action == "append_note":
                _append_note(step, field, rule["text_payload"])
                log.append(f"{label} 在「{name}」{field_name}追加提醒")
            else:
                step[field] = rule["text_payload"]
                log.append(f"{label} 更新了「{name}」的{field_name}")
            step["is_customer_highlight"] = True


def _synthesize(library, board_type, material_types, counts, customer_code):
    frameworks = {row["board_type"]: row for row in library["board_frameworks"]}
    framework = frameworks.get(board_type.strip())
    fallback = framework is None
    if fallback:
        framework = next(row for row in frameworks.values() if row["is_default"])
    board_name = framework["board_type"]
    log = [f"未找到匹配的板类流程，已使用默认流程：{board_name}" if fallback
           else f"使用板类默认流程：{board_name}"]
    modules = {row["id"]: row for row in library["process_modules"] if row["scope"] == "official"}
    steps = [step for key in framework["module_ids"] for step in _module_steps(modules[key])]
    _inject_materials(library, material_types, counts, modules, steps, log)
    _apply_customer(library, customer_code, modules, steps, log)
    return {"process_steps": resequence_steps(steps), "applied_rules": log, "used_fallback": fallback}


def synthesize_process(library, board_type, material_counts, customer_code):
    material_types = {row["key"]: row for row in library["material_types"]}
    counts = _material_counts(material_counts, material_types)
    return _synthesize(library, board_type, material_types, counts, customer_code)


def generate_draft(library, wizard):
    wizard = mapping(wizard, "新建向导")
    header = normalize_header(wizard.get("header", {}))
    required(header["model_no"], "生产型号")
    material_types = {row["key"]: row for row in library["material_types"]}
    counts = _material_counts(wizard.get("material_counts", {}), material_types)
    bom = _make_bom(library, material_types, counts)
    result = _synthesize(library, header["board_type"], material_types, counts, header["customer_code"])
    now = timestamp()
    return normalize_document({
        "header": header, "bom_items": bom, "process_steps": result["process_steps"],
        "aux_cards": sync_aux_cards(bom, [], material_types),
        "revisions": [{"version": "A0", "content": "首次样品"}],
        "created_at": now, "updated_at": now,
    })


def render_model(value, model_no):
    return value.replace("{{MODEL}}", model_no)
