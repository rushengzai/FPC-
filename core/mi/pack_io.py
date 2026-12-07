from __future__ import annotations

import base64
import sqlite3
from datetime import datetime
from pathlib import Path

from app_common import MI_EDITION_GENERIC, MI_EDITION_XYTD

from . import envelope_io, seed_data
from .envelope_io import checksum as _checksum  # 兼容已有的校验值调用方。
from .models import (
    CATALOGS, OFFICIAL_CATALOGS, MiError, array, mapping, normalize_mi_edition, normalize_record,
    normalize_template_schema, record_key, required, string, validate_library,
)


_FORMAT = "xytd-mi-pack"
_SCHEMA_VERSION = 1


def export_pack(storage, file_path):
    now = datetime.now()
    payload = storage.official_snapshot(include_excel_template=storage.edition == MI_EDITION_GENERIC)
    if storage.edition == MI_EDITION_GENERIC:
        template = payload["excel_template"]
        workbook = template.pop("workbook")
        template["workbook_base64"] = base64.b64encode(workbook).decode("ascii") if workbook is not None else ""
    pack = envelope_io.write_envelope(
        file_path, expected_suffix=".mipack.json", suffix_error="官方数据包文件名必须以 .mipack.json 结尾",
        format_name=_FORMAT, schema_version=_SCHEMA_VERSION,
        metadata={"library_version": now.strftime("%Y%m%d-%H%M%S"),
                  "exported_at": now.isoformat(timespec="seconds"), "edition": storage.edition},
        payload=payload, write_error_prefix="官方数据包导出失败",
    )
    return _summary(Path(file_path), pack)


def _decode_excel_template(value):
    template = mapping(value, "Excel 模板快照")
    encoded = string(template.get("workbook_base64", ""), "Excel 工作簿编码")
    try:
        workbook = base64.b64decode(encoded, validate=True) if encoded else None
    except ValueError as exc:
        raise MiError("Excel 工作簿 Base64 编码无效") from exc
    return {
        "schema": normalize_template_schema(template.get("schema")),
        "file_name": string(template.get("file_name", ""), "Excel 工作簿文件名"),
        "workbook": workbook,
    }


def _read_pack(file_path, *, expected_edition=None):
    pack, payload = envelope_io.read_envelope(
        file_path, label="官方数据包", expected_format=_FORMAT, format_error="不是鑫盈通达 MI 官方数据包",
        schema_version=_SCHEMA_VERSION, version_error="不支持的数据包结构版本", time_error="数据包导出时间无效",
        other_formats={"xytd-mi-doc": "这是 MI 流程卡交接文件，请点击「导入 MI 文件」而不是「导入工艺库」"},
    )
    edition = normalize_mi_edition(pack.get("edition", MI_EDITION_XYTD))
    if expected_edition is not None and edition != expected_edition:
        if edition == MI_EDITION_GENERIC:
            raise MiError("这是通用版工艺库文件，不能导入到专版库")
        raise MiError("这是专版工艺库文件，不能导入到通用版库")
    version = required(pack.get("library_version", ""), "官方库版本")

    library = {}
    for catalog in OFFICIAL_CATALOGS:
        if edition == MI_EDITION_XYTD and catalog == "param_dict_categories" and catalog not in payload:
            continue
        key_field = CATALOGS[catalog][1]
        records = []
        keys = set()
        raw_records = payload.get(catalog, []) if catalog == "material_groups" else payload.get(catalog)
        for raw_record in array(raw_records, catalog):
            record = mapping(raw_record, catalog)
            required(record.get(key_field, ""), f"{catalog} 记录标识")
            row = normalize_record(catalog, record)
            key = record_key(catalog, row)
            if key in keys:
                raise MiError(f"官方数据包存在重复的库记录：{key}")
            records.append(row)
            keys.add(key)
        library[catalog] = records
    if "param_dict_categories" not in library:
        library["param_dict_categories"] = seed_data.legacy_param_categories(library["param_dict_items"])
    validate_library(library)
    excel_template = None
    if "excel_template" in payload:
        if edition != MI_EDITION_GENERIC:
            raise MiError("专版工艺库文件不能包含通用 Excel 模板")
        excel_template = _decode_excel_template(payload["excel_template"])
    return {
        "schema_version": pack["schema_version"],
        "library_version": version,
        "exported_at": pack["exported_at"],
        "payload": library,
        "excel_template": excel_template,
    }


def _summary(file_path, pack):
    return {
        "file_path": str(file_path),
        "schema_version": pack["schema_version"],
        "library_version": pack["library_version"],
        "exported_at": pack["exported_at"],
        "counts": {key: len(pack["payload"][key]) for key in OFFICIAL_CATALOGS
                   if key != "param_dict_items"},
    }


def inspect_pack(file_path):
    return _summary(file_path, _read_pack(file_path))


def import_pack(storage, file_path):
    pack = _read_pack(file_path, expected_edition=storage.edition)
    try:
        storage.replace_official_library(pack["payload"], pack["library_version"],
                                         excel_template=pack["excel_template"])
    except sqlite3.Error as exc:
        raise MiError("官方数据包导入失败，原有库未更新") from exc
    except OSError as exc:
        raise MiError(f"官方数据包导入失败，原有库未更新：{exc}") from exc
    return _summary(file_path, pack)
