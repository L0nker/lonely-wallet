"""Focused tests for manual -> Pluggy reconciliation on variable-income assets."""
from __future__ import annotations

import ast
import json
import sqlite3
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
HTML = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')


def _load_helper(connection):
    tree = ast.parse(SOURCE)
    node = next(
        n for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == '_pluggy_reconcile_variable_manual_operation'
    )
    namespace = {
        'db': lambda: connection,
        'json': json,
        'datetime': datetime,
        'date': date,
        'math': __import__('math'),
        'TZ': timezone.utc,
        'unicodedata': unicodedata,
        '_PLUGGY_VARIABLE_ASSET_TYPES': frozenset({'acao', 'fii', 'etf', 'bdr', 'stocks', 'internacional', 'reit', 'cripto'}),
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<pluggy-variable-reconcile>', 'exec'), namespace)
    return namespace[node.name]


class TestVariableManualPluggyReconciliationTests:
    def setup_method(self):
        self.con = sqlite3.connect(':memory:')
        self.con.row_factory = sqlite3.Row
        self.con.execute('''CREATE TABLE operacoes(
            id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT, tipo TEXT, lado TEXT,
            quantidade REAL, preco REAL, data TEXT, custos REAL, status TEXT,
            data_registro TEXT, data_execucao TEXT, detalhes TEXT
        )''')
        self.reconcile = _load_helper(self.con)

    def teardown_method(self):
        self.con.close()

    def add_manual(self, quantity, price=3.38, costs=0.0, ticker='KLBN4', asset_type='acao',
                   side='compra', day='2026-11-29', status='executada', details='{}'):
        cur = self.con.execute(
            '''INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,
               data_registro,data_execucao,detalhes) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
            (ticker, asset_type, side, quantity, price, day, costs, status, day,
             day + 'T10:00:00-03:00', details),
        )
        self.con.commit()
        return cur.lastrowid

    def reconcile_one(self, external_id, quantity, price=3.40, costs=0.62,
                      asset_type='acao', ticker='KLBN4', side='compra', day='2026-11-29'):
        movement = {'id': external_id, 'type': 'BUY' if side == 'compra' else 'SELL',
                    'quantity': quantity, 'value': price, 'amount': quantity * price,
                    'tradeDate': day, 'description': 'Buy'}
        return self.reconcile('item-1', external_id, ticker, asset_type, side, day,
                              quantity, price, costs, quantity * price, movement,
                              'Buy', '2026-12-04T10:00:00-03:00')

    def test_equal_quantity_converts_manual_row_to_confirmed_pluggy_record_and_corrects_price(self):
        manual_id = self.add_manual(31, price=3.38, costs=0.31)
        matched = self.reconcile_one('pluggy-equal', 31, price=3.40, costs=0.62)
        assert matched == manual_id
        rows = self.con.execute('SELECT * FROM operacoes ORDER BY id').fetchall()
        assert len(rows) == 1
        row = rows[0]
        details = json.loads(row['detalhes'])
        assert row['quantidade'] == 31
        assert row['preco'] == 3.40
        assert row['custos'] == 0.62
        assert details['origem'] == 'Pluggy'
        assert details['pluggy_transaction_id'] == 'pluggy-equal'
        assert details['confirmacao_lancamento_manual'] is True

    def test_pluggy_greater_quantity_imports_only_missing_units(self):
        manual_id = self.add_manual(30, price=3.38, costs=0.30)
        matched = self.reconcile_one('pluggy-more', 31, price=3.40, costs=0.62)
        assert matched == manual_id
        rows = self.con.execute('SELECT * FROM operacoes ORDER BY id').fetchall()
        assert len(rows) == 2
        assert sum(float(row['quantidade']) for row in rows) == 31
        assert all(row['preco'] == 3.40 for row in rows)
        assert sorted(round(float(row['quantidade']), 6) for row in rows) == [1.0, 30.0]
        assert all(json.loads(row['detalhes'])['origem'] == 'Pluggy' for row in rows)
        plugin_parts = sorted((float(row['quantidade']), json.loads(row['detalhes'])) for row in rows)
        missing_part = next(details for quantity, details in plugin_parts if quantity == 1.0)
        matched_part = next(details for quantity, details in plugin_parts if quantity == 30.0)
        assert missing_part['valor_bruto'] == 3.4
        assert matched_part['valor_bruto'] == 102.0

    def test_pluggy_smaller_quantity_preserves_unmatched_manual_remainder(self):
        manual_id = self.add_manual(31, price=3.38, costs=0.62)
        matched = self.reconcile_one('pluggy-partial', 30, price=3.40, costs=0.60)
        assert matched == manual_id
        rows = self.con.execute('SELECT * FROM operacoes ORDER BY id').fetchall()
        assert len(rows) == 2
        plugin = next(row for row in rows if json.loads(row['detalhes']).get('origem') == 'Pluggy')
        manual = next(row for row in rows if json.loads(row['detalhes']).get('origem') != 'Pluggy')
        assert plugin['quantidade'] == 30
        assert plugin['preco'] == 3.40
        assert manual['quantidade'] == 1
        assert manual['preco'] == 3.38

    def test_split_same_day_pluggy_movements_reconcile_one_manual_aggregate(self):
        self.add_manual(31)
        first = self.reconcile_one('pluggy-split-30', 30, price=3.40, costs=0.60)
        second = self.reconcile_one('pluggy-split-1', 1, price=3.40, costs=0.02)
        assert first is not None and second is not None and first != second
        rows = self.con.execute('SELECT * FROM operacoes ORDER BY id').fetchall()
        assert len(rows) == 2
        assert sum(float(row['quantidade']) for row in rows) == 31
        assert all(json.loads(row['detalhes'])['origem'] == 'Pluggy' for row in rows)

    def test_manual_operation_one_day_later_is_reconciled_only_with_same_quantity_and_close_price(self):
        manual_id = self.add_manual(
            2, price=13.06, ticker='TAEE4', day='2026-12-23'
        )
        matched = self.reconcile(
            'pluggy-taee4-duplicate', 'pluggy-taee4-duplicate', 'TAEE4', 'acao',
            'compra', '2026-12-22', 2, 13.10, 0.02, 26.22,
            {'id': 'pluggy-taee4-duplicate', 'type': 'BUY',
             'tradeDate': '2026-12-22T00:00:00Z', 'quantity': 2,
             'value': 13.10, 'amount': 26.22},
            'Buy', '2026-12-24T10:00:00-03:00', 'investment-1'
        )
        assert matched == manual_id
        rows = self.con.execute('SELECT * FROM operacoes ORDER BY id').fetchall()
        assert len(rows) == 1
        assert rows[0]['data'] == '2026-12-22'
        assert rows[0]['quantidade'] == 2
        assert rows[0]['preco'] == 13.10
        metadata = json.loads(rows[0]['detalhes'])
        assert metadata['origem'] == 'Pluggy'
        assert metadata['pluggy_transaction_id'] == 'pluggy-taee4-duplicate'

    def test_neighboring_day_does_not_match_when_unit_price_is_different(self):
        self.add_manual(2, price=14.00, ticker='TAEE4', day='2026-12-23')
        matched = self.reconcile(
            'pluggy-taee4-wrong-price', 'pluggy-taee4-wrong-price', 'TAEE4', 'acao',
            'compra', '2026-12-22', 2, 13.10, 0.02, 26.22,
            {'id': 'pluggy-taee4-wrong-price', 'type': 'BUY',
             'tradeDate': '2026-12-22T00:00:00Z', 'quantity': 2,
             'value': 13.10, 'amount': 26.22},
            'Buy', '2026-12-24T10:00:00-03:00', 'investment-1'
        )
        assert matched is None
        assert self.con.execute('SELECT COUNT(*) FROM operacoes').fetchone()[0] == 1

    def test_neighboring_day_does_not_match_partial_quantity(self):
        self.add_manual(10, price=13.10, ticker='TAEE4', day='2026-12-23')
        matched = self.reconcile(
            'pluggy-taee4-partial', 'pluggy-taee4-partial', 'TAEE4', 'acao',
            'compra', '2026-12-22', 2, 13.10, 0.02, 26.22,
            {'id': 'pluggy-taee4-partial', 'type': 'BUY',
             'tradeDate': '2026-12-22T00:00:00Z', 'quantity': 2,
             'value': 13.10, 'amount': 26.22},
            'Buy', '2026-12-24T10:00:00-03:00', 'investment-1'
        )
        assert matched is None

    def test_neighboring_day_is_not_guessed_when_both_adjacent_dates_match(self):
        self.add_manual(2, price=13.10, ticker='TAEE4', day='2026-12-21')
        self.add_manual(2, price=13.10, ticker='TAEE4', day='2026-12-23')
        matched = self.reconcile(
            'pluggy-taee4-ambiguous', 'pluggy-taee4-ambiguous', 'TAEE4', 'acao',
            'compra', '2026-12-22', 2, 13.10, 0.02, 26.22,
            {'id': 'pluggy-taee4-ambiguous', 'type': 'BUY',
             'tradeDate': '2026-12-22T00:00:00Z', 'quantity': 2,
             'value': 13.10, 'amount': 26.22},
            'Buy', '2026-12-24T10:00:00-03:00', 'investment-1'
        )
        assert matched is None
        assert self.con.execute('SELECT COUNT(*) FROM operacoes').fetchone()[0] == 2


    def test_rule_is_not_applied_to_fixed_income_other_dates_other_sides_or_scheduled_rows(self):
        fixed_id = self.add_manual(10, asset_type='renda_fixa')
        date_id = self.add_manual(10, ticker='VALE3', day='2026-11-27')
        side_id = self.add_manual(10, ticker='PETR4', side='venda')
        scheduled_id = self.add_manual(10, ticker='ABEV3', status='agendada')
        self.assert_no_match(fixed_id, 'renda_fixa')
        self.assert_no_match(date_id, 'acao', ticker='VALE3')
        self.assert_no_match(side_id, 'acao', ticker='PETR4')
        self.assert_no_match(scheduled_id, 'acao', ticker='ABEV3')
        assert self.con.execute('SELECT COUNT(*) FROM operacoes').fetchone()[0] == 4

    def assert_no_match(self, _row_id, asset_type, ticker='KLBN4'):
        result = self.reconcile_one('pluggy-nomatch-' + ticker + asset_type, 10,
                                    asset_type=asset_type, ticker=ticker)
        assert result is None


def test_reimported_pluggy_operation_replaces_duplicate_manual_row_when_dates_differ_by_one_day():
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.executescript("""
        CREATE TABLE operacoes(
            id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT, tipo TEXT, lado TEXT,
            quantidade REAL, preco REAL, data TEXT, custos REAL, status TEXT,
            data_registro TEXT, data_execucao TEXT, detalhes TEXT
        );
        CREATE TABLE pluggy_investment_transactions(
            transaction_id TEXT PRIMARY KEY, item_id TEXT, investment_id TEXT, ticker TEXT,
            transaction_date TEXT, description TEXT, movement_type TEXT, quantity REAL,
            unit_value REAL, amount REAL, import_state TEXT, imported_operation_id INTEGER,
            import_reason TEXT, raw_json TEXT, updated_at TEXT
        );
    """)
    manual_details = json.dumps({"origem": "manual"})
    connection.execute(
        """INSERT INTO operacoes
           (id,ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes)
           VALUES(1,'TAEE4','acao','compra',2,13.06,'2026-12-23',0,'executada',
                  '2026-12-23','2026-12-23T10:00:00-03:00',?)""",
        (manual_details,),
    )
    old_details = json.dumps({
        "origem": "Pluggy",
        "pluggy_transaction_id": "taee4-buy-1",
        "pluggy_trade_date": "2026-12-22",
        "pluggy_trade_timestamp": "2026-12-22T00:00:00Z",
        "item_id": "item-1",
        "investment_id": "investment-1",
    })
    connection.execute(
        """INSERT INTO operacoes
           (id,ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes)
           VALUES(2,'TAEE4','acao','compra',2,13.10, '2026-12-22',0.02,'executada',
                  '2026-12-22','2026-12-22T10:00:00-03:00',?)""",
        (old_details,),
    )
    old_movement = json.dumps({
        "id": "taee4-buy-1", "type": "BUY", "tradeDate": "2026-12-22T00:00:00Z",
        "quantity": 2, "value": 13.10, "amount": 26.22,
    })
    connection.execute(
        """INSERT INTO pluggy_investment_transactions
           (transaction_id,item_id,investment_id,ticker,transaction_date,description,movement_type,
            quantity,unit_value,amount,import_state,imported_operation_id,import_reason,raw_json,updated_at)
           VALUES('taee4-buy-1','item-1','investment-1','TAEE4','2026-12-22','Compra',
                  'BUY',2,13.10,26.22,'imported_operation',2,'',?,'2026-12-24T10:00:00-03:00')""",
        (old_movement,),
    )
    connection.commit()

    tree = ast.parse(SOURCE)
    needed = {
        "_pluggy_date",
        "_pluggy_reconcile_variable_manual_operation",
        "_pluggy_trade_positive_value",
        "_pluggy_trade_values",
        "_pluggy_trade_import_reason",
        "_pluggy_import_investment_transaction",
    }
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in needed
    ]
    namespace = {
        "json": json,
        "math": __import__("math"),
        "db": lambda: connection,
        "date": date,
        "datetime": datetime,
        "TZ": timezone.utc,
        "unicodedata": unicodedata,
        "_refine_pluggy_asset_type": lambda _investment: "acao",
        "_pluggy_ticker": lambda investment: str(investment.get("code") or "").upper(),
        "_pluggy_expenses_total": lambda movement: float(movement.get("expenses") or 0),
        "_PLUGGY_VARIABLE_ASSET_TYPES": frozenset({
            "acao", "fii", "etf", "bdr", "stocks", "internacional", "reit", "cripto", "fundo"
        }),
        "_is_pluggy_income_movement": lambda *_args: False,
        "_normalize_provento_category": lambda *_args: "",
        "_pluggy_amount_candidates": lambda *_args, **_kwargs: [],
        "_pluggy_income_receipt_amount": lambda *_args, **_kwargs: 0.0,
        "_mark_matching_api_forecast_paid": lambda *_args, **_kwargs: None,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<pluggy-reimport-reconcile>", "exec"), namespace)

    result = namespace["_pluggy_import_investment_transaction"](
        "item-1",
        {"id": "investment-1", "code": "TAEE4", "type": "EQUITY", "subtype": "STOCK"},
        {
            "id": "taee4-buy-1", "type": "BUY",
            "tradeDate": "2026-12-23T00:00:00Z",
            "quantity": 2, "value": 13.10, "amount": 26.22, "expenses": 0.02,
        },
        "2026-12-24T10:00:00-03:00",
    )

    assert result == "matched_existing"
    rows = connection.execute("SELECT * FROM operacoes ORDER BY id").fetchall()
    assert len(rows) == 1
    assert tuple(rows[0][key] for key in ("ticker", "quantidade", "preco", "data")) == (
        "TAEE4", 2, 13.10, "2026-12-23"
    )
    details = json.loads(rows[0]["detalhes"])
    assert details["origem"] == "Pluggy"
    assert details["pluggy_transaction_id"] == "taee4-buy-1"
    transaction = connection.execute(
        "SELECT transaction_date,import_state,imported_operation_id "
        "FROM pluggy_investment_transactions WHERE transaction_id='taee4-buy-1'"
    ).fetchone()
    assert tuple(transaction) == ("2026-12-23", "matched_existing", rows[0]["id"])
    connection.close()


def test_pluggy_trade_date_preserves_provider_calendar_day_before_timezone_conversion():
    tree = ast.parse(SOURCE)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_pluggy_date')
    namespace = {'date': date, 'datetime': datetime, 'timezone': timezone,
                 'TZ': timezone.utc}
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<pluggy-trade-date>', 'exec'), namespace)
    parse_trade_date = namespace['_pluggy_date']
    assert parse_trade_date('2026-12-23T00:00:00Z') == '2026-12-23'
    assert parse_trade_date('2026-12-23T00:00:00-03:00') == '2026-12-23'
    assert parse_trade_date('2026-12-23') == '2026-12-23'


def test_profit_positions_uses_exact_meus_ativos_fields_and_two_color_loss_bucket():
    assert 'function profitPositionReturnPct(item){' in HTML
    helper = HTML[HTML.index('function profitPositionReturnPct(item){'):HTML.index('function isVariableQuotedPosition(item){')]
    assert 'item.lucro_pct' in helper
    assert 'function profitPositionVariationPct(item){' in helper
    assert 'item.variacao_pct' in helper
    assert "return rows.filter(item=>{\n  const value=profitPositionReturnPct(item);" in HTML
    assert "return value<=0.000001;" in HTML
    assert "profitPositionTone(value){return value>0.000001?'positive':value< -0.000001?'negative':'neutral';}" in HTML
    assert 'class="value-pill ${variationTone}' in HTML
    assert 'class="value-pill ${profitabilityTone}' in HTML
    assert '.value-pill.neutral{' in HTML
    assert 'const lossPct=countableRows.length?(losers/countableRows.length)*100:0;' in HTML
    assert '<span class="insight-bar-fill" style="background:${positionsBarBackground}"></span>' in HTML
    assert 'linear-gradient(90deg,#20bd82 0%,#20bd82 ${positivePct}%,#f17898 ${positivePct}%,#f17898 100%)' in HTML
    assert '<span class="negative" style="width:${lossPct}%"></span>' not in HTML
    assert '<span class="neutral" style="width:${neutralPct}%"></span>' not in HTML
    assert "openProfitPositionsModal('neutro')" not in HTML


def test_pluggy_variable_manual_reconciliation_is_called_only_after_real_buy_or_sell_confirmation():
    importer_start = SOURCE.index('def _pluggy_import_investment_transaction(')
    importer_end = SOURCE.index('\n\ndef ', importer_start + 1)
    importer = SOURCE[importer_start:importer_end]
    assert "if movement_type in ('BUY', 'SELL') and not import_reason:" in importer
    assert "_pluggy_trade_import_reason(" in importer
    assert "_pluggy_trade_values(movement)" in importer
    assert '_pluggy_reconcile_variable_manual_operation(' in importer
    helper = SOURCE[SOURCE.index('def _pluggy_reconcile_variable_manual_operation('):SOURCE.index('def _pluggy_import_investment_transaction(')]
    assert "'renda_fixa'" not in helper.split('_PLUGGY_VARIABLE_ASSET_TYPES', 1)[-1].split('def _pluggy_reconcile_variable_manual_operation', 1)[0]
    assert "date(data) BETWEEN date(?,'-1 day') AND date(?,'+1 day')" in helper
    assert "status='executada'" in helper
    assert "details.get('pluggy_transaction_id')" in helper
    assert "details['origem']" not in helper
