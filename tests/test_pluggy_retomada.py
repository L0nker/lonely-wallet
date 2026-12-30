"""Uma sincronização interrompida depois do último investimento precisa conseguir retomar."""
import time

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


def test_recomeco_nao_deixa_o_banco_travado_para_o_registro_da_resposta(wallet, monkeypatch):
    saved = []
    original = wallet._wallet_snapshot_store

    def results(path, params=None):
        wallet._commit_pending_pluggy_writes_before_request_log('pluggy')
        return [{'id': 'outro', 'code': 'PETR4', 'type': 'EQUITY'}] if path == '/investments' else []

    def store(key, payload, source=''):
        saved.append((key, wallet.db().in_transaction))
        return original(key, payload, source)

    monkeypatch.setattr(wallet, '_pluggy_results', results)
    monkeypatch.setattr(wallet, '_wallet_snapshot_store', store)
    with wallet.app.test_request_context():
        wallet.db().execute(
            "INSERT INTO pluggy_sync_runs(run_id,item_id,started_at,status,last_investment_id) "
            "VALUES('antiga','item-1','2026-12-01T10:00:00','failed','sumiu')")
        wallet.db().commit()
    monkeypatch.setattr(wallet, '_api_cache_connection',
                        lambda: __import__('sqlite3').connect(wallet.active_db_path(), timeout=0.2))
    with wallet.app.test_request_context('/api/pluggy/sync', method='POST', json={'item_id': 'item-1'}):
        wallet._pluggy_sync_impl()
    assert saved and not any(pending for _key, pending in saved), saved


def test_consulta_de_classificacao_nao_espera_a_propria_gravacao(wallet, monkeypatch):
    """A consulta à brapi usa outra conexão no mesmo banco: a gravação precisa estar fechada."""
    investments = [{'id': f'inv-{n}', 'code': code, 'name': code, 'type': 'EQUITY', 'quantity': 1}
                   for n, code in enumerate(('AAAA3', 'BBBB3'))]

    def results(path, params=None):
        wallet._commit_pending_pluggy_writes_before_request_log('pluggy')
        return investments if path == '/investments' else []

    class Resposta:
        status_code, headers, text, content = 200, {}, '{"stocks": []}', b'{"stocks": []}'

        def json(self):
            return {'stocks': []}

        def raise_for_status(self):
            return None

    monkeypatch.setattr(wallet, '_pluggy_results', results)
    monkeypatch.setattr(wallet.requests, 'get', lambda *a, **k: Resposta())
    monkeypatch.setattr(wallet, '_ASSET_CLASS_CACHE', {})
    with wallet.app.test_request_context('/api/pluggy/sync', method='POST', json={'item_id': 'item-1'}):
        started = time.monotonic()
        wallet._pluggy_sync_impl()
        elapsed = time.monotonic() - started
        logged = wallet.db().execute("SELECT COUNT(*) FROM api_request_log WHERE provider='brapi'").fetchone()[0]
    assert logged == 2
    assert elapsed < 10, elapsed
