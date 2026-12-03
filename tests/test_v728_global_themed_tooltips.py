from pathlib import Path
import re
import unittest

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


class GlobalThemedTooltipTests(unittest.TestCase):
    def test_project_no_longer_uses_help_cursor_for_tooltips(self):
        self.assertNotRegex(HTML, r"cursor\s*:\s*help\b")
        self.assertNotIn("cursor-help", HTML)

    def test_existing_tooltip_triggers_use_normal_cursor(self):
        for selector in (
            ".value-hint", ".info-tip", ".ideal-balance-hint",
            ".variation-money-trigger", ".price-update-tooltip-trigger",
            ".patrimony-total-value-hint", ".fixed-income-total-value-tooltip",
        ):
            self.assertIn(selector, HTML)
        self.assertIn("[data-hint]:not(button):not(a)", HTML)
        self.assertIn("[data-app-tooltip]:not(button):not(a)", HTML)
        self.assertIn("cursor: default !important", HTML)

    def test_native_title_tooltips_are_migrated_to_theme_tooltip(self):
        self.assertIn('id="v7-0-28-global-themed-tooltip-runtime"', HTML)
        self.assertIn("data-app-tooltip", HTML)
        self.assertIn("document.querySelectorAll('[title]').forEach(migrateTitle)", HTML)
        self.assertIn("new MutationObserver", HTML)
        self.assertIn("element.removeAttribute('title')", HTML)
        self.assertIn("element.setAttribute('data-app-tooltip', nativeTitle.trim())", HTML)

    def test_native_tooltip_uses_project_theme_and_keyboard_focus(self):
        self.assertIn("background: var(--panel2, var(--panel", HTML)
        self.assertIn("color: var(--text", HTML)
        self.assertIn("border: 1px solid var(--line", HTML)
        self.assertIn("document.addEventListener('focusin'", HTML)
        self.assertIn("document.addEventListener('focusout'", HTML)

    def test_global_tooltip_is_clamped_to_viewport_and_can_scroll_when_tall(self):
        self.assertIn("max-height: calc(100vh - 24px);", HTML)
        self.assertIn("overflow-y: auto;", HTML)
        self.assertIn("const availableAbove = Math.max(0, rect.top - margin - gap);", HTML)
        self.assertIn("const availableBelow = Math.max(0, viewportHeight - rect.bottom - margin - gap);", HTML)
        self.assertIn("top = Math.max(margin, Math.min(top, viewportHeight - box.height - margin));", HTML)


if __name__ == "__main__":
    unittest.main()
