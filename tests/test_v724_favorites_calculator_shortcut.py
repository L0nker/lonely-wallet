from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')


def _block(start, end):
    return HTML[HTML.index(start):HTML.index(end, HTML.index(start) + len(start))]


def test_saved_favorites_include_calculator_button_before_variation_metrics():
    render = _block('function renderFavoriteGroups(){', 'function applyFavoriteQuoteBatch(')
    assert 'favorite-calculator-button' in render
    assert 'openFavoriteAssetInCalculator(${jsArg(key)},${jsArg(item.ticker)},${jsArg(item.nome||item.ticker)})' in render
    assert 'aria-label="${escapeHTML(calculatorLabel)}"' in render
    assert 'favorite-asset-main' in render and '${calculatorButton}${favoriteMetricsMarkup(item,quote)}' in render


def test_calculator_navigation_prefills_both_automatic_methods_and_respects_method_scope():
    prefill = _block('function prefillUnsupportedCalculatorAsset(', 'function updateDocumentIdentity(')
    assert "openCalculatorInFavorites('push')" in prefill
    assert "['bazin','graham'].forEach(method=>" in prefill
    assert 'calculatorAllowedAssetTypes[method]' in prefill
    assert 'selectCalculatorAsset(method,assetType,symbol,label)' in prefill
    assert 'prefillUnsupportedCalculatorAsset(method,assetType,symbol,label)' in prefill
    assert 'state.selected=null;state.detail=null' in prefill
    assert "method==='graham'" in prefill
    assert 'ativo foi preenchido para consulta' in prefill


def test_calculator_shortcut_uses_fixed_column_before_the_four_metric_tracks():
    styles = _block('<style id="v7-0-24-favorites-automatic-calculator-shortcut">', '</style>')
    assert 'minmax(145px,1fr) 36px repeat(4,max-content) minmax(112px,max-content) max-content' in styles
    assert '.favorite-calculator-button{grid-column:2' in styles
    assert '.favorite-metrics-grid{grid-column:3/7' in styles
    assert '.favorite-asset-quote{grid-column:7' in styles
    assert '.favorite-asset-actions{grid-column:8' in styles
    assert '@media(max-width:1100px)' in styles and 'grid-row:2' in styles and 'grid-row:3' in styles


def test_calculator_prefill_runtime_for_equities_fiis_and_etfs():
    # The executable runtime coverage lives in a companion Node test; this guards
    # that both controls continue to exist in the actual calculator page.
    assert 'id="bazinAutoSearch"' in HTML
    assert 'id="grahamAutoSearch"' in HTML
    assert "const calculatorAllowedAssetTypes={bazin:['acao','fii'],graham:['acao']}" in HTML
    assert 'function openFavoriteAssetInCalculator(tipo,ticker,nome)' in HTML
    calculator_nav = _block('function openCalculatorInFavorites(', 'function openFavoriteAssetInCalculator(')
    assert "showPage('favoritos',historyMode)" in calculator_nav
    assert "favoritesCalculatorSection" in calculator_nav and "scrollIntoView" in calculator_nav


def test_release_metadata_is_v724():
    import json
    assert (ROOT / 'VERSION').read_text(encoding='utf-8').strip() == CURRENT_VERSION
    compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
    assert f'version: "{CURRENT_VERSION}"' in compose
    assert compose.count(f"v={CURRENT_VERSION}") == 2
    status = json.loads((ROOT / 'app' / 'static' / 'vendor' / 'chartjs-build-status.json').read_text(encoding='utf-8'))
    assert status['application_version'] == CURRENT_VERSION
