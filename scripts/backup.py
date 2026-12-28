#!/usr/bin/env python3
"""Create consistent, private backups of every Lonely Wallet user and portfolio database."""
import argparse
import errno
import json
import os
import shutil
import sqlite3
import stat
import tempfile
from datetime import datetime
from pathlib import Path


EXCLUDED_DIRS = {"backups", "cache", "__pycache__", ".git", ".deletion-staging", ".deleting-users"}
KEY_FILES = (".api-credentials.key", ".lonely-wallet-session.key")


def _read_regular_file(source: Path, *, missing_ok: bool = False) -> bytes | None:
    """Read a regular file without following a symlink or reopening it."""
    source = Path(source)
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        fd = os.open(source, flags)
    except FileNotFoundError:
        if missing_ok:
            return None
        raise
    except OSError as exc:
        if getattr(exc, "errno", None) == errno.ELOOP or source.is_symlink():
            raise RuntimeError(f"Arquivo de backup não pode ser link simbólico: {source.name}") from exc
        raise
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise RuntimeError(f"Arquivo de backup precisa ser um arquivo regular: {source.name}")
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            return handle.read()
    finally:
        if fd >= 0:
            os.close(fd)


def copy_json_cache(source: Path, target: Path) -> bool:
    """Copy the exact bytes parsed and validated, never reopening a changing cache."""
    content = _read_regular_file(source, missing_ok=True)
    if content is None:
        return False
    try:
        payload = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Cache inválido: JSON malformado em {Path(source).name}.") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"Cache inválido: esperado um objeto JSON em {Path(source).name}.")
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    target.write_bytes(content)
    os.chmod(target, 0o600)
    return True


def copy_private_file(source: Path, target: Path) -> bool:
    """Copy an optional private key from one already-opened regular-file snapshot."""
    content = _read_regular_file(source, missing_ok=True)
    if content is None:
        return False
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    target.write_bytes(content)
    os.chmod(target, 0o600)
    return True


def backup_database(source: Path, target: Path) -> None:
    """Copy one SQLite database through SQLite's online backup API and verify it."""
    source = Path(source)
    target = Path(target)
    if source.is_symlink():
        raise RuntimeError(f"Banco de dados não pode ser link simbólico: {source.name}")
    if not source.is_file():
        raise FileNotFoundError(f"Banco de dados desapareceu antes do backup: {source}")
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    src = sqlite3.connect(source.expanduser().resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
    dst = sqlite3.connect(target, timeout=30)
    try:
        src.backup(dst, pages=256, sleep=0.05)
        result = dst.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"Integridade inválida em {source.name}: {result}")
    finally:
        dst.close()
        src.close()
    os.chmod(target, 0o600)


def _database_files(data_dir: Path):
    """Find root and per-user/per-wallet SQLite files without traversing backups."""
    found = []
    for root, directories, files in os.walk(data_dir, topdown=True, followlinks=False):
        current = Path(root)
        safe_directories = []
        for name in directories:
            if name in EXCLUDED_DIRS:
                continue
            path = current / name
            if path.is_symlink():
                raise RuntimeError(
                    f"Backup incompleto: diretório de dados contém link simbólico: "
                    f"{path.relative_to(data_dir).as_posix()}."
                )
            safe_directories.append(name)
        directories[:] = safe_directories
        for name in files:
            path = current / name
            if path.suffix.lower() != ".db":
                continue
            if path.is_symlink():
                raise RuntimeError(
                    f"Backup incompleto: banco de dados é link simbólico: "
                    f"{path.relative_to(data_dir).as_posix()}."
                )
            if path.is_file():
                found.append(path)
    return sorted(found, key=lambda path: path.relative_to(data_dir).as_posix())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", default="/backup", help="Diretório de destino")
    parser.add_argument(
        "--include-keys", action="store_true",
        help="Inclui chaves de criptografia/sessão; guarde o backup em local criptografado e separado",
    )
    args = parser.parse_args()

    configured_data_dir = Path(os.environ.get("DATA_DIR", "/data")).expanduser()
    # Validate every lexical component before normalizing the configured path.
    # Checking only the leaf would still follow a symlinked parent directory.
    data_dir = Path(os.path.abspath(str(configured_data_dir)))
    current = data_dir
    while True:
        if current.is_symlink():
            raise RuntimeError(
                f"DATA_DIR não pode ser um link simbólico (componente: {current})."
            )
        if current.parent == current:
            break
        current = current.parent
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Diretório de dados não encontrado: {data_dir}")

    configured_backup_root = Path(args.destination).expanduser()
    backup_root = Path(os.path.abspath(str(configured_backup_root)))
    current = backup_root
    while True:
        if current.is_symlink():
            raise RuntimeError(
                f"Diretório de destino do backup não pode conter link simbólico: {current}."
            )
        if current.parent == current:
            break
        current = current.parent
    backup_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    final_dir = backup_root / f"lonely-wallet-{stamp}"
    if final_dir.exists():
        raise FileExistsError(f"O destino do backup já existe: {final_dir}")

    staging = Path(tempfile.mkdtemp(prefix=".lonely-wallet-staging-", dir=backup_root))
    os.chmod(staging, 0o700)
    try:
        copied = []
        for source in _database_files(data_dir):
            relative = source.relative_to(data_dir)
            target = staging / relative
            backup_database(source, target)
            copied.append(relative.as_posix())

        for cache_name in ("quotes_last_valid.json", "sgs_cache.json"):
            source = data_dir / cache_name
            target = staging / cache_name
            if copy_json_cache(source, target):
                copied.append(cache_name)

        if args.include_keys:
            secret_dir = staging / "secrets"
            secret_dir.mkdir(mode=0o700)
            for name in KEY_FILES:
                source = data_dir / name
                target = secret_dir / name
                if copy_private_file(source, target):
                    copied.append(f"secrets/{name}")

        if not copied:
            raise RuntimeError("Nenhum arquivo de dados encontrado para backup.")

        manifest = {
            "application": "Lonely Wallet",
            "created_at": datetime.now().astimezone().isoformat(),
            "files": copied,
            "includes_all_sqlite_databases": True,
            "includes_encryption_keys": bool(args.include_keys),
        }
        manifest_path = staging / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.chmod(manifest_path, 0o600)
        # Atomic publication: the final folder appears only after all database checks pass.
        os.replace(staging, final_dir)
        print(f"Backup concluído: {final_dir}")
        if not args.include_keys:
            print("Atenção: chaves não incluídas. Credenciais criptografadas exigem a chave original para restauração.")
        return 0
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
