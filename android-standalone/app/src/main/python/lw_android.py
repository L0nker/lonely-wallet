"""Inicia o backend do Lonely Wallet dentro do app Android e cuida dos backups."""
import os
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from pathlib import Path

PORT = 18086
_server = None
_data = None
_lock = threading.Lock()


def _configure(data):
    paths = {
        'DATA_DIR': '', 'DB_PATH': 'carteira.db', 'ASSETS_DB_PATH': 'ativos.db',
        'TOKEN_DB_PATH': 'tokens.db', 'USER_DB_PATH': 'users.db',
        'SESSION_SECRET_FILE': '.lonely-wallet-session.key',
        'API_KEYS_KEY_FILE': '.api-credentials.key',
        'QUOTE_HISTORY_PATH': 'quotes_last_valid.json',
        'DASHBOARD_CACHE_PATH': 'dashboard_cache.json',
        'SGS_CACHE_PATH': 'sgs_cache.json', 'BACKUP_DIR': 'backups',
    }
    for name, relative in paths.items():
        os.environ[name] = str(data / relative) if relative else str(data)
    os.environ['HOME'] = str(data.parent)
    os.environ['TZ'] = 'America/Sao_Paulo'
    os.environ['LONELY_WALLET_ENABLE_QUOTE_WORKER'] = '1'


def _keep_only_owner(root):
    """O app tem um usuário só: descarta as demais contas de um backup do servidor."""
    database = root / 'users.db'
    if not database.is_file():
        return
    con = sqlite3.connect(database)
    try:
        con.execute('PRAGMA foreign_keys=ON')
        if con.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('users.db corrompido.')
        others = [row[0] for row in con.execute("SELECT id FROM users WHERE role<>'master'")]
        for user_id in others:
            con.execute('DELETE FROM wallets WHERE user_id=?', (user_id,))
            con.execute('DELETE FROM users WHERE id=?', (user_id,))
            for folder in ('users', 'cache'):
                shutil.rmtree(root / folder / str(user_id), ignore_errors=True)
        con.commit()
    finally:
        con.close()


def restore_backup(archive, data):
    """Substitui os dados pelos do zip. Os anteriores ficam em data.anterior."""
    with tempfile.TemporaryDirectory(dir=data.parent) as temporary:
        extracted = Path(temporary) / 'x'
        with zipfile.ZipFile(archive) as bundle:
            for info in bundle.infolist():
                target = (extracted / info.filename).resolve()
                if extracted.resolve() not in target.parents:
                    raise ValueError('O backup contém um caminho inválido.')
            bundle.extractall(extracted)
        found = sorted(extracted.rglob('users.db'), key=lambda p: len(p.parts))
        if not found:
            raise ValueError('O zip não contém users.db; envie a pasta data completa.')
        root = found[0].parent
        for marker in ('.deleting-users', '.deleting-installation', '.deletion-staging'):
            path = root / marker
            if path.is_dir():
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()
        _keep_only_owner(root)
        previous = data.parent / 'data.anterior'
        shutil.rmtree(previous, ignore_errors=True)
        if data.exists():
            data.rename(previous)
        root.rename(data)


def export_backup(target):
    """Zip consistente: bancos são copiados pela API de backup do SQLite."""
    skip = {'backups', 'cache', '.deleting-users', '.deletion-staging'}
    with tempfile.TemporaryDirectory() as temporary, zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(_data.rglob('*')):
            relative = path.relative_to(_data)
            if (not path.is_file() or skip & set(relative.parts)
                    or path.name.endswith(('.lock', '-wal', '-shm', '.tmp'))):
                continue
            if path.suffix == '.db':
                copy = Path(temporary) / 'copy.db'
                source, destination = sqlite3.connect(path), sqlite3.connect(copy)
                try:
                    source.backup(destination)
                finally:
                    source.close()
                    destination.close()
                bundle.write(copy, Path('data') / relative)
                copy.unlink()
            else:
                bundle.write(path, Path('data') / relative)


def start(files_dir, restore_zip=''):
    """Retorna 'porta|aviso'. Chamadas repetidas reaproveitam o servidor."""
    global _server, _data
    with _lock:
        if _server is not None:
            return f'{_server.server_port}|'
        # /data/user/0 é um link no Android e o backend recusa links simbólicos.
        base = Path(os.path.realpath(files_dir))
        _data = base / 'data'
        message = ''
        archive = Path(restore_zip) if restore_zip else None
        if archive and archive.is_file():
            try:
                restore_backup(archive, _data)
                message = 'Backup restaurado.'
            except Exception as exc:
                message = f'Backup não restaurado: {exc}'
            finally:
                archive.unlink()
        _data.mkdir(mode=0o700, exist_ok=True)
        _configure(_data)

        from werkzeug.serving import make_server
        from app.main import app

        try:
            _server = make_server('127.0.0.1', PORT, app, threaded=True)
        except (OSError, SystemExit):
            _server = make_server('127.0.0.1', 0, app, threaded=True)
        threading.Thread(target=_server.serve_forever, daemon=True).start()
        return f'{_server.server_port}|{message}'
