from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import seed_data
from .models import (
    CATALOGS, OFFICIAL_CATALOGS, MiError, array, mapping, normalize_record, parse_json,
    record_key, required, validate_library,
)


_FORMAT = "xytd-mi-pack"
_SCHEMA_VERSION = 1


def _checksum(payload):
    normalized = json.dumps(
        payload, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def export_pack(storage, file_path):
    path = Path(file_path)
    if not path.name.lower().endswith(".mipack.json"):
        raise MiError("官方数据包文件名必须以 .mipack.json 结尾")
    payload = storage.official_snapshot()
    now = datetime.now()
    pack = {
        "format": _FORMAT, "schema_version": _SCHEMA_VERSION,
        "library_version": now.strftime("%Y%m%d-%H%M%S"),
        "exported_at": now.isoformat(timespec="seconds"),
        "sha256": _checksum(payload), "payload": payload,
    }
    try:
        _write_json_file(path, pack)
    except OSError as exc:
        raise MiError(f"官方数据包导出失败：{exc}") from exc
    return _summary(path, pack)


def _write_json_file(path, pack):
    temp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=str(path.parent),
                                suffix=".tmp", delete=False) as file:
            temp = Path(file.name)
            json.dump(pack, file, ensure_ascii=False, allow_nan=False, indent=2)
            file.write("\n")
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def _verify_checksum(payload, checksum, label):
    if not isinstance(checksum, str) or re.fullmatch(r"[0-9a-fA-F]{64}", checksum) is None:
        raise MiError(f"{label} SHA256 校验值无效")
    try:
        matches = hmac.compare_digest(checksum.lower(), _checksum(payload))
    except (ValueError, RecursionError) as exc:
        raise MiError(f"{label}内容无法校验") from exc
    if not matches:
        raise MiError(f"{label} SHA256 校验失败，文件可能已损坏或被修改")


def _read_pack(file_path):
    path = Path(file_path)
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise MiError(f"无法读取官方数据包：{exc}") from exc
    pack = mapping(parse_json(raw, "官方数据包"), "官方数据包")
    if pack.get("format") == "xytd-mi-doc":
        raise MiError("这是 MI 流程卡交接文件，请点击「导入 MI 文件」而不是「导入工艺库」")
    if pack.get("format") != _FORMAT:
        raise MiError("不是鑫盈通达 MI 官方数据包")
    schema_version = pack.get("schema_version")
    if type(schema_version) is not int or schema_version != _SCHEMA_VERSION:
        raise MiError("不支持的数据包结构版本")
    version = required(pack.get("library_version", ""), "官方库版本")
    exported_at = required(pack.get("exported_at", ""), "导出时间")
    try:
        datetime.fromisoformat(exported_at)
    except ValueError as exc:
        raise MiError("数据包导出时间无效") from exc

    payload = mapping(pack.get("payload"), "官方数据包内容")
    _verify_checksum(payload, pack.get("sha256"), "官方数据包")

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
        "schema_version": schema_version,
        "library_version": version,
        "exported_at": exported_at,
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
