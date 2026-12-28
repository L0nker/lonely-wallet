#!/usr/local/bin/python
"""Prepare the persistent data volume once, then drop privileges."""
import os
import pwd
import grp
import sys
import tempfile
import stat
from pathlib import Path

def _configured_data_root(value=None) -> Path:
    """Resolve DATA_DIR consistently before deriving marker and storage paths."""
    configured = os.environ.get('DATA_DIR', '/data') if value is None else value
    return Path(configured).expanduser()


DATA = _configured_data_root()
USER = 'app'
GROUP = 'app'
MARKER = DATA / '.lonely-wallet-permissions-v1'


def _validate_data_root(data_dir: Path) -> Path:
    """Require DATA_DIR and every parent component to be real directories."""
    root = Path(os.path.abspath(str(Path(data_dir).expanduser())))
    current = root
    while True:
        if current.is_symlink():
            raise RuntimeError(
                f'DATA_DIR não pode ser um link simbólico (componente: {current}).'
            )
        if current.parent == current:
            break
        current = current.parent
    if root.exists() and not root.is_dir():
        raise RuntimeError('DATA_DIR precisa ser um diretório.')
    return root


def migrate_permissions(data_dir: Path, uid: int, gid: int) -> None:
    """Apply ownership to the persistent volume or fail without marking success."""
    root = _validate_data_root(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    root = _validate_data_root(root)
    for current_root, dirs, files in os.walk(root, followlinks=False):
        paths = [Path(current_root)] + [Path(current_root) / name for name in dirs + files]
        for path in paths:
            try:
                os.chown(path, uid, gid, follow_symlinks=False)
            except FileNotFoundError:
                # A concurrently removed transient file does not need ownership.
                continue
            except OSError as exc:
                raise RuntimeError(f'Não foi possível ajustar permissões de {path.name}: {exc.__class__.__name__}') from exc


def _permissions_migrated() -> bool:
    """Trust only a regular, non-symlink marker containing the exact version."""
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    fd = None
    try:
        fd = os.open(str(MARKER), flags)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return False
        with os.fdopen(fd, 'r', encoding='utf-8') as handle:
            fd = None
            return handle.read(128).strip() == 'permissions-migrated-v1'
    except (OSError, UnicodeDecodeError):
        return False
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass


def _write_marker(uid: int, gid: int) -> None:
    """Write marker atomically, and only after it already has correct ownership."""
    DATA.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=MARKER.name + '.', suffix='.tmp', dir=str(DATA))
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write('permissions-migrated-v1\n')
            handle.flush()
            os.fchmod(handle.fileno(), 0o600)
            os.fchown(handle.fileno(), uid, gid)
            os.fsync(handle.fileno())
        os.replace(temporary, MARKER)
        try:
            directory_fd = os.open(DATA, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            pass
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def main():
    if len(sys.argv) < 2:
        raise SystemExit('Comando do container não informado.')
    if os.geteuid() == 0:
        _validate_data_root(DATA)
        DATA.mkdir(parents=True, exist_ok=True)
        _validate_data_root(DATA)
        uid = pwd.getpwnam(USER).pw_uid
        gid = grp.getgrnam(GROUP).gr_gid
        if not _permissions_migrated():
            migrate_permissions(DATA, uid, gid)
            _write_marker(uid, gid)
        os.setgroups([])
        os.setgid(gid)
        os.setuid(uid)
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == '__main__':
    main()
