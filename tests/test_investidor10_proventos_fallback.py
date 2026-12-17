"""Tests for the Investidor10 fallback that backfills missing paid-provento details."""
from __future__ import annotations

import ast
import json
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

from app.market_overview import parse_favorite_asset_calculator_data
from app.stock_data import finite_number

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


def _api_date(value):
    if value in (None, ""):
        return ""
    try:
        return date.fromisoformat(str(value).strip()[:10]).isoformat()
    except ValueError:
        return ""


def _load_fallback(monkeypatch, html):
    tree = ast.parse(MAIN)
    names = {"_fetch_investidor10_provento_history", "_normalize_provento_category"}
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in names
    ]
    calls = []

    def provider_get(provider, url, **kwargs):
        calls.append((provider, url, kwargs))
        return SimpleNamespace(status_code=200, text=html)

    namespace = {
        "json": json,
        "re": re,
        "unicodedata": unicodedata,
        "math": __import__("math"),
        "USER_AGENT": "pytest",
        "finite_number": finite_number,
        "_api_date": _api_date,
        "_provider_get": provider_get,
        "parse_favorite_asset_calculator_data": parse_favorite_asset_calculator_data,
        "safe_error_text": lambda error, limit: str(error)[:limit],
        "typesafe_asset_type": lambda ticker: "fii" if str(ticker).upper().endswith("11") else "acao",
    }
    exec(
        compile(ast.Module(body=nodes, type_ignores=[]), "<investidor10-provento-fallback>", "exec"),
        namespace,
    )
    return namespace["_fetch_investidor10_provento_history"], calls


def test_investidor10_fallback_parses_jcp_data_com_payment_and_unit_value(monkeypatch):
    html = """
    <html><body>
      <h2>Histórico de Dividendos</h2>
      <table><tr><td>JCP</td><td>01/12/2026</td><td>10/12/2026</td><td>0,20</td></tr></table>
    </body></html>
    """
    fetch, calls = _load_fallback(monkeypatch, html)
    events, error = fetch("PETR4", "acao")

    assert error == ""
    assert len(events) == 1
    assert events[0]["symbol"] == "PETR4"
    assert events[0]["lastDatePrior"] == "2026-12-01"
    assert events[0]["paymentDate"] == "2026-12-10"
    assert events[0]["rawRate"] == 0.20
    assert events[0]["label"] == "JCP"
    assert calls[0][0] == "investidor10"
    assert calls[0][1] == "https://investidor10.com.br/acoes/petr4/"
    assert calls[0][2]["cache_ttl"] == 24 * 3600
    assert calls[0][2]["stale_ttl"] == 30 * 86400


def test_investidor10_taxed_fii_distribution_is_normalized_to_rendimento():
    html = """
    <html><body>
      <h2>Histórico de Dividendos</h2>
      <table><tr><td>Rend. Trib.</td><td>30/09/2026</td><td>14/10/2026</td><td>1,17</td></tr></table>
    </body></html>
    """
    fetch, _ = _load_fallback(None, html)
    events, error = fetch("HGLG11", "fii")

    assert error == ""
    assert len(events) == 1
    assert events[0]["lastDatePrior"] == "2026-09-30"
    assert events[0]["paymentDate"] == "2026-10-14"
    assert events[0]["rawRate"] == 1.17
    assert events[0]["label"] == "RENDIMENTO"


def test_investidor10_history_is_queried_only_for_paid_tickers_with_missing_details():
    sync_start = MAIN.index("def sync_brapi_proventos(")
    sync_end = MAIN.index("\n\ndef _proventos_sync_signature(", sync_start)
    sync = MAIN[sync_start:sync_end]
    assert "for receipt in _received_proventos_records()" in sync
    assert "missing_distribution_tickers.add(ticker)" in sync
    assert "for ticker in sorted(missing_distribution_tickers)" in sync
    assert "_fetch_investidor10_provento_history(ticker, asset_kind)" in sync
    assert "category_missing = receipt.get('tipo_evento') not in (" in sync
    assert "'JCP', 'DIVIDENDO', 'RENDIMENTO'" in sync
    assert "categoria JCP/DIVIDENDO identificável" in sync
    assert "position_quantity_on_date_details(ticker, record_date)" in sync


def test_investidor10_event_is_kept_when_local_position_quantity_is_unavailable():
    sync_start = MAIN.index("def sync_brapi_proventos(")
    sync_end = MAIN.index("\n\ndef _proventos_sync_signature(", sync_start)
    sync = MAIN[sync_start:sync_end]
    assert "is_investidor10_event = str(event.get('source') or '').strip().casefold() == 'investidor10'" in sync
    assert "if qty <= 1e-8 and not is_investidor10_event:" in sync
    assert "if total <= 0 and not (is_investidor10_event and record_date and payment_date):" in sync
    assert "Quantidade pendente de reconciliação com o recebimento confirmado da Pluggy." in sync
    assert "quantidade=CASE WHEN excluded.quantidade>0 THEN excluded.quantidade ELSE proventos_api.quantidade END" in sync
    assert "valor_total=CASE WHEN excluded.valor_total>0 THEN excluded.valor_total ELSE proventos_api.valor_total END" in sync


def test_investidor10_fallback_does_not_replace_the_confirmed_pluggy_cash_amount():
    receipt_start = MAIN.index("def _received_proventos_records(")
    receipt_end = MAIN.index("\n\ndef _confirmed_received_proventos(", receipt_start)
    receipt = MAIN[receipt_start:receipt_end]
    assert "'valor_total': round(amount, 2)" in receipt
    assert "distribution.get('valor_por_ativo')" in receipt


def test_investidor10_fallback_normalizes_all_project_asset_type_aliases():
    html = """
    <html><body>
      <h2>Histórico de Dividendos</h2>
      <table><tr><td>Dividendos</td><td>01/08/2026</td><td>15/08/2026</td><td>0,50</td></tr></table>
    </body></html>
    """
    aliases = {
        "acoes": ("PETR4", "https://investidor10.com.br/acoes/petr4/"),
        "Ações": ("PETR4", "https://investidor10.com.br/acoes/petr4/"),
        "fundos imobiliarios": ("HGRU11", "https://investidor10.com.br/fiis/hgru11/"),
        "Fundos Imobiliários": ("HGRU11", "https://investidor10.com.br/fiis/hgru11/"),
        "fundos imobiliarios listados": ("HGRU11", "https://investidor10.com.br/fiis/hgru11/"),
        "bdrs": ("BBDC4", "https://investidor10.com.br/bdrs/bbdc4/"),
        "etfs": ("XXXX11", "https://investidor10.com.br/etfs/xxxx11/"),
    }
    for asset_type, (ticker, expected_url) in aliases.items():
        fetch, calls = _load_fallback(None, html)
        events, error = fetch(ticker, asset_type)
        assert error == "", (asset_type, error)
        assert len(events) == 1, asset_type
        assert calls[0][1] == expected_url, asset_type


def test_investidor10_fallback_recognizes_jscp_as_jcp():
    html = """
    <html><body>
      <h2>Histórico de Dividendos</h2>
      <table><tr><td>JSCP</td><td>01/08/2026</td><td>15/08/2026</td><td>0,50</td></tr></table>
    </body></html>
    """
    fetch, _ = _load_fallback(None, html)
    events, error = fetch("PETR4", "acoes")
    assert error == ""
    assert events[0]["label"] == "JCP"


def test_investidor10_fallback_uses_currency_formatted_history_rates():
    html = """
    <html><body>
      <h2>Histórico de Proventos</h2>
      <table><tr><td>Rendimentos</td><td>30/11/2026</td><td>13/12/2026</td><td>R$ 1,17</td></tr></table>
    </body></html>
    """
    fetch, _ = _load_fallback(None, html)
    events, error = fetch("HGLG11", "fundos imobiliarios")
    assert error == ""
    assert len(events) == 1
    assert events[0]["lastDatePrior"] == "2026-11-30"
    assert events[0]["paymentDate"] == "2026-12-13"
    assert events[0]["rawRate"] == 1.17
    assert events[0]["label"] == "RENDIMENTO"


def test_fii_dividend_label_is_normalized_to_rendimento_for_pluggy_matching():
    html = """
    <html><body>
      <h2>HGRU11 Dividendos</h2>
      <table><tr><td>Dividendos</td><td>30/11/2026</td><td>14/12/2026</td><td>0,95</td></tr></table>
    </body></html>
    """
    fetch, _ = _load_fallback(None, html)
    events, error = fetch("HGRU11", "fundos imobiliarios")
    assert error == ""
    assert len(events) == 1
    assert events[0]["label"] == "RENDIMENTO"
    assert events[0]["lastDatePrior"] == "2026-11-30"
    assert events[0]["paymentDate"] == "2026-12-14"
    assert events[0]["rawRate"] == 0.95
