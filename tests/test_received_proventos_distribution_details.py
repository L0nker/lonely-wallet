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


def _load_helper(connection, position_details=None, previous_session=None):
    tree = ast.parse(MAIN)
    names = {
        "_pluggy_received_provento_details",
        "_normalize_provento_category",
        "_pluggy_amount_candidates",
        "_pluggy_match_tolerance",
        "_is_pluggy_income_movement",
        "_pluggy_related_income_transactions",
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
        "previous_b3_session": previous_session or (lambda value: value),
        "position_quantity_on_date_details": position_details or (lambda ticker, reference_date: (0.0, "")),
    }
    exec(
        compile(ast.Module(body=nodes, type_ignores=[]), "<paid-provento-details>", "exec"),
        namespace,
    )
    return namespace["_pluggy_received_provento_details"]


class TestPaidProventoDistributionDetails:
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
        self.connection.execute(
            """CREATE TABLE pluggy_investment_transactions(
                transaction_id TEXT, ticker TEXT, transaction_date TEXT,
                movement_type TEXT, description TEXT, amount REAL,
                quantity REAL, unit_value REAL, import_state TEXT, raw_json TEXT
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
                "quantity": 43,
                "value": 0.20,
            },
            8.60,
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
                "quantity": 43,
                "value": 0.19,
            },
            8.60,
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


    def test_investidor10_event_recovers_quantity_when_local_history_has_no_position(self):
        self.add_forecast(quantity=0, total=0)
        self.connection.execute(
            "UPDATE proventos_api SET remarks=? WHERE event_key=?",
            ("Fonte oficial do evento e do valor por ativo: Investidor10.", "forecast-1"),
        )
        self.connection.commit()
        result = self.details(
            "PETR4", "2026-12-10", "JCP",
            {
                "type": "INTEREST",
                "description": "JCP",
                "grossAmount": 8.60,
                "amount": 8.60,
                "netAmount": 7.31,
            },
            7.31,
        )
        assert result["data_com"] == "2026-12-01"
        assert result["quantidade"] == 43.0
        assert result["valor_por_ativo"] == 0.20
        assert "reconciliada" in result["remarks"].lower()
        assert "quantidade pendente" not in result["remarks"].lower()

    def test_investidor10_unit_value_corrects_an_inaccurate_snapshot_quantity(self):
        self.add_forecast(quantity=50, total=10.00)
        self.connection.execute(
            "UPDATE proventos_api SET remarks=? WHERE event_key=?",
            ("Fonte oficial do evento e do valor por ativo: Investidor10.", "forecast-1"),
        )
        self.connection.commit()
        result = self.details(
            "PETR4", "2026-12-10", "JCP",
            {
                "type": "INTEREST",
                "description": "JCP",
                "grossAmount": 8.60,
                "amount": 8.60,
                "netAmount": 7.31,
            },
            7.31,
        )
        assert result["data_com"] == "2026-12-01"
        assert result["quantidade"] == 43.0
        assert result["valor_por_ativo"] == 0.20

    def test_net_jcp_credit_does_not_reduce_a_known_position_quantity(self):
        self.add_forecast(quantity=43, total=8.60)
        self.connection.execute(
            "UPDATE proventos_api SET remarks=? WHERE event_key=?",
            ("Fonte oficial do evento e do valor por ativo: Investidor10.", "forecast-1"),
        )
        self.connection.commit()
        result = self.details(
            "PETR4", "2026-12-10", "JCP",
            {"type": "INTEREST", "description": "JCP", "netAmount": 7.31},
            7.31,
        )
        assert result["data_com"] == "2026-12-01"
        assert result["quantidade"] == 43.0
        assert result["valor_por_ativo"] == 0.20
        assert "crédito líquido" in result["remarks"].lower()


    def test_missing_details_are_recovered_from_another_matching_pluggy_import(self):
        peer = {
            "type": "INTEREST",
            "movementType": "CREDIT",
            "description": "JCP",
            "recordDate": "2026-12-01",
            "amount": 8.60,
            "quantity": 43,
            "value": 0.20,
        }
        self.connection.execute(
            """INSERT INTO pluggy_investment_transactions VALUES(
                ?,?,?,?,?,?,?,?,?,?
            )""",
            (
                "peer-jcp", "PETR4", "2026-12-10", "INTEREST", "JCP",
                8.60, 43, 0.20, "imported_only", json.dumps(peer),
            ),
        )
        self.connection.commit()
        result = self.details(
            "PETR4", "2026-12-10", "JCP",
            {"type": "INTEREST", "movementType": "DEBIT", "amount": 8.60},
            8.60, transaction_id="current-receipt",
        )
        assert result["data_com"] == "2026-12-01"
        assert result["quantidade"] == 43.0
        assert result["valor_por_ativo"] == 0.20
        assert "outra transação Pluggy equivalente" in result["remarks"]

    def test_missing_paid_record_date_is_returned_as_an_explicit_estimate(self):
        self.details = _load_helper(
            self.connection,
            position_details=lambda ticker, reference_date: (
                43.0, "quantidade estimada pela posição reconstruída"
            ),
            previous_session=lambda value: date(2026, 12, 21),
        )
        result = self.details(
            "PETR4",
            "2026-12-22",
            "PROVENTO",
            {
                "type": "INTEREST",
                "movementType": "CREDIT",
                "amount": 8.60,
            },
            8.60,
        )

        assert result["data_com"] == "2026-12-21"
        assert result["quantidade"] == 43.0
        assert result["valor_por_ativo"] == 0.20
        assert "Data-com estimada pelo pregão anterior ao pagamento" in result["remarks"]
        assert "Valor por ativo calculado pelo crédito efetivamente recebido" in result["remarks"]


    def test_ambiguous_investidor10_events_do_not_guess_record_date_or_unit_value(self):
        self.add_forecast(event_key="forecast-a", record_date="2026-12-01",
                          quantity=0, total=0)
        self.add_forecast(event_key="forecast-b", record_date="2026-12-02",
                          rate=0.10, quantity=0, total=0)
        self.connection.execute(
            "UPDATE proventos_api SET remarks=?",
            ("Fonte oficial do evento e do valor por ativo: Investidor10.",),
        )
        self.connection.commit()
        result = self.details(
            "PETR4", "2026-12-10", "JCP",
            {"type": "INTEREST", "description": "JCP"},
            8.60,
        )
        assert result["data_com"] is None
        assert result["quantidade"] is None
        assert result["valor_por_ativo"] is None
        assert "Data-com não estimada" in result["remarks"]
        assert "Data-com estimada pelo pregão anterior ao pagamento" not in result["remarks"]


    def test_generic_interest_recovers_unique_investidor10_details_after_payment_date_drift(self):
        self.add_forecast(
            event_key="investidor10-event",
            category="JCP",
            record_date="2026-12-01",
            payment_date="2026-12-10",
            rate=0.20,
            quantity=0,
            total=0,
        )
        self.connection.execute(
            "UPDATE proventos_api SET remarks=? WHERE event_key=?",
            ("Fonte oficial do evento e do valor por ativo: Investidor10.", "investidor10-event"),
        )
        self.connection.commit()

        result = self.details(
            "PETR4",
            "2026-12-13",
            "PROVENTO",
            {"type": "INTEREST", "movementType": "CREDIT", "amount": 8.60},
            8.60,
        )

        assert result["data_com"] == "2026-12-01"
        assert result["quantidade"] == 43.0
        assert result["valor_por_ativo"] == 0.20
        assert result["fonte_detalhes"] == "Investidor10"

    def test_generic_interest_recovers_shared_details_without_guessing_between_categories(self):
        self.add_forecast(
            event_key="jcp-event",
            category="JCP",
            record_date="2026-12-01",
            payment_date="2026-12-10",
            rate=0.20,
            quantity=0,
            total=0,
        )
        self.add_forecast(
            event_key="dividend-event",
            category="DIVIDENDO",
            record_date="2026-12-01",
            payment_date="2026-12-10",
            rate=0.20,
            quantity=0,
            total=0,
        )
        self.connection.execute(
            "UPDATE proventos_api SET remarks=?",
            ("Fonte oficial do evento e do valor por ativo: Investidor10.",),
        )
        self.connection.commit()

        result = self.details(
            "PETR4",
            "2026-12-10",
            "PROVENTO",
            {"type": "INTEREST", "movementType": "CREDIT", "amount": 8.60},
            8.60,
        )

        assert result["data_com"] == "2026-12-01"
        assert result["quantidade"] == 43.0
        assert result["valor_por_ativo"] == 0.20
        assert result["fonte_detalhes"] == "Investidor10"

    def test_investidor10_rate_recalculates_quantity_even_inside_cent_tolerance(self):
        self.add_forecast(
            event_key="investidor10-rounded-position",
            category="DIVIDENDO",
            record_date="2026-12-01",
            payment_date="2026-12-10",
            rate=0.35,
            quantity=35.49535353,
            total=12.42,
        )
        self.connection.execute(
            "UPDATE proventos_api SET remarks=? WHERE event_key=?",
            ("Fonte oficial do evento e do valor por ativo: Investidor10.", "investidor10-rounded-position"),
        )
        self.connection.commit()

        result = self.details(
            "PETR4",
            "2026-12-10",
            "DIVIDENDO",
            {
                "type": "DIVIDEND",
                "recordDate": "2026-12-01",
                "grossAmount": 12.44,
                "amount": 12.44,
                "netAmount": 12.44,
                "quantity": 1,
                "value": 12.44,
            },
            12.44,
        )

        assert result["data_com"] == "2026-12-01"
        assert result["quantidade"] == 36.0
        assert "Quantidade estimada" in result["remarks"]
        assert result["valor_por_ativo"] == 0.35
        assert result["fonte_detalhes"] == "Investidor10"


def test_dashboard_received_rows_use_distribution_details_and_keep_paid_amount_source():
    received_start = MAIN.index("def _received_proventos_records(")
    received_end = MAIN.index("\n\ndef _confirmed_received_proventos(", received_start)
    received = MAIN[received_start:received_end]
    assert "COALESCE(tx.quantity,0)" not in received
    assert "COALESCE(tx.unit_value,0)" not in received
    assert "COALESCE(tx.raw_json,'{}') AS movement_raw" in received
    assert "_pluggy_received_provento_details(" in received
    assert "'data_com': saved['data_com']" in received
    assert "'quantidade': saved['quantidade']" in received
    assert "'valor_por_ativo': saved['valor_por_ativo']" in received
    assert "'fonte_detalhes': saved['fonte_detalhes']" in received
    assert "'valor_total': round(amount, 2)" in received


def test_my_proventos_table_displays_the_classified_event_type():
    html_path = ROOT / "app" / "templates" / "index.html"
    html = html_path.read_text(encoding="utf-8")
    assert "${escapeHTML(String(x.tipo_evento||x.tipo||'Provento')" in html
    assert "${x.remarks?" not in html
    assert "isPaid" not in html
    assert "${x.data_com?estimatedValue(" in html
    assert "${x.data_pagamento?new Date(x.data_pagamento+'T12:00:00')" in html
    assert "estimatedValue(Number(x.quantidade)" in html
    assert "estimatedValue(brl(x.valor_por_ativo),x.valores_estimados)" in html
    assert 'brl(x.valor_total)' in html
