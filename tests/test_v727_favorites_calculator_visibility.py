from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')


def _block(start, end):
    first = HTML.index(start)
    return HTML[first:HTML.index(end, first + len(start))]


def test_favorite_button_visibility_uses_automatic_calculator_allowlist():
    render = _block('function renderFavoriteGroups(){', 'function applyFavoriteQuoteBatch(')
    assert 'favoriteAssetSupportsAutomaticCalculator(key)' in render
    assert 'const calculatorButton=supportsCalculator?' in render
    assert "favorite-asset-card${supportsCalculator?'':' favorite-no-calculator'}" in render
    assert 'favorite-calculator-button' in render

    helper = _block('const calculatorAllowedAssetTypes={', 'function changeCalculatorAssetType(')
    assert "bazin:['acao','fii'],graham:['acao']" in helper
    assert 'Object.values(calculatorAllowedAssetTypes).some(allowed=>allowed.includes(assetType))' in helper


def test_ineligible_favorite_cards_do_not_reserve_calculator_grid_track():
    css = _block('<style id="v7-0-27-favorites-calculator-only-supported-classes">', '</style>')
    assert '.favorite-no-calculator' in css
    assert 'repeat(4,max-content)' in css
    assert '.favorite-no-calculator:not(.favorite-result-card) .favorite-metrics-grid{grid-column:2/6' in css
    assert '@media(max-width:1100px)' in css
    assert '@media(max-width:760px)' in css
    assert '"identity quote" "metrics metrics" "actions actions"' in css
