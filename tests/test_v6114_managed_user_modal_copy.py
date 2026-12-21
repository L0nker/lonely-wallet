from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


class ManagedUserModalCopyTests(unittest.TestCase):


    def test_release_version_is_consistent(self):
        version = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
        self.assertTrue(version)
        compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
        self.assertIn(f'v={version}', compose)


if __name__ == '__main__':
    unittest.main()
