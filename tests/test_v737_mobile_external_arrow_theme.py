from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def block_after(text, start, end):
    start_at = text.index(start)
    end_at = text.index(end, start_at + len(start))
    return text[start_at:end_at]


def test_investidor10_shortcut_uses_theme_aware_svg_arrow():
    brand_start = HTML.index('<div class="brand">')
    brand_end = HTML.index('id="topActions"', brand_start)
    brand = HTML[brand_start:brand_end]
    link = block_after(brand, '<a class="investidor10-link"', "</a>")

    assert 'href="https://investidor10.com.br/"' in link
    assert 'target="_blank"' in link
    assert '<svg class="investidor10-link-icon"' in link
    assert 'stroke="currentColor"' in link
    assert "↗" not in link

    investor_css = block_after(
        HTML,
        '<style id="v6-1-30-investidor10-shortcut">',
        "</style>",
    )
    light_css = block_after(
        HTML,
        '<style id="v6-1-31-investidor10-light-theme-and-tooltip">',
        "</style>",
    )
    assert ".investidor10-link-icon{" in investor_css
    assert "color:var(--gold)" in investor_css
    assert "body.light-theme .investidor10-link-icon" in light_css


def test_indices_market_tab_uses_svg_arrow_and_preserves_navigation():
    tabs = block_after(HTML, '<div class="market-hub-tabs"', "</div>")
    indices = block_after(tabs, 'data-market-hub-tab="indices"', "</button>")

    assert 'onclick="selectMarketHubTab(\'indices\')"' in indices
    assert '<svg class="market-hub-tab-icon"' in indices
    assert 'stroke="currentColor"' in indices
    assert "↗" not in indices
