import math
from app.valuation import calculate_graham, calculate_bazin, calculate_dcf, analyze_fii


def test_graham_formula_and_upside():
    result = calculate_graham({'eps': 4, 'bvps': 20, 'price': 20})
    assert result['available'] is True
    assert result['fair_value'] == round(math.sqrt(22.5 * 4 * 20), 4)
    assert result['upside_pct'] == round((result['fair_value'] / 20 - 1) * 100, 2)


def test_graham_rejects_missing_or_nonpositive_inputs():
    assert calculate_graham({'eps': 0, 'bvps': 20})['available'] is False
    assert calculate_graham({'eps': 4})['available'] is False


def test_bazin_uses_annual_dividends_and_minimum_yield():
    result = calculate_bazin({'annual_dividends_per_share': 3, 'minimum_yield_pct': 6, 'price': 30})
    assert result['available'] is True
    assert result['fair_value'] == 50
    assert result['upside_pct'] == round((50 / 30 - 1) * 100, 2)


def test_bazin_requires_positive_yield_and_dividends():
    assert calculate_bazin({'annual_dividends_per_share': 0, 'minimum_yield_pct': 6})['available'] is False
    assert calculate_bazin({'annual_dividends_per_share': 3, 'minimum_yield_pct': 0})['available'] is False


def test_dcf_validates_terminal_growth_below_discount_rate():
    payload = {'fcf': 100, 'shares': 10, 'discount_rate_pct': 10, 'growth_rate_pct': 4,
               'terminal_growth_pct': 3, 'years': 5, 'cash': 20, 'debt': 10}
    result = calculate_dcf(payload)
    assert result['available'] is True
    assert result['fair_value'] > 0
    payload['terminal_growth_pct'] = 10
    assert calculate_dcf(payload)['available'] is False


def test_dcf_rejects_invalid_years_and_negative_equity():
    payload = {'fcf': 100, 'shares': 10, 'discount_rate_pct': 10, 'growth_rate_pct': 4,
               'terminal_growth_pct': 3, 'years': 0, 'cash': 0, 'debt': 0}
    assert calculate_dcf(payload)['available'] is False
    payload['years'] = 5
    payload['debt'] = 100000
    assert calculate_dcf(payload)['available'] is False


def test_fii_analysis_reports_metrics_without_inventing_rating():
    result = analyze_fii({'dy_12m_pct': 9, 'pvp': 0.95, 'vacancy_pct': 4.5, 'daily_liquidity': 100000})
    assert result['available'] is True
    assert result['metrics']['pvp'] == 0.95
    assert 'observations' in result


def test_fii_requires_at_least_one_metric():
    assert analyze_fii({})['available'] is False


def test_valuation_page_and_endpoints_are_registered_in_source():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    template = (root / 'app/templates/index.html').read_text(encoding='utf-8')
    main = (root / 'app/main.py').read_text(encoding='utf-8')
    assert 'data-page="valuation"' in template
    assert 'id="page-valuation"' in template
    assert "@app.route('/api/valuation/calculate', methods=['POST'])" in main
    assert "@app.route('/api/valuation/history', methods=['GET'])" in main
