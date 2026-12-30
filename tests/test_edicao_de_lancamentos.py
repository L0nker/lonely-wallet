"""Editar uma compra que sustenta vendas posteriores não pode ser recusado à toa."""
import pytest

from app import main as app_wallet


@pytest.fixture
def wallet(tmp_path, monkeypatch):
    monkeypatch.setattr(app_wallet, 'active_db_path', lambda *a, **k: tmp_path / 'carteira.db')
    monkeypatch.setattr(app_wallet, '_brapi_asset_type_for_ticker', lambda ticker: None)
    monkeypatch.setattr(app_wallet, '_invalidate_operation_dashboard_snapshot', lambda *a: None)
    with app_wallet.app.test_request_context():
        app_wallet.init_db()
    return app_wallet


def _ledger(wallet, rows):
    with wallet.app.test_request_context():
        con = wallet.db()
        for number, (side, quantity, day) in enumerate(rows, 1):
            con.execute(
                "INSERT INTO operacoes(id,ticker,tipo,lado,quantidade,preco,data,status) "
                "VALUES(?,'PETR4','acao',?,?,10,?,'executada')", (number, side, quantity, day))
        con.commit()


def _edit(wallet, op_id, body):
    with wallet.app.test_request_context(f'/api/operacoes/{op_id}', method='PUT', json=body):
        result = wallet.delete_operacao(op_id)
    return result[1] if isinstance(result, tuple) else result.status_code


@pytest.mark.parametrize('body,status', [
    ({'preco': 11}, 200),
    ({'quantidade': 120}, 200),
    ({'quantidade': 50}, 200),
    ({'data': '2025-02-10'}, 200),
    ({'data': '2025-03-10'}, 200),
    ({'quantidade': 40}, 409),
    ({'data': '2025-04-10'}, 409),
    ({'ticker': 'VALE3'}, 409),
])
def test_editar_compra_com_venda_posterior(wallet, body, status):
    _ledger(wallet, [('compra', 100, '2025-01-10'), ('venda', 50, '2025-03-10')])
    assert _edit(wallet, 1, body) == status


def test_compra_nao_pode_pular_por_cima_de_uma_venda_intermediaria(wallet):
    _ledger(wallet, [('compra', 100, '2025-01-10'), ('venda', 100, '2025-02-10'),
                     ('compra', 100, '2025-03-10')])
    assert _edit(wallet, 1, {'data': '2025-04-10'}) == 409


@pytest.mark.parametrize('second_day', ['2099-03-02', '2099-03-03'])
def test_nao_agenda_duas_vendas_das_mesmas_cotas(wallet, second_day):
    _ledger(wallet, [('compra', 100, '2025-01-10')])

    def sell(day):
        body = {'ticker': 'PETR4', 'tipo': 'acao', 'lado': 'venda', 'quantidade': 100, 'preco': 10,
                'data': day, 'data_hora': day + 'T11:00'}
        with wallet.app.test_request_context('/api/operacoes', method='POST', json=body):
            result = wallet.operacoes()
        return result[1] if isinstance(result, tuple) else result.status_code

    assert sell('2099-03-02') == 200
    assert sell(second_day) == 400
