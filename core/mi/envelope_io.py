from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .models import MiError, mapping, parse_json, required


def checksum(payload):
    canonical = json.dumps(payload, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _atomic_write(path, envelope):
    temp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=str(path.parent),
                                suffix=".tmp", delete=False) as file:
            temp = Path(file.name)
            json.dump(envelope, file, ensure_ascii=False, allow_nan=False, indent=2)
            file.write("\n")
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def write_envelope(path, *, expected_suffix, suffix_error, format_name, schema_version,
                   metadata, payload, write_error_prefix):
    path = Path(path)
    if not path.name.lower().endswith(expected_suffix):
        raise MiError(suffix_error)
    try:
        envelope = {"format": format_name, "schema_version": schema_version, **metadata,
                    "sha256": checksum(payload), "payload": payload}
        _atomic_write(path, envelope)
    except (OSError, UnicodeError) as exc:
        raise MiError(f"{write_error_prefix}：{exc}") from exc
    return envelope


def read_envelope(path, *, label, expected_format, format_error, schema_version, version_error,
                  other_formats=None, read_error_prefix=None, time_error=None):
    try:
        raw = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        prefix = read_error_prefix or f"无法读取{label}"
        raise MiError(f"{prefix}：{exc}") from exc
    pack = mapping(parse_json(raw, label), label)
    actual = pack.get("format")
    if other_formats and isinstance(actual, str) and actual in other_formats:
        raise MiError(other_formats[actual])
    if actual != expected_format:
        raise MiError(format_error)
    version = pack.get("schema_version")
    if type(version) is not int or version != schema_version:
        raise MiError(version_error)
    pack["exported_at"] = required(pack.get("exported_at", ""), "导出时间")
    try:
        datetime.fromisoformat(pack["exported_at"])
    except ValueError as exc:
        raise MiError(time_error or f"{label}导出时间无效") from exc
    payload = mapping(pack.get("payload"), f"{label}内容")
    digest = pack.get("sha256")
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-fA-F]{64}", digest) is None:
        raise MiError(f"{label} SHA256 校验值无效")
    try:
        matches = hmac.compare_digest(digest.lower(), checksum(payload))
    except (ValueError, RecursionError) as exc:
        raise MiError(f"{label}内容无法校验") from exc
    if not matches:
        raise MiError(f"{label} SHA256 校验失败，文件可能已损坏或被修改")
    return pack, payload
