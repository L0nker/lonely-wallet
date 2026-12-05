from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_favorites_quote_completion_caption_is_cleared_after_final_batch():
    quotes = block_after(
        HTML,
        "async function loadFavoriteQuotesProgressively(",
        "async function loadFavoritesPage(",
    )
    assert "setFavoriteQuoteProgress('');" in quotes
    assert "Consultas concluídas para" not in quotes
    assert "Campos sem fonte confiável permanecem sem valor" not in quotes
    assert "Atualizando cotações e indicadores:" in quotes
    assert "Não foi possível atualizar o lote seguinte." in quotes


def test_rankings_category_tabs_match_market_hub_button_theme():
    markup = block_after(HTML, '<div class="asset-rankings-toolbar"', '</div>')
    for kind in ("acao", "fii", "stocks", "cripto"):
        assert f'data-ranking-type="{kind}"' in markup

    css = block_after(
        HTML,
        '<style id="v7-0-37-ranking-category-and-full-ranking-button-theme">',
        "</style>",
    )
    assert "border-radius:8px!important" in css
    assert "background:#222631!important" in css
    assert ".asset-rankings-toolbar button.active" in css
    assert "background:#2478d4!important" in css
    assert "body.light-theme .asset-rankings-toolbar button" in css


def test_full_ranking_link_uses_standard_primary_button_theme():
    renderer = block_after(
        HTML,
        "function renderAssetRankingsPage(){",
        "function selectAssetRankingType(",
    )
    assert "Ver ranking completo" in renderer
    css = block_after(
        HTML,
        '<style id="v7-0-37-ranking-category-and-full-ranking-button-theme">',
        "</style>",
    )
    assert ".asset-ranking-footer a{" in css
    assert "background:#2478d4!important" in css
    assert "border-radius:8px!important" in css


def test_ranking_tabs_keep_existing_navigation_and_accessibility():
    markup = block_after(HTML, '<div class="asset-rankings-toolbar"', '</div>')
    for kind in ("acao", "fii", "stocks", "cripto"):
        assert f"onclick=\\"selectAssetRankingType('{kind}')\\"" in markup
    assert 'role="tab"' in markup
    assert 'aria-selected="true"' in markup
