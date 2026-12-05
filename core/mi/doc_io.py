from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from .models import (
    MiError, array, format_customers_inline, format_models_inline, header_models,
    mapping, normalize_document, parse_json, required,
)
from .pack_io import _checksum, _verify_checksum, _write_json_file
from .synthesizer import _resolve_official_material


_FORMAT = "xytd-mi-doc"
_SCHEMA_VERSION = 1


def export_document(storage, doc, file_path):
    path = Path(file_path)
    if not path.name.lower().endswith(".midoc.json"):
        raise MiError("MI 交接文件名必须以 .midoc.json 结尾")
    snapshot = normalize_document(doc)
    snapshot.update(id="", created_at="", updated_at="")
    payload = {"documents": [snapshot]}
    metadata = {
        "schema_version": _SCHEMA_VERSION,
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "source_library_version": storage.library_snapshot()["library_version"],
    }
    try:
        _write_json_file(path, {"format": _FORMAT, **metadata, "sha256": _checksum(payload), "payload": payload})
    except (OSError, UnicodeError) as exc:
        raise MiError(f"MI 交接文件导出失败：{exc}") from exc
    return {"file_path": str(path), **metadata, "model_no": format_models_inline(snapshot["header"]),
            "version": snapshot["version"]}


def _read_document(file_path):
    path = Path(file_path)
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise MiError(f"无法读取 MI 交接文件：{exc}") from exc
    pack = mapping(parse_json(raw, "MI 交接文件"), "MI 交接文件")
    if pack.get("format") == "xytd-mi-pack":
        raise MiError("这是 MI 官方工艺库文件，请点击「导入工艺库」而不是「导入 MI 文件」")
    if pack.get("format") != _FORMAT:
        raise MiError("不是鑫盈通达 MI 流程卡交接文件")
    version = pack.get("schema_version")
    if type(version) is not int or version != _SCHEMA_VERSION:
        raise MiError("不支持的 MI 交接文件结构版本")
    exported = required(pack.get("exported_at", ""), "导出时间")
    try:
        datetime.fromisoformat(exported)
    except ValueError as exc:
        raise MiError("MI 交接文件导出时间无效") from exc
    metadata = {"file_path": str(path), "schema_version": version, "exported_at": exported,
                "source_library_version": required(pack.get("source_library_version", ""), "来源工艺库版本")}
    payload = mapping(pack.get("payload"), "MI 交接文件内容")
    _verify_checksum(payload, pack.get("sha256"), "MI 交接文件")
    documents = array(payload.get("documents"), "交接单据列表")
    if not documents:
        raise MiError("该 MI 交接文件不包含有效单据")
    if len(documents) > 1:
        raise MiError("当前版本暂仅支持导入单份 MI 交接文件")
    return metadata, normalize_document(documents[0])


def _align_materials(doc, library):
    types = {row["key"] for row in library["material_types"]}
    by_id, by_name = {}, {}
    for material in library["official_materials"]:
        by_id[material["id"]] = material
        by_name.setdefault((material["material_type_key"], material["name"].strip()), material)
    rebound, missing = 0, []
    for item in doc["bom_items"]:
        if item["is_custom_material"]:
            item["material_id"] = ""
            continue
        if item["material_type_key"] not in types:
            reason = "missing_type"
        else:
            if not item["material_name"].strip() and not item["material_id"]:
                continue
            material = _resolve_official_material(item, by_id, by_name)
            if material is not None:
                if item["material_id"] != material["id"]:
                    item["material_id"] = material["id"]
                    rebound += 1
                continue
            reason = "missing_material"
        item["material_id"] = ""
        missing.append({
            "bom_uid": item["uid"], "display_name": item["display_name"],
            "material_type_key": item["material_type_key"], "material_name": item["material_name"],
            "spec_type": item["spec_type"], "reason": reason,
        })
    return {"rebound_count": rebound, "missing_materials": missing}


def inspect_document_file(storage, file_path):
    metadata, doc = _read_document(file_path)
    alignment = _align_materials(doc, storage.library_snapshot())
    header = doc["header"]
    summary = {
        "model_no": format_models_inline(header), "primary_model_no": header["model_no"],
        "shared_models": header["shared_models"], "board_type": header["board_type"],
        "customer_code": header["customer_code"], "customer_name": format_customers_inline(header),
        "version": doc["version"], "author": header["author"], "bom_count": len(doc["bom_items"]),
        "step_count": len(doc["process_steps"]), "aux_count": len(doc["aux_cards"]),
    }
    return {**metadata, "document_summary": summary, **alignment,
            "conflicts": storage.find_conflicting_documents(header_models(header))}


def import_document_file(storage, file_path, conflict_mode="keep_both", target_doc_id=""):
    if conflict_mode not in ("keep_both", "overwrite"):
        raise MiError("不支持的导入冲突处理方式")
    target = ""
    if conflict_mode == "overwrite":
        target = target_doc_id.strip()
        if not target:
            raise MiError("覆盖导入必须指定目标本地单据")
    metadata, doc = _read_document(file_path)
    alignment = _align_materials(doc, storage.library_snapshot())
    try:
        saved = storage.import_document(doc, overwrite_doc_id=target)
    except sqlite3.Error as exc:
        raise MiError("MI 流程卡导入失败，原本地数据未更改") from exc
    return {"file_path": metadata["file_path"], "document": saved, "overwritten": bool(target), **alignment}
