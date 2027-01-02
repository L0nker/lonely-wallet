from datetime import date, timedelta

from app import main as wallet


def _serie(inicio, fim, dias):
    return [{'date': (fim - timedelta(days=dias)).isoformat(), 'close': inicio}, {'date': fim.isoformat(), 'close': 12.0}]


def test_variacao_12m_ignora_serie_curta_ou_parada():
    hoje = date(2027, 1, 2)
    historico = {
        'aaaa3': _serie(10.0, date(2026, 12, 30), 365),
        'CURT3': _serie(10.0, date(2026, 12, 30), 90),
        'PARA3': _serie(10.0, date(2026, 8, 1), 365),
        'VAZI3': [],
    }
    assert wallet._asset_price_variation_12m(historico, today=hoje) == {'AAAA3': 20.0}


def test_pagina_analise_fica_antes_de_lancamentos():
    html = (wallet.Path(wallet.__file__).parent / 'templates' / 'index.html').read_text(encoding='utf-8')
    assert html.index('data-page="analise"') < html.index('data-page="lancamentos"')
    assert 'id="page-analise"' in html
