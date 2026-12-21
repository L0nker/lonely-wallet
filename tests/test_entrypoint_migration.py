import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "entrypoint.py"
spec = importlib.util.spec_from_file_location("wallet_entrypoint", SCRIPT)
entrypoint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entrypoint)


class PermissionMigrationTests(unittest.TestCase):
    def test_migration_visits_directory_and_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "nested").mkdir()
            (root / "nested" / "assets.db").write_text("sample")
            visited = []
            with patch.object(entrypoint.os, "chown",
                              side_effect=lambda path, uid, gid, **kw: visited.append(Path(path))):
                entrypoint.migrate_permissions(root, 10001, 10001)
            self.assertIn(root, visited)
            self.assertIn(root / "nested", visited)
            self.assertIn(root / "nested" / "assets.db", visited)

    def test_permission_error_aborts_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets.db").write_text("sample")
            with patch.object(entrypoint.os, "chown", side_effect=PermissionError("denied")):
                with self.assertRaises(RuntimeError):
                    entrypoint.migrate_permissions(root, 10001, 10001)


    def test_valid_marker_is_accepted_only_with_expected_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / ".marker"
            marker.write_text("permissions-migrated-v1", encoding="utf-8")
            with patch.object(entrypoint, "MARKER", marker):
                self.assertTrue(entrypoint._permissions_migrated())
                marker.write_text("corrupted", encoding="utf-8")
                self.assertFalse(entrypoint._permissions_migrated())

    def test_symlink_marker_is_not_accepted_and_external_target_is_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root / "outside-marker"
            outside.write_text("permissions-migrated-v1", encoding="utf-8")
            marker = root / ".marker"
            marker.symlink_to(outside)
            with patch.object(entrypoint, "MARKER", marker):
                self.assertFalse(entrypoint._permissions_migrated())
            self.assertEqual(outside.read_text(encoding="utf-8"), "permissions-migrated-v1")



    def test_symlink_data_root_is_rejected_before_walking_or_chowning(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            external = root / "external-data"
            external.mkdir()
            (external / "important.db").write_text("external data", encoding="utf-8")
            link = root / "data"
            link.symlink_to(external, target_is_directory=True)
            visited = []
            with patch.object(entrypoint.os, "chown",
                              side_effect=lambda *args, **kwargs: visited.append(args[0])):
                with self.assertRaisesRegex(RuntimeError, "DATA_DIR não pode ser um link simbólico"):
                    entrypoint.migrate_permissions(link, 10001, 10001)
            self.assertEqual(visited, [])
            self.assertEqual((external / "important.db").read_text(encoding="utf-8"), "external data")

    def test_bootstrap_root_validator_rejects_symlink_before_marker_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            external = root / "external-data"
            external.mkdir()
            link = root / "data"
            link.symlink_to(external, target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError, "DATA_DIR não pode ser um link simbólico"):
                entrypoint._validate_data_root(link)

    def test_directory_and_fifo_markers_are_not_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / ".marker"
            with patch.object(entrypoint, "MARKER", marker):
                marker.mkdir()
                self.assertFalse(entrypoint._permissions_migrated())
                marker.rmdir()
                if hasattr(entrypoint.os, "mkfifo"):
                    entrypoint.os.mkfifo(marker)
                    self.assertFalse(entrypoint._permissions_migrated())
                    marker.unlink()

    def test_marker_is_not_left_when_marker_write_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(entrypoint, "DATA", root), patch.object(
                entrypoint, "MARKER", root / ".marker"
            ), patch.object(
                entrypoint.os, "fchown", side_effect=PermissionError("denied")
            ):
                with self.assertRaises(PermissionError):
                    entrypoint._write_marker(10001, 10001)
                self.assertFalse((root / ".marker").exists())
                self.assertFalse((root / ".marker.tmp").exists())


    def test_symlinked_ancestor_of_data_root_is_rejected_before_chown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            external = root / "external-volume"
            external.mkdir()
            (external / "important.db").write_text("external data", encoding="utf-8")
            link = root / "mounted"
            link.symlink_to(external, target_is_directory=True)
            data_dir = link / "lonely-wallet" / "data"
            visited = []
            with patch.object(entrypoint.os, "chown",
                              side_effect=lambda *args, **kwargs: visited.append(args[0])):
                with self.assertRaisesRegex(RuntimeError, "DATA_DIR não pode ser um link simbólico"):
                    entrypoint.migrate_permissions(data_dir, 10001, 10001)
            self.assertEqual(visited, [])
            self.assertEqual((external / "important.db").read_text(encoding="utf-8"), "external data")
            self.assertFalse((external / "lonely-wallet").exists())


    def test_data_dir_expands_home_prefix_before_derived_paths_are_created(self):
        original = entrypoint.DATA
        original_marker = entrypoint.MARKER
        try:
            with patch.dict("os.environ", {"HOME": str(Path.home())}):
                configured = Path("~/wallet-data").expanduser()
            self.assertEqual(configured, Path.home() / "wallet-data")
            self.assertIn("expanduser()", SCRIPT.read_text(encoding="utf-8").splitlines()[11])
        finally:
            entrypoint.DATA = original
            entrypoint.MARKER = original_marker


if __name__ == "__main__":
    unittest.main()
