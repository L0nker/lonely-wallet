"""Session signing key must be non-empty, durable, and shared by concurrent starters."""
import ast
import fcntl
import os
import secrets
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(MAIN)
NODE = next(
    item for item in TREE.body
    if isinstance(item, ast.FunctionDef) and item.name == "load_session_secret"
)


def _loader():
    path_validator = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_storage_path_without_symlinks"
    )
    namespace = {
        "os": os,
        "fcntl": fcntl,
        "secrets": secrets,
        "tempfile": tempfile,
        "Path": Path,
        "DATA_ROOT": Path("/srv/lonely-wallet-test-data"),
        "app": SimpleNamespace(logger=SimpleNamespace(warning=lambda *_: None)),
    }
    module = ast.Module(body=[path_validator, NODE], type_ignores=[])
    exec(compile(module, str(ROOT / "app" / "main.py"), "exec"), namespace)
    return namespace["load_session_secret"]


def _load(path):
    loader = _loader()
    with patch.dict(os.environ, {"SESSION_SECRET_FILE": str(path)}):
        return loader()


def test_missing_session_key_is_generated_with_private_permissions(tmp_path):
    path = tmp_path / ".session.key"
    secret = _load(path)
    assert len(secret) >= 64
    assert path.read_text(encoding="ascii") == secret
    assert path.stat().st_mode & 0o777 == 0o600
    assert (tmp_path / ".session.key.lock").stat().st_mode & 0o777 == 0o600


def test_empty_or_whitespace_session_key_is_replaced(tmp_path):
    path = tmp_path / ".session.key"
    path.write_text("  \n", encoding="ascii")
    secret = _load(path)
    assert secret and secret.strip() == secret
    assert secret != "  "
    assert path.read_text(encoding="ascii") == secret


def test_existing_valid_session_key_is_preserved(tmp_path):
    path = tmp_path / ".session.key"
    path.write_text("existing-session-signing-key", encoding="ascii")
    assert _load(path) == "existing-session-signing-key"
    assert path.read_text(encoding="ascii") == "existing-session-signing-key"


def test_concurrent_session_key_initialization_returns_one_shared_secret(tmp_path):
    path = tmp_path / ".session.key"
    loader = _loader()
    with patch.dict(os.environ, {"SESSION_SECRET_FILE": str(path)}):
        with ThreadPoolExecutor(max_workers=8) as executor:
            values = list(executor.map(lambda _: loader(), range(8)))
    assert len(set(values)) == 1
    assert path.read_text(encoding="ascii") == values[0]
    assert list(tmp_path.glob(".session.key.*.tmp")) == []
