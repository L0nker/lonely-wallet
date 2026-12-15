from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
AUTH = (ROOT / "app" / "templates" / "auth.html").read_text(encoding="utf-8")
INDEX = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()


class AuthTooltipsAndInvestorThemeTests(unittest.TestCase):
    def test_auth_form_disables_native_browser_validation_bubbles(self):
        form = re.search(r'<form id="authForm"[^>]*>', AUTH)
        self.assertIsNotNone(form)
        self.assertIn("novalidate", form.group(0))
        self.assertIn("showFieldTooltip", AUTH)

    def test_username_field_has_no_placeholder_and_keeps_center_alignment(self):
        match = re.search(r'<input id="username"[^>]*>', AUTH)
        self.assertIsNotNone(match)
        self.assertNotRegex(match.group(0), r'\bplaceholder\s*=')
        self.assertIn('text-align:center', match.group(0))
        self.assertIn('id="usernameTooltip"', AUTH)

    def test_login_validation_tooltips_use_wallet_theme_tokens(self):
        self.assertIn(".field-tooltip", AUTH)
        self.assertIn("var(--panel)", AUTH)
        self.assertIn("var(--line)", AUTH)
        self.assertIn("var(--text)", AUTH)
        self.assertIn("var(--red)", AUTH)
        self.assertIn("aria-describedby", AUTH)

    def test_investidor10_header_shortcut_is_removed(self):
        brand = INDEX[INDEX.index('<div class="brand">'):INDEX.index('id="topActions"', INDEX.index('<div class="brand">'))]
        self.assertNotIn('class="investidor10-link"', brand)
        self.assertIn('id="walletPicker"', brand)
        self.assertIn('mobileAddOperationButton', brand)

    def test_release_metadata_is_consistent(self):
        self.assertTrue(VERSION)
        self.assertIn(f'version: "{VERSION}"', COMPOSE)
        self.assertIn(f'v={VERSION}', COMPOSE)
        self.assertNotIn(f"Versão {VERSION}", README)
        self.assertNotIn("Destaques da versão", README)


if __name__ == "__main__":
    unittest.main()
