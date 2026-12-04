from __future__ import annotations

import hashlib
import hmac
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

import config

from . import seed_data
from .models import (
    CATALOGS, OFFICIAL_CATALOGS, MiError, json_text, new_id, normalize_document,
    normalize_record, parse_json, record_key, required, timestamp, validate_library,
)


_ADMIN_USER = "admin"
_PASSWORD_ITERATIONS = 100_000
_SUMMARY_FIELDS = (
    "id", "model_no", "board_type", "customer_code", "customer_name", "version",
    "bom_count", "step_count", "aux_count", "updated_at",
)


def _password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PASSWORD_ITERATIONS)


class MiStorage:
    def __init__(self, db_path=None):
        self.db_path = Path(db_path) if db_path is not None else config.config_dir() / "mi_data.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(self.db_path), isolation_level=None)
        self._db.row_factory = sqlite3.Row
        try:
            self._initialize()
        except BaseException:
            self.close()
            raise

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
            for table, _, _ in CATALOGS.values():
                self._db.execute(f"""
                    CREATE TABLE IF NOT EXISTS {table} (
                        record_key TEXT PRIMARY KEY NOT NULL,
                        sort_order INTEGER NOT NULL,
                        record_json TEXT NOT NULL
                    )
                """)
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS mi_settings (
                    key TEXT PRIMARY KEY NOT NULL,
                    value TEXT NOT NULL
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
                validate_library(seed_data.OFFICIAL_LIBRARY)
                for catalog, records in seed_data.OFFICIAL_LIBRARY.items():
                    for row in records:
                        self._put_record(catalog, row)
                self._write_password("xytd1234")
                self._set_setting("library_version", seed_data.LIBRARY_VERSION)
                self._set_setting("initialized", "1")

    def _setting(self, key):
        row = self._db.execute("SELECT value FROM mi_settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else ""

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
        return [parse_json(row["record_json"], "数据库库记录") for row in rows]

    def _official_records(self):
        return {key: self._records(key) for key in OFFICIAL_CATALOGS}

    def official_snapshot(self):
        with self._transaction():
            return self._official_records()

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
            self._put_record(catalog, row)
            if catalog in OFFICIAL_CATALOGS:
                validate_library(self._official_records())
        return row

    def _delete_record(self, catalog, key):
        table = CATALOGS[catalog][0]
        return self._db.execute(f"DELETE FROM {table} WHERE record_key = ?", (key,)).rowcount

    def delete_record(self, catalog, key):
        key = required(key, "库记录标识")
        if catalog == "customer_rules":
            key = key.casefold()
        with self._transaction(write=True):
            if catalog == "board_frameworks":
                if any(row["is_default"] and row["board_type"] == key
                       for row in self._records(catalog)):
                    raise MiError("不能删除默认板类框架")
            if not self._delete_record(catalog, key):
                raise MiError("找不到对应的库记录")
            if catalog == "material_types":
                self._delete_dependents("official_materials", "material_type_key", key)
                self._delete_dependents("material_bindings", "material_type_key", key)
            elif catalog == "official_modules":
                self._delete_dependents("material_bindings", "module_id", key)
                self._remove_module_references(key)

    def _delete_dependents(self, catalog, field, key):
        for row in self._records(catalog):
            if row[field] == key:
                self._delete_record(catalog, record_key(catalog, row))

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

    def replace_official_library(self, library, version):
        validate_library(library)
        with self._transaction(write=True):
            self._backup()
            for catalog in OFFICIAL_CATALOGS:
                table = CATALOGS[catalog][0]
                self._db.execute(f"DELETE FROM {table}")
                for row in library[catalog]:
                    self._put_record(catalog, row)
            self._set_setting("library_version", version)
            self._set_setting("imported_at", timestamp())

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

    def load_document(self, doc_id):
        row = self._db.execute(
            "SELECT doc_json FROM mi_documents WHERE id = ?", (doc_id,)
        ).fetchone()
        if row is None:
            raise MiError("找不到该 MI 单据")
        return parse_json(row["doc_json"], "数据库 MI 单据")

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
        """, (doc["id"], header["model_no"], header["board_type"], header["customer_code"],
              header["customer_name"], doc["version"], len(doc["bom_items"]),
              len(doc["process_steps"]), len(doc["aux_cards"]),
              doc["updated_at"].replace("T", " "), json_text(doc)))

    def save_document(self, value):
        doc = normalize_document(value)
        with self._transaction(write=True):
            now = timestamp()
            if doc["id"]:
                doc["created_at"] = self.load_document(doc["id"])["created_at"]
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
            doc["created_at"] = doc["updated_at"] = timestamp()
            self._write_document(doc)
        return doc
