from __future__ import annotations

import hashlib
import hmac
import logging
import os
import shutil
import sqlite3
import stat
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile, gettempdir
from typing import Optional, Tuple

import config
from app_common import MI_EDITION_GENERIC, MI_EDITION_XYTD

from . import seed_data
from .models import (
    CATALOGS, OFFICIAL_CATALOGS, MiError, array, format_customers_inline, format_models_inline,
    header_models, json_text, mapping, new_id, normalize_document, normalize_mi_edition, normalize_record,
    normalize_template_schema, parse_json, record_key, required, string, timestamp, validate_library,
)


_ADMIN_USER = "admin"
_PASSWORD_ITERATIONS = 100_000
_DB_NAME = "mi_data.db"
_GENERIC_DB_NAME = "mi_generic.db"
_BUSY_TIMEOUT_MS = 5000
logger = logging.getLogger(f"{config.APP_NAME}.{__name__}")
_SUMMARY_FIELDS = (
    "id", "model_no", "board_type", "customer_code", "customer_name", "version",
    "bom_count", "step_count", "aux_count", "updated_at",
)


def _password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PASSWORD_ITERATIONS)


def _clear_readonly(path):
    mode = path.stat().st_mode
    if not mode & stat.S_IWRITE:
        os.chmod(path, stat.S_IMODE(mode) | stat.S_IWRITE | stat.S_IREAD)


def _can_write_sqlite(db_file):
    try:
        db_file.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=str(db_file.parent), suffix=".db", delete=False) as file:
            probe = Path(file.name)
        try:
            database = db_file if db_file.exists() else probe
            _clear_readonly(database)
            with closing(sqlite3.connect(database.absolute().as_uri() + "?mode=rw",
                                         uri=True, isolation_level=None)) as conn:
                conn.execute("BEGIN IMMEDIATE")
                # 写回相同值，实际触发回滚日志或 WAL 检查，同时保持库内容不变。
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                conn.execute(f"PRAGMA user_version = {version}")
                conn.rollback()
        finally:
            probe.unlink(missing_ok=True)
    except sqlite3.OperationalError as exc:
        reason = str(exc).lower()
        if not any(text in reason for text in (
            "readonly", "read-only", "unable to open", "disk i/o error", "disk is full",
        )):
            raise
        logger.warning("MI 数据库写入探测失败：%s，%s", db_file, exc)
        return False
    except OSError as exc:
        logger.warning("MI 数据库目录写入探测失败：%s，%s", db_file, exc)
        return False
    return True


def _fallback_db_paths(db_name=_DB_NAME):
    local = os.environ.get("LOCALAPPDATA")
    if local:
        yield Path(local) / config.APP_NAME / db_name
    try:
        yield Path.home() / "Documents" / config.APP_NAME / db_name
    except RuntimeError as exc:
        logger.warning("无法定位 MI 数据库的用户文档目录：%s", exc)
    yield Path(__file__).resolve().parents[2] / "mi_data" / db_name
    try:
        yield Path(gettempdir()) / config.APP_NAME / db_name
    except OSError as exc:
        logger.warning("无法定位 MI 数据库的临时备用目录：%s", exc)


def _migrate_db(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=str(target.parent), suffix=".db", delete=False) as file:
        staged = Path(file.name)
    try:
        with closing(sqlite3.connect(source.absolute().as_uri() + "?mode=ro", uri=True)) as original:
            original.execute("BEGIN")
            original.execute("PRAGMA schema_version").fetchone()
            if original.execute("PRAGMA journal_mode").fetchone()[0] == "wal":
                with closing(sqlite3.connect(str(staged))) as snapshot:
                    original.backup(snapshot)
            else:
                shutil.copy2(source, staged)
        _clear_readonly(staged)
        try:
            if os.name == "nt":
                staged.rename(target)
            else:
                os.link(staged, target)
        except FileExistsError:
            # 并发启动时保留先完成迁移的数据库。
            logger.warning("MI 数据库迁移目标已存在，保留该库：%s", target)
    finally:
        staged.unlink(missing_ok=True)


def _resolve_default_db_path(db_name=_DB_NAME):
    try:
        preferred = config.config_dir() / db_name
    except OSError as exc:
        base = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
        preferred = Path(base) / config.APP_NAME / db_name
        logger.warning("MI 数据库默认目录无法使用：%s，%s", preferred, exc)
    else:
        if _can_write_sqlite(preferred):
            return preferred

    migration_failed = False
    candidates = tuple(_fallback_db_paths(db_name))
    for candidate in candidates:
        if candidate == preferred or not _can_write_sqlite(candidate):
            continue
        source = preferred
        try:
            if not candidate.exists():
                # 旧版备用库可能已有新增单据，提升到新目录时保留这份历史。
                source = next((path for path in candidates if path not in (preferred, candidate) and path.exists()),
                              preferred)
                if source.exists():
                    _migrate_db(source, candidate)
        except (OSError, sqlite3.Error) as exc:
            migration_failed = True
            logger.warning("MI 数据库迁移失败：%s → %s，%s", source, candidate, exc)
            continue
        logger.warning("MI 数据库默认路径无法写入，已切换：%s → %s", preferred, candidate)
        return candidate
    if migration_failed:
        raise MiError(f"MI 数据库无法迁移到备用目录，请检查旧库是否可读取（{preferred}）")
    raise MiError("找不到可写的 MI 数据库目录，请检查目录权限或安全软件设置后重试")


class MiStorage:
    def __init__(self, db_path=None, *, edition=MI_EDITION_XYTD):
        self._edition = normalize_mi_edition(edition)
        db_name = _GENERIC_DB_NAME if self.edition == MI_EDITION_GENERIC else _DB_NAME
        self.db_path = Path(db_path) if db_path is not None else _resolve_default_db_path(db_name)
        self.using_temp_fallback = False
        if db_path is None:
            try:
                self.using_temp_fallback = Path(gettempdir()).resolve() in self.db_path.resolve().parents
            except OSError as exc:
                logger.warning("无法定位 MI 数据库的临时目录：%s", exc)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(self.db_path), isolation_level=None)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")
            self._initialize()
        except BaseException:
            self.close()
            raise

    @property
    def edition(self) -> str:
        return self._edition

    def close(self):
        self._db.close()

    @contextmanager
    def _transaction(self, *, write=False):
        self._db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self._db.commit()
        except BaseException:
            self._db.rollback()
            raise

    def _initialize(self):
        with self._transaction(write=True):
            has_tables = self._db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' LIMIT 1").fetchone()
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS mi_settings (
                    key TEXT PRIMARY KEY NOT NULL,
                    value TEXT NOT NULL
                )
            """)
            stored_edition = self._setting("edition", None)
            database_edition = stored_edition
            if database_edition is None:
                database_edition = MI_EDITION_XYTD if has_tables else self.edition
            if database_edition != self.edition:
                raise MiError(f"MI 数据库版本为 {database_edition}，不能以 {self.edition} 模式打开：{self.db_path}")
            if stored_edition is None:
                self._set_setting("edition", database_edition)

            for table, _, _ in CATALOGS.values():
                self._db.execute(f"""
                    CREATE TABLE IF NOT EXISTS {table} (
                        record_key TEXT PRIMARY KEY NOT NULL,
                        sort_order INTEGER NOT NULL,
                        record_json TEXT NOT NULL
                    )
                """)
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS mi_excel_template (
                    id TEXT PRIMARY KEY NOT NULL,
                    file_name TEXT NOT NULL,
                    schema_json TEXT NOT NULL,
                    workbook_blob BLOB,
                    updated_at TEXT NOT NULL
                )
            """)
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS mi_documents (
                    id TEXT PRIMARY KEY NOT NULL,
                    model_no TEXT NOT NULL,
                    board_type TEXT NOT NULL,
                    customer_code TEXT NOT NULL,
                    customer_name TEXT NOT NULL,
                    version TEXT NOT NULL,
                    bom_count INTEGER NOT NULL,
                    step_count INTEGER NOT NULL,
                    aux_count INTEGER NOT NULL,
                    updated_at TEXT NOT NULL,
                    doc_json TEXT NOT NULL
                )
            """)
            self._db.execute("""
                CREATE INDEX IF NOT EXISTS mi_documents_board_updated
                ON mi_documents (board_type, updated_at DESC)
            """)
            self._db.execute("""
                CREATE INDEX IF NOT EXISTS mi_documents_updated
                ON mi_documents (updated_at DESC, id)
            """)
            if not self._setting("initialized"):
                self._initialize_seed()
            elif self.edition == MI_EDITION_XYTD:
                if self._setting("param_categories_seeded") != "1":
                    if not self._db.execute("SELECT 1 FROM official_param_dict_categories LIMIT 1").fetchone():
                        for row in seed_data.legacy_param_categories(self._records("param_dict_items")):
                            self._put_record("param_dict_categories", row)
                    self._set_setting("param_categories_seeded", "1")
                self._migrate_pack_remark()

    def _initialize_seed(self):
        if self.edition == MI_EDITION_GENERIC:
            library, version, password = seed_data.GENERIC_EMPTY_LIBRARY, seed_data.GENERIC_LIBRARY_VERSION, "admin1234"
            self._put_excel_template(seed_data.default_generic_template_schema(), "", None)
        else:
            library, version, password = seed_data.OFFICIAL_LIBRARY, seed_data.LIBRARY_VERSION, "xytd1234"
        validate_library(library)
        for catalog in OFFICIAL_CATALOGS:
            for row in library.get(catalog, []):
                self._put_record(catalog, row)
        self._write_password(password)
        self._set_setting("library_version", version)
        self._set_setting("initialized", "1")
        self._set_setting("param_categories_seeded", "1")

    def _migrate_pack_remark(self):
        # 这里只迁移官方包装模板，未重存的历史单据由 Excel 导出时兼容。
        record = self._db.execute(
            "SELECT record_json FROM official_process_modules WHERE record_key = 'mod_pack'"
        ).fetchone()
        if record is None:
            return
        module = parse_json(record["record_json"], "包装入库模块")
        if module.get("steps"):
            step = module["steps"][0]
            if (step.get("extra_param", "").strip() == seed_data.PACK_LABEL_REMARK
                    and not step.get("remark", "").strip()):
                step.update(extra_param="", remark=seed_data.PACK_LABEL_REMARK)
                self._db.execute("UPDATE official_process_modules SET record_json = ? WHERE record_key = 'mod_pack'",
                                 (json_text(module),))

    def _setting(self, key, default=""):
        row = self._db.execute("SELECT value FROM mi_settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def _set_setting(self, key, value):
        self._db.execute("""
            INSERT INTO mi_settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (key, value))

    def _write_password(self, password):
        salt = os.urandom(16)
        self._set_setting("admin_salt", salt.hex())
        self._set_setting("admin_hash", _password_hash(password, salt).hex())

    def authenticate(self, username, password):
        if username != _ADMIN_USER:
            return False
        with self._transaction():
            return self._matches_password(password)

    def _matches_password(self, password):
        try:
            salt = bytes.fromhex(self._setting("admin_salt"))
            stored = bytes.fromhex(self._setting("admin_hash"))
        except ValueError as exc:
            raise MiError("管理员认证数据损坏") from exc
        if len(salt) != 16 or len(stored) != 32:
            raise MiError("管理员认证数据损坏")
        return hmac.compare_digest(_password_hash(password, salt), stored)

    def change_password(self, old_password, new_password):
        if len(new_password) < 4:
            raise MiError("新密码至少需要 4 个字符")
        with self._transaction(write=True):
            if not self._matches_password(old_password):
                raise MiError("原密码不正确")
            self._write_password(new_password)

    def _records(self, catalog):
        table = CATALOGS[catalog][0]
        rows = self._db.execute(f"""
            SELECT record_json FROM {table} ORDER BY sort_order, rowid
        """)
        records = [parse_json(row["record_json"], "数据库库记录") for row in rows]
        return [normalize_record(catalog, row) for row in records]

    def _official_records(self):
        return {key: self._records(key) for key in OFFICIAL_CATALOGS}

    def library_version(self) -> str:
        with self._transaction():
            return self._setting("library_version")

    def official_snapshot(self, *, include_excel_template=False):
        with self._transaction():
            official = self._official_records()
            if include_excel_template and self.edition == MI_EDITION_GENERIC:
                template = self.get_excel_template()
                _, workbook = self.get_excel_template_workbook()
                official["excel_template"] = {
                    "schema": template["schema"], "file_name": template["file_name"], "workbook": workbook,
                }
            return official

    def get_excel_template(self) -> dict:
        row = self._db.execute("""
            SELECT file_name, schema_json, workbook_blob IS NOT NULL AS has_workbook, updated_at
            FROM mi_excel_template WHERE id = 'active'
        """).fetchone()
        if row is None:
            return {"schema": seed_data.default_generic_template_schema(), "file_name": "",
                    "has_workbook": False, "updated_at": ""}
        return {
            "schema": normalize_template_schema(parse_json(row["schema_json"], "数据库 Excel 模板契约")),
            "file_name": row["file_name"],
            "has_workbook": bool(row["has_workbook"]),
            "updated_at": row["updated_at"],
        }

    def get_excel_template_workbook(self) -> Tuple[str, Optional[bytes]]:
        row = self._db.execute("SELECT file_name, workbook_blob FROM mi_excel_template WHERE id = 'active'").fetchone()
        return (row["file_name"], row["workbook_blob"]) if row is not None else ("", None)

    def _put_excel_template(self, schema, file_name, workbook, *, keep_workbook=False):
        if workbook is not None and (not isinstance(workbook, bytes) or not workbook):
            raise MiError("Excel 工作簿必须为非空二进制内容")
        self._db.execute("""
            INSERT INTO mi_excel_template (id, file_name, schema_json, workbook_blob, updated_at)
            VALUES ('active', :file_name, :schema, :workbook, :updated_at)
            ON CONFLICT(id) DO UPDATE SET
                file_name = CASE WHEN :keep_workbook THEN mi_excel_template.file_name ELSE excluded.file_name END,
                schema_json = excluded.schema_json,
                workbook_blob = CASE WHEN :keep_workbook THEN mi_excel_template.workbook_blob
                                     ELSE excluded.workbook_blob END,
                updated_at = excluded.updated_at
        """, {"file_name": file_name, "schema": json_text(schema), "workbook": workbook,
              "updated_at": timestamp(), "keep_workbook": keep_workbook})

    def save_excel_template(self, schema, *, file_name=None, workbook_bytes=None) -> dict:
        schema = normalize_template_schema(schema)
        keep_workbook = workbook_bytes is None
        name = "" if keep_workbook else string(
            schema["source_file_name"] if file_name is None else file_name, "Excel 工作簿文件名"
        )
        with self._transaction(write=True):
            self._put_excel_template(schema, name, workbook_bytes, keep_workbook=keep_workbook)
            return self.get_excel_template()

    def library_snapshot(self):
        with self._transaction():
            library = self._official_records()
            params = {}
            for item in library["param_dict_items"]:
                params.setdefault(item["dict_key"], []).append(item["value"])
            return {
                "library_version": self._setting("library_version"),
                "imported_at": self._setting("imported_at"),
                "process_modules": library.pop("official_modules") + self._records("local_modules"),
                "param_dicts": params,
                **library,
            }

    def _put_record(self, catalog, row):
        table = CATALOGS[catalog][0]
        self._db.execute(f"""
            INSERT INTO {table} (record_key, sort_order, record_json) VALUES (?, ?, ?)
            ON CONFLICT(record_key) DO UPDATE SET
                sort_order = excluded.sort_order, record_json = excluded.record_json
        """, (record_key(catalog, row), row.get("sort_order", 0), json_text(row)))

    def save_record(self, catalog, value):
        row = normalize_record(catalog, value)
        with self._transaction(write=True):
            if catalog == "param_dict_categories" and not row["is_builtin"]:
                row["is_builtin"] = any(old["key"] == row["key"] and old["is_builtin"]
                                        for old in self._records(catalog))
            self._put_record(catalog, row)
            if catalog in OFFICIAL_CATALOGS:
                library = self._official_records()
                validate_library(library)
                if catalog == "board_frameworks":
                    self._ensure_board_type(row["board_type"], library["param_dict_items"])
        return row

    def _ensure_board_type(self, board_type, parameters):
        board_types = [item for item in parameters if item["dict_key"] == "board_types"]
        if not any(item["value"] == board_type for item in board_types):
            self._put_record("param_dict_items", normalize_record("param_dict_items", {
                "dict_key": "board_types", "value": board_type,
                # 同排序值按插入顺序读取，因此新选项排在当前字典末尾。
                "sort_order": board_types[-1]["sort_order"] if board_types else 1,
            }))

    def batch_assign_material_group(self, material_ids, group_id=""):
        ids = dict.fromkeys(required(value, "材料型号标识")
                            for value in array(material_ids, "材料型号标识列表"))
        if not ids:
            return 0
        group_id = string(group_id, "材料分组标识").strip()
        with self._transaction(write=True):
            library = self._official_records()
            materials = {row["id"]: row for row in library["official_materials"]}
            if ids.keys() - materials.keys():
                raise MiError("所选材料中有型号不存在，请刷新后重试")
            if group_id and not any(group["id"] == group_id for group in library["material_groups"]):
                raise MiError("目标材料分组不存在，请刷新后重试")
            for key in ids:
                materials[key]["group_id"] = group_id
            validate_library(library)
            for key in ids:
                self._put_record("official_materials", materials[key])
        return len(ids)

    def _delete_record(self, catalog, key):
        table = CATALOGS[catalog][0]
        return self._db.execute(f"DELETE FROM {table} WHERE record_key = ?", (key,)).rowcount

    def delete_record(self, catalog, key):
        key = required(key, "库记录标识")
        if catalog == "customer_rules":
            key = key.casefold()
        with self._transaction(write=True):
            if self.edition == MI_EDITION_XYTD and catalog == "material_types" and key == "soft_board":
                raise MiError("「软板」是基础主材料种类，不能删除")
            if catalog == "board_frameworks":
                if any(row["is_default"] and row["board_type"] == key
                       for row in self._records(catalog)):
                    raise MiError("不能删除默认板类框架")
            if not self._delete_record(catalog, key):
                raise MiError("找不到对应的库记录")
            if catalog == "material_types":
                self._delete_dependents("material_groups", "material_type_key", key)
                self._delete_dependents("official_materials", "material_type_key", key)
                self._delete_dependents("material_bindings", "material_type_key", key)
            elif catalog == "board_frameworks":
                self._delete_dependents("material_bindings", "board_type", key)
            elif catalog == "param_dict_categories":
                self._delete_dependents("param_dict_items", "dict_key", key)
            elif catalog == "material_groups":
                for row in self._records("official_materials"):
                    if row["group_id"] == key:
                        self._put_record("official_materials", {**row, "group_id": ""})
                self._delete_binding_targets("group", key)
            elif catalog == "official_materials":
                self._delete_binding_targets("material", key)
            elif catalog == "official_modules":
                self._delete_dependents("material_bindings", "module_id", key)
                self._remove_module_references(key)

    def _delete_dependents(self, catalog, field, key):
        for row in self._records(catalog):
            if row[field] == key:
                self._delete_record(catalog, record_key(catalog, row))

    def _delete_binding_targets(self, scope, key):
        for row in self._records("material_bindings"):
            if row["scope_type"] == scope and row["target_id"] == key:
                self._delete_record("material_bindings", row["id"])

    def _remove_module_references(self, module_id):
        for row in self._records("board_frameworks"):
            if module_id in row["module_ids"]:
                row["module_ids"] = [key for key in row["module_ids"] if key != module_id]
                self._put_record("board_frameworks", row)
        for row in self._records("customer_rules"):
            rules = [rule for rule in row["rules"]
                     if not (rule["action"] == "insert_module" and rule["module_id"] == module_id)]
            if len(rules) != len(row["rules"]):
                row["rules"] = rules
                self._put_record("customer_rules", row)

    def _backup(self):
        backup = self.db_path.with_suffix(".db.bak")
        with NamedTemporaryFile(dir=str(backup.parent), suffix=".tmp", delete=False) as file:
            temp = Path(file.name)
        try:
            with closing(sqlite3.connect(str(self.db_path))) as source:
                with closing(sqlite3.connect(str(temp))) as target:
                    source.backup(target)
            os.replace(temp, backup)
        finally:
            temp.unlink(missing_ok=True)

    def replace_official_library(self, library, version, *, excel_template=None):
        validate_library(library)
        if excel_template is not None:
            if self.edition != MI_EDITION_GENERIC:
                raise MiError("专版工艺库不能导入通用 Excel 模板")
            template = mapping(excel_template, "Excel 模板")
            schema = normalize_template_schema(template.get("schema"))
            file_name = string(template.get("file_name", ""), "Excel 工作簿文件名")
        with self._transaction(write=True):
            try:
                self._backup()
            except OSError as exc:
                logger.warning("MI 官方库导入前备份失败：%s，%s", self.db_path, exc)
                raise MiError("官方数据包导入失败，无法备份旧库，请检查数据库目录权限") from exc
            for catalog in OFFICIAL_CATALOGS:
                table = CATALOGS[catalog][0]
                self._db.execute(f"DELETE FROM {table}")
                records = library.get(catalog, []) if catalog == "material_groups" else library[catalog]
                for row in records:
                    self._put_record(catalog, row)
            if excel_template is not None:
                self._put_excel_template(schema, file_name, template.get("workbook"))
            self._set_setting("library_version", version)
            self._set_setting("imported_at", timestamp())
            self._set_setting("param_categories_seeded", "1")

    def list_documents(self, keyword="", board_type=""):
        keyword = keyword.strip().lower()
        fields = ", ".join(_SUMMARY_FIELDS)
        rows = self._db.execute(f"""
            SELECT {fields} FROM mi_documents
            WHERE (? = '' OR board_type = ?)
              AND (? = '' OR instr(lower(model_no), ?) > 0
                   OR instr(lower(customer_code), ?) > 0 OR instr(lower(customer_name), ?) > 0)
            ORDER BY updated_at DESC, id
        """, (board_type.strip(), board_type.strip(), keyword, keyword, keyword, keyword))
        return [{**dict(row), "updated_at": row["updated_at"][:19]} for row in rows]

    def find_conflicting_documents(self, models):
        target = {model.strip().casefold() for model in models if model.strip()}
        if not target:
            return []
        conflicts = []
        rows = self._db.execute("SELECT id, updated_at, doc_json FROM mi_documents ORDER BY updated_at DESC, id")
        for row in rows:
            doc = parse_json(row["doc_json"], "数据库 MI 单据")
            header = doc["header"]
            matched = [model for model in header_models(header) if model.casefold() in target]
            if matched:
                conflicts.append({
                    "id": row["id"], "model_no": format_models_inline(header),
                    "customer_name": format_customers_inline(header), "version": doc["version"],
                    "updated_at": row["updated_at"][:19], "matched_models": matched,
                })
        return conflicts

    def load_document(self, doc_id):
        row = self._db.execute(
            "SELECT doc_json FROM mi_documents WHERE id = ?", (doc_id,)
        ).fetchone()
        if row is None:
            raise MiError("找不到该 MI 单据")
        doc = parse_json(row["doc_json"], "数据库 MI 单据")
        return normalize_document(doc, preserve_legacy_origin=True, edition=self.edition)

    def _write_document(self, doc):
        header = doc["header"]
        self._db.execute("""
            INSERT INTO mi_documents
                (id, model_no, board_type, customer_code, customer_name, version,
                 bom_count, step_count, aux_count, updated_at, doc_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                model_no = excluded.model_no, board_type = excluded.board_type,
                customer_code = excluded.customer_code, customer_name = excluded.customer_name,
                version = excluded.version, bom_count = excluded.bom_count,
                step_count = excluded.step_count, aux_count = excluded.aux_count,
                updated_at = excluded.updated_at, doc_json = excluded.doc_json
        """, (doc["id"], format_models_inline(header), header["board_type"], header["customer_code"],
              format_customers_inline(header), doc["version"], len(doc["bom_items"]),
              len(doc["process_steps"]), len(doc["aux_cards"]),
              doc["updated_at"].replace("T", " "), json_text(doc)))

    def save_document(self, value):
        doc = normalize_document(value, preserve_legacy_origin=True, edition=self.edition)
        return self._save_document(doc)

    def import_document(self, value, overwrite_doc_id=""):
        doc = normalize_document(value, preserve_legacy_origin=True, edition=self.edition)
        doc["id"] = overwrite_doc_id.strip()
        return self._save_document(doc, require_model_match=True)

    def _save_document(self, doc, require_model_match=False):
        with self._transaction(write=True):
            now = timestamp()
            if doc["id"]:
                existing = self.load_document(doc["id"])
                if require_model_match:
                    target = {m.casefold() for m in header_models(existing["header"])}
                    if not any(m.casefold() in target for m in header_models(doc["header"])):
                        raise MiError("目标单据与导入单据没有相同型号，请重新预检")
                doc["created_at"] = existing["created_at"]
            else:
                doc["id"] = new_id()
                doc["created_at"] = now
            doc["updated_at"] = now
            self._write_document(doc)
        return doc

    def delete_document(self, doc_id):
        with self._transaction(write=True):
            result = self._db.execute("DELETE FROM mi_documents WHERE id = ?", (doc_id,))
            if not result.rowcount:
                raise MiError("找不到该 MI 单据")

    def duplicate_document(self, doc_id, new_model_no):
        model_no = required(new_model_no, "生产型号")
        with self._transaction(write=True):
            doc = self.load_document(doc_id)
            doc["id"] = new_id()
            doc["header"]["model_no"] = model_no
            doc["header"]["shared_models"] = []
            doc["created_at"] = doc["updated_at"] = timestamp()
            self._write_document(doc)
        return doc
