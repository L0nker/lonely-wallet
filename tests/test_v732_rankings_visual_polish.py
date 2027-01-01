from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_rankings_market_tab_uses_project_trophy_icon_instead_of_emoji():
    tabs = block_after(HTML, '<div class="market-hub-tabs"', '</div>')
    ranking = block_after(tabs, 'data-market-hub-tab="rankings"', '</button>')
    nav = block_after(HTML, '<nav class="nav" id="nav"', '</nav>')
    assert '<svg class="market-hub-tab-icon"' in ranking
    assert 'stroke="currentColor"' in ranking
    assert '🏆' not in ranking
    assert 'nav-page-icon' in nav and 'stroke="currentColor"' in nav


def test_market_hub_tabs_reserve_hover_space_and_do_not_clip_top_edge():
    css = block_after(HTML, '<style id="v7-0-32-rankings-tab-hover-and-market-sort-alignment">', '</style>')
    assert 'flex-wrap:wrap!important' in css
    assert 'overflow:visible!important' in css
    assert 'padding:8px 3px 12px!important' in css
    assert '.market-hub-tab:hover,.market-hub-tab:focus-visible' in css
    assert 'z-index:2!important' in css
    assert 'outline-offset:2px!important' in css


def test_market_overview_sort_controls_are_aligned_at_right_edge():
    css = block_after(HTML, '<style id="v7-0-32-rankings-tab-hover-and-market-sort-alignment">', '</style>')
    assert 'grid-template-columns:minmax(0,1fr) minmax(150px,190px)!important' in css
    assert '.market-overview-toolbar>label[for$="Sort"]' not in css
    assert '.market-overview-toolbar>.lw-select-wrap' in css
    assert '.market-overview-toolbar>select' in css
    assert 'grid-column:2!important;justify-self:end!important' in css
    assert '@media(max-width:620px)' in css
    assert 'grid-template-columns:minmax(0,1fr) minmax(130px,190px)!important' in css
    assert '.market-overview-toolbar>span:not(.lw-select-wrap){grid-column:1!important;width:100%!important;min-width:0!important;max-width:100%!important}' in css


def test_three_market_sort_selects_remain_in_their_respective_tabs():
    for name in ('commodities', 'moedas', 'indices'):
        assert f'id="{name}Sort"' in HTML
        assert f'<label class="mini" for="{name}Sort">Ordenar por</label>' not in HTML
        assert f'onchange="renderMarketOverviewPage(\'{name}\')"' in HTML


def test_version_metadata_is_732():
    assert (ROOT / 'VERSION').read_text(encoding='utf-8').strip() == CURRENT_VERSION


def test_market_sort_selectors_have_no_redundant_caption_and_stay_above_cards():
    for name in ('commodities', 'moedas', 'indices'):
        toolbar_start = HTML.index(f'<div class="market-overview-toolbar"><span class="mini" id="{name}Status"')
        toolbar_end = HTML.index('</div>', toolbar_start)
        toolbar = HTML[toolbar_start:toolbar_end]
        assert f'<select id="{name}Sort"' in toolbar
        assert f'<label class="mini" for="{name}Sort">Ordenar por</label>' not in toolbar
        cards_start = HTML.index(f'<div class="market-overview-grid" id="{name}Cards">')
        assert toolbar_start < cards_start


def test_mobile_sort_control_shares_status_row_without_expanding_above_cards():
    css = block_after(HTML, '<style id="v7-0-32-rankings-tab-hover-and-market-sort-alignment">', '</style>')
    assert '@media(max-width:620px)' in css
    assert '.market-overview-toolbar>span:not(.lw-select-wrap){grid-column:1!important;width:100%!important;min-width:0!important;max-width:100%!important}' in css
    assert '.market-overview-toolbar>.lw-select-wrap' in css
    assert '.market-overview-toolbar>select' in css
    assert 'grid-column:2!important;justify-self:end!important' in css
    assert 'grid-column:1/-1!important;width:100%!important' not in css
