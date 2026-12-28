from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_landscape_menu_uses_four_equal_utility_columns():
    style_start = HTML.index('<style id="v7-0-34-mobile-landscape-actions-grid">')
    style_end = HTML.index("</style>", style_start)
    css = HTML[style_start:style_end]
    assert "(min-width:761px) and (max-width:1200px) and (orientation:landscape) and (pointer:coarse)" in css
    assert "grid-template-columns:repeat(4,minmax(0,1fr))!important" in css
    assert "#privacyToggle{grid-column:1!important;grid-row:2!important}" in css
    assert "#themeToggle{grid-column:2!important;grid-row:2!important}" in css
    assert "#favoritesShortcut{grid-column:3!important;grid-row:2!important}" in css
    assert "#settingsShortcut{grid-column:4!important;grid-row:2!important}" in css


def test_landscape_utility_buttons_override_tablet_fixed_width():
    style_start = HTML.index('<style id="v7-0-34-mobile-landscape-actions-grid">')
    style_end = HTML.index("</style>", style_start)
    css = HTML[style_start:style_end]
    assert ".top.mobile-header-menu-open .topright>button.utility-btn" in css
    assert "width:100%!important;min-width:0!important;max-width:100%!important" in css
    assert "height:40px!important;min-height:40px!important" in css


def test_landscape_primary_and_logout_share_one_compact_row():
    style_start = HTML.index('<style id="v7-0-34-mobile-landscape-actions-grid">')
    style_end = HTML.index("</style>", style_start)
    css = HTML[style_start:style_end]
    assert ".top.mobile-header-menu-open .topright>.primary" in css
    assert ".top.mobile-header-menu-open .topright>.logout-top-btn" in css
    assert "grid-column:1/span 3!important;grid-row:3!important" in css
    assert "grid-column:4!important;grid-row:3!important" in css
    assert "height:42px!important;min-height:42px!important" in css
    assert "white-space:nowrap!important" in css


def test_portrait_layout_remains_two_columns_and_unchanged():
    assert '.top.mobile-header-menu-open .topright{grid-template-columns:repeat(2,minmax(0,1fr))!important;grid-auto-flow:row!important}' in HTML
    assert '.topright #privacyToggle{grid-column:1!important;grid-row:2!important}' in HTML
    assert '.topright #themeToggle{grid-column:2!important;grid-row:2!important}' in HTML
    assert '.topright #favoritesShortcut{grid-column:1!important;grid-row:3!important}' in HTML
    assert '.topright #settingsShortcut{grid-column:2!important;grid-row:3!important}' in HTML
