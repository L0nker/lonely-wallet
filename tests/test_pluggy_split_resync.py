"""Ressincronizar uma compra manual completada pela Pluggy não pode duplicar cotas."""
import pytest

from app import main


@pytest.fixture
def wallet(tmp_path, monkeypatch):
    monkeypatch.setattr(main, '_refine_pluggy_asset_type', lambda investment: 'acao')
    monkeypatch.setattr(main, 'active_db_path', lambda: str(tmp_path / 'carteira.db'))
    with main.app.app_context():
        con = main.db()
        con.executescript('''
            CREATE TABLE operacoes(id INTEGER PRIMARY KEY, ticker TEXT, tipo TEXT, lado TEXT,
                quantidade REAL, preco REAL, data TEXT, custos REAL, status TEXT,
                data_registro TEXT, data_execucao TEXT, detalhes TEXT);
            CREATE TABLE pluggy_investment_transactions(transaction_id TEXT PRIMARY KEY, item_id TEXT,
                investment_id TEXT, ticker TEXT, transaction_date TEXT, description TEXT,
                movement_type TEXT, quantity REAL, unit_value REAL, amount REAL, import_state TEXT,
                imported_operation_id INTEGER, import_reason TEXT, raw_json TEXT, updated_at TEXT);
            CREATE TABLE saldos_importados(ticker TEXT, data_base TEXT, quantidade REAL,
                preco_medio REAL, tipo TEXT, origem TEXT);
            INSERT INTO operacoes VALUES(1,'KLBN4','acao','compra',10,3.4,'2026-11-27',0,'executada',
                '2026-11-27','2026-11-27T10:00:00-03:00','{}');
        ''')
        yield con


def _sync(quantity):
    main._pluggy_import_investment_transaction(
        'item-1', {'id': 'inv-1', 'code': 'KLBN4', 'type': 'EQUITY', 'subtype': 'STOCK'},
        {'id': 'tx-1', 'type': 'BUY', 'tradeDate': '2026-11-27T00:00:00Z',
         'quantity': quantity, 'value': 3.4, 'amount': quantity * 3.4, 'expenses': {'brokerageFee': 0.31}},
        '2026-12-24T10:00:00-03:00')
    main.db().commit()


def _totals(con):
    return tuple(con.execute('SELECT COUNT(*),SUM(quantidade),ROUND(SUM(custos),2) FROM operacoes').fetchone())


def test_resync_keeps_confirmed_quantity_and_costs(wallet):
    for _ in range(3):
        _sync(31)
        assert _totals(wallet) == (2, 31, 0.31)


def test_resync_repairs_already_duplicated_rows(wallet):
    _sync(31)
    wallet.execute('UPDATE operacoes SET quantidade=31,custos=0.31 WHERE id=1')
    _sync(31)
    assert _totals(wallet) == (2, 31, 0.31)


def test_resync_follows_provider_reduction(wallet):
    _sync(31)
    _sync(15)
    assert _totals(wallet) == (1, 15, 0.31)
