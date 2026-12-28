"""Regressões de custo de posição, IRPF, data-com, renda fixa e ordem no mesmo dia."""
import json

import pytest

from app import main as wallet


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(wallet, 'active_db_path', lambda *a, **k: tmp_path / 'carteira.db')
    with wallet.app.test_request_context():
        wallet.init_db()
        yield wallet.db()


def _op(con, ticker, kind, side, quantity, price, day, details=None):
    con.execute(
        "INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) "
        "VALUES(?,?,?,?,?,?,0,'executada',?,?,?)",
        (ticker, kind, side, quantity, price, day, day, day + 'T10:00:00', json.dumps(details or {})))
    con.commit()


def test_partial_pluggy_history_keeps_full_snapshot_cost(ledger, monkeypatch):
    ledger.execute("INSERT INTO pluggy_items(item_id,active,created_at,updated_at) VALUES('i',1,'2026-01-01','2026-01-01')")
    ledger.execute(
        "INSERT INTO pluggy_position_snapshots(item_id,investment_id,ticker,asset_type,quantity,amount_original,balance,snapshot_at,baseline_at) "
        "VALUES('i','v','PETR4','acao',100,3000,3500,'2026-12-01T10:00:00-03:00','2026-12-01T10:00:00-03:00')")
    _op(ledger, 'PETR4', 'acao', 'compra', 10, 34, '2026-10-02', {'origem': 'Pluggy', 'pluggy_trade_date': '2026-10-02'})
    for name in ('cotacao', 'cotacao_cacheada'):
        monkeypatch.setattr(wallet, name, lambda *a, **k: {'regularMarketPrice': 35})
    item = wallet.carteira().get_json()['itens'][0]
    assert (item['quantidade'], item['preco_medio'], item['investido']) == (100, 30, 3000)
    position = wallet._corporate_event_position_info('PETR4')
    assert (position['custo_total'], position['custo_conhecido']) == (3000, True)


def test_irpf_ignores_conversions_and_assets_outside_b3(ledger):
    _op(ledger, 'CDB X', 'renda_fixa', 'compra', 1, 10000, '2025-01-02')
    _op(ledger, 'CDB X', 'renda_fixa', 'venda', 1, 11000, '2026-03-02')
    _op(ledger, 'O', 'reit', 'compra', 10, 50, '2026-01-05')
    _op(ledger, 'O', 'reit', 'venda', 10, 60, '2026-03-05')
    _op(ledger, 'RBRR11', 'fii', 'compra', 10, 100, '2026-01-05')
    _op(ledger, 'RBRR11', 'fii', 'venda', 10, 100, '2026-04-05', {'origem': 'EventoCorporativo', 'conversao': True})
    summary = wallet.build_irpf_summary(2026)
    assert summary['operacoes'] == []
    assert summary['posicoes'] == []


def test_buys_after_record_date_do_not_earn_the_dividend(ledger):
    ledger.execute("INSERT INTO saldos_importados(ticker,tipo,quantidade,preco_medio,preco_base,data_base,nome,origem) "
                   "VALUES('HGLG11','fii',100,150,150,'2026-10-31','HGLG','Teste')")
    _op(ledger, 'HGLG11', 'fii', 'compra', 100, 150, '2026-09-10')
    assert wallet.position_quantity_on_date('HGLG11', '2026-08-31') == 0


def test_same_day_sale_with_lower_id_consumes_the_purchase(ledger):
    _op(ledger, 'CDB Y', 'renda_fixa', 'venda', 1, 1000, '2026-03-02')
    _op(ledger, 'CDB Y', 'renda_fixa', 'compra', 1, 1000, '2026-03-02')
    assert wallet._fixed_income_position_value('CDB Y', 0, 0)[0] == 0


def test_partial_redemption_keeps_principal_of_remaining_units():
    base = {'ticker': 'CDB Z', 'tipo': 'renda_fixa', 'custos': 0, 'status': 'executada'}

    def buy(identifier, quantity):
        return dict(base, id=identifier, lado='compra', quantidade=quantity, preco=1000, data='2025-01-02',
                    detalhes='{"indexador":"PREFIXADO","taxa":"10% a.a."}')

    def last_value(operations):
        return wallet.build_portfolio_performance(operations, [], history={})['series_patrimonio'][-1]['patrimonio']

    sale = dict(base, id=2, lado='venda', quantidade=1, preco=1100, data='2026-01-02', detalhes='{}')
    # A unidade que sobrou vale o mesmo que uma unidade comprada sozinha.
    assert last_value([buy(1, 2), sale]) == pytest.approx(last_value([buy(1, 1)]), abs=0.01)
