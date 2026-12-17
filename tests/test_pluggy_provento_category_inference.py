"""Regression tests for classifying Pluggy INTEREST transactions as JCP or dividends."""
from __future__ import annotations

import ast
import json
import math
import re
import sqlite3
import unicodedata
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


def _api_date(value):
    if value in (None, ""):
        return ""
    try:
        return date.fromisoformat(str(value).strip()[:10]).isoformat()
    except ValueError:
        return ""


def _load_helpers(connection):
    tree = ast.parse(MAIN)
    names = {
        "_normalize_provento_category",
        "_pluggy_amount_candidates",
        "_pluggy_match_tolerance",
        "_pluggy_record_date",
        "_is_pluggy_income_movement",
        "_pluggy_related_income_transactions",
        "_pluggy_infer_provento_category",
    }
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in names
    ]
    namespace = {
        "json": json, "math": math, "re": re, "unicodedata": unicodedata,
        "date": date, "_api_date": _api_date, "db": lambda: connection,
        "typesafe_asset_type": lambda ticker: (
            "fii" if str(ticker or "").upper().endswith("11") else "acao"
        ),
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<pluggy-category>", "exec"), namespace)
    return namespace


def _connection():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript("""
        CREATE TABLE proventos_api(
            event_key TEXT, ticker TEXT, tipo_evento TEXT, data_com TEXT,
            data_pagamento TEXT, valor_total REAL
        );
        CREATE TABLE pluggy_investment_transactions(
            transaction_id TEXT, item_id TEXT, investment_id TEXT, ticker TEXT,
            transaction_date TEXT, description TEXT, movement_type TEXT,
            quantity REAL, unit_value REAL, amount REAL, import_state TEXT,
            raw_json TEXT
        );
    """)
    return connection


def _insert_forecast(connection, category, total=20.0, record_date="2026-12-01"):
    connection.execute(
        "INSERT INTO proventos_api VALUES(?,?,?,?,?,?)",
        (f"{category}-{total}", "PETR4", category, record_date, "2026-12-10", total),
    )
    connection.commit()


def _insert_peer(connection, transaction_id, description, raw, amount=20.0):
    connection.execute(
        """INSERT INTO pluggy_investment_transactions(
            transaction_id,item_id,investment_id,ticker,transaction_date,
            description,movement_type,quantity,unit_value,amount,import_state,raw_json
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            transaction_id, "item-1", "investment-1", "PETR4", "2026-12-10",
            description, "INTEREST", 0, 0, amount, "imported_only",
            json.dumps(raw, ensure_ascii=False),
        ),
    )
    connection.commit()


def test_pluggy_description_identifies_jcp_even_with_generic_interest_type():
    connection = _connection()
    try:
        helpers = _load_helpers(connection)
        movement = {
            "type": "INTEREST", "movementType": "CREDIT",
            "description": "Pagamento de Juros sobre Capital Próprio",
        }
        assert helpers["_pluggy_infer_provento_category"](
            "PETR4", "2026-12-10", "INTEREST", movement["description"], movement, 20.0
        ) == "JCP"
    finally:
        connection.close()


def test_pluggy_description_identifies_dividend_and_ignores_credit_debit_direction():
    connection = _connection()
    try:
        helpers = _load_helpers(connection)
        for direction in ("CREDIT", "DEBIT"):
            movement = {
                "type": "INTEREST", "movementType": direction,
                "description": "Dividendos recebidos",
            }
            assert helpers["_pluggy_infer_provento_category"](
                "PETR4", "2026-12-10", "INTEREST", movement["description"], movement, 20.0
            ) == "DIVIDENDO"
        generic = {"type": "INTEREST", "movementType": "CREDIT", "description": "Investment income"}
        assert helpers["_pluggy_infer_provento_category"](
            "PETR4", "2026-12-10", "INTEREST", "Investment income", generic, 20.0
        ) is None
    finally:
        connection.close()


def test_nested_pluggy_category_metadata_is_used():
    connection = _connection()
    try:
        helpers = _load_helpers(connection)
        movement = {
            "type": "INTEREST", "movementType": "CREDIT",
            "metadata": {"incomeType": "INTEREST_ON_EQUITY"},
        }
        assert helpers["_pluggy_infer_provento_category"](
            "PETR4", "2026-12-10", "INTEREST", "", movement, 20.0
        ) == "JCP"
    finally:
        connection.close()


def test_unique_market_event_match_identifies_generic_interest_as_jcp():
    connection = _connection()
    try:
        _insert_forecast(connection, "JCP", total=20.0)
        helpers = _load_helpers(connection)
        movement = {"type": "INTEREST", "movementType": "CREDIT", "description": ""}
        assert helpers["_pluggy_infer_provento_category"](
            "PETR4", "2026-12-10", "INTEREST", "", movement, 20.0
        ) == "JCP"
    finally:
        connection.close()


def test_equal_jcp_and_dividend_matches_remain_ambiguous():
    connection = _connection()
    try:
        _insert_forecast(connection, "JCP", total=20.0)
        _insert_forecast(connection, "DIVIDENDO", total=20.0)
        helpers = _load_helpers(connection)
        movement = {"type": "INTEREST", "movementType": "CREDIT", "description": ""}
        assert helpers["_pluggy_infer_provento_category"](
            "PETR4", "2026-12-10", "INTEREST", "", movement, 20.0
        ) is None
    finally:
        connection.close()


def test_other_imported_pluggy_transactions_can_identify_the_category():
    connection = _connection()
    try:
        _insert_peer(connection, "peer-jcp", "JCP credit", {
            "type": "INTEREST", "movementType": "CREDIT",
            "description": "JCP credit", "amount": 20.0,
        })
        helpers = _load_helpers(connection)
        movement = {"type": "INTEREST", "movementType": "DEBIT", "description": ""}
        assert helpers["_pluggy_infer_provento_category"](
            "PETR4", "2026-12-10", "INTEREST", "", movement, 20.0,
            transaction_id="current-receipt"
        ) == "JCP"
    finally:
        connection.close()


def test_explicit_income_tax_reconciling_gross_and_net_is_a_jcp_signal():
    connection = _connection()
    try:
        helpers = _load_helpers(connection)
        movement = {
            "type": "INTEREST", "movementType": "CREDIT",
            "amount": 100.0, "netAmount": 85.0,
            "expenses": {"incomeTax": 15.0},
        }
        assert helpers["_pluggy_infer_provento_category"](
            "PETR4", "2026-12-10", "INTEREST", "", movement, 85.0
        ) == "JCP"
    finally:
        connection.close()


def test_generic_fii_interest_is_a_rendimento_not_a_stock_dividend():
    connection = _connection()
    try:
        helpers = _load_helpers(connection)
        movement = {"type": "INTEREST", "movementType": "CREDIT"}
        assert helpers["_pluggy_infer_provento_category"](
            "HGLG11", "2026-12-10", "INTEREST", "", movement, 20.0
        ) == "RENDIMENTO"
    finally:
        connection.close()


def test_explicit_income_description_is_accepted_for_other_but_not_for_tax_or_trade():
    connection = _connection()
    try:
        helpers = _load_helpers(connection)
        is_income = helpers["_is_pluggy_income_movement"]
        assert is_income("OTHER", "Pagamento de dividendos")
        assert is_income("OTHER", "Juros sobre capital próprio")
        assert not is_income("TAX", "Imposto sobre dividendos")
        assert not is_income("BUY", "Compra de ativo com dividendos")
        assert not is_income("INTEREST", "Amortização de principal")
    finally:
        connection.close()


def test_legacy_category_hint_is_used_but_standard_credit_debit_is_not():
    connection = _connection()
    try:
        helpers = _load_helpers(connection)
        normalize = helpers["_normalize_provento_category"]
        assert normalize("INTEREST", "PETR4", "", {"movementType": "JCP"}) == "JCP"
        assert normalize("INTEREST", "PETR4", "", {"movementType": "CREDIT"}) is None
    finally:
        connection.close()


def test_importer_now_derives_income_description_flag_from_raw_metadata():
    importer_start = MAIN.index("def _pluggy_import_investment_transaction(")
    importer_end = MAIN.index("\n\ndef ", importer_start + 1)
    importer = MAIN[importer_start:importer_end]
    assert "is_income_description = (" in importer
    assert "_normalize_provento_category(movement_type, ticker, description, movement)" in importer
