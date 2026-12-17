"""Regression tests for paid provento distribution details in the receipt table."""
from __future__ import annotations

import ast
import json
import math
import re
import sqlite3
import unicodedata
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


def _api_date(value):
    if value in (None, ""):
        return ""
    raw = str(value).strip()
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError:
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            return ""


def _load_helper(connection):
    tree = ast.parse(MAIN)
    names = {
        "_pluggy_received_provento_details",
        "_normalize_provento_category",
        "_pluggy_amount_candidates",
        "_pluggy_match_tolerance",
    }
    nodes = [
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names
    ]
    namespace = {
        "json": json,
        "math": math,
        "re": re,
        "unicodedata": unicodedata,
        "date": date,
        "_api_date": _api_date,
        "db": lambda: connection,
        "typesafe_asset_type": lambda ticker: (
            "fii" if str(ticker or "").upper().endswith("11") else "acao"
        ),
        "previous_b3_session": lambda value: value,
        "position_quantity_on_date_details": lambda ticker, reference_date: (0.0, ""),
    }
    exec(
        compile(ast.Module(body=nodes, type_ignores=[]), "<paid-provento-details>", "exec"),
        namespace,
    )
    return namespace["_pluggy_received_provento_details"]


class PaidProventoDistributionDetailsTests:
    def setup_method(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.execute(
            """CREATE TABLE proventos_api(
                event_key TEXT PRIMARY KEY,
                ticker TEXT,
                tipo_evento TEXT,
                data_com TEXT,
                data_pagamento TEXT,
                valor_por_ativo REAL,
                quantidade REAL,
                valor_total REAL,
                remarks TEXT,
                status TEXT
            )"""
        )
        self.connection.commit()
        self.details = _load_helper(self.connection)

    def teardown_method(self):
        self.connection.close()

    def add_forecast(
        self, event_key="forecast-1", category="JCP",
        record_date="2026-12-01", payment_date="2026-12-10",
        rate=0.20, quantity=43, total=8.60,
    ):
        self.connection.execute(
            """INSERT INTO proventos_api(
                event_key,ticker,tipo_evento,data_com,data_pagamento,
                valor_por_ativo,quantidade,valor_total,remarks,status
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                event_key, "PETR4", category, record_date, payment_date,
                rate, quantity, total, "", "Pago",
            ),
        )
        self.connection.commit()

    def test_paid_credit_uses_its_matching_forecast_even_when_jcp_was_credited_net(self):
        self.add_forecast()
        result = self.details(
            "PETR4", "2026-12-10", "JCP",
            {
                "type": "INTEREST",
                "description": "JCP",
                "grossAmount": 8.60,
                "amount": 8.60,
                "netAmount": 7.31,
                "recordDate": "2026-12-01",
            },
            7.31,
        )
        assert result["data_com"] == "2026-12-01"
        assert result["quantidade"] == 43.0
        assert result["valor_por_ativo"] == 0.20

    def test_provider_quantity_and_unit_value_are_used_only_when_the_product_reconciles(self):
        result = self.details(
            "PETR4", "2026-12-10", "DIVIDENDO",
            {
                "type": "DIVIDEND",
                "grossAmount": 8.60,
                "netAmount": 8.60,
                "recordDate": "2026-12-01",
            },
            8.60,
            transaction_quantity=43,
            transaction_unit_value=0.20,
        )
        assert result["data_com"] == "2026-12-01"
        assert result["quantidade"] == 43.0
        assert result["valor_por_ativo"] == 0.20

    def test_unreconciled_provider_quantity_and_unit_value_are_not_shown(self):
        result = self.details(
            "PETR4", "2026-12-10", "DIVIDENDO",
            {
                "type": "DIVIDEND",
                "grossAmount": 8.60,
                "netAmount": 8.60,
                "recordDate": "2026-12-01",
            },
            8.60,
            transaction_quantity=43,
            transaction_unit_value=0.19,
        )
        assert result["data_com"] == "2026-12-01"
        assert result["quantidade"] is None
        assert result["valor_por_ativo"] is None

    def test_forecast_with_a_conflicting_record_date_is_rejected(self):
        self.add_forecast()
        result = self.details(
            "PETR4", "2026-12-10", "JCP",
            {
                "type": "INTEREST",
                "description": "JCP",
                "grossAmount": 8.60,
                "netAmount": 7.31,
                "recordDate": "2026-12-02",
            },
            7.31,
        )
        assert result["data_com"] == "2026-12-02"
        assert result["quantidade"] is None
        assert result["valor_por_ativo"] is None

    def test_equally_good_forecasts_with_different_distribution_details_are_not_guessed(self):
        self.add_forecast(event_key="forecast-a", rate=0.20, quantity=43)
        self.add_forecast(event_key="forecast-b", rate=0.10, quantity=86)
        result = self.details(
            "PETR4", "2026-12-10", "JCP",
            {
                "type": "INTEREST",
                "description": "JCP",
                "grossAmount": 8.60,
                "netAmount": 7.31,
                "recordDate": "2026-12-01",
            },
            7.31,
        )
        assert result["data_com"] == "2026-12-01"
        assert result["quantidade"] is None
        assert result["valor_por_ativo"] is None


def test_dashboard_received_rows_use_distribution_details_and_keep_paid_amount_source():
    received_start = MAIN.index("def _received_proventos_records(")
    received_end = MAIN.index("\n\ndef _confirmed_received_proventos(", received_start)
    received = MAIN[received_start:received_end]
    assert "COALESCE(tx.quantity,0) AS transaction_quantity" in received
    assert "COALESCE(tx.unit_value,0) AS transaction_unit_value" in received
    assert "_pluggy_received_provento_details(" in received
    assert "'data_com': distribution.get('data_com')" in received
    assert "'quantidade': distribution.get('quantidade')" in received
    assert "'valor_por_ativo': distribution.get('valor_por_ativo')" in received
    assert "'valor_total': round(amount, 2)" in received
