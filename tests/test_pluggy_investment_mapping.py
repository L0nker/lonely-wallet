"""Regression tests for Pluggy's documented investment payload fields."""
import ast
import json
import re
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


def _load_pluggy_helpers(connection):
    tree = ast.parse(MAIN)
    names = {
        "_pluggy_asset_type",
        "_pluggy_ticker",
        "_pluggy_fixed_income_snapshot_rows",
    }
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    namespace = {
        "re": re,
        "json": json,
        "math": __import__("math"),
        "db": lambda: connection,
        "_pluggy_date": lambda value: str(value)[:10] if value else None,
        "_pluggy_mark_snapshot_reflected_operations": lambda *_args: None,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app/main.py", "exec"), namespace)
    namespace["_refine_pluggy_asset_type"] = namespace["_pluggy_asset_type"]
    return namespace


def _connection():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE pluggy_position_snapshots (
            item_id TEXT NOT NULL, investment_id TEXT NOT NULL, ticker TEXT NOT NULL,
            asset_type TEXT NOT NULL, quantity REAL NOT NULL, amount_original REAL NOT NULL,
            balance REAL NOT NULL, snapshot_at TEXT NOT NULL, baseline_at TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE operacoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT NOT NULL, tipo TEXT NOT NULL,
            lado TEXT NOT NULL, quantidade REAL NOT NULL, preco REAL NOT NULL, data TEXT NOT NULL,
            custos REAL NOT NULL, status TEXT NOT NULL, data_registro TEXT NOT NULL,
            data_execucao TEXT NOT NULL, detalhes TEXT NOT NULL
        );
    """)
    return con


class PluggyInvestmentMappingTests(unittest.TestCase):
    def test_official_mutual_fund_subtype_is_not_misclassified_as_fixed_income(self):
        helpers = _load_pluggy_helpers(_connection())
        fund = {
            "id": "fund-123",
            "type": "MUTUAL_FUND",
            "subtype": "FIXED_INCOME_FUND",
            "code": "11.222.333/0001-44",
            "name": "Fundo de Renda Fixa",
        }
        self.assertEqual(helpers["_pluggy_asset_type"](fund), "fundo")
        self.assertEqual(helpers["_pluggy_ticker"](fund), "FND11222333000144")

    def test_official_fixed_income_rate_type_is_not_imported_into_the_portfolio(self):
        con = _connection()
        helpers = _load_pluggy_helpers(con)
        investment = {
            "id": "cdb-123", "type": "FIXED_INCOME", "subtype": "CDB",
            "name": "CDB Nubank 100% CDI", "issuer": "Nubank",
            "quantity": 1, "amountOriginal": 1000, "balance": 1050,
            "rate": 100, "rateType": "CDI",
            "purchaseDate": "2025-01-20T00:00:00.000Z",
            "dueDate": "2027-01-20T00:00:00.000Z", "status": "ACTIVE",
        }
        counts = helpers["_pluggy_fixed_income_snapshot_rows"](
            "item-123", [investment], "2026-12-16", "2026-12-16T12:00:00-03:00"
        )
        self.assertEqual(counts, (0, 0, 0))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0], 0)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM pluggy_position_snapshots").fetchone()[0], 0)

    def test_fixed_income_prefixed_rate_is_not_imported(self):
        con = _connection()
        helpers = _load_pluggy_helpers(con)
        investment = {
            "id": "cdb-prefixado", "type": "FIXED_INCOME", "subtype": "CDB",
            "name": "CDB Prefixado", "quantity": 1, "amountOriginal": 1000,
            "balance": 1100, "fixedAnnualRate": 12.5,
            "ratePeriodicity": "ANNUAL", "issueDate": "2025-02-01T00:00:00.000Z",
            "status": "ACTIVE",
        }
        counts = helpers["_pluggy_fixed_income_snapshot_rows"](
            "item-456", [investment], "2026-12-16", "2026-12-16T12:00:00-03:00"
        )
        self.assertEqual(counts, (0, 0, 0))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0], 0)

    def test_cnpj_mutual_fund_creates_a_position_snapshot(self):
        con = _connection()
        helpers = _load_pluggy_helpers(con)
        fund = {
            "id": "fund-123",
            "type": "MUTUAL_FUND",
            "subtype": "FIXED_INCOME_FUND",
            "code": "11.222.333/0001-44",
            "name": "Fundo de Renda Fixa",
            "quantity": 2.5,
            "amountOriginal": 1000,
            "balance": 1150,
            "value": 460,
            "status": "ACTIVE",
        }
        counts = helpers["_pluggy_fixed_income_snapshot_rows"](
            "item-789", [fund], "2026-12-16", "2026-12-16T12:00:00-03:00"
        )
        self.assertEqual(counts, (0, 1, 0))
        row = con.execute(
            "SELECT ticker,asset_type,quantity,amount_original,balance FROM pluggy_position_snapshots"
        ).fetchone()
        self.assertEqual(row["ticker"], "FND11222333000144")
        self.assertEqual(row["asset_type"], "fundo")
        self.assertEqual(row["quantity"], 2.5)
        self.assertEqual(row["balance"], 1150)
        self.assertEqual(row["amount_original"], 1000)


if __name__ == "__main__":
    unittest.main()



def test_hybrid_fixed_income_is_not_imported_even_with_complete_contract_data():
    con = _connection()
    helpers = _load_pluggy_helpers(con)
    investment = {
        "id": "cdb-hybrid", "type": "FIXED_INCOME", "subtype": "CDB",
        "name": "CDB 100% CDI + 5%", "quantity": 1, "amountOriginal": 1000,
        "balance": 1150, "rate": 100, "rateType": "CDI", "fixedAnnualRate": 5,
        "ratePeriodicity": "ANNUAL", "issueDate": "2025-02-01T00:00:00.000Z",
        "status": "ACTIVE",
    }
    counts = helpers["_pluggy_fixed_income_snapshot_rows"](
        "item-hybrid", [investment], "2026-12-16", "2026-12-16T12:00:00-03:00"
    )
    assert counts == (0, 0, 0)
    assert con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM pluggy_position_snapshots").fetchone()[0] == 0


def test_semiannual_rate_periodicity_is_supported():
    tree = ast.parse(MAIN)
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name in ("_fixed_income_rate_periodicity", "_fixed_income_periodic_daily_factor")
    ]
    from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP, localcontext
    namespace = {
        "unicodedata": __import__("unicodedata"),
        "re": re,
        "Decimal": Decimal,
        "ROUND_DOWN": ROUND_DOWN,
        "ROUND_HALF_UP": ROUND_HALF_UP,
        "localcontext": localcontext,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app/main.py", "exec"), namespace)
    periodicity = namespace["_fixed_income_rate_periodicity"]("5% ao semestre")
    assert periodicity == "semiannual"
    assert namespace["_fixed_income_periodic_daily_factor"](5, periodicity) > 0

# Regression coverage for official Pluggy field mappings and rate composition.



def test_pluggy_rate_periodicity_accepts_official_english_enums():
    tree = ast.parse(MAIN)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef)
        and item.name == "_fixed_income_rate_periodicity"
    )
    namespace = {"unicodedata": __import__("unicodedata"), "re": re}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    helper = namespace["_fixed_income_rate_periodicity"]
    assert helper("5% SEMESTERLY") == "semiannual"
    assert helper("12% YEARLY") == "annual"


def test_pluggy_equity_derivatives_are_kept_as_portfolio_snapshots():
    con = _connection()
    helpers = _load_pluggy_helpers(con)
    investment = {
        "id": "option-123",
        "type": "EQUITY",
        "subtype": "OPTION",
        "code": "PETRJ20",
        "name": "Opção PETRJ20",
        "quantity": 10,
        "amountOriginal": 500,
        "balance": 450,
        "value": 45,
        "status": "ACTIVE",
    }
    counts = helpers["_pluggy_fixed_income_snapshot_rows"](
        "item-option", [investment], "2026-12-16", "2026-12-16T12:00:00-03:00"
    )
    assert counts == (0, 1, 0)
    row = con.execute(
        "SELECT ticker,asset_type,quantity,amount_original,balance FROM pluggy_position_snapshots"
    ).fetchone()
    assert row["ticker"] == "PETRJ20"
    assert row["asset_type"] == "outros"
    assert row["quantity"] == 10
    assert row["balance"] == 450


def test_mutual_funds_use_variable_income_manual_reconciliation_rules():
    assert "'fundo'" in MAIN.split("_PLUGGY_VARIABLE_ASSET_TYPES =", 1)[1].split("\n", 1)[0]


def test_successful_pluggy_sync_rebuilds_local_dashboard_snapshot():
    sync_start = MAIN.index("def _pluggy_sync_impl():")
    sync_end = MAIN.index("# Local-only polling:", sync_start)
    sync = MAIN[sync_start:sync_end]
    assert "summary['dashboard_snapshot'] = _run_background_cache_refresh_task(('dashboard', None))" in sync
    dashboard_start = MAIN.index("def _run_background_cache_refresh_task(task):")
    dashboard = MAIN[dashboard_start:MAIN.index("\n\ndef _background_cache_refresh_cycle", dashboard_start)]
    assert "/api/dashboard?full=1&refresh_quotes=0&cache_only=1" in dashboard
    assert "summary['warnings'].append(" in sync


def test_clearing_removed_pluggy_connection_resets_deduplication_for_reimport():
    clear_start = MAIN.index("def pluggy_clear_item_data(item_id):")
    clear_end = MAIN.index("@app.route('/api/pluggy/items/<item_id>', methods=['DELETE'])", clear_start)
    clear = MAIN[clear_start:clear_end]
    for required in (
        "'pluggy_investment_transactions'",
        "'pluggy_position_snapshots'",
        "DELETE FROM pluggy_imported_events",
        "DELETE FROM pluggy_sync_runs",
        "'pluggy:investments:'",
        "'UPDATE pluggy_items SET last_synced_at=?",
    ):
        assert required in clear

    add_start = MAIN.index("@app.route('/api/pluggy/items', methods=['POST'])")
    add_end = MAIN.index("@app.route('/api/pluggy/items/<item_id>/clear'", add_start)
    add = MAIN[add_start:add_end]
    assert "active=0" in add
    assert "removed_at=''" in add
    assert "sync_started=False" in add
    assert "_pluggy_request(" not in add
    assert "_start_pluggy_item_sync_after_add(" not in add
    assert "if was_disconnected:" in add
    assert "DELETE FROM pluggy_sync_runs WHERE item_id=?" in add



def test_market_position_without_original_amount_does_not_create_snapshot():
    con = _connection()
    helpers = _load_pluggy_helpers(con)
    investment = {
        "id": "equity-without-cost",
        "type": "EQUITY",
        "subtype": "STOCK",
        "code": "PETR4",
        "name": "Petrobras",
        "quantity": 100,
        "balance": 2500,
        "status": "ACTIVE",
    }
    counts = helpers["_pluggy_fixed_income_snapshot_rows"](
        "item-no-cost", [investment], "2026-12-19", "2026-12-19T12:00:00-03:00"
    )
    assert counts == (0, 0, 0)
    assert con.execute("SELECT COUNT(*) FROM pluggy_position_snapshots").fetchone()[0] == 0


def test_costless_refresh_preserves_existing_costed_baseline():
    con = _connection()
    con.execute(
        "INSERT INTO pluggy_position_snapshots(item_id,investment_id,ticker,asset_type,quantity,amount_original,balance,snapshot_at,baseline_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        ("item-1", "investment-1", "PETR4", "acao", 8, 101.44, 110.0,
         "2026-12-04T12:00:00-03:00", "2026-12-04T12:00:00-03:00")
    )
    helpers = _load_pluggy_helpers(con)
    investment = {
        "id": "investment-1", "type": "EQUITY", "subtype": "STOCK",
        "code": "PETR4", "quantity": 9, "balance": 120.0, "status": "ACTIVE",
    }
    helpers["_pluggy_fixed_income_snapshot_rows"](
        "item-1", [investment], "2026-12-19", "2026-12-19T12:00:00-03:00"
    )
    row = con.execute(
        "SELECT quantity,amount_original,baseline_at FROM pluggy_position_snapshots "
        "WHERE item_id='item-1' AND investment_id='investment-1'"
    ).fetchone()
    assert row["quantity"] == 8
    assert row["amount_original"] == 101.44
    assert row["baseline_at"] == "2026-12-04T12:00:00-03:00"
