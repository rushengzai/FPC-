from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from . import envelope_io, seed_data
from .envelope_io import checksum as _checksum  # 兼容已有的校验值调用方。
from .models import (
    CATALOGS, OFFICIAL_CATALOGS, MiError, array, mapping, normalize_record,
    record_key, required, validate_library,
)


_FORMAT = "xytd-mi-pack"
_SCHEMA_VERSION = 1


def export_pack(storage, file_path):
    now = datetime.now()
    pack = envelope_io.write_envelope(
        file_path, expected_suffix=".mipack.json", suffix_error="官方数据包文件名必须以 .mipack.json 结尾",
        format_name=_FORMAT, schema_version=_SCHEMA_VERSION,
        metadata={"library_version": now.strftime("%Y%m%d-%H%M%S"), "exported_at": now.isoformat(timespec="seconds")},
        payload=storage.official_snapshot(), write_error_prefix="官方数据包导出失败",
    )
    return _summary(Path(file_path), pack)


def _read_pack(file_path):
    pack, payload = envelope_io.read_envelope(
        file_path, label="官方数据包", expected_format=_FORMAT, format_error="不是鑫盈通达 MI 官方数据包",
        schema_version=_SCHEMA_VERSION, version_error="不支持的数据包结构版本", time_error="数据包导出时间无效",
        other_formats={"xytd-mi-doc": "这是 MI 流程卡交接文件，请点击「导入 MI 文件」而不是「导入工艺库」"},
    )
    version = required(pack.get("library_version", ""), "官方库版本")

    library = {}
    for catalog in OFFICIAL_CATALOGS:
        if catalog == "param_dict_categories" and catalog not in payload:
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
    return {
        "schema_version": pack["schema_version"],
        "library_version": version,
        "exported_at": pack["exported_at"],
        "payload": library,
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
    pack = _read_pack(file_path)
    try:
        storage.replace_official_library(pack["payload"], pack["library_version"])
    except sqlite3.Error as exc:
        raise MiError("官方数据包导入失败，原有库未更新") from exc
    except OSError as exc:
        raise MiError(f"官方数据包导入失败，原有库未更新：{exc}") from exc
    return _summary(file_path, pack)
