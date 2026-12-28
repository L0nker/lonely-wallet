"""Managed database/key paths must never follow symbolic links."""
import ast
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
NODE = next(
    item for item in TREE.body
    if isinstance(item, ast.FunctionDef) and item.name == "_storage_path_without_symlinks"
)


def _validator(root):
    namespace = {"Path": Path, "os": os, "DATA_ROOT": Path(root)}
    exec(compile(ast.Module(body=[NODE], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)
    return namespace["_storage_path_without_symlinks"]



def test_pending_deletion_recovery_rejects_symlink_manifest_before_reading(tmp_path):
    import json
    import logging
    import shutil
    import uuid
    from datetime import datetime
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    root = tmp_path / "data"
    stage = root / ".deletion-staging" / "operation-1"
    outside = tmp_path / "outside-manifest.json"
    stage.mkdir(parents=True)
    outside.write_text(json.dumps({"items": [], "user_id": "external-user"}), encoding="utf-8")
    (stage / "manifest.json").symlink_to(outside)

    required = [
        "_storage_path_without_symlinks",
        "recover_pending_account_deletions",
    ]
    nodes = [
        next(item for item in TREE.body if isinstance(item, ast.FunctionDef) and item.name == name)
        for name in required
    ]
    namespace = {
        "Path": Path,
        "os": os,
        "json": json,
        "DATA_ROOT": root,
        "identity_connection": lambda: pytest.fail("manifesto inseguro não deve provocar consulta ao banco"),
        "app": SimpleNamespace(logger=logging.getLogger("storage-symlink-test")),
        "WalletDeletionInProgress": RuntimeError,
        "BOOT_ID": "test-boot",
        "_marker_matches_current_process": lambda _path: False,
    }
    exec(
        compile(ast.Module(body=nodes, type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"),
        namespace,
    )

    with pytest.raises(RuntimeError, match="link simbólico"):
        namespace["recover_pending_account_deletions"]()
    assert outside.read_text(encoding="utf-8") == json.dumps(
        {"items": [], "user_id": "external-user"}
    )



def test_predelete_backup_refuses_symlinked_backup_root_before_opening_databases(tmp_path):
    import logging
    import shutil
    from types import SimpleNamespace

    root = tmp_path / "data"
    outside = root / "another-users-data"
    root.mkdir()
    outside.mkdir()
    (root / "backups").symlink_to(outside, target_is_directory=True)

    nodes = [
        next(item for item in TREE.body if isinstance(item, ast.FunctionDef) and item.name == name)
        for name in (
            "_storage_path_without_symlinks",
            "_ensure_private_data_directory",
            "create_predelete_backup",
        )
    ]
    namespace = {
        "Path": Path,
        "os": os,
        "uuid": __import__("uuid"),
        "tempfile": tempfile,
        "sqlite3": __import__("sqlite3"),
        "shutil": shutil,
        "datetime": __import__("datetime").datetime,
        "TZ": __import__("zoneinfo").ZoneInfo("America/Sao_Paulo"),
        "DATA_ROOT": root,
        "db": lambda: pytest.fail("banco financeiro não deveria ser aberto"),
        "token_db": lambda: pytest.fail("cofre de tokens não deveria ser aberto"),
        "active_db_path": lambda: str(root / "ativos.db"),
        "active_token_db_path": lambda: str(root / "tokens.db"),
        "rotate_predelete_backups": lambda *_args, **_kwargs: [],
        "app": SimpleNamespace(logger=logging.getLogger("predelete-backup-test")),
    }
    exec(
        compile(ast.Module(body=nodes, type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"),
        namespace,
    )

    with patch.dict(os.environ, {"BACKUP_DIR": str(root / "backups")}):
        with pytest.raises(RuntimeError, match="link simbólico"):
            namespace["create_predelete_backup"]()
    assert list(outside.iterdir()) == []

def test_quote_schema_migration_backup_refuses_symlinked_backup_directory(tmp_path):
    import logging
    import re
    import uuid
    from datetime import datetime, timezone
    from types import SimpleNamespace

    root = tmp_path / "data"
    root.mkdir()
    outside = root / "other-backups"
    outside.mkdir()
    (root / "backups").symlink_to(outside, target_is_directory=True)

    class _Result:
        def __init__(self, value):
            self.value = value
        def fetchone(self):
            return self.value

    class _Connection:
        def execute(self, sql):
            if "name='quotes'" in sql:
                return _Result(None)
            if "COUNT(*)" in sql:
                return _Result((1,))
            raise AssertionError(f"SQL inesperado: {sql}")
        def backup(self, *_args, **_kwargs):
            pytest.fail("backup SQLite não deve iniciar com diretório inseguro")

    def no_connect(*_args, **_kwargs):
        pytest.fail("SQLite não deve abrir arquivo fora do caminho validado")

    nodes = [
        next(item for item in TREE.body if isinstance(item, ast.FunctionDef) and item.name == name)
        for name in (
            "_storage_path_without_symlinks",
            "_ensure_private_data_directory",
            "_backup_quote_table_migration_if_needed",
        )
    ]
    namespace = {
        "Path": Path,
        "os": os,
        "re": re,
        "uuid": uuid,
        "tempfile": tempfile,
        "sqlite3": SimpleNamespace(connect=no_connect, Error=Exception),
        "datetime": datetime,
        "timezone": timezone,
        "DATA_ROOT": root,
        "active_scope_key": lambda: "user-a:wallet-a",
        "_storage_path_without_symlinks": None,
        "app": SimpleNamespace(logger=logging.getLogger("quote-backup-symlink-test")),
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)

    with pytest.raises(RuntimeError, match="link simbólico"):
        namespace["_backup_quote_table_migration_if_needed"](_Connection(), root / "users" / "user-a" / "ativos.db")
    assert list(outside.iterdir()) == []



def test_creation_rollback_refuses_in_volume_symlink_to_another_users_tree(tmp_path):
    root = tmp_path / "data"
    users = root / "users"
    victim = users / "bob"
    (victim / "wallets" / "wallet-2").mkdir(parents=True)
    (victim / "wallets" / "wallet-2" / "ativos.db").write_bytes(b"bob portfolio")
    (users / "alice").symlink_to(victim, target_is_directory=True)

    helper = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_remove_created_storage_tree"
    )
    path_validator = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_storage_path_without_symlinks"
    )
    namespace = {
        "Path": Path,
        "os": os,
        "shutil": __import__("shutil"),
        "DATA_ROOT": root,
        "_storage_path_without_symlinks": None,
    }
    exec(
        compile(ast.Module(body=[path_validator, helper], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"),
        namespace,
    )

    with pytest.raises(RuntimeError, match="link simbólico"):
        namespace["_remove_created_storage_tree"](users / "alice")
    assert (victim / "wallets" / "wallet-2" / "ativos.db").read_bytes() == b"bob portfolio"


def test_creation_rollback_refuses_paths_outside_data_root(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.db").write_bytes(b"external")

    helper = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_remove_created_storage_tree"
    )
    path_validator = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_storage_path_without_symlinks"
    )
    namespace = {
        "Path": Path,
        "os": os,
        "shutil": __import__("shutil"),
        "DATA_ROOT": root,
        "_storage_path_without_symlinks": None,
    }
    exec(
        compile(ast.Module(body=[path_validator, helper], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"),
        namespace,
    )

    with pytest.raises(RuntimeError, match="saiu do volume"):
        namespace["_remove_created_storage_tree"](outside)
    assert (outside / "keep.db").read_bytes() == b"external"

def test_legacy_auth_record_rejects_symlinked_token_database_before_reading(tmp_path):
    root = tmp_path / "data"
    outside = tmp_path / "outside-tokens.db"
    root.mkdir()
    outside.write_bytes(b"external credentials")
    linked = root / "tokens.db"
    linked.symlink_to(outside)

    helper = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_storage_path_without_symlinks"
    )
    function = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_legacy_auth_record"
    )
    namespace = {
        "Path": Path,
        "os": os,
        "DATA_ROOT": root,
        "TOKEN_DB_PATH": str(linked),
        "sqlite3": type("SQLite", (), {
            "connect": staticmethod(lambda *_args, **_kwargs: pytest.fail("não deve ler tokens externos")),
            "Row": object,
        })(),
        "_storage_path_without_symlinks": None,
    }
    exec(compile(ast.Module(body=[helper, function], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)

    with pytest.raises(RuntimeError, match="link simbólico"):
        namespace["_legacy_auth_record"]()
    assert outside.read_bytes() == b"external credentials"

def test_storage_path_rejects_database_file_symlink(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    outside = tmp_path / "outside.db"
    outside.write_bytes(b"external database")
    linked = root / "ativos.db"
    linked.symlink_to(outside)

    validate = _validator(root)
    import pytest
    with pytest.raises(RuntimeError, match="link simbólico"):
        validate(linked, "banco financeiro")
    assert outside.read_bytes() == b"external database"


def test_storage_path_rejects_symlink_in_parent_directory(tmp_path):
    root = tmp_path / "data"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    outside_file = outside / "tokens.db"
    outside_file.write_bytes(b"external credentials")
    (root / "users").symlink_to(outside, target_is_directory=True)

    validate = _validator(root)
    import pytest
    with pytest.raises(RuntimeError, match="link simbólico"):
        validate(root / "users" / "tokens.db", "banco de credenciais")
    assert outside_file.read_bytes() == b"external credentials"


def test_storage_path_allows_normal_files_and_explicit_external_paths(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    normal = root / "ativos.db"
    normal.touch()
    external = tmp_path / "external" / "tokens.db"
    validate = _validator(root)

    assert validate(normal, "banco financeiro") == str(normal)
    assert validate(external, "banco de credenciais") == str(external)

def test_legacy_database_migration_rejects_symlink_source_before_reading(tmp_path):
    root = tmp_path / "data"
    outside = tmp_path / "legacy.db"
    root.mkdir()
    outside.write_bytes(b"outside database")
    link = root / "carteira.db"
    link.symlink_to(outside)
    validate = _validator(root)

    migration = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "migrate_legacy_database"
    )
    namespace = {
        "Path": Path,
        "_storage_path_without_symlinks": validate,
        "os": os,
    }
    exec(compile(ast.Module(body=[migration], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)

    import pytest
    with pytest.raises(RuntimeError, match="link simbólico"):
        namespace["migrate_legacy_database"](link, root / "ativos.db")
    assert outside.read_bytes() == b"outside database"


def test_legacy_token_merge_rejects_symlink_source_before_reading(tmp_path):
    root = tmp_path / "data"
    outside = tmp_path / "legacy-tokens.db"
    root.mkdir()
    outside.write_bytes(b"outside credentials")
    link = root / "users" / "user-a" / "tokens.db"
    link.parent.mkdir(parents=True)
    link.symlink_to(outside)
    validate = _validator(root)

    merge = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_merge_legacy_wallet_tokens"
    )
    namespace = {
        "Path": Path,
        "_storage_path_without_symlinks": validate,
        "os": os,
    }
    exec(compile(ast.Module(body=[merge], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)

    import pytest
    with pytest.raises(RuntimeError, match="link simbólico"):
        namespace["_merge_legacy_wallet_tokens"](link, root / "users" / "user-a" / "tokens.db")
    assert outside.read_bytes() == b"outside credentials"

def test_legacy_json_cache_read_write_paths_are_validated_before_file_io():
    expected = {
        "_dashboard_cache_signature",
        "_load_last_valid_quote",
        "_save_last_valid_quote",
        "_load_sgs_cache_from_disk",
        "_persist_sgs_cache",
    }
    functions = {
        node.name: ast.unparse(node)
        for node in TREE.body if isinstance(node, ast.FunctionDef)
    }
    for name in expected:
        assert name in functions
        assert "_storage_path_without_symlinks" in functions[name]

    assert "open(QUOTE_HISTORY_PATH" not in functions["_load_last_valid_quote"]
    assert "open(QUOTE_HISTORY_PATH" not in functions["_save_last_valid_quote"]
    assert "open(SGS_CACHE_PATH" not in functions["_load_sgs_cache_from_disk"]
    assert "os.replace(tmp_path, SGS_CACHE_PATH)" not in functions["_persist_sgs_cache"]

def test_quote_worker_lease_rejects_identity_database_symlink(tmp_path):
    root = tmp_path / "data"
    outside = tmp_path / "outside-users.db"
    root.mkdir()
    outside.write_bytes(b"identity database")
    linked = root / "users.db"
    linked.symlink_to(outside)

    worker_start = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_start_quote_worker"
    )
    namespace = {
        "Path": Path,
        "os": os,
        "DATA_ROOT": root,
        "USER_DB_PATH": str(linked),
        "QUOTE_WORKER": None,
        "_quote_worker_tick": lambda: None,
        "QuoteWorker": lambda *args, **kwargs: pytest.fail("worker não deveria ser criado"),
        "_storage_path_without_symlinks": _validator(root),
        "app": type("App", (), {"debug": False, "logger": object()})(),
    }
    exec(compile(ast.Module(body=[worker_start], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)

    with patch.dict(os.environ, {"LONELY_WALLET_ENABLE_QUOTE_WORKER": "1"}):
        with pytest.raises(RuntimeError, match="link simbólico"):
            namespace["_start_quote_worker"]()
    assert outside.read_bytes() == b"identity database"


def test_quote_worker_lease_receives_validated_identity_database_path(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    identity = root / "users.db"
    identity.touch()
    created = {}

    class FakeWorker:
        def __init__(self, path, callback, **kwargs):
            created["path"] = path
        def start(self):
            return True

    worker_start = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_start_quote_worker"
    )
    namespace = {
        "Path": Path,
        "os": os,
        "DATA_ROOT": root,
        "USER_DB_PATH": str(identity),
        "QUOTE_WORKER": None,
        "_quote_worker_tick": lambda: None,
        "QuoteWorker": FakeWorker,
        "_storage_path_without_symlinks": _validator(root),
        "app": type("App", (), {"debug": False, "logger": object()})(),
    }
    exec(compile(ast.Module(body=[worker_start], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)

    with patch.dict(os.environ, {"LONELY_WALLET_ENABLE_QUOTE_WORKER": "1"}):
        assert namespace["_start_quote_worker"]() is True
    assert created["path"] == str(identity)


def test_sgs_json_cache_symlink_is_blocked_without_breaking_sqlite_snapshot(tmp_path):
    import json
    import math
    import threading
    import time

    root = tmp_path / "data"
    outside = tmp_path / "outside-sgs.json"
    root.mkdir()
    outside.write_text('{"external":"must remain untouched"}', encoding="utf-8")
    link = root / "sgs_cache.json"
    link.symlink_to(outside)
    stored = []

    persist = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_persist_sgs_cache"
    )
    namespace = {
        "SGS_CACHE_LOCK": threading.RLock(),
        "SGS_CACHE": {},
        "time": time,
        "math": math,
        "json": json,
        "os": os,
        "tempfile": tempfile,
        "threading": threading,
        "SGS_CACHE_PATH": str(link),
        "DATA_ROOT": root,
        "Path": Path,
        "_storage_path_without_symlinks": _validator(root),
        "_wallet_snapshot_store": lambda *args, **kwargs: stored.append(args[0]) or True,
        "app": type("App", (), {"logger": type("Logger", (), {"warning": lambda *args: None})()})(),
    }
    exec(compile(ast.Module(body=[persist], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)

    namespace["_persist_sgs_cache"]()
    assert stored == ["macro:sgs"]
    assert outside.read_text(encoding="utf-8") == '{"external":"must remain untouched"}'
    assert list(root.glob("sgs_cache.json.*.tmp")) == []


def test_wallet_deletion_marker_rejects_symlink_parent(tmp_path):
    import re

    root = tmp_path / "data"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / ".deleting-wallets").symlink_to(outside, target_is_directory=True)

    required = [
        "_storage_path_without_symlinks",
        "_ensure_private_data_directory",
        "_create_wallet_deletion_marker",
    ]
    nodes = [next(item for item in TREE.body if isinstance(item, ast.FunctionDef) and item.name == name) for name in required]
    namespace = {"Path": Path, "os": os, "re": re, "DATA_ROOT": root, "BOOT_ID": "test-boot"}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)

    with pytest.raises(RuntimeError, match="link simbólico"):
        namespace["_create_wallet_deletion_marker"]("user-1", "wallet-1")
    assert list(outside.iterdir()) == []


def test_account_deletion_marker_rejects_symlink_parent(tmp_path):
    root = tmp_path / "data"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / ".deleting-users").symlink_to(outside, target_is_directory=True)

    required = [
        "_storage_path_without_symlinks",
        "_ensure_private_data_directory",
        "_create_account_deletion_marker",
    ]
    nodes = [next(item for item in TREE.body if isinstance(item, ast.FunctionDef) and item.name == name) for name in required]
    namespace = {"Path": Path, "os": os, "DATA_ROOT": root, "BOOT_ID": "test-boot"}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)

    with pytest.raises(RuntimeError, match="link simbólico"):
        namespace["_create_account_deletion_marker"]("user-1", reset_installation=False)
    assert list(outside.iterdir()) == []


def test_deletion_marker_creation_uses_private_mode_and_no_follow(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    required = [
        "_storage_path_without_symlinks",
        "_ensure_private_data_directory",
        "_create_account_deletion_marker",
    ]
    nodes = [next(item for item in TREE.body if isinstance(item, ast.FunctionDef) and item.name == name) for name in required]
    namespace = {"Path": Path, "os": os, "DATA_ROOT": root, "BOOT_ID": "test-boot"}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)

    marker = namespace["_create_account_deletion_marker"]("user-1", reset_installation=False)
    assert marker.read_text(encoding="ascii") == "test-boot"
    assert marker.stat().st_mode & 0o777 == 0o600

