from __future__ import annotations

from collections import Counter, defaultdict

from app_common import MI_EDITION_XYTD

from .models import (
    MiError, array, integer, mapping, new_id, normalize_aux, normalize_bom, normalize_bom_items,
    normalize_document, normalize_header, normalize_step, required, resequence_steps, timestamp,
)


_RULE_FIELD_NAMES = {"description": "工艺说明栏", "extra_param": "附加参数栏", "remark": "备注栏"}


def _material_counts(value, material_types, *, edition=MI_EDITION_XYTD):
    selected = mapping(value, "物料份数")
    for key in selected:
        if key not in material_types:
            raise MiError(f"未知物料类型：{key}")
    counts = {}
    for key, material in material_types.items():
        count = integer(selected.get(key, material["default_count"]), f"{material['name']}份数")
        if edition == MI_EDITION_XYTD and key == "soft_board":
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
                "material_id": default.get("id", ""),
                "spec_type": default.get("default_spec", ""),
                "thickness": default.get("default_thickness", ""),
                "panel_size": material["default_panel_size"],
                "unit_usage": material["default_unit_usage"],
                "has_lot_card": material["has_lot_card"],
                "instance_index": index,
                "custom_fields": default.get("custom_fields"),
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


def _module_steps(module, highlight=False, *, binding_origin=""):
    steps = []
    for template in module["steps"]:
        step = normalize_step(template, template=True)
        step.update(uid=new_id(), source_module_id=module["id"], source_binding_origin=binding_origin,
                    is_customer_highlight=highlight or step["is_customer_highlight"])
        for sub in step["sub_rows"]:
            sub["uid"] = new_id()
        steps.append(step)
    return steps


def _anchor_index(steps, key, occurrence="first"):
    if not key:
        return None
    indices = range(len(steps))
    if occurrence == "last":
        indices = reversed(indices)
    return next((index for index in indices if steps[index]["anchor_key"] == key), None)


def _insert(steps, new_steps, index, position, tails):
    if position == "after":
        # 记录同一锚点最后追加的工序 UID，使多条后置规则按声明顺序串联。
        anchor_uid = steps[index]["uid"]
        tail_uid = tails.get(anchor_uid, anchor_uid)
        index = next(i for i, step in enumerate(steps) if step["uid"] == tail_uid) + 1
        tails[anchor_uid] = new_steps[-1]["uid"]
    steps[index:index] = new_steps


def _append_note(fields, field, text):
    current = fields.get(field, "")
    if text and text not in current:
        fields[field] = "\n".join(value for value in (current, text) if value)
        return True
    return False


def index_official_materials(library):
    by_id, by_type_name = {}, {}
    for material in library["official_materials"]:
        by_id[material["id"]] = material
        by_type_name.setdefault((material["material_type_key"], material["name"].strip()), material)
    return by_id, by_type_name


def resolve_official_material(bom_item, material_index):
    if bom_item["is_custom_material"]:
        return None
    mats_by_id, mats_by_type_name = material_index
    type_key = bom_item["material_type_key"]
    material = mats_by_id.get(bom_item.get("material_id", ""))
    if material is not None and material["material_type_key"] == type_key:
        return material
    return mats_by_type_name.get((type_key, bom_item["material_name"].strip()))


def _resolve_bom_bindings(library, material_types, bom_items, board_type=""):
    by_scope = defaultdict(list)
    binding_order = {}
    for index, binding in enumerate(library["material_bindings"]):
        scope = binding.get("scope_type") or "type"
        target = binding.get("target_id", "") if scope != "type" else ""
        by_scope[binding["material_type_key"], scope, target, binding.get("board_type", "")].append(binding)
        binding_order[binding["id"]] = binding.get("sort_order", 0), index

    board_key = (board_type or "").strip()
    board_choices = (board_key, "") if board_key else ("",)
    material_index = index_official_materials(library)
    groups = {group["id"]: group["name"] for group in library.get("material_groups", [])}
    resolved = {}
    for item in bom_items:
        type_key = item["material_type_key"]
        if type_key not in material_types:
            continue
        type_name = material_types[type_key]["name"]
        material = resolve_official_material(item, material_index)
        group_id = material.get("group_id", "") if material is not None else ""
        scopes = []
        if material is not None:
            scopes.append(("material", material["id"], f"{type_name}·{material['name']}"))
        if group_id:
            scopes.append(("group", group_id, f"{type_name}·{groups[group_id]}组"))
        scopes.append(("type", "", type_name))
        # 先比较材料层级，再在同一层级内优先匹配当前板类。
        choices = ((scope, target, board, label)
                   for scope, target, label in scopes for board in board_choices)
        for scope, target, board, label in choices:
            bindings = by_scope.get((type_key, scope, target, board))
            if bindings:
                if board:
                    label = f"{label}（{board}）"
                for binding in bindings:
                    entry = resolved.setdefault(binding["module_id"], {
                        "binding": binding, "scope_type": scope, "source_label": label, "bom_display_names": [],
                    })
                    name = item["display_name"] or type_name
                    if name not in entry["bom_display_names"]:
                        entry["bom_display_names"].append(name)
                break
    # 模块位置取首个命中的 BOM 项，实际插入沿用官方绑定的排序。
    return dict(sorted(resolved.items(), key=lambda item: binding_order[item[1]["binding"]["id"]]))


def _insert_material_module(steps, module, binding, tails):
    new_steps = _module_steps(module, binding_origin="material")
    candidates = [
        (binding["anchor_key"], binding["insert_position"], binding.get("anchor_occurrence", "first"), False),
    ]
    candidates.extend((row["anchor_key"], row["insert_position"], row.get("anchor_occurrence", "first"), True)
                      for row in binding.get("fallback_anchors", []))
    candidates.extend((key, "before", "last", True) for key in ("fqc", "fqa", "pack"))
    for key, position, occurrence, used_fallback in candidates:
        index = _anchor_index(steps, key, occurrence)
        if index is not None:
            _insert(steps, new_steps, index, position, tails)
            return new_steps[0], used_fallback
    steps.extend(new_steps)
    return new_steps[0], True


def _set_material_note(step, names):
    current = step["remark"]
    lines = current.split("\n") if current else []
    lines = [line for line in lines if not line.startswith("涉及：")]
    if len(names) > 1:
        lines.append(f"涉及：{'、'.join(names)}")
    step["remark"] = "\n".join(lines)


def _module_leads(steps):
    first = {}
    for step in steps:
        first.setdefault(step["source_module_id"], step)
    return first


def _inject_materials(resolved, modules, steps, log):
    first_by_module = _module_leads(steps)
    tails = {}
    for module_id, entry in resolved.items():
        module = modules[module_id]
        scope, label = entry["scope_type"], entry["source_label"]
        source = {"type": f"勾选「{label}」", "group": f"按分组「{label}」规则",
                  "material": f"按型号「{label}」专属规则"}[scope]
        lead = first_by_module.get(module_id)
        if lead is None:
            lead, fallback = _insert_material_module(steps, module, entry["binding"], tails)
            suffix = "，已使用备用插入位置" if fallback else ""
            log.append(f"{source}自动加入「{module['name']}」{suffix}")
        else:
            log.append(f"{'已' if scope == 'type' else ''}{source}，继续使用流程中已有的「{module['name']}」")
        names = entry["bom_display_names"]
        if len(names) > 1:
            _append_note(lead, "remark", f"涉及：{'、'.join(names)}")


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
            if field.startswith("custom:"):
                field = field.partition(":")[2]
                target = step["custom_fields"]
                field_name = f"自定义字段「{field}」"
            else:
                target = step
                field_name = _RULE_FIELD_NAMES[field]
            is_description = target is step and field == "description"
            if action == "append_note":
                text = rule["text_payload"]
                if _append_note(target, field, text) and is_description and step["desc_segments"]:
                    step["desc_segments"].append({"text": text, "align": "center"})
                log.append(f"{label} 在「{name}」{field_name}追加提醒")
            else:
                target[field] = rule["text_payload"]
                if is_description:
                    step["desc_segments"] = []
                log.append(f"{label} 更新了「{name}」的{field_name}")
            step["is_customer_highlight"] = True


def _board_framework(library, board_type):
    frameworks = {row["board_type"]: row for row in library["board_frameworks"]}
    framework = frameworks.get(board_type.strip())
    fallback = framework is None
    if fallback:
        framework = next(row for row in frameworks.values() if row["is_default"])
    return framework, fallback


def _official_modules(library):
    return {row["id"]: row for row in library["process_modules"] if row["scope"] == "official"}


def _synthesize(library, board_type, material_types, customer_code, bom_items):
    framework, fallback = _board_framework(library, board_type)
    board_name = framework["board_type"]
    log = [f"未找到匹配的板类流程，已使用默认流程：{board_name}" if fallback
           else f"使用板类默认流程：{board_name}"]
    modules = _official_modules(library)
    steps = [step for key in framework["module_ids"] for step in _module_steps(modules[key])]
    _inject_materials(_resolve_bom_bindings(library, material_types, bom_items, board_name), modules, steps, log)
    _apply_customer(library, customer_code, modules, steps, log)
    return {"process_steps": resequence_steps(steps), "applied_rules": log, "used_fallback": fallback}


def synthesize_process(library, board_type, material_counts, customer_code, bom_items=None):
    material_types = {row["key"]: row for row in library["material_types"]}
    if bom_items is None:
        counts = _material_counts(material_counts, material_types)
        bom = _make_bom(library, material_types, counts)
    else:
        bom = normalize_bom_items(bom_items)
    return _synthesize(library, board_type, material_types, customer_code, bom)


def generate_draft(library, wizard, *, edition=MI_EDITION_XYTD):
    wizard = mapping(wizard, "新建向导")
    header = normalize_header(wizard.get("header", {}), edition=edition)
    required(header["model_no"], "生产型号")
    material_types = {row["key"]: row for row in library["material_types"]}
    counts = _material_counts(wizard.get("material_counts", {}), material_types, edition=edition)
    bom = _make_bom(library, material_types, counts)
    result = _synthesize(library, header["board_type"], material_types, header["customer_code"], bom)
    now = timestamp()
    return normalize_document({
        "header": header, "bom_items": bom, "process_steps": result["process_steps"],
        "aux_cards": sync_aux_cards(bom, [], material_types),
        "revisions": [{"version": "A0", "content": "首次样品"}],
        "created_at": now, "updated_at": now,
    }, edition=edition)


def _is_removable_step(step, removable_module_ids, framework_module_ids, legacy):
    module_id = step["source_module_id"]
    if module_id not in removable_module_ids:
        return False
    if not legacy:
        return step["source_binding_origin"] == "material"
    # 旧单据没有来源字段，历史编辑器用 step_ 前缀标识手工拖入的模块。
    return (not step["uid"].startswith("step_") and module_id not in framework_module_ids
            and not step["is_customer_highlight"])


def plan_material_process_sync(library, doc, old_bom_items, new_bom_items):
    doc = mapping(doc, "MI 单据")
    raw_steps = array(doc.get("process_steps", []), "主工序列表")
    old_bom = normalize_bom_items(old_bom_items)
    new_bom = normalize_bom_items(new_bom_items)
    material_types = {row["key"]: row for row in library["material_types"]}
    modules = _official_modules(library)
    board_type = normalize_header(doc.get("header", {}))["board_type"]
    framework, _ = _board_framework(library, board_type)
    framework_ids = set(framework["module_ids"])
    board_name = framework["board_type"]
    old_resolved = _resolve_bom_bindings(library, material_types, old_bom, board_name)
    new_resolved = _resolve_bom_bindings(library, material_types, new_bom, board_name)
    removable = old_resolved.keys() - new_resolved.keys()
    updated_steps, removed_ids = [], {}
    for raw in raw_steps:
        step = normalize_step(raw, preserve_legacy_origin=True)
        legacy = "source_binding_origin" not in raw
        if _is_removable_step(step, removable, framework_ids, legacy):
            removed_ids[step["source_module_id"]] = None
        else:
            updated_steps.append(step)

    first_by_module = _module_leads(updated_steps)
    added_ids, tails = [], {}
    for module_id, entry in new_resolved.items():
        lead = first_by_module.get(module_id)
        if lead is None:
            lead, _ = _insert_material_module(updated_steps, modules[module_id], entry["binding"], tails)
            added_ids.append(module_id)
        _set_material_note(lead, entry["bom_display_names"])

    added = [{"id": key, "name": modules[key]["name"]} for key in added_ids]
    removed = [{"id": key, "name": modules[key]["name"]} for key in removed_ids]
    changes = [label + "、".join(f"「{module['name']}」" for module in changed)
               for label, changed in (("将新增", added), ("移除", removed)) if changed]
    return {
        "has_changes": bool(changes),
        "added_modules": added,
        "removed_modules": removed,
        "summary": "；".join(changes) if changes else "主件流程无需增减",
        "process_steps": resequence_steps(updated_steps),
    }


def render_model(value, model_no):
    return value.replace("{{MODEL}}", model_no)
