"""Cálculos transparentes de valuation. Não substituem análise profissional."""
from math import isfinite, sqrt


def number(value, default=None):
    try:
        n = float(str(value).replace(',', '.'))
        return n if isfinite(n) else default
    except (TypeError, ValueError):
        return default


def _positive(data, key):
    value = number(data.get(key))
    return value if value is not None and value > 0 else None


def calculate_graham(data):
    eps, bvps = _positive(data, 'eps'), _positive(data, 'bvps')
    if eps is None or bvps is None:
        return {'available': False, 'method': 'Graham', 'reason': 'Informe LPA e VPA positivos.'}
    fair = sqrt(22.5 * eps * bvps)
    price = _positive(data, 'price')
    return {'available': True, 'method': 'Graham', 'fair_value': round(fair, 4),
            'upside_pct': round((fair / price - 1) * 100, 2) if price else None,
            'inputs': {'eps': eps, 'bvps': bvps},
            'formula': '√(22,5 × LPA × VPA)'}


def calculate_bazin(data):
    dividends = _positive(data, 'annual_dividends_per_share')
    minimum_yield = _positive(data, 'minimum_yield_pct')
    if dividends is None or minimum_yield is None:
        return {'available': False, 'method': 'Bazin', 'reason': 'Informe dividendos/JCP por ação dos últimos 12 meses e DY mínimo positivo.'}
    fair = dividends / (minimum_yield / 100)
    price = _positive(data, 'price')
    return {'available': True, 'method': 'Bazin', 'fair_value': round(fair, 4),
            'upside_pct': round((fair / price - 1) * 100, 2) if price else None,
            'inputs': {'annual_dividends_per_share': dividends, 'minimum_yield_pct': minimum_yield},
            'formula': 'Dividendos anuais por ação ÷ (DY mínimo ÷ 100)'}


def calculate_dcf(data):
    fcf = _positive(data, 'fcf')
    shares = _positive(data, 'shares')
    discount = number(data.get('discount_rate_pct'))
    growth = number(data.get('growth_rate_pct'))
    terminal = number(data.get('terminal_growth_pct'))
    cash = number(data.get('cash'), 0) or 0
    debt = number(data.get('debt'), 0) or 0
    years_value = number(data.get('years'), 5)
    years = int(years_value) if years_value is not None else 5
    if fcf is None or shares is None or discount is None or growth is None or terminal is None:
        return {'available': False, 'method': 'DCF', 'reason': 'Informe FCF, ações em circulação, taxa de desconto, crescimento e crescimento terminal.'}
    if not 1 <= years <= 10 or discount <= terminal or terminal < 0 or growth <= -100 or discount <= 0:
        return {'available': False, 'method': 'DCF', 'reason': 'Parâmetros inválidos: anos entre 1 e 10, desconto maior que crescimento terminal e taxas coerentes.'}
    projected = [fcf * (1 + growth / 100) ** year for year in range(1, years + 1)]
    pv_flows = sum(value / (1 + discount / 100) ** year for year, value in enumerate(projected, 1))
    terminal_value = projected[-1] * (1 + terminal / 100) / ((discount - terminal) / 100)
    pv_terminal = terminal_value / (1 + discount / 100) ** years
    equity = pv_flows + pv_terminal + cash - debt
    fair = equity / shares
    if not isfinite(fair) or fair <= 0:
        return {'available': False, 'method': 'DCF', 'reason': 'O valor patrimonial calculado não é positivo; revise os dados e premissas.'}
    price = _positive(data, 'price')
    return {'available': True, 'method': 'DCF', 'fair_value': round(fair, 4),
            'upside_pct': round((fair / price - 1) * 100, 2) if price else None,
            'enterprise_value': round(pv_flows + pv_terminal, 2), 'equity_value': round(equity, 2),
            'projected_fcf': [round(v, 2) for v in projected],
            'inputs': {'fcf': fcf, 'shares': shares, 'discount_rate_pct': discount, 'growth_rate_pct': growth,
                       'terminal_growth_pct': terminal, 'cash': cash, 'debt': debt, 'years': years},
            'formula': 'VP dos FCF projetados + VP do valor terminal + caixa − dívida'}


def analyze_fii(data):
    price = _positive(data, 'price')
    dy = number(data.get('dy_12m_pct'))
    pvp = number(data.get('pvp'))
    vacancy = number(data.get('vacancy_pct'))
    liquidity = number(data.get('daily_liquidity'))
    if all(value is None for value in (dy, pvp, vacancy, liquidity)):
        return {'available': False, 'method': 'Análise de FIIs', 'reason': 'Informe ao menos DY 12M, P/VP, vacância ou liquidez diária.'}
    flags = []
    if dy is not None and dy < 0: flags.append('DY negativo ou inconsistente: confira a fonte.')
    if pvp is not None and pvp <= 0: flags.append('P/VP inválido ou patrimônio líquido negativo.')
    if vacancy is not None and not 0 <= vacancy <= 100: flags.append('Vacância fora do intervalo de 0% a 100%.')
    return {'available': True, 'method': 'Análise de FIIs', 'metrics': {
        'dy_12m_pct': dy, 'pvp': pvp, 'vacancy_pct': vacancy, 'daily_liquidity': liquidity,
        'price': price, 'monthly_income_per_share': number(data.get('monthly_income_per_share'))},
        'observations': flags, 'note': 'Indicadores isolados não determinam qualidade. Avalie segmento, imóveis, contratos, concentração, gestão, endividamento e recorrência dos rendimentos.'}


def calculate_all(data):
    return {'graham': calculate_graham(data), 'bazin': calculate_bazin(data),
            'dcf': calculate_dcf(data), 'fii': analyze_fii(data)}
