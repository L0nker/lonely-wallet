"""Ativo que só existe na foto da Pluggy não pode virar lucro no mês."""
from datetime import date, datetime, timedelta

import pytest

from app import main


def _run(current_positions):
    today = datetime.now(main.TZ).date()
    start = today.replace(day=1) - timedelta(days=80)
    operations = [{'id': 1, 'ticker': 'AAAA3', 'tipo': 'acao', 'lado': 'compra', 'quantidade': 100,
                   'preco': 10, 'custos': 0, 'data': start.isoformat(), 'status': 'executada'}]
    history = {
        ticker: [{'data': start + timedelta(days=i), 'preco': 10.0} for i in range((today - start).days + 1)]
        for ticker in ('AAAA3', 'BBBB3')
    }
    return main.build_portfolio_performance(
        operations, [], history=history, current_positions=current_positions
    )


def _synced(ticker, quantity, kind='acao'):
    return {'ticker': ticker, 'tipo': kind, 'quantidade': quantity, 'investido': quantity * 10,
            'valor_atual': quantity * 10, 'pluggy_snapshot': True,
            'pluggy_snapshot_at': datetime.now(main.TZ).date().isoformat()}


@pytest.mark.parametrize('extra', [
    [_synced('BBBB3', 50)],                  # só na foto
    [_synced('CCCC3', 50)],                  # só na foto e sem histórico de preço
    [_synced('CDB-X', 50, 'renda_fixa')],    # renda fixa sem lançamento
])
def test_synced_asset_without_transactions_is_not_a_gain(extra):
    result = _run([_synced('AAAA3', 100), *extra])
    assert result['series_total'][-1]['valor'] == 0
    assert result['rentabilidade_12m'] == 0


@pytest.mark.parametrize('quantity', [60, 140])
def test_quantity_gap_against_transactions_is_not_a_return(quantity):
    result = _run([_synced('AAAA3', quantity)])
    assert result['series_total'][-1]['valor'] == 0
    assert result['rentabilidade_12m'] == 0
