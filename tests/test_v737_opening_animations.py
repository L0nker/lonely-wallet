from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def test_pages_slide_in_direction_when_navigating_between_sections():
    assert "lwPageEnterFromRight" in HTML
    assert "lwPageEnterFromLeft" in HTML
    assert "lw-page-enter-forward" in HTML
    assert "lw-page-enter-backward" in HTML
    assert "const previousPage=document.querySelector('main > .page:not(.hidden)')" in HTML
    assert "targetIndex<previousIndex" in HTML


def test_modals_menus_and_internal_tabs_receive_lightweight_entry_motion():
    assert '.modalback[style*="display: flex"]>.modal' in HTML
    assert ".wallet-picker-menu:not([hidden])" in HTML
    assert ".prov-history-menu:not(.hidden)" in HTML
    assert ".suggestions:not(.hidden)" in HTML
    assert "lw-pane-enter-forward" in HTML
    assert "function showIRPFTab(name)" in HTML
    assert ".asset-action-menu" in HTML
    assert "function animateExpandedAssetGroup(type,opening)" in HTML
    assert "playLwEntryMotion(body,'lw-group-open',230)" in HTML


def test_motion_respects_reduced_motion_and_keeps_current_version():
    assert "@media(prefers-reduced-motion:reduce)" in HTML
    assert "animation:none!important" in HTML
    assert VERSION == CURRENT_VERSION
