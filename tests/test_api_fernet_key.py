"""API Fernet key creation must be atomic and safe under concurrent startup."""
import ast
import fcntl
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def _cipher_factory(root, key_path):
    helper = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_storage_path_without_symlinks"
    )
    target = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_api_fernet"
    )
    namespace = {
        "Path": Path,
        "os": os,
        "fcntl": fcntl,
        "tempfile": tempfile,
        "Fernet": Fernet,
        "DATA_ROOT": Path(root),
        "API_KEY_FILE": str(key_path),
        "_storage_path_without_symlinks": None,
        "app": SimpleNamespace(logger=SimpleNamespace(warning=lambda *_: None)),
    }
    module = ast.Module(body=[helper, target], type_ignores=[])
    exec(compile(module, str(ROOT / "app" / "main.py"), "exec"), namespace)
    return namespace["_api_fernet"]


def test_api_fernet_creates_private_key_atomically(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    key_path = root / ".api-key"
    cipher = _cipher_factory(root, key_path)

    value = cipher()
    encrypted = value.encrypt(b"pluggy-secret")
    assert value.decrypt(encrypted) == b"pluggy-secret"
    assert key_path.exists()
    assert key_path.stat().st_mode & 0o777 == 0o600
    assert (root / ".api-key.lock").stat().st_mode & 0o777 == 0o600
    assert list(root.glob(".api-key.*.tmp")) == []


def test_api_fernet_concurrent_first_use_returns_one_shared_key(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    key_path = root / ".api-key"
    cipher = _cipher_factory(root, key_path)

    with ThreadPoolExecutor(max_workers=12) as executor:
        ciphers = list(executor.map(lambda _: cipher(), range(12)))

    encrypted = ciphers[0].encrypt(b"shared-api-credential")
    assert all(item.decrypt(encrypted) == b"shared-api-credential" for item in ciphers)
    assert key_path.stat().st_mode & 0o777 == 0o600
    assert list(root.glob(".api-key.*.tmp")) == []


def test_api_fernet_does_not_replace_existing_empty_key(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    key_path = root / ".api-key"
    key_path.write_bytes(b"")
    cipher = _cipher_factory(root, key_path)

    with pytest.raises(RuntimeError, match="está vazia"):
        cipher()
    assert key_path.read_bytes() == b""


def test_api_fernet_does_not_replace_existing_invalid_key(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    key_path = root / ".api-key"
    original = b"not-a-fernet-key"
    key_path.write_bytes(original)
    cipher = _cipher_factory(root, key_path)

    with pytest.raises(RuntimeError, match="é inválida"):
        cipher()
    assert key_path.read_bytes() == original
