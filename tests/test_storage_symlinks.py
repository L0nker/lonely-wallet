"""Managed database/key paths must never follow symbolic links."""
import ast
import os
import tempfile
from pathlib import Path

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
