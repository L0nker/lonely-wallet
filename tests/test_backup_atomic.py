import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'backup.py'


class BackupAtomicTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / 'data'
        self.out = self.root / 'out'
        self.data.mkdir()
        database_paths = [
            self.data / 'ativos.db',
            self.data / 'tokens.db',
            self.data / 'users.db',
            self.data / 'users' / 'user-1' / 'wallets' / 'wallet-1' / 'ativos.db',
            self.data / 'users' / 'user-1' / 'wallets' / 'wallet-1' / 'tokens.db',
            self.data / 'users' / 'user-2' / 'wallets' / 'wallet-2' / 'ativos.db',
        ]
        for index, path in enumerate(database_paths):
            path.parent.mkdir(parents=True, exist_ok=True)
            con = sqlite3.connect(path)
            con.execute('CREATE TABLE sample(value INTEGER)')
            con.execute('INSERT INTO sample VALUES (?)', (index + 1,))
            con.commit()
            con.close()
        (self.data / '.api-credentials.key').write_text('test-key')
        (self.data / 'quotes_last_valid.json').write_text('{"PETR4": {"price": 10}}')
        self.env = dict(os.environ, DATA_DIR=str(self.data))

    def tearDown(self):
        self.tmp.cleanup()

    def run_backup(self):
        return subprocess.run(['python', str(SCRIPT), '--destination', str(self.out)], env=self.env, capture_output=True, text=True)

    def test_success_publishes_manifest_and_files(self):
        result = self.run_backup()
        self.assertEqual(result.returncode, 0, result.stderr)
        folders = list(self.out.glob('lonely-wallet-*'))
        self.assertEqual(len(folders), 1)
        manifest = json.loads((folders[0] / 'manifest.json').read_text())
        self.assertIn('ativos.db', manifest['files'])
        self.assertIn('tokens.db', manifest['files'])
        self.assertIn('users.db', manifest['files'])
        self.assertIn('users/user-1/wallets/wallet-1/ativos.db', manifest['files'])
        self.assertIn('users/user-1/wallets/wallet-1/tokens.db', manifest['files'])
        self.assertIn('users/user-2/wallets/wallet-2/ativos.db', manifest['files'])
        self.assertTrue((folders[0] / 'tokens.db').exists())
        self.assertTrue((folders[0] / 'users/user-1/wallets/wallet-1/tokens.db').exists())
        self.assertFalse((folders[0] / 'secrets/.api-credentials.key').exists())
        for path in folders[0].rglob('*.db'):
            con = sqlite3.connect(path)
            try:
                self.assertEqual(con.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            finally:
                con.close()


    def test_include_keys_stores_global_keys_with_private_permissions(self):
        result = subprocess.run(
            ['python', str(SCRIPT), '--destination', str(self.out), '--include-keys'],
            env=self.env, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = next(self.out.glob('lonely-wallet-*'))
        key = folder / 'secrets' / '.api-credentials.key'
        self.assertEqual(key.read_text(), 'test-key')
        self.assertEqual(key.stat().st_mode & 0o777, 0o600)
        self.assertTrue(json.loads((folder / 'manifest.json').read_text())['includes_encryption_keys'])

    def test_backup_skips_existing_backup_directories(self):
        nested = self.data / 'backups' / 'old' / 'old.db'
        nested.parent.mkdir(parents=True)
        con = sqlite3.connect(nested)
        con.execute('CREATE TABLE sample(value INTEGER)')
        con.commit(); con.close()
        result = self.run_backup()
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = next(self.out.glob('lonely-wallet-*'))
        self.assertFalse((folder / 'backups/old/old.db').exists())

    def test_backup_skips_in_progress_account_deletion_quarantine(self):
        staged = self.data / '.deletion-staging' / 'operation-1' / 'payload' / 'users' / 'deleted-user' / 'tokens.db'
        staged.parent.mkdir(parents=True)
        con = sqlite3.connect(staged)
        con.execute('CREATE TABLE sample(value INTEGER)')
        con.commit(); con.close()
        marker = self.data / '.deleting-users' / 'deleted-user.deleting'
        marker.parent.mkdir(parents=True)
        marker.write_text('boot-id')
        result = self.run_backup()
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = next(self.out.glob('lonely-wallet-*'))
        manifest = json.loads((folder / 'manifest.json').read_text())
        self.assertFalse(any('.deletion-staging' in name or '.deleting-users' in name for name in manifest['files']))

    def test_backup_database_fails_when_source_disappears_before_copy(self):
        from scripts.backup import backup_database
        missing = self.data / 'removed-during-backup.db'
        target = self.out / 'removed-during-backup.db'
        with self.assertRaisesRegex(FileNotFoundError, 'desapareceu antes do backup'):
            backup_database(missing, target)
        self.assertFalse(target.exists())

    def test_backup_database_rejects_symbolic_link_sources(self):
        from scripts.backup import backup_database
        real_source = self.data / 'real.db'
        link_source = self.data / 'linked.db'
        target = self.out / 'linked.db'
        con = sqlite3.connect(real_source)
        con.execute('CREATE TABLE sample(value INTEGER)')
        con.commit()
        con.close()
        link_source.symlink_to(real_source)
        with self.assertRaisesRegex(RuntimeError, 'link simbólico'):
            backup_database(link_source, target)
        self.assertFalse(target.exists())

    def test_backup_database_supports_special_path_characters(self):
        from scripts.backup import backup_database
        root = self.data / 'origem ? # % com espaco'
        root.mkdir()
        source = root / 'carteira ? # %.db'
        target = root / 'backup ? # %.db'
        con = sqlite3.connect(source)
        con.execute('CREATE TABLE sample(value TEXT)')
        con.execute('INSERT INTO sample VALUES(?)', ('backup persistido',))
        con.commit(); con.close()
        backup_database(source, target)
        verify = sqlite3.connect(target)
        try:
            self.assertEqual(verify.execute('SELECT value FROM sample').fetchone()[0], 'backup persistido')
        finally:
            verify.close()

    def test_invalid_cache_leaves_no_partial_backup(self):
        self.data.joinpath('quotes_last_valid.json').write_text('{invalid')
        result = self.run_backup()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(self.out.glob('lonely-wallet-*')), [])
        self.assertEqual(list(self.out.glob('.lonely-wallet-staging-*')), [])


    def test_backup_rejects_symlink_data_root_instead_of_following_external_directory(self):
        external = self.root / "external-data"
        external.mkdir()
        database = external / "private.db"
        connection = sqlite3.connect(database)
        connection.execute("CREATE TABLE sample(value TEXT)")
        connection.execute("INSERT INTO sample VALUES('outside volume')")
        connection.commit()
        connection.close()

        linked_data = self.root / "linked-data"
        linked_data.symlink_to(external, target_is_directory=True)
        linked_env = dict(self.env, DATA_DIR=str(linked_data))
        result = subprocess.run(
            ["python", str(SCRIPT), "--destination", str(self.out)],
            env=linked_env, capture_output=True, text=True
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DATA_DIR não pode ser um link simbólico", result.stderr)
        self.assertEqual(list(self.out.glob("lonely-wallet-*")) if self.out.exists() else [], [])
        self.assertTrue(database.exists())


    def test_json_cache_backup_copies_the_same_bytes_it_validated(self):
        from scripts import backup as backup_module
        from unittest.mock import patch

        source = self.data / "quotes_last_valid.json"
        target = self.out / "quotes_last_valid.json"
        original = '{"PETR4":{"price":10,"source":"Yahoo"}}'
        source.write_text(original, encoding="utf-8")
        real_loads = backup_module.json.loads

        def loads_then_mutate(value):
            parsed = real_loads(value)
            source.write_text('{"partial":', encoding="utf-8")
            return parsed

        with patch.object(backup_module.json, "loads", side_effect=loads_then_mutate):
            self.assertTrue(backup_module.copy_json_cache(source, target))

        self.assertEqual(target.read_text(encoding="utf-8"), original)
        self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["PETR4"]["price"], 10)

    def test_cache_and_private_key_copy_reject_symbolic_link_sources(self):
        from scripts import backup as backup_module

        outside = self.root / "outside-secret"
        outside.write_text('{"secret":"must not be copied"}', encoding="utf-8")
        cache_link = self.data / "quotes_last_valid.json"
        cache_link.unlink(missing_ok=True)
        cache_link.symlink_to(outside)
        with self.assertRaisesRegex(RuntimeError, "link simbólico"):
            backup_module.copy_json_cache(cache_link, self.out / "cache.json")

        key_link = self.data / ".api-credentials.key"
        key_link.unlink(missing_ok=True)
        key_link.symlink_to(outside)
        with self.assertRaisesRegex(RuntimeError, "link simbólico"):
            backup_module.copy_private_file(key_link, self.out / "key")
        self.assertFalse((self.out / "cache.json").exists())
        self.assertFalse((self.out / "key").exists())


    def test_backup_rejects_fifo_cache_without_blocking(self):
        from scripts import backup as backup_module

        if not hasattr(os, "mkfifo"):
            self.skipTest("FIFO não é suportado nesta plataforma")
        source = self.data / "quotes_last_valid.json"
        source.unlink(missing_ok=True)
        os.mkfifo(source)
        target = self.out / "cache.json"

        with self.assertRaisesRegex(RuntimeError, "arquivo regular"):
            backup_module.copy_json_cache(source, target)

        self.assertFalse(target.exists())


    def test_backup_rejects_symlinked_ancestor_of_data_root(self):
        external = self.root / "external-volume"
        external.mkdir()
        external_data = external / "wallet-data"
        external_data.mkdir()
        database = external_data / "private.db"
        connection = sqlite3.connect(database)
        connection.execute("CREATE TABLE sample(value TEXT)")
        connection.execute("INSERT INTO sample VALUES('external data')")
        connection.commit()
        connection.close()

        mounted = self.root / "mounted-volume"
        mounted.symlink_to(external, target_is_directory=True)
        linked_data = mounted / "wallet-data"
        linked_env = dict(self.env, DATA_DIR=str(linked_data))
        result = subprocess.run(
            ["python", str(SCRIPT), "--destination", str(self.out)],
            env=linked_env, capture_output=True, text=True
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DATA_DIR não pode ser um link simbólico", result.stderr)
        self.assertEqual(list(self.out.glob("lonely-wallet-*")) if self.out.exists() else [], [])
        self.assertTrue(database.exists())


    def test_backup_refuses_symlinked_database_instead_of_publishing_incomplete_manifest(self):
        real_db = self.data / "real.db"
        connection = sqlite3.connect(real_db)
        connection.execute("CREATE TABLE sample(value TEXT)")
        connection.execute("INSERT INTO sample VALUES('data')")
        connection.commit()
        connection.close()

        linked_db = self.data / "other-user.db"
        linked_db.symlink_to(real_db)

        result = self.run_backup()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Backup incompleto: banco de dados é link simbólico", result.stderr)
        self.assertEqual(list(self.out.glob("lonely-wallet-*")) if self.out.exists() else [], [])
        self.assertTrue(real_db.exists())

    def test_backup_refuses_symlinked_data_subdirectory_instead_of_skipping_wallets(self):
        outside = self.root / "external-wallet-data"
        outside.mkdir()
        database = outside / "wallet.db"
        connection = sqlite3.connect(database)
        connection.execute("CREATE TABLE sample(value TEXT)")
        connection.execute("INSERT INTO sample VALUES('data')")
        connection.commit()
        connection.close()

        users_link = self.data / "external-wallets"
        users_link.symlink_to(outside, target_is_directory=True)

        result = self.run_backup()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Backup incompleto: diretório de dados contém link simbólico", result.stderr)
        self.assertEqual(list(self.out.glob("lonely-wallet-*")) if self.out.exists() else [], [])
        self.assertTrue(database.exists())


    def test_backup_rejects_symlinked_destination_without_writing_outside(self):
        external = self.root / "external-backups"
        external.mkdir()
        linked_destination = self.root / "backup-link"
        linked_destination.symlink_to(external, target_is_directory=True)
        linked_env = dict(self.env)
        result = subprocess.run(
            ["python", str(SCRIPT), "--destination", str(linked_destination)],
            env=linked_env, capture_output=True, text=True
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Diretório de destino do backup não pode conter link simbólico", result.stderr)
        self.assertEqual(list(external.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
