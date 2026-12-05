from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_mobile_market_status_and_sort_control_stay_on_one_row():
    patch = HTML.split('id="v7-0-37-mobile-market-sort-toolbar-row"', 1)[1].split("</style>", 1)[0]
    assert "@media(max-width:620px)" in patch
    assert "display:flex!important" in patch
    assert "flex-direction:row!important" in patch
    assert "flex-wrap:nowrap!important" in patch
    assert ".market-overview-toolbar>span:not(.lw-select-wrap)" in patch
    assert "flex:1 1 0!important" in patch
    assert "width:auto!important" in patch
    assert "text-overflow:ellipsis!important" in patch
    assert ".market-overview-toolbar>.lw-select-wrap" in patch
    assert "flex:0 0 clamp(128px,42vw,148px)!important" in patch


def test_mobile_market_sort_control_handles_native_and_custom_select_states():
    patch = HTML.split('id="v7-0-37-mobile-market-sort-toolbar-row"', 1)[1].split("</style>", 1)[0]
    assert ".market-overview-toolbar>select" in patch
    assert ".market-overview-toolbar>.lw-select-wrap{display:inline-flex!important}" in patch
    assert ".market-overview-toolbar>select{display:block!important}" in patch
    assert ".market-overview-toolbar>.lw-select-wrap .lw-select-button" in patch


def test_three_market_pages_keep_status_and_sort_inside_toolbar_above_cards():
    for page in ("commodities", "moedas", "indices"):
        toolbar = HTML.index(f'<div class="market-overview-toolbar"><span class="mini" id="{page}Status"')
        cards = HTML.index(f'<div class="market-overview-grid" id="{page}Cards">')
        assert toolbar < cards
        assert f'<select id="{page}Sort"' in HTML[toolbar:cards]

def test_desktop_market_sort_control_is_flush_right_with_cards():
    patch = HTML.split('id="v7-0-37-desktop-market-sort-align-right"', 1)[1].split("</style>", 1)[0]
    assert "@media(min-width:621px)" in patch
    assert "display:flex!important" in patch
    assert "flex-direction:row!important" in patch
    assert "justify-content:space-between!important" in patch
    assert "width:100%!important" in patch
    assert "box-sizing:border-box!important" in patch
    assert ".market-overview-toolbar>.lw-select-wrap" in patch
    assert "margin:0 0 0 auto!important" in patch
    assert "flex:0 0 150px!important" in patch


def test_desktop_alignment_does_not_override_mobile_market_toolbar_layout():
    desktop = HTML.split('id="v7-0-37-desktop-market-sort-align-right"', 1)[1].split("</style>", 1)[0]
    mobile = HTML.split('id="v7-0-37-mobile-market-sort-toolbar-row"', 1)[1].split("</style>", 1)[0]
    assert "@media(min-width:621px)" in desktop
    assert "@media(max-width:620px)" in mobile
    assert "flex-wrap:nowrap!important" in desktop
    assert "flex-wrap:nowrap!important" in mobile


