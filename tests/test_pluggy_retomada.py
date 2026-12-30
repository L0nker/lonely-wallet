"""Uma sincronização interrompida depois do último investimento precisa conseguir retomar."""
import pytest

from app import main as app_wallet


@pytest.fixture
def wallet(tmp_path, monkeypatch):
    monkeypatch.setattr(app_wallet, 'active_db_path', lambda *a, **k: tmp_path / 'carteira.db')
    investment = {'id': 'inv-1', 'code': 'PETR4', 'name': 'PETR4', 'type': 'EQUITY',
                  'quantity': 10, 'amountOriginal': 300, 'balance': 320, 'value': 32}

    def results(path, params=None):
        return [investment] if path == '/investments' else []

    monkeypatch.setattr(app_wallet, '_pluggy_results', results)
    monkeypatch.setattr(app_wallet, '_pluggy_request', lambda *a, **k: {'status': 'UPDATED'})
    monkeypatch.setattr(app_wallet, '_pluggy_api_key', lambda *a, **k: 'key')
    monkeypatch.setattr(app_wallet, '_run_background_cache_refresh_task', lambda task: True)
    monkeypatch.setattr(app_wallet, '_queue_proventos_sync', lambda **k: {})
    with app_wallet.app.test_request_context():
        app_wallet.init_db()
        app_wallet.db().execute(
            "INSERT INTO pluggy_items(item_id,label,active,created_at,updated_at) "
            "VALUES('item-1','Banco',1,'2026-12-01','2026-12-01')")
        app_wallet.db().commit()
    return app_wallet


@pytest.mark.parametrize('status', ['failed', 'running'])
def test_retoma_depois_do_ultimo_investimento(wallet, status):
    with wallet.app.test_request_context():
        wallet.db().execute(
            "INSERT INTO pluggy_sync_runs(run_id,item_id,started_at,status,last_investment_id) "
            "VALUES('antiga','item-1','2026-12-01T10:00:00',?,'inv-1')", (status,))
        wallet.db().commit()
    with wallet.app.test_request_context('/api/pluggy/sync', method='POST', json={'item_id': 'item-1'}):
        result = wallet._pluggy_sync_impl()
        response, code = result if isinstance(result, tuple) else (result, 200)
        assert code == 200, response.get_json()
        row = wallet.db().execute(
            "SELECT status,last_investment_id FROM pluggy_sync_runs WHERE run_id<>'antiga'").fetchone()
        assert (row['status'], row['last_investment_id']) == ('completed', 'inv-1')
