"""Regression tests for Lonely Wallet 4.2.x security and financial fixes."""
import os
import tempfile
import unittest
import datetime
import io
import sqlite3
from pathlib import Path
from unittest.mock import patch

ROOT = Path(tempfile.mkdtemp(prefix='lonely-wallet-tests-'))
os.environ['ASSETS_DB_PATH'] = str(ROOT / 'ativos.db')
os.environ['DB_PATH'] = str(ROOT / 'legacy.db')
os.environ['TOKEN_DB_PATH'] = str(ROOT / 'tokens.db')
os.environ['SESSION_SECRET_FILE'] = str(ROOT / '.session.key')
os.environ['API_KEYS_KEY_FILE'] = str(ROOT / '.api.key')
os.environ['DATA_DIR'] = str(ROOT / 'data')
os.environ['SGS_CACHE_PATH'] = str(ROOT / 'sgs_cache.json')

from app import main as wallet  # noqa: E402


class RegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wallet.prepare_database_files()
        wallet.init_db()

    def setUp(self):
        self.client = wallet.app.test_client()
        self.test_username = 'testmaster'
        self.test_pin = '123456'
        with wallet.app.app_context():
            # Legacy credential tables and provider state are isolated per test.
            secrets_db = wallet.token_db()
            secrets_db.execute('DELETE FROM app_auth')
            secrets_db.execute('DELETE FROM auth_attempts')
            secrets_db.commit()

            identity = wallet.identity_connection()
            try:
                # The Master is protected by a database trigger in production.
                # This fixture deliberately resets the registry between tests,
                # so temporarily remove only the delete guard and restore it
                # before the disposable account is created.
                identity.execute('DROP TRIGGER IF EXISTS protect_master_delete')
                identity.execute('DELETE FROM users')
                identity.execute('DELETE FROM auth_attempts')
                identity.execute('DELETE FROM registration_attempts')
                identity.execute("""CREATE TRIGGER protect_master_delete
                    BEFORE DELETE ON users WHEN OLD.role='master'
                    BEGIN SELECT RAISE(ABORT, 'A conta Master não pode ser excluída por outra conta.'); END""")
                identity.commit()
            finally:
                identity.close()

            con = wallet.db()
            # Each test starts with clean financial source tables. This prevents
            # imported opening balances from leaking into IRPF/position tests.
            for table in (
                'b3_importados', 'b3_import_lotes', 'proventos_api', 'proventos',
                'pluggy_imported_events', 'pluggy_investment_transactions',
                'operacoes', 'saldos_importados', 'irpf_lancamentos',
                'api_response_cache', 'api_request_log', 'api_cache_stats', 'api_provider_state'
            ):
                con.execute(f'DELETE FROM {table}')
            con.commit()

        # The application now protects every portfolio API with a user session.
        # Create a disposable Master through the same first-run endpoint the UI uses.
        authenticated = self.client.post('/api/auth/setup', json={
            'username': self.test_username, 'pin': self.test_pin, 'confirm': self.test_pin
        })
        self.assertEqual(authenticated.status_code, 200, authenticated.get_data(as_text=True))

    def test_00_setup_fixture_leaves_a_balance_for_next_test_to_check(self):
        with wallet.app.app_context():
            con = wallet.db()
            con.execute('INSERT INTO saldos_importados(ticker,tipo,quantidade,preco_medio,preco_base,data_base,nome,origem) VALUES(?,?,?,?,?,?,?,?)',
                        ('ISOLATION4','acao',1,10,10,'2026-01-01','Fixture isolation','Teste'))
            con.commit()

    def test_01_setup_clears_all_imported_balances_between_tests(self):
        with wallet.app.app_context():
            count = wallet.db().execute('SELECT COUNT(*) FROM saldos_importados').fetchone()[0]
            self.assertEqual(count, 0)

    def test_dashboard_lifetime_received_total_includes_sold_assets_and_excludes_future(self):
        today = wallet.datetime.now(wallet.TZ).date()
        receipts = [
            {
                'ticker': 'ACTIVE4', 'tipo': 'Provento', 'tipo_ativo': 'acao',
                'status': 'Pago', 'data_pagamento': (today - datetime.timedelta(days=10)).isoformat(),
                'valor_total': 12.50, 'tipo_evento': 'DIVIDENDO', 'origem': 'Pluggy',
                'pluggy_transaction_id': 'lifetime-active-receipt'
            },
            {
                'ticker': 'SOLD4', 'tipo': 'Provento', 'tipo_ativo': 'acao',
                'status': 'Pago', 'data_pagamento': (today - datetime.timedelta(days=400)).isoformat(),
                'valor_total': 27.50, 'tipo_evento': 'JCP', 'origem': 'Pluggy',
                'pluggy_transaction_id': 'lifetime-sold-receipt'
            },
            {
                'ticker': 'FUTURE4', 'tipo': 'Provento', 'tipo_ativo': 'acao',
                'status': 'Pago', 'data_pagamento': (today + datetime.timedelta(days=1)).isoformat(),
                'valor_total': 99.00, 'tipo_evento': 'DIVIDENDO', 'origem': 'Pluggy',
                'pluggy_transaction_id': 'future-receipt-must-not-count'
            },
        ]
        portfolio = {
            'itens': [{'ticker': 'ACTIVE4', 'tipo': 'acao', 'valor_atual': 100.0}],
            'resumo': {'investido': 100.0, 'atual': 100.0, 'lucro': 0.0, 'proventos': 12.50}
        }
        with (
            patch.object(wallet, '_read_dashboard_snapshot', return_value=None),
            patch.object(wallet, 'carteira', side_effect=lambda **kwargs: wallet.jsonify(**portfolio)),
            patch.object(wallet, '_received_proventos_records', return_value=receipts),
            patch.object(wallet, '_pluggy_is_configured', return_value=False),
            patch.object(wallet, 'cotacao', return_value={}),
            patch.object(wallet, 'snapshot_date_for', return_value=None),
            patch.object(wallet, '_write_dashboard_snapshot', return_value=wallet.datetime.now(wallet.TZ).isoformat())
        ):
            response = self.client.get('/api/dashboard?full=1&current_only=1&refresh_quotes=0')

        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        payload = response.get_json()
        self.assertEqual(payload['resumo']['proventos'], 40.00)
        self.assertEqual(payload['proventos_dashboard']['total_12m'], 12.50)
        self.assertEqual(
            sum(row['valor_total'] for row in payload['proventos_dashboard']['recebidos']),
            40.00
        )

    def test_cached_dashboard_rebuilds_12m_total_from_same_lifetime_receipts(self):
        today = wallet.datetime.now(wallet.TZ).date()
        receipts = [
            {
                'ticker': 'ACTIVE4', 'tipo': 'Provento', 'tipo_ativo': 'acao',
                'status': 'Pago', 'data_pagamento': (today - datetime.timedelta(days=30)).isoformat(),
                'valor_total': 464.16, 'tipo_evento': 'DIVIDENDO', 'origem': 'Pluggy',
                'pluggy_transaction_id': 'recent-cache-receipt'
            },
            {
                'ticker': 'SOLD4', 'tipo': 'Provento', 'tipo_ativo': 'acao',
                'status': 'Pago', 'data_pagamento': (today - datetime.timedelta(days=400)).isoformat(),
                'valor_total': 15.00, 'tipo_evento': 'JCP', 'origem': 'Pluggy',
                'pluggy_transaction_id': 'old-sold-cache-receipt'
            },
            {
                'ticker': 'FUTURE4', 'tipo': 'Provento', 'tipo_ativo': 'acao',
                'status': 'Pago', 'data_pagamento': (today + datetime.timedelta(days=1)).isoformat(),
                'valor_total': 99.00, 'tipo_evento': 'DIVIDENDO', 'origem': 'Pluggy',
                'pluggy_transaction_id': 'future-cache-receipt'
            },
        ]
        cached_payload = {
            'itens': [{'ticker': 'ACTIVE4', 'tipo': 'acao', 'valor_atual': 100.0}],
            'resumo': {'investido': 100.0, 'proventos': 479.16},
            'proventos_dashboard': {
                'recebidos': [], 'a_receber': [],
                'mensal': [], 'total_12m': 499.02,
                'total_confirmado_12m': 653.69, 'media_mensal': 55.45,
                'media_mensal_meses': 9
            }
        }
        cache_snapshot = {
            'payload': cached_payload, 'saved_at': '2026-12-15T09:00:00-03:00',
            'age_seconds': 600, 'source': 'SQLite'
        }
        with (
            wallet.app.test_request_context('/api/dashboard'),
            patch.object(wallet, '_read_dashboard_snapshot', return_value=cache_snapshot),
            patch.object(wallet, '_apply_summary_rebalance_cache', side_effect=lambda payload: payload),
            patch.object(wallet, '_received_proventos_records', return_value=receipts),
            patch.object(wallet, '_wallet_snapshot_store'),
            patch.object(wallet, '_queue_proventos_sync', return_value={'ok': True})
        ):
            response = wallet.dashboard()

        payload = response.get_json()
        self.assertEqual(payload['resumo']['proventos'], 479.16)
        self.assertEqual(payload['proventos_dashboard']['total_12m'], 464.16)
        self.assertLessEqual(
            payload['proventos_dashboard']['total_12m'],
            payload['resumo']['proventos']
        )
        self.assertEqual(
            sum(row['valor_total'] for row in payload['proventos_dashboard']['recebidos']),
            479.16
        )

    def test_dashboard_route_omits_expired_unpaid_proventos(self):
        today = wallet.datetime.now(wallet.TZ).date()
        payment_date = (today - datetime.timedelta(days=7)).isoformat()
        month_key = payment_date[:7]
        with wallet.app.app_context():
            con = wallet.db()
            con.execute(
                '''INSERT INTO proventos_api(
                    event_key,ticker,tipo_ativo,tipo_evento,data_com,data_pagamento,
                    valor_por_ativo,quantidade,valor_total,status,sincronizado_em
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
                ('dashboard-expired-fixture', 'MXRF11', 'fii', 'RENDIMENTO',
                 (today - datetime.timedelta(days=24)).isoformat(), payment_date,
                 0.10, 86.4, 8.64, 'A receber', wallet.datetime.now(wallet.TZ).isoformat())
            )
            con.commit()

        portfolio = {
            'itens': [{'ticker': 'MXRF11', 'tipo': 'fii', 'valor_atual': 100.0}],
            'resumo': {}
        }
        with patch.object(wallet, '_read_dashboard_snapshot', return_value=None), \
             patch.object(wallet, 'carteira', side_effect=lambda **kwargs: wallet.jsonify(**portfolio)), \
             patch.object(wallet, '_received_proventos_records', return_value=[]), \
             patch.object(wallet, '_pluggy_is_configured', return_value=False), \
             patch.object(wallet, 'cotacao', return_value={}), \
             patch.object(wallet, 'snapshot_date_for', return_value=None), \
             patch.object(wallet, '_write_dashboard_snapshot', return_value=wallet.datetime.now(wallet.TZ).isoformat()):
            response = self.client.get('/api/dashboard?full=1&current_only=1&refresh_quotes=0')

        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        payload = response.get_json()
        dashboard = payload['proventos_dashboard']
        self.assertEqual(dashboard['a_receber'], [])
        self.assertNotIn('atrasados', dashboard)
        self.assertNotIn('total_atrasado', dashboard)
        monthly = next(row for row in dashboard['mensal'] if row['mes'] == month_key)
        self.assertEqual(monthly['recebido'], 0.0)
        self.assertEqual(monthly['a_receber'], 0.0)
        self.assertNotIn('atrasado', monthly)
        self.assertEqual(monthly['total'], 0.0)

    def test_api_response_cache_migration_adds_payload_without_losing_rows(self):
        legacy = sqlite3.connect(':memory:')
        legacy.execute('''CREATE TABLE api_response_cache (
            cache_key TEXT PRIMARY KEY, provider TEXT NOT NULL, endpoint TEXT NOT NULL DEFAULT '',
            status_code INTEGER NOT NULL DEFAULT 200, fetched_at REAL NOT NULL DEFAULT 0,
            expires_at REAL NOT NULL DEFAULT 0, stale_until REAL NOT NULL DEFAULT 0
        )''')
        legacy.execute(
            'INSERT INTO api_response_cache(cache_key,provider,endpoint,status_code) VALUES(?,?,?,?)',
            ('legacy-cache-key', 'brapi', '/api/quote/TEST4', 200)
        )
        wallet._migrate_api_response_cache_schema(legacy)
        columns = {row[1] for row in legacy.execute('PRAGMA table_info(api_response_cache)').fetchall()}
        self.assertIn('payload', columns)
        self.assertIn('payload_json', columns)
        row = legacy.execute(
            'SELECT cache_key,provider,endpoint,payload FROM api_response_cache WHERE cache_key=?',
            ('legacy-cache-key',)
        ).fetchone()
        self.assertEqual(row[:3], ('legacy-cache-key', 'brapi', '/api/quote/TEST4'))
        self.assertEqual(bytes(row[3] or b''), b'')
        legacy.close()

    def test_api_response_cache_legacy_cached_at_not_null_can_be_migrated_and_written(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'legacy-cached-at.db')
            legacy = sqlite3.connect(path)
            legacy.execute('''CREATE TABLE api_response_cache (
                cache_key TEXT PRIMARY KEY, provider TEXT NOT NULL,
                endpoint TEXT NOT NULL DEFAULT '', payload_json TEXT NOT NULL DEFAULT '',
                status_code INTEGER NOT NULL DEFAULT 200, cached_at REAL NOT NULL,
                expires_at REAL NOT NULL DEFAULT 0, stale_until REAL NOT NULL DEFAULT 0
            )''')
            legacy.execute('INSERT INTO api_response_cache(cache_key,provider,payload_json,cached_at) VALUES(?,?,?,?)',
                           ('cached-at-old', 'brapi', '{\"legacy\":true}', 123.0))
            wallet._migrate_api_response_cache_schema(legacy)
            legacy.commit()
            legacy.close()
            with patch.object(wallet, 'DB_PATH', path):
                old_cached = wallet._api_cache_row('cached-at-old')
                wallet._api_cache_store('cached-at-new', 'yahoo', '/quote', b'{"ok":true}', 200, 60, 300)
                cached = wallet._api_cache_row('cached-at-new')
            self.assertIsNotNone(old_cached)
            self.assertEqual(old_cached['fetched_at'], 123.0)
            self.assertEqual(old_cached['payload'], b'{"legacy":true}')
            self.assertIsNotNone(cached)
            self.assertEqual(cached['payload'], b'{"ok":true}')
            self.assertGreater(cached['fetched_at'], 0)

    def test_api_response_cache_iso_cached_at_legacy_timestamp_is_readable_and_writable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'legacy-iso-cache.db')
            legacy = sqlite3.connect(path)
            legacy.row_factory = sqlite3.Row
            legacy.execute('''CREATE TABLE api_response_cache (
                cache_key TEXT PRIMARY KEY, provider TEXT NOT NULL, cached_at TEXT NOT NULL,
                payload_json TEXT NOT NULL, status_code INTEGER NOT NULL DEFAULT 200
            )''')
            legacy.execute(
                'INSERT INTO api_response_cache(cache_key,provider,cached_at,payload_json) VALUES(?,?,?,?)',
                ('iso-cached-at', 'yahoo', '2026-11-23T11:00:00-03:00', '{"legacy":true}')
            )
            wallet._migrate_api_response_cache_schema(legacy)
            legacy.commit()
            legacy.close()
            with patch.object(wallet, 'DB_PATH', path):
                old_cached = wallet._api_cache_row('iso-cached-at')
                wallet._api_cache_store('iso-cached-new', 'yahoo', '/quote', b'{"fresh":true}', 200, 60, 300)
                new_cached = wallet._api_cache_row('iso-cached-new')
            self.assertIsNotNone(old_cached)
            self.assertGreater(old_cached['fetched_at'], 0)
            self.assertEqual(old_cached['payload'], b'{"legacy":true}')
            self.assertIsNotNone(new_cached)
            self.assertEqual(new_cached['payload'], b'{"fresh":true}')

    def test_api_response_cache_legacy_payload_json_not_null_can_be_migrated_and_written(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'legacy-cache.db')
            legacy = sqlite3.connect(path)
            legacy.execute('''CREATE TABLE api_response_cache (
                cache_key TEXT PRIMARY KEY, provider TEXT NOT NULL,
                endpoint TEXT NOT NULL DEFAULT '', payload_json TEXT NOT NULL,
                status_code INTEGER NOT NULL DEFAULT 200, fetched_at REAL NOT NULL DEFAULT 0,
                expires_at REAL NOT NULL DEFAULT 0, stale_until REAL NOT NULL DEFAULT 0
            )''')
            legacy.execute(
                'INSERT INTO api_response_cache(cache_key,provider,endpoint,payload_json) VALUES(?,?,?,?)',
                ('legacy-json-key', 'yahoo', '/query', '{"legacy":true}')
            )
            wallet._migrate_api_response_cache_schema(legacy)
            legacy.commit()
            migrated = legacy.execute(
                'SELECT payload,payload_json FROM api_response_cache WHERE cache_key=?',
                ('legacy-json-key',)
            ).fetchone()
            self.assertEqual(bytes(migrated[0]), b'{"legacy":true}')
            self.assertEqual(migrated[1], '{"legacy":true}')
            legacy.close()
            with patch.object(wallet, 'DB_PATH', path):
                wallet._api_cache_store('new-json-key', 'brapi', '/quote', b'{"ok":true}', 200, 60, 300)
                cached = wallet._api_cache_row('new-json-key')
            self.assertIsNotNone(cached)
            self.assertEqual(cached['payload'], b'{"ok":true}')

    def test_sgs_series_retries_empty_response_and_parses_valid_json(self):
        start, end = '2026-01-01', '2026-01-03'
        key = (12, start, end)
        wallet.SGS_CACHE.pop(key, None)
        empty = wallet.requests.Response()
        empty.status_code = 200
        empty._content = b''
        valid = wallet.requests.Response()
        valid.status_code = 200
        valid._content = wallet.json.dumps([{'data': '02/01/2026', 'valor': '0,05'}]).encode()
        valid.headers['Content-Type'] = 'application/json'
        with patch.object(wallet, '_provider_get', side_effect=[empty, valid]) as mocked, \
             patch.object(wallet.time, 'sleep'), patch.object(wallet, '_api_cache_delete'):
            points = wallet._sgs_series(12, start, end)
        self.assertEqual(mocked.call_count, 2)
        self.assertEqual(points, [(wallet.date(2026, 1, 2), 0.05)])

    def test_sgs_series_uses_recent_stale_cache_when_bcb_returns_empty(self):
        start, end = '2026-01-01', '2026-01-03'
        key = (12, start, end)
        cached_points = [(wallet.date(2026, 1, 2), 0.05)]
        wallet.SGS_CACHE[key] = (wallet.time.time() - wallet.SGS_CACHE_TTL - 60, cached_points)
        empty = wallet.requests.Response()
        empty.status_code = 200
        empty._content = b''
        with patch.object(wallet, '_provider_get', return_value=empty) as mocked, \
             patch.object(wallet.time, 'sleep'), patch.object(wallet, '_api_cache_delete'):
            points = wallet._sgs_series(12, start, end)
        self.assertEqual(mocked.call_count, 3)
        self.assertEqual(points, cached_points)
        wallet.SGS_CACHE.pop(key, None)

    def test_sgs_cache_survives_process_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            old_path = wallet.SGS_CACHE_PATH
            old_loaded = wallet.SGS_CACHE_LOADED
            old_cache = dict(wallet.SGS_CACHE)
            try:
                wallet.SGS_CACHE_PATH = str(Path(directory) / 'sgs_cache.json')
                wallet.SGS_CACHE.clear()
                wallet.SGS_CACHE_LOADED = True
                key = (12, '2026-01-01', '2026-01-03')
                points = [(wallet.date(2026, 1, 2), 0.05)]
                wallet.SGS_CACHE[key] = (wallet.time.time(), points)
                wallet._persist_sgs_cache()
                wallet.SGS_CACHE.clear()
                wallet.SGS_CACHE_LOADED = False
                wallet._load_sgs_cache_from_disk()
                self.assertEqual(wallet.SGS_CACHE[key][1], points)
                self.assertTrue(Path(wallet.SGS_CACHE_PATH).is_file())
            finally:
                wallet.SGS_CACHE_PATH = old_path
                wallet.SGS_CACHE_LOADED = old_loaded
                wallet.SGS_CACHE.clear()
                wallet.SGS_CACHE.update(old_cache)

    def test_legacy_paid_api_forecasts_are_reset_without_pluggy_confirmation(self):
        with wallet.app.app_context():
            con = wallet.db()
            stamp = wallet.datetime.now(wallet.TZ).isoformat(timespec='seconds')
            con.execute("INSERT INTO proventos_api(event_key,ticker,tipo_ativo,tipo_evento,data_com,data_ex,data_pagamento,valor_por_ativo,quantidade,valor_total,status,remarks,sincronizado_em) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ('LEGACY-UNCONFIRMED','LEGACY4','acao','DIVIDENDO','2026-11-01','2026-11-02','2026-11-20',1,10,10,'Pago','status antigo',stamp))
            cursor = con.execute('INSERT INTO proventos(ticker,valor_total,data) VALUES(?,?,?)',
                                 ('CONFIRM4', 20.0, '2026-11-20'))
            con.execute("INSERT INTO pluggy_imported_events(external_id,event_type,ticker,event_date,amount,target_id,import_state,created_at) VALUES(?,?,?,?,?,?,?,?)",
                        ('confirmed-legacy-id','provento','CONFIRM4','2026-11-20',20.0,int(cursor.lastrowid),'imported',stamp))
            con.execute('''INSERT INTO pluggy_investment_transactions
                (transaction_id,item_id,investment_id,ticker,transaction_date,description,movement_type,
                 quantity,unit_value,amount,import_state,imported_operation_id,raw_json,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                ('confirmed-legacy-id','item-legacy','investment-legacy','CONFIRM4','2026-11-20',
                 'Dividend payment','DIVIDEND',0,0,20.0,'imported_provento',None,'{}',stamp))
            con.execute("INSERT INTO proventos_api(event_key,ticker,tipo_ativo,tipo_evento,data_com,data_ex,data_pagamento,valor_por_ativo,quantidade,valor_total,status,remarks,sincronizado_em) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ('LEGACY-CONFIRMED','CONFIRM4','acao','DIVIDENDO','2026-11-01','2026-11-02','2026-11-20',1,20,20,'Pago','Pluggy confirmou',stamp))
            con.commit()
            changed = wallet._migrate_unconfirmed_proventos_api_status(con)
            con.commit()
            self.assertEqual(changed, 1)
            unconfirmed = con.execute("SELECT status FROM proventos_api WHERE event_key='LEGACY-UNCONFIRMED'").fetchone()
            confirmed = con.execute("SELECT status FROM proventos_api WHERE event_key='LEGACY-CONFIRMED'").fetchone()
            self.assertEqual(unconfirmed['status'], 'A receber')
            self.assertEqual(confirmed['status'], 'Pago')

    def test_api_cache_row_treats_empty_migrated_payload_as_cache_miss(self):
        with wallet.app.app_context():
            con = wallet.db()
            con.execute(
                '''INSERT INTO api_response_cache(cache_key,provider,endpoint,payload,status_code,
                   fetched_at,expires_at,stale_until) VALUES(?,?,?,?,?,?,?,?)''',
                ('empty-migrated-cache', 'brapi', '/api/quote/OLD4', sqlite3.Binary(b''),
                 200, wallet.time.time(), wallet.time.time() + 3600, wallet.time.time() + 86400)
            )
            con.commit()
            self.assertIsNone(wallet._api_cache_row('empty-migrated-cache'))

    def test_sgs_series_rejects_repeated_empty_responses_without_fabricating_data(self):
        start, end = '2026-03-01', '2026-03-03'
        key = (12, start, end)
        wallet.SGS_CACHE.pop(key, None)
        empty = wallet.requests.Response()
        empty.status_code = 200
        empty._content = b''
        with patch.object(wallet, '_provider_get', return_value=empty) as mocked, \
             patch.object(wallet.time, 'sleep'), patch.object(wallet, '_api_cache_delete'):
            with self.assertRaisesRegex(ValueError, 'resposta vazia ou não JSON'):
                wallet._sgs_series(12, start, end)
        self.assertEqual(mocked.call_count, 3)

    def test_brapi_response_cache_persists_and_avoids_repeat_request(self):
        payload = {'results': [{'symbol': 'CACHE4', 'regularMarketPrice': 12.34}]}
        response = wallet.requests.Response()
        response.status_code = 200
        response._content = wallet.json.dumps(payload).encode('utf-8')
        response.headers['Content-Type'] = 'application/json'
        with wallet.app.app_context(), patch.object(wallet.requests, 'get', return_value=response) as mocked:
            first = wallet._brapi_get('https://brapi.dev/api/quote/CACHE4',
                params={'token': 'test-token-cache'}, headers={'Authorization': 'Bearer test-token-cache'},
                cache_ttl=3600, stale_ttl=86400)
            second = wallet._brapi_get('https://brapi.dev/api/quote/CACHE4',
                params={'token': 'test-token-cache'}, headers={'Authorization': 'Bearer test-token-cache'},
                cache_ttl=3600, stale_ttl=86400)
            self.assertEqual(first.status_code, 200)
            self.assertEqual(second.status_code, 200)
            self.assertEqual(second.headers.get('X-LonelyWallet-Cache'), 'hit')
            self.assertEqual(mocked.call_count, 1)
            cache_key = wallet._api_response_cache_key('brapi', 'https://brapi.dev/api/quote/CACHE4',
                {'token': 'test-token-cache'}, {'Authorization': 'Bearer test-token-cache'})
            self.assertNotIn('test-token-cache', cache_key)
            usage = wallet._api_usage_snapshot()
            self.assertGreaterEqual(usage['cache_hits'], 1)

    def test_api_request_registration_succeeds_and_returns_id(self):
        with wallet.app.app_context():
            request_id = wallet._api_record_request('pluggy', 'AUTH:regression-test', 0)
            self.assertIsNotNone(request_id)
            row = wallet.db().execute(
                'SELECT provider,endpoint,status_code FROM api_request_log WHERE id=?',
                (request_id,)
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row['provider'], 'pluggy')
            self.assertEqual(row['endpoint'], 'AUTH:regression-test')

    def test_pluggy_request_gap_uses_persisted_request_log(self):
        with wallet.app.app_context():
            con = wallet.db()
            now = wallet.time.time()
            con.execute(
                'INSERT INTO api_request_log(provider,endpoint,requested_at,status_code) VALUES(?,?,?,?)',
                ('pluggy', 'GET:investments', now - 0.2, 200)
            )
            con.commit()
            with patch.object(wallet.time, 'sleep') as sleep:
                wallet._provider_wait_for_gap('pluggy')
            self.assertEqual(sleep.call_count, 1)
            self.assertGreater(sleep.call_args.args[0], 0)
            self.assertLessEqual(sleep.call_args.args[0], wallet.PLUGGY_REQUEST_GAP_SECONDS)

    def test_pluggy_429_cooldown_blocks_requests_even_if_gap_is_disabled(self):
        with wallet.app.app_context(), patch.object(wallet, 'PLUGGY_REQUEST_GAP_SECONDS', 0):
            wallet._provider_set_cooldown('pluggy', 60, 429, 'rate_limited')
            with self.assertRaises(wallet.ProviderCooldownError) as raised:
                wallet._provider_wait_for_gap('pluggy')
        self.assertEqual(raised.exception.status_code, 429)
        self.assertGreaterEqual(raised.exception.retry_after, 1)

    def test_api_provider_cooldown_is_persisted_after_network_failure(self):
        with wallet.app.app_context():
            wallet._provider_set_cooldown('brapi', 45, 0, 'network_error')
            row = wallet.db().execute(
                'SELECT cooldown_until,last_status_code,last_error FROM api_provider_state WHERE provider=?',
                ('brapi',)
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertGreater(row['cooldown_until'], wallet.time.time())
            self.assertEqual(row['last_error'], 'network_error')

    def test_request_history_is_monitoring_only_and_does_not_create_local_quotas(self):
        with wallet.app.app_context():
            ok = wallet.requests.Response(); ok.status_code = 200; ok._content = b'{"ok":true}'
            with patch.object(wallet.requests, 'get', return_value=ok) as mocked:
                for idx in range(12):
                    wallet._api_record_request('brapi', f'previous-{idx}', 200)
                response = wallet._brapi_get('https://brapi.dev/api/quote/AFTER12',
                    params={'unique': 'no-artificial-quota'}, cache_ttl=0, stale_ttl=3600)
                self.assertEqual(response.status_code, 200)
                mocked.assert_called_once()
                usage = wallet._api_usage_snapshot()
                self.assertFalse(usage['budget_enabled'])
                self.assertIsNone(usage['local_budget'])

    def test_hgbrasil_and_dadosb3_request_history_does_not_block_network(self):
        with wallet.app.app_context():
            cases = (
                ('hgbrasil', 'https://api.hgbrasil.com/finance'),
                ('dadosb3', 'https://dadosb3.com/indices/IFIX/precos'),
            )
            for provider, url in cases:
                with self.subTest(provider=provider):
                    ok = wallet.requests.Response(); ok.status_code = 200; ok._content = b'{"ok":true}'
                    with patch.object(wallet.requests, 'get', return_value=ok) as mocked:
                        wallet._api_record_request(provider, 'previous-request', 200)
                        response = wallet._provider_get(provider, url, params={'unique': provider}, cache_ttl=0)
                        self.assertEqual(response.status_code, 200)
                        mocked.assert_called_once()

    def test_api_usage_endpoint_uses_only_local_database(self):
        response = self.client.get('/api/integracoes/consumo')
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()['brapi']
        self.assertIn('requests_last_30_days', payload)
        self.assertIn('remaining_local_budget', payload)
        self.assertIsNone(payload['remaining_local_budget'])
        self.assertFalse(payload['budget_enabled'])
        self.assertIn('cache_hits', payload)

    def test_retired_market_apis_are_not_available(self):
        self.assertNotIn('twelvedata', wallet.API_PROVIDERS)
        self.assertNotIn('alphavantage', wallet.API_PROVIDERS)

    def test_health_endpoint(self):
        response = self.client.get('/api/health')
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload['ok'])
        self.assertIn(payload['status'], ('healthy', 'degraded'))
        self.assertIn('charts', payload)
        self.assertIn(payload['charts']['engine'], ('chartjs', 'fallback'))
        self.assertTrue(payload['charts']['fallback_available'])

    def test_dashboard_loads_fallback_as_a_separate_script(self):
        template = (Path(wallet.__file__).resolve().parent / 'templates' / 'index.html').read_text(encoding='utf-8')
        primary = template.index("filename='vendor/chart.umd.min.js'")
        fallback = template.index("filename='vendor/chart-fallback.js'")
        self.assertLess(primary, fallback)
        self.assertNotIn('onerror=', template[primary - 80:fallback + 100])

    def test_non_finite_operation_values_rejected(self):
        with wallet.app.test_request_context('/'):
            for value in ('NaN', 'Infinity', '-Infinity'):
                payload = {
                    'ticker': 'PETR4', 'tipo': 'acao', 'lado': 'compra',
                    'quantidade': value, 'preco': '10', 'custos': '0',
                    'data': '2026-01-02'
                }
                result, error = wallet.valid_operation(payload)
                self.assertIsNone(result)
                self.assertIsNotNone(error)

    def test_user_pin_authentication_cannot_be_disabled(self):
        response = self.client.post('/api/auth/disable', json={'pin': self.test_pin})
        self.assertEqual(response.status_code, 410)
        self.assertIn('não pode ser desativada', response.get_json()['error'])


    def test_pin_lockout_is_scoped_to_client_ip(self):
        statuses = []
        for _ in range(5):
            response = self.client.post(
                '/api/auth/login',
                json={'username': self.test_username, 'pin': '000000'},
                environ_base={'REMOTE_ADDR': '192.0.2.10'},
            )
            statuses.append(response.status_code)
        self.assertEqual(statuses[-1], 429)
        response = self.client.post(
            '/api/auth/login',
            json={'username': self.test_username, 'pin': self.test_pin},
            environ_base={'REMOTE_ADDR': '192.0.2.44'},
        )
        self.assertEqual(response.status_code, 200)

    def test_cross_origin_auth_post_rejected(self):
        response = self.client.post(
            '/api/auth/disable', json={'pin': '123456'},
            headers={'Origin': 'https://attacker.example'}
        )
        self.assertEqual(response.status_code, 403)

    def test_non_finite_values_rejected_by_financial_write_endpoints(self):
        cases = [
            ('/api/irpf/lancamentos', {'grupo':'isento','natureza':'Teste','fonte_pagadora':'Teste','valor':'Infinity','data':'2026-01-02'}),
            ('/api/darfs', {'competencia':'2026-01','codigo':'6015','valor':'Infinity','vencimento':'2026-02-20','status':'pendente'}),
        ]
        for url, payload in cases:
            with self.subTest(url=url):
                response = self.client.post(url, json=payload)
                self.assertEqual(response.status_code, 400)

    def test_proventos_collection_is_read_only(self):
        response = self.client.post(
            '/api/proventos',
            json={'ticker':'TEST4','valor_total':'Infinity','data':'2026-01-02'}
        )
        self.assertEqual(response.status_code, 405)

    def test_imported_balance_asset_can_be_sold(self):
        with wallet.app.app_context():
            con = wallet.db()
            con.execute('DELETE FROM saldos_importados WHERE ticker=?', ('BASEONLY4',))
            con.execute('INSERT INTO saldos_importados(ticker,tipo,quantidade,preco_medio,preco_base,data_base,nome,origem) VALUES(?,?,?,?,?,?,?,?)',
                        ('BASEONLY4','acao',10,20,20,'2026-01-01','Base only','Teste'))
            con.commit()
        with wallet.app.test_request_context('/'):
            result, error = wallet.valid_operation({'ticker':'BASEONLY4','tipo':'acao','lado':'venda',
                'quantidade':'2','preco':'25','custos':'0','data':'2026-02-01'})
            self.assertIsNone(error)
            self.assertIsNotNone(result)



    def test_carteira_route_is_bound_to_portfolio_view(self):
        rules = [rule for rule in wallet.app.url_map.iter_rules() if rule.rule == '/api/carteira']
        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0].endpoint, 'carteira')
        self.assertIs(wallet.app.view_functions[rules[0].endpoint], wallet.carteira)

    def test_retroactive_sale_cannot_break_later_sale(self):
        with wallet.app.app_context():
            con = wallet.db()
            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)='RETROTEST4'")
            con.execute("DELETE FROM saldos_importados WHERE UPPER(ticker)='RETROTEST4'")
            con.execute('INSERT INTO saldos_importados(ticker,tipo,quantidade,preco_medio,preco_base,data_base,nome,origem) VALUES(?,?,?,?,?,?,?,?)',
                        ('RETROTEST4','acao',10,20,20,'2026-01-01','Retro Test','Teste'))
            con.execute("INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        ('RETROTEST4','acao','venda',8,25,'2026-03-02',0,'executada','2026-03-02','2026-03-02T10:00:00-03:00','{}'))
            con.commit()
            self.assertTrue(wallet.sale_breaks_future_position('RETROTEST4','2026-02-01',-5))
            self.assertFalse(wallet.sale_breaks_future_position('RETROTEST4','2026-02-01',-2))


    def test_removing_purchase_cannot_leave_future_sale_unfunded(self):
        with wallet.app.app_context():
            con = wallet.db()
            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)='DELETEBUY4'")
            con.execute("DELETE FROM saldos_importados WHERE UPPER(ticker)='DELETEBUY4'")
            con.execute('INSERT INTO saldos_importados(ticker,tipo,quantidade,preco_medio,preco_base,data_base,nome,origem) VALUES(?,?,?,?,?,?,?,?)',
                        ('DELETEBUY4','acao',10,20,20,'2026-01-01','Delete Buy Test','Teste'))
            purchase = con.execute("INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        ('DELETEBUY4','acao','compra',5,20,'2026-02-01',0,'executada','2026-02-01','2026-02-01T10:00:00-03:00','{}'))
            con.execute("INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        ('DELETEBUY4','acao','venda',12,25,'2026-03-02',0,'executada','2026-03-02','2026-03-02T10:00:00-03:00','{}'))
            con.commit()
            self.assertTrue(wallet.sale_breaks_future_position('DELETEBUY4','2026-02-01',0.0,{int(purchase.lastrowid)}))

    def test_pluggy_requires_enabled_credentials_and_an_active_item_for_receipt_authority(self):
        with wallet.app.app_context():
            # Isolate connection authority from active items created by other tests.
            wallet.db().execute('DELETE FROM pluggy_items')
            wallet.db().commit()
            secrets_db = wallet.token_db()
            secrets_db.execute("DELETE FROM api_credentials WHERE provider='pluggy'")
            secrets_db.commit()
            wallet.db().execute("INSERT OR REPLACE INTO pluggy_items(item_id,active,created_at,updated_at) VALUES(?,?,?,?)",
                                ('stale-item-test',1,'2026-01-01','2026-01-01'))
            wallet.db().commit()
            self.assertFalse(wallet._pluggy_is_configured())
            wallet.db().execute("DELETE FROM pluggy_items WHERE item_id='stale-item-test'")
            wallet.db().commit()
            secrets_db.execute('INSERT INTO api_credentials(provider,token_encrypted,enabled,updated_at) VALUES(?,?,?,?)',
                               ('pluggy','encrypted-test',1,'2026-01-01'))
            secrets_db.commit()
            with patch.object(wallet, '_get_api_token', return_value='{"client_id":"id","client_secret":"secret"}'):
                self.assertFalse(wallet._pluggy_is_configured())
                wallet.db().execute("INSERT OR REPLACE INTO pluggy_items(item_id,active,created_at,updated_at) VALUES(?,?,?,?)",
                                    ('active-item-test',1,'2026-01-01','2026-01-01'))
                wallet.db().commit()
                self.assertTrue(wallet._pluggy_is_configured())
            secrets_db.execute("DELETE FROM api_credentials WHERE provider='pluggy'")
            secrets_db.commit()
            wallet.db().execute("DELETE FROM pluggy_items WHERE item_id='active-item-test'")
            wallet.db().commit()

    def test_alternative_api_past_payments_are_never_receipts_without_pluggy(self):
        with wallet.app.app_context():
            con = wallet.db()
            stamp = wallet.datetime.now(wallet.TZ).isoformat(timespec='seconds')
            con.execute("INSERT INTO proventos_api(event_key,ticker,tipo_ativo,tipo_evento,data_com,data_ex,data_pagamento,valor_por_ativo,quantidade,valor_total,status,remarks,sincronizado_em) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ('PROVTEST4:PAID','PROVTEST4','fii','Rendimento','2026-01-10','2026-01-11','2026-01-15',1.0,20,20.0,'A receber','BRAPI sem confirmação Pluggy',stamp))
            con.execute("INSERT INTO proventos_api(event_key,ticker,tipo_ativo,tipo_evento,data_com,data_ex,data_pagamento,valor_por_ativo,quantidade,valor_total,status,remarks,sincronizado_em) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ('PROVTEST4:FUTURE','PROVTEST4','fii','Rendimento','2026-12-10','2026-12-11','2026-12-15',1.0,20,20.0,'A receber','Teste',stamp))
            con.execute("INSERT INTO proventos_api(event_key,ticker,tipo_ativo,tipo_evento,data_com,data_ex,data_pagamento,valor_por_ativo,quantidade,valor_total,status,remarks,sincronizado_em) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ('PROVTEST4:TODAY','PROVTEST4','fii','Rendimento','2026-11-22','2026-11-22','2026-11-23',1.0,20,20.0,'A receber','Teste pagamento hoje',stamp))
            con.execute("INSERT INTO proventos_api(event_key,ticker,tipo_ativo,tipo_evento,data_com,data_ex,data_pagamento,valor_por_ativo,quantidade,valor_total,status,remarks,sincronizado_em) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ('PROVTEST4:API-PAID','PROVTEST4','fii','Rendimento','2026-01-10','2026-01-11','2026-01-15',1.0,20,20.0,'Pago','Status API não comprova crédito',stamp))
            con.execute('INSERT INTO proventos(ticker,valor_total,data) VALUES(?,?,?)',
                        ('PROVTEST4', 99.0, '2026-01-15'))
            con.commit()
            with patch.object(wallet, '_pluggy_is_configured', return_value=False):
                records = wallet._received_proventos_records(['PROVTEST4'])
            self.assertEqual(records, [])
            # Market-calendar rows and manual entries remain persisted; they are
            # not promoted to receipts based on elapsed dates or API status.
            self.assertEqual(con.execute("SELECT COUNT(*) FROM proventos_api WHERE ticker='PROVTEST4'").fetchone()[0], 4)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM proventos WHERE ticker='PROVTEST4'").fetchone()[0], 1)

    def test_alternative_api_payment_earlier_this_month_is_not_a_receipt(self):
        with wallet.app.app_context():
            con = wallet.db()
            today = wallet.datetime.now(wallet.TZ).date()
            current_month_payment = today.replace(day=1).isoformat()
            stamp = wallet.datetime.now(wallet.TZ).isoformat(timespec='seconds')
            con.execute(
                "INSERT INTO proventos_api(event_key,ticker,tipo_ativo,tipo_evento,data_com,data_ex,data_pagamento,valor_por_ativo,quantidade,valor_total,status,remarks,sincronizado_em) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ('CURRENTMONTH:PAST-DAY','CURRENTMONTH','fii','Rendimento',current_month_payment,current_month_payment,current_month_payment,1.0,10,10.0,'A receber','Pagamento publicado no mês atual',stamp)
            )
            con.commit()
            with patch.object(wallet, '_pluggy_is_configured', return_value=False):
                records = wallet._received_proventos_records(['CURRENTMONTH'])
            self.assertEqual(records, [])

    def test_alternative_api_events_are_never_received_even_if_api_says_paid(self):
        with wallet.app.app_context():
            con = wallet.db()
            stamp = wallet.datetime.now(wallet.TZ).isoformat(timespec='seconds')
            con.execute("INSERT INTO proventos_api(event_key,ticker,tipo_ativo,tipo_evento,data_com,data_ex,data_pagamento,valor_por_ativo,quantidade,valor_total,status,remarks,sincronizado_em) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ('PROVTEST4:STRICT','PROVTEST4','fii','Rendimento','2026-01-10','2026-01-11','2026-01-15',1.0,20,20.0,'Pago','BRAPI status Pago sem transação Pluggy',stamp))
            con.commit()
            with patch.object(wallet, '_pluggy_is_configured', return_value=True):
                records = wallet._received_proventos_records(['PROVTEST4'])
            self.assertEqual(records, [])

    def test_only_pluggy_confirmed_proventos_are_received_and_distinct_ids_survive(self):
        with wallet.app.app_context():
            con = wallet.db()
            stamp = wallet.datetime.now(wallet.TZ).isoformat(timespec='seconds')
            targets = []
            for external_id in ('pluggy-event-a', 'pluggy-event-b'):
                # A matched manual/B3 target may have a slightly different
                # amount/date; the Pluggy event remains the authoritative value.
                cursor = con.execute('INSERT INTO proventos(ticker,valor_total,data) VALUES(?,?,?)',
                                      ('ABCD4', 19.95, '2026-01-13'))
                target_id = int(cursor.lastrowid)
                targets.append(target_id)
                con.execute('''INSERT INTO pluggy_imported_events
                    (external_id,event_type,ticker,event_date,amount,target_id,import_state,created_at)
                    VALUES(?,?,?,?,?,?,?,?)''',
                    (external_id, 'provento', 'ABCD4', '2026-01-15', 20.0, target_id, 'imported', stamp))
                con.execute('''INSERT INTO pluggy_investment_transactions
                    (transaction_id,item_id,investment_id,ticker,transaction_date,description,movement_type,
                     quantity,unit_value,amount,import_state,imported_operation_id,raw_json,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                    (external_id, 'item1', 'inv1', 'ABCD4', '2026-01-15', 'Dividend payment', 'DIVIDEND',
                     1, 20, 20, 'imported_provento', None, '{}', stamp))
            # A BRAPI event with status Pago and a manual record are not proof of receipt.
            con.execute('''INSERT INTO proventos_api(event_key,ticker,tipo_ativo,tipo_evento,data_com,data_ex,data_pagamento,
                valor_por_ativo,quantidade,valor_total,status,remarks,sincronizado_em)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                ('ABCD4:api','ABCD4','acao','DIVIDENDO','2026-01-10','2026-01-11','2026-01-15',20,1,20,'Pago','BRAPI',stamp))
            con.execute('INSERT INTO proventos(ticker,valor_total,data) VALUES(?,?,?)',
                        ('ABCD4', 20.0, '2026-01-15'))
            con.commit()
            with patch.object(wallet, '_pluggy_is_configured', return_value=False):
                records = wallet._received_proventos_records(['ABCD4'])
            self.assertEqual(len(records), 2)
            self.assertEqual([row['valor_total'] for row in records], [20.0, 20.0])
            self.assertEqual({row['data_pagamento'] for row in records}, {'2026-01-15'})
            self.assertEqual({row['pluggy_transaction_id'] for row in records},
                             {'pluggy-event-a', 'pluggy-event-b'})
            self.assertTrue(all(row['origem'] == 'Pluggy' and row['status'] == 'Pago' for row in records))

    def test_orphaned_pluggy_event_without_transaction_is_not_a_receipt(self):
        with wallet.app.app_context():
            con = wallet.db()
            cursor = con.execute("INSERT INTO proventos(ticker,valor_total,data) VALUES(?,?,?)",
                                 ('ORPHAN4', 10.0, '2026-01-15'))
            target_id = int(cursor.lastrowid)
            stamp = wallet.datetime.now(wallet.TZ).isoformat(timespec='seconds')
            con.execute("INSERT INTO pluggy_imported_events (external_id,event_type,ticker,event_date,amount,target_id,import_state,created_at) VALUES(?,?,?,?,?,?,?,?)",
                        ('orphan-pluggy-event', 'provento', 'ORPHAN4', '2026-01-15', 10.0,
                         target_id, 'imported', stamp))
            con.commit()
            self.assertEqual(wallet._received_proventos_records(['ORPHAN4']), [])
            self.assertFalse(wallet._pluggy_confirmed_provento_exists(
                'ORPHAN4', '2026-01-15', 10.0, event_type='DIVIDENDO'
            ))

    def test_distinct_pluggy_ids_match_manual_once_then_create_separate_receipts(self):
        with wallet.app.app_context():
            con = wallet.db()
            con.execute('INSERT INTO proventos(ticker,valor_total,data) VALUES(?,?,?)',
                        ('ABCD4', 20.0, '2026-01-15'))
            stamp = wallet.datetime.now(wallet.TZ).isoformat(timespec='seconds')
            con.execute("INSERT INTO proventos_api(event_key,ticker,tipo_ativo,tipo_evento,data_com,data_ex,data_pagamento,valor_por_ativo,quantidade,valor_total,status,remarks,sincronizado_em) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        ('ABCD4:FORECAST','ABCD4','acao','DIVIDENDO','2026-01-10','2026-01-11','2026-01-15',20,1,20,'A receber','BRAPI forecast',stamp))
            con.commit()
            investment = {'id': 'inv-ABCD4', 'code': 'ABCD4', 'type': 'EQUITY', 'subtype': 'STOCK'}
            for external_id in ('pluggy-match-a', 'pluggy-match-b'):
                movement = {'id': external_id, 'type': 'DIVIDEND', 'tradeDate': '2026-01-15',
                            'quantity': 1, 'value': 20, 'amount': 20, 'description': 'Dividend'}
                wallet._pluggy_import_investment_transaction('item-test', investment, movement, now_text='2026-01-15T10:00:00-03:00')
            # Idempotent replay of the second external event must not add a third row.
            movement = {'id': 'pluggy-match-b', 'type': 'DIVIDEND', 'tradeDate': '2026-01-15',
                        'quantity': 1, 'value': 20, 'amount': 20, 'description': 'Dividend'}
            wallet._pluggy_import_investment_transaction('item-test', investment, movement, now_text='2026-01-15T10:00:00-03:00')
            con.commit()
            with patch.object(wallet, '_pluggy_is_configured', return_value=True):
                rows = wallet._received_proventos_records(['ABCD4'])
            self.assertEqual(len(rows), 2)
            self.assertEqual({row['pluggy_transaction_id'] for row in rows},
                             {'pluggy-match-a', 'pluggy-match-b'})
            forecast = con.execute("SELECT status FROM proventos_api WHERE event_key='ABCD4:FORECAST'").fetchone()
            self.assertEqual(forecast['status'], 'Pago')

    def test_upcoming_proventos_filter_discards_elapsed_unpaid_payments(self):
        as_of = datetime.date(2026, 11, 23)
        rows = [
            {'ticker':'EXPIRED11','status':'A receber','data_pagamento':'2026-10-31','valor_total':10.00,'tipo_evento':'DIVIDENDO'},
            {'ticker':'CURRENT11','status':'A receber','data_pagamento':'2026-11-02','valor_total':12.00,'tipo_evento':'DIVIDENDO'},
            {'ticker':'TODAY11','status':'A receber','data_pagamento':'2026-11-23','valor_total':7.00,'tipo_evento':'DIVIDENDO'},
            {'ticker':'FUTURE11','status':'A receber','data_pagamento':'2026-12-15','valor_total':13.00,'tipo_evento':'JCP'},
            {'ticker':'PAID11','status':'Pago','data_pagamento':'2026-11-22','valor_total':14.00,'tipo_evento':'DIVIDENDO'},
            {'ticker':'AMORT11','status':'A receber','data_pagamento':'2026-12-01','valor_total':15.00,'tipo_evento':'AMORTIZAÇÃO'},
        ]
        filtered = wallet._filter_current_future_proventos(rows, as_of=as_of)
        self.assertEqual([row['ticker'] for row in filtered], ['TODAY11', 'FUTURE11'])
        self.assertTrue(all(row['status'] == 'A receber' for row in filtered))
        self.assertEqual(sum(row['valor_total'] for row in filtered), 20.00)

    def test_confirmed_proventos_total_adds_only_announced_payments_within_next_12_months(self):
        as_of = datetime.date(2026, 11, 22)
        upcoming = [
            {'ticker':'ABCD11','status':'A receber','data_pagamento':'2026-11-22','valor_total':5.00,'tipo_evento':'RENDIMENTO'},
            {'ticker':'ABCD11','status':'A receber','data_pagamento':'2026-11-23','valor_total':20.00,'tipo_evento':'RENDIMENTO'},
            {'ticker':'ABCD11','status':'A receber','data_pagamento':'2026-11-23','valor_total':20.00,'tipo_evento':'RENDIMENTO'},
            {'ticker':'EFGH11','status':'A receber','data_pagamento':'2027-11-22','valor_total':30.00,'tipo_evento':'DIVIDENDO'},
            {'ticker':'IJKL11','status':'A receber','data_pagamento':'2027-11-23','valor_total':999.00,'tipo_evento':'DIVIDENDO'},
            {'ticker':'MNOP11','status':'A receber','data_pagamento':'2026-11-21','valor_total':500.00,'tipo_evento':'DIVIDENDO'},
            {'ticker':'QRST11','status':'Pago','data_pagamento':'2026-12-01','valor_total':600.00,'tipo_evento':'DIVIDENDO'},
            {'ticker':'UVWX11','status':'Cancelado','data_pagamento':'2026-12-01','valor_total':700.00,'tipo_evento':'DIVIDENDO'},
            {'ticker':'YZAA11','status':'A receber','data_pagamento':'2026-12-01','valor_total':800.00,'tipo_evento':'AMORTIZAÇÃO'},
            {'ticker':'BCDE11','status':'A receber','data_pagamento':'2026-12-01','valor_total':'NaN','tipo_evento':'DIVIDENDO'},
        ]
        total = wallet._confirmed_proventos_total_12m(100.00, upcoming, as_of=as_of)
        self.assertEqual(total, 155.00)

    def test_proventos_received_card_excludes_upcoming_and_unconfirmed_events(self):
        as_of = datetime.date(2026, 11, 22)
        records = [
            {'ticker':'PAID4','status':'Pago','data_pagamento':'2026-11-22','valor_total':12.50,'tipo_evento':'DIVIDENDO'},
            {'ticker':'PAID4','status':'Pago','data_pagamento':'2026-10-15','valor_total':7.50,'tipo_evento':'JCP'},
            {'ticker':'PAID4','status':'Pago','data_pagamento':'2026-11-23','valor_total':100.00,'tipo_evento':'DIVIDENDO'},
            {'ticker':'PAID4','status':'A receber','data_pagamento':'2026-11-20','valor_total':200.00,'tipo_evento':'DIVIDENDO'},
            {'ticker':'PAID4','status':'Pago','data_pagamento':'2025-08-01','valor_total':300.00,'tipo_evento':'DIVIDENDO'},
            {'ticker':'PAID4','status':'Pago','data_pagamento':'2026-11-01','valor_total':400.00,'tipo_evento':'AMORTIZAÇÃO'},
        ]
        confirmed = wallet._confirmed_received_proventos(records, as_of=as_of)
        self.assertEqual([row['valor_total'] for row in confirmed], [12.50, 7.50, 300.00])
        monthly = wallet._confirmed_received_proventos_by_month(
            records, ['2026-10', '2026-11'], as_of=as_of
        )
        self.assertEqual(monthly, {'2026-11': 12.50, '2026-10': 7.50})
        self.assertEqual(round(sum(monthly.values()), 2), 20.00)

    def test_error_text_redacts_tokens_in_urls(self):
        message = wallet.safe_error_text('Request failed https://api.example.test/path?api_key=secret123&token=other')
        self.assertNotIn('secret123', message)
        self.assertNotIn('other', message)
        self.assertIn('api.example.test', message)

    def test_quote_parser_uses_last_valid_yahoo_daily_close(self):
        timestamp = 1795219200
        payload = {'chart': {'result': [{
            'meta': {'symbol':'RBRR11.SA','regularMarketPrice':0,'previousClose':62.5,'chartPreviousClose':62.5,'longName':'RBR Rendimento'},
            'timestamp':[timestamp],
            'indicators': {'quote':[{'close':[63.10]}]}
        }]}}
        class FakeResponse:
            status_code = 200
            content = b'{"chart":{"result":[]}}'
            headers = {'content-type': 'application/json'}
            def raise_for_status(self):
                return None
            def json(self):
                return payload
        with patch.object(wallet, '_get_api_token', return_value=None), patch.object(wallet.requests, 'get', return_value=FakeResponse()):
            quote = wallet._fallback_market_quote('RBRR11', selected_provider='yahoo')
        self.assertEqual(quote['regularMarketPrice'], 63.10)
        self.assertTrue(quote['quoteIsStale'])
        self.assertEqual(quote['quoteProvider'], 'Yahoo Finance · último fechamento')
        self.assertEqual(quote['quoteLastUpdated'], '2026-11-21')

    def test_predelete_backup_rotation_keeps_ten_newest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for index in range(12):
                folder = root / f'pre-exclusao-{index:02d}'
                folder.mkdir()
                (folder / 'backup.db').write_text(str(index))
                os.utime(folder, (index + 1, index + 1))
            removed = wallet.rotate_predelete_backups(root, keep=10)
            remaining = sorted(path.name for path in root.glob('pre-exclusao-*'))
            self.assertEqual(len(remaining), 10)
            self.assertIn('pre-exclusao-00', removed)
            self.assertIn('pre-exclusao-01', removed)

    def test_legacy_db_migration_does_not_publish_invalid_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            invalid_source = root / 'legacy.db'
            invalid_source.write_bytes(b'not a sqlite database')
            destination = root / 'carteira.db'
            with self.assertRaises(Exception):
                wallet.migrate_legacy_database(invalid_source, destination)
            self.assertFalse(destination.exists())
            self.assertEqual(list(root.glob('.carteira.db.migration-*.tmp')), [])

    def test_b3_rejects_non_finite_cells(self):
        for value in ('NaN', 'Infinity', '-Infinity'):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    wallet._b3_number(value)

    def test_b3_semantic_duplicate_requires_same_date_and_exact_fill(self):
        with wallet.app.app_context():
            con = wallet.db()
            con.execute("INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        ('SEMANTIC4','acao','compra',10,10,'2026-03-10',0,'executada','2026-03-10','2026-03-10T10:00:00-03:00','{}'))
            con.commit()
            same = {'categoria':'operacao','registro':{'ticker':'SEMANTIC4','tipo':'acao','lado':'compra','quantidade':10,'preco':10,'data':'2026-03-10'}}
            near = {'categoria':'operacao','registro':{'ticker':'SEMANTIC4','tipo':'acao','lado':'compra','quantidade':10,'preco':10,'data':'2026-03-11'}}
            self.assertIsNotNone(wallet._b3_semantic_duplicate(same))
            self.assertIsNone(wallet._b3_semantic_duplicate(near))

    def test_irpf_counts_sale_from_imported_opening_balance(self):
        with wallet.app.app_context():
            con = wallet.db()
            con.execute("DELETE FROM saldos_importados WHERE ticker=?", ('IRPFBASE4',))
            con.execute('INSERT INTO saldos_importados(ticker,tipo,quantidade,preco_medio,preco_base,data_base,nome,origem) VALUES(?,?,?,?,?,?,?,?)',
                        ('IRPFBASE4','acao',10,20,20,'2025-12-31','IRPF base','Teste'))
            con.execute("INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        ('IRPFBASE4','acao','venda',4,30,'2026-02-10',0,'executada','2026-02-10','2026-02-10T10:00:00-03:00','{}'))
            con.commit()
            summary = wallet.build_irpf_summary(2026)
            self.assertGreater(summary['resumo']['resultado_vendas'], 0)
            self.assertTrue(any(x['ticker']=='IRPFBASE4' and x['quantidade']==6 for x in summary['posicoes']))

    def test_confirmed_proventos_same_ticker_date_amount_different_event_types_are_not_merged(self):
        as_of = datetime.date(2026, 11, 22)
        upcoming = [
            {'ticker':'DUPL11','status':'A receber','data_pagamento':'2026-12-10','valor_total':12.50,'tipo_evento':'DIVIDENDO'},
            {'ticker':'DUPL11','status':'A receber','data_pagamento':'2026-12-10','valor_total':12.50,'tipo_evento':'JCP'},
        ]
        self.assertEqual(wallet._confirmed_proventos_total_12m(0, upcoming, as_of=as_of), 25.00)

    def test_upload_over_limit_returns_413_with_clear_message(self):
        payload = b'x' * (16 * 1024 * 1024 + 1)
        response = self.client.post('/api/importar-b3', data={
            'arquivo': (io.BytesIO(payload), 'planilha-grande.xlsx')
        }, content_type='multipart/form-data')
        self.assertEqual(response.status_code, 413)
        self.assertIn('Arquivo grande demais', response.get_json()['erro'])

    def test_legacy_db_migration_supports_special_path_characters(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'diretorio ? hash # porcento % e espaco'
            root.mkdir()
            source = root / 'origem #1?.db'
            destination = root / 'destino %2F.db'
            con = __import__('sqlite3').connect(source)
            con.execute('CREATE TABLE sample(value TEXT)')
            con.execute('INSERT INTO sample VALUES(?)', ('persistido',))
            con.commit(); con.close()
            self.assertTrue(wallet.migrate_legacy_database(source, destination))
            verify = __import__('sqlite3').connect(destination)
            try:
                self.assertEqual(verify.execute('SELECT value FROM sample').fetchone()[0], 'persistido')
            finally:
                verify.close()

    def test_backup_rotation_tolerates_candidate_removed_during_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for index in range(3):
                folder = root / f'pre-exclusao-{index:02d}'
                folder.mkdir()
                (folder / 'backup.db').write_text(str(index))
                os.utime(folder, (index + 1, index + 1))
            candidate = root / 'pre-exclusao-00'
            original_stat = Path.stat
            def race_stat(path, *args, **kwargs):
                if path == candidate:
                    raise FileNotFoundError('simulated concurrent cleanup')
                return original_stat(path, *args, **kwargs)
            with patch.object(Path, 'stat', race_stat):
                removed = wallet.rotate_predelete_backups(root, keep=1)
            self.assertIsInstance(removed, list)

    def test_version_is_dynamic_in_footer_and_user_agent(self):
        version = (Path(wallet.__file__).resolve().parents[1] / 'VERSION').read_text().strip()
        self.assertEqual(wallet.APP_VERSION, version)
        self.assertIn(version, wallet.USER_AGENT)
        template = (Path(wallet.__file__).resolve().parents[1] / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('Lonely Wallet v{{ app_version }}', template)

    def test_pluggy_api_log_commits_pending_portfolio_writes(self):
        with wallet.app.app_context():
            con = wallet.db()
            key = 'test_pluggy_commit_before_api_log'
            con.execute('INSERT OR REPLACE INTO app_settings(key,value) VALUES(?,?)', (key, 'pending'))
            self.assertTrue(con.in_transaction)
            request_id = wallet._api_record_request('pluggy', 'GET:regression-test', 0)
            self.assertIsNotNone(request_id)
            self.assertFalse(con.in_transaction)
            row = con.execute('SELECT value FROM app_settings WHERE key=?', (key,)).fetchone()
            self.assertEqual(row['value'], 'pending')
            con.execute('DELETE FROM app_settings WHERE key=?', (key,))
            con.commit()

    def test_process_due_operations_does_not_write_when_nothing_is_due(self):
        with wallet.app.app_context():
            con = wallet.db()
            before = con.total_changes
            self.assertEqual(wallet.process_due_operations(), 0)
            self.assertEqual(con.total_changes, before)
            self.assertFalse(con.in_transaction)

    def test_process_due_operations_promotes_due_rows(self):
        with wallet.app.app_context():
            con = wallet.db()
            due_at = (datetime.datetime.now(wallet.TZ) - datetime.timedelta(minutes=5)).isoformat(timespec='minutes')
            con.execute(
                "INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                ('LOCK4','acao','compra',1,10,due_at[:10],0,'agendada',due_at,due_at,'{}')
            )
            con.commit()
            self.assertEqual(wallet.process_due_operations(), 1)
            row = con.execute("SELECT status,data FROM operacoes WHERE ticker='LOCK4'").fetchone()
            self.assertEqual(row['status'], 'executada')
            self.assertEqual(row['data'], due_at[:10])


    def _insert_active_pluggy_market_snapshot(self, item_id, ticker, quantity, principal, balance, snapshot_at):
        con = wallet.db()
        con.execute(
            """INSERT OR REPLACE INTO pluggy_items(
                item_id,label,connector_name,status,consent_expires_at,active,created_at,updated_at
            ) VALUES(?,?,?,?,?,1,?,?)""",
            (item_id, 'Conta de teste', 'Teste', 'UPDATED', '', snapshot_at, snapshot_at)
        )
        con.execute(
            """INSERT OR REPLACE INTO pluggy_position_snapshots(
                item_id,investment_id,ticker,asset_type,quantity,amount_original,balance,snapshot_at,
                baseline_at,baseline_quantity,baseline_amount_original,baseline_balance
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (item_id, 'investment-' + ticker, ticker, 'acao', quantity, principal, balance, snapshot_at,
             snapshot_at, quantity, principal, balance)
        )

    def test_portfolio_reconciles_same_day_manual_sale_when_snapshot_timestamp_is_later(self):
        with wallet.app.app_context(), patch.object(wallet, 'cotacao_cacheada', return_value={}):
            con = wallet.db()
            ticker = 'SNAPSALE4'
            item_id = 'regression-manual-sale-partial'
            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)=?", (ticker,))
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            now = wallet.datetime.now(wallet.TZ)
            day = now.date().isoformat()
            snapshot_time = now.replace(hour=8, minute=0, second=0, microsecond=0)
            sale_time = snapshot_time + datetime.timedelta(hours=2)
            before_snapshot = snapshot_time - datetime.timedelta(hours=1)
            self._insert_active_pluggy_market_snapshot(
                item_id, ticker, 144, 501.12, 403.20,
                snapshot_time.isoformat(timespec='seconds')
            )
            # Both trades are same-day manual entries; the later Pluggy timestamp must not erase the sale.
            con.execute(
                """INSERT INTO operacoes(
                    ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (ticker, 'acao', 'compra', 5, 3.00, day, 0, 'executada',
                 (before_snapshot + datetime.timedelta(minutes=1)).isoformat(timespec='seconds'),
                 before_snapshot.isoformat(timespec='seconds'), '{}')
            )
            con.execute(
                """INSERT INTO operacoes(
                    ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (ticker, 'acao', 'venda', 50, 2.80, day, 0, 'executada',
                 (sale_time + datetime.timedelta(minutes=1)).isoformat(timespec='seconds'),
                 sale_time.isoformat(timespec='seconds'), '{}')
            )
            con.commit()

            payload = wallet.carteira(use_cached_quotes=True).get_json()
            position = next(item for item in payload['itens'] if item['ticker'] == ticker)
            self.assertEqual(position['quantidade'], 94)
            self.assertAlmostEqual(position['valor_atual'], 263.20, places=2)
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            con.commit()

    def test_recent_pluggy_snapshot_does_not_override_market_quote(self):
        with wallet.app.app_context(), \
             patch.object(wallet, 'cotacao_cacheada', return_value={
                 'regularMarketPrice': 13.01,
                 'quoteIsStale': False,
                 'quoteLastUpdated': wallet.datetime.now(wallet.TZ).isoformat(timespec='seconds'),
                 'quoteProvider': 'brapi'
             }):
            con = wallet.db()
            ticker = 'STALEPRICE4'
            item_id = 'regression-stale-price-balance'
            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)=?", (ticker,))
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            now = wallet.datetime.now(wallet.TZ)
            snapshot_at = now.replace(hour=8, minute=0, second=0, microsecond=0)
            self._insert_active_pluggy_market_snapshot(
                item_id, ticker, 91, 1277.64, 1201.23,
                snapshot_at.isoformat(timespec='seconds')
            )
            con.commit()

            payload = wallet.carteira(use_cached_quotes=True).get_json()
            position = next(item for item in payload['itens'] if item['ticker'] == ticker)
            self.assertEqual(position['quantidade'], 91)
            self.assertEqual(position['preco_atual'], 13.01)
            self.assertAlmostEqual(position['valor_atual'], 91 * 13.01, places=2)
            self.assertAlmostEqual(
                position['valor_atual'],
                position['quantidade'] * position['preco_atual'],
                places=2
            )
            self.assertTrue(position['cotacao_disponivel'])
            self.assertEqual(position['valor_atual_origem'], 'brapi')

            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            con.commit()

    def test_pluggy_balance_is_not_used_as_variable_asset_price_when_quote_is_missing(self):
        with wallet.app.app_context(), patch.object(wallet, 'cotacao_cacheada', return_value={}):
            con = wallet.db()
            ticker = 'NOQUOTE4'
            item_id = 'regression-no-quote-pluggy-balance'
            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)=?", (ticker,))
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            now = wallet.datetime.now(wallet.TZ)
            snapshot_at = now.replace(hour=8, minute=0, second=0, microsecond=0)
            self._insert_active_pluggy_market_snapshot(
                item_id, ticker, 91, 1277.64, 1201.23,
                snapshot_at.isoformat(timespec='seconds')
            )
            con.commit()

            payload = wallet.carteira(use_cached_quotes=True).get_json()
            position = next(item for item in payload['itens'] if item['ticker'] == ticker)
            self.assertEqual(position['quantidade'], 91)
            self.assertIsNone(position['preco_atual'])
            self.assertAlmostEqual(position['investido'], 1277.64, places=2)
            self.assertAlmostEqual(position['valor_atual'], 1201.23, places=2)
            self.assertFalse(position['cotacao_disponivel'])
            self.assertFalse(position['cotacao_referencia_disponivel'])
            self.assertEqual(position['valor_atual_origem'], 'Saldo institucional da Pluggy (referência sem cotação)')

            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            con.commit()

    def test_legacy_pluggy_market_valuation_is_migrated_to_saved_market_quote(self):
        legacy = {
            'itens': [{
                'ticker': 'LEGACY4', 'tipo': 'acao', 'quantidade': 10,
                'preco_medio': 10.0, 'preco_atual': 12.01, 'investido': 100.0,
                'valor_atual': 120.10, 'proventos': 0.0, 'lucro': 20.10,
                'cotacao_disponivel': True, 'cotacao_referencia_disponivel': True,
                'valor_atual_origem': 'Pluggy · saldo institucional da corretora',
                'cotacao_origem': 'Pluggy · saldo institucional da corretora',
            }],
            'resumo': {'investido': 100.0, 'atual': 120.10, 'lucro': 20.10, 'ativos': 1},
            'alocacao': {'acao': 120.10},
        }
        quote_snapshot = {
            'payload': {
                'regularMarketPrice': 11.25,
                'quoteProvider': 'brapi',
                'quoteLastUpdated': '2026-12-16T12:00:00-03:00',
                'quoteFetchedAt': '2026-12-16T12:01:00-03:00',
                'quoteTimestampUnavailable': False,
            }
        }
        with wallet.app.app_context(), patch.object(
            wallet, '_wallet_snapshot_get', return_value=quote_snapshot
        ):
            migrated = wallet._migrate_legacy_pluggy_market_valuations(legacy)

        position = migrated['itens'][0]
        self.assertAlmostEqual(position['preco_atual'], 11.25, places=8)
        self.assertAlmostEqual(position['valor_atual'], 112.50, places=2)
        self.assertEqual(position['valor_atual_origem'], 'brapi')
        self.assertTrue(position['cotacao_desatualizada'])
        self.assertFalse(position['cotacao_disponivel'])
        self.assertEqual(migrated['resumo']['atual'], 112.50)
        self.assertEqual(migrated['alocacao']['acao'], 112.50)

    def test_old_pluggy_snapshot_does_not_override_fresh_market_quote(self):
        with wallet.app.app_context(), \
             patch.object(wallet, 'cotacao_cacheada', return_value={
                 'regularMarketPrice': 13.01,
                 'quoteIsStale': False,
                 'quoteLastUpdated': wallet.datetime.now(wallet.TZ).isoformat(timespec='seconds'),
                 'quoteProvider': 'brapi'
             }):
            con = wallet.db()
            ticker = 'OLDSNAPSHOT4'
            item_id = 'regression-old-pluggy-market-snapshot'
            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)=?", (ticker,))
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            now = wallet.datetime.now(wallet.TZ)
            old_snapshot = now - datetime.timedelta(hours=36)
            self._insert_active_pluggy_market_snapshot(
                item_id, ticker, 91, 1277.64, 1201.20,
                old_snapshot.isoformat(timespec='seconds')
            )
            con.commit()

            payload = wallet.carteira(use_cached_quotes=True).get_json()
            position = next(item for item in payload['itens'] if item['ticker'] == ticker)
            self.assertEqual(position['preco_atual'], 13.01)
            self.assertAlmostEqual(position['valor_atual'], 91 * 13.01, places=2)
            self.assertEqual(position['valor_atual_origem'], 'brapi')

            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            con.commit()

    def test_pluggy_snapshot_refresh_does_not_apply_the_same_launched_sale_twice(self):
        with wallet.app.app_context(), \
             patch.object(wallet, '_refine_pluggy_asset_type', return_value='acao'), \
             patch.object(wallet, 'cotacao_cacheada', return_value={}):
            con = wallet.db()
            ticker = 'SYNC4'
            item_id = 'regression-stale-sync-sale'
            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)=?", (ticker,))
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            now = wallet.datetime.now(wallet.TZ)
            day = now.date().isoformat()
            baseline = now.replace(hour=8, minute=0, second=0, microsecond=0)
            sale_time = baseline + datetime.timedelta(hours=2)
            self._insert_active_pluggy_market_snapshot(
                item_id, ticker, 144, 501.12, 403.20,
                baseline.isoformat(timespec='seconds')
            )
            con.execute(
                """INSERT INTO operacoes(
                    ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (ticker, 'acao', 'venda', 50, 2.80, day, 0, 'executada',
                 (sale_time + datetime.timedelta(minutes=1)).isoformat(timespec='seconds'),
                 sale_time.isoformat(timespec='seconds'), '{}')
            )
            con.commit()

            investment_stale = {
                'id': 'investment-' + ticker, 'type': 'EQUITY', 'subtype': 'STOCK',
                'code': ticker, 'quantity': 144, 'amountOriginal': 501.12,
                'balance': 403.20, 'status': 'ACTIVE'
            }
            stale_sync_at = baseline + datetime.timedelta(hours=4)
            wallet._pluggy_fixed_income_snapshot_rows(
                item_id, [investment_stale], day,
                stale_sync_at.isoformat(timespec='seconds')
            )
            snapshot = con.execute(
                'SELECT quantity,snapshot_at,baseline_at FROM pluggy_position_snapshots WHERE item_id=?',
                (item_id,)
            ).fetchone()
            self.assertEqual(snapshot['quantity'], 144)
            self.assertEqual(snapshot['snapshot_at'], stale_sync_at.isoformat(timespec='seconds'))
            self.assertEqual(snapshot['baseline_at'], baseline.isoformat(timespec='seconds'))

            stale_payload = wallet.carteira(use_cached_quotes=True).get_json()
            stale_position = next(item for item in stale_payload['itens'] if item['ticker'] == ticker)
            self.assertEqual(stale_position['quantidade'], 94)

            investment_updated = dict(investment_stale, quantity=94, balance=263.20)
            updated_sync_at = baseline + datetime.timedelta(hours=8)
            wallet._pluggy_fixed_income_snapshot_rows(
                item_id, [investment_updated], day,
                updated_sync_at.isoformat(timespec='seconds')
            )
            operation = con.execute(
                'SELECT detalhes FROM operacoes WHERE UPPER(ticker)=? AND lower(lado)=?',
                (ticker, 'venda')
            ).fetchone()
            details = wallet.json.loads(operation['detalhes'] or '{}')
            self.assertNotIn('pluggy_snapshot_reflected_quantity_delta', details)
            self.assertNotIn('pluggy_snapshot_reflected_at', details)

            updated_payload = wallet.carteira(use_cached_quotes=True).get_json()
            updated_position = next(item for item in updated_payload['itens'] if item['ticker'] == ticker)
            self.assertEqual(updated_position['quantidade'], 94)

            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)=?", (ticker,))
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            con.commit()

    def test_pluggy_snapshot_quantity_changes_only_apply_when_buy_or_sell_is_in_launches(self):
        with wallet.app.app_context(), patch.object(wallet, 'cotacao_cacheada', return_value={}):
            con = wallet.db()
            ticker = 'LAUNCHONLY4'
            item_id = 'regression-launch-only-quantity'
            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)=?", (ticker,))
            con.execute("DELETE FROM pluggy_investment_transactions WHERE ticker=?", (ticker,))
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            now = wallet.datetime.now(wallet.TZ)
            baseline = now - datetime.timedelta(days=3)
            baseline_at = baseline.isoformat(timespec='seconds')
            self._insert_active_pluggy_market_snapshot(
                item_id, ticker, 100, 1000, 950, baseline_at
            )
            con.execute(
                """INSERT INTO pluggy_investment_transactions(
                    transaction_id,item_id,investment_id,ticker,transaction_date,description,movement_type,
                    quantity,unit_value,amount,import_state,raw_json,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                ('pending-buy-60', item_id, 'investment-' + ticker, ticker,
                 (baseline + datetime.timedelta(days=1)).date().isoformat(), 'Compra sem lançamento',
                 'BUY', 60, 10, 600, 'imported_only', '{"type":"BUY"}', now.isoformat(timespec='seconds'))
            )
            con.execute(
                """UPDATE pluggy_position_snapshots
                   SET quantity=160,amount_original=1600,balance=1520,snapshot_at=?
                   WHERE item_id=? AND ticker=?""",
                (now.isoformat(timespec='seconds'), item_id, ticker)
            )
            con.commit()

            pending_payload = wallet.carteira(use_cached_quotes=True).get_json()
            pending_position = next(item for item in pending_payload['itens'] if item['ticker'] == ticker)
            self.assertEqual(pending_position['quantidade'], 100)

            buy_day = (baseline + datetime.timedelta(days=1)).date().isoformat()
            buy_time = (baseline + datetime.timedelta(days=1, hours=2)).isoformat(timespec='seconds')
            con.execute(
                """INSERT INTO operacoes(
                    ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (ticker, 'acao', 'compra', 60, 10, buy_day, 0, 'executada',
                 buy_time, buy_time,
                 wallet.json.dumps({'origem':'Pluggy','pluggy_transaction_id':'confirmed-buy-60','item_id':item_id}))
            )
            con.commit()

            bought_payload = wallet.carteira(use_cached_quotes=True).get_json()
            bought_position = next(item for item in bought_payload['itens'] if item['ticker'] == ticker)
            self.assertEqual(bought_position['quantidade'], 160)

            # The provider snapshot can move again, but it cannot apply a sale
            # unless the corresponding executed operation is visible in Lançamentos.
            later_sync = now + datetime.timedelta(hours=2)
            con.execute(
                """UPDATE pluggy_position_snapshots SET quantity=150,balance=1425,snapshot_at=?
                   WHERE item_id=? AND ticker=?""",
                (later_sync.isoformat(timespec='seconds'), item_id, ticker)
            )
            con.commit()
            snapshot_only_sale_payload = wallet.carteira(use_cached_quotes=True).get_json()
            snapshot_only_sale = next(item for item in snapshot_only_sale_payload['itens'] if item['ticker'] == ticker)
            self.assertEqual(snapshot_only_sale['quantidade'], 160)

            sale_day = later_sync.date().isoformat()
            sale_time = (later_sync + datetime.timedelta(minutes=1)).isoformat(timespec='seconds')
            con.execute(
                """INSERT INTO operacoes(
                    ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (ticker, 'acao', 'venda', 10, 9.50, sale_day, 0, 'executada',
                 sale_time, sale_time,
                 wallet.json.dumps({'origem':'Pluggy','pluggy_transaction_id':'confirmed-sell-10','item_id':item_id}))
            )
            con.commit()

            sold_payload = wallet.carteira(use_cached_quotes=True).get_json()
            sold_position = next(item for item in sold_payload['itens'] if item['ticker'] == ticker)
            self.assertEqual(sold_position['quantidade'], 150)

            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)=?", (ticker,))
            con.execute("DELETE FROM pluggy_investment_transactions WHERE ticker=?", (ticker,))
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            con.commit()

    def test_fully_sold_pluggy_position_disappears_from_portfolio(self):
        with wallet.app.app_context(), patch.object(wallet, 'cotacao_cacheada', return_value={}):
            con = wallet.db()
            ticker = 'SNAPFULL4'
            item_id = 'regression-manual-sale-full'
            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)=?", (ticker,))
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            now = wallet.datetime.now(wallet.TZ)
            day = now.date().isoformat()
            snapshot_time = now.replace(hour=8, minute=0, second=0, microsecond=0)
            sale_time = snapshot_time + datetime.timedelta(hours=2)
            self._insert_active_pluggy_market_snapshot(
                item_id, ticker, 144, 501.12, 403.20,
                snapshot_time.isoformat(timespec='seconds')
            )
            con.execute(
                """INSERT INTO operacoes(
                    ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (ticker, 'acao', 'venda', 144, 2.80, day, 0, 'executada',
                 (sale_time + datetime.timedelta(minutes=1)).isoformat(timespec='seconds'),
                 sale_time.isoformat(timespec='seconds'), '{}')
            )
            con.commit()

            payload = wallet.carteira(use_cached_quotes=True).get_json()
            self.assertFalse(any(item['ticker'] == ticker for item in payload['itens']))
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            con.commit()




    def test_pluggy_snapshot_on_same_day_as_balance_base_is_used_and_replays_later_manual_trade(self):
        with wallet.app.app_context(), patch.object(wallet, 'cotacao_cacheada', return_value={}):
            con = wallet.db()
            ticker = 'SAMEBASE4'
            item_id = 'regression-pluggy-same-global-base'
            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)=?", (ticker,))
            con.execute("DELETE FROM saldos_importados WHERE UPPER(ticker)=?", ('BASEMARKER4',))
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            now = wallet.datetime.now(wallet.TZ)
            day = now.date().isoformat()
            snapshot_time = now.replace(hour=8, minute=0, second=0, microsecond=0)
            sale_time = snapshot_time + datetime.timedelta(hours=2)
            # Another asset creates a global imported-balance base for this same day.
            con.execute(
                "INSERT INTO saldos_importados(ticker,tipo,quantidade,preco_medio,preco_base,data_base,nome,origem) VALUES(?,?,?,?,?,?,?,?)",
                ('BASEMARKER4','acao',1,10,10,day,'Base marker','Teste')
            )
            self._insert_active_pluggy_market_snapshot(
                item_id, ticker, 100, 1000, 950,
                snapshot_time.isoformat(timespec='seconds')
            )
            con.execute(
                "UPDATE pluggy_position_snapshots SET baseline_at=? WHERE item_id=?",
                ((snapshot_time - datetime.timedelta(days=7)).isoformat(timespec='seconds'), item_id)
            )
            con.execute(
                """INSERT INTO operacoes(
                    ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (ticker, 'acao', 'venda', 10, 9.50, day, 0, 'executada',
                 (sale_time + datetime.timedelta(minutes=1)).isoformat(timespec='seconds'),
                 sale_time.isoformat(timespec='seconds'), '{}')
            )
            con.commit()

            payload = wallet.carteira(use_cached_quotes=True).get_json()
            position = next(item for item in payload['itens'] if item['ticker'] == ticker)
            self.assertEqual(position['quantidade'], 90)
            self.assertAlmostEqual(position['valor_atual'], 855.00, places=2)

            con.execute("DELETE FROM operacoes WHERE UPPER(ticker)=?", (ticker,))
            con.execute("DELETE FROM saldos_importados WHERE UPPER(ticker)=?", ('BASEMARKER4',))
            con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
            con.execute("DELETE FROM pluggy_items WHERE item_id=?", (item_id,))
            con.commit()

if __name__ == '__main__':
    unittest.main()
