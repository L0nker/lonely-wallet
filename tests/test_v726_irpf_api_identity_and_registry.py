"""Contract tests for CPF acquisition from Pluggy and issuer CNPJ lookup APIs.

The Flask app cannot be imported in lightweight test environments without Flask,
so route helpers are extracted from its AST and exercised with provider stubs.
"""
from __future__ import annotations

import ast
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.irpf import (
    cpf_from_pluggy_account,
    cpf_from_pluggy_identity,
    cpf_mask,
    valid_cpf,
    valid_cnpj,
)

MAIN_TEXT = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


def _function_node(name: str):
    tree = ast.parse(MAIN_TEXT)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"Function {name} not found")


def _load_function(name: str, namespace: dict):
    node = _function_node(name)
    module = ast.Module(body=[node], type_ignores=[])
    exec(compile(module, f"<extract:{name}>", "exec"), namespace)
    return namespace[name]


class FakeHTTPError(Exception):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.response = SimpleNamespace(status_code=status)


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status
        self.content = b"{}"
        self.headers = {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise FakeHTTPError(self.status_code)

    def json(self):
        return self._payload


def test_cpf_is_accepted_only_when_pluggy_document_type_is_cpf():
    assert valid_cpf("111.444.777-35")
    assert not valid_cpf("111.444.777-34")
    assert cpf_from_pluggy_identity({
        "documentType": "CPF", "document": "111.444.777-35", "fullName": "Titular Teste"
    }) == {"cpf": "11144477735", "nome": "Titular Teste"}
    assert cpf_from_pluggy_identity({
        "documentType": "CNPJ", "document": "84.429.695/0001-11", "fullName": "Empresa"
    }) is None
    assert cpf_from_pluggy_identity({"document": "11144477735"}) is None


def test_accounts_tax_number_is_used_only_when_it_is_a_valid_cpf():
    assert cpf_from_pluggy_account({"taxNumber": "111.444.777-35", "owner": "Pessoa"}) == {
        "cpf": "11144477735", "nome": "Pessoa"
    }
    assert cpf_from_pluggy_account({"taxNumber": "84.429.695/0001-11", "owner": "Empresa"}) is None
    assert cpf_from_pluggy_account({"taxNumber": "***.***.123-22"}) is None


def test_pluggy_identity_route_helper_uses_identity_endpoint_first():
    calls = []
    identity = {"documentType": "CPF", "document": "11144477735", "fullName": "Pessoa"}
    ns = {
        "_pluggy_request": lambda method, path, params=None: calls.append((method, path, params)) or identity,
        "_pluggy_results": lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("fallback not expected")),
        "cpf_from_pluggy_identity": cpf_from_pluggy_identity,
        "cpf_from_pluggy_account": cpf_from_pluggy_account,
        "requests": SimpleNamespace(HTTPError=FakeHTTPError),
    }
    fetch = _load_function("_irpf_fetch_pluggy_holder_identity", ns)
    status, payload = fetch("item-123")
    assert status == "found"
    assert payload["cpf"] == "11144477735"
    assert payload["fonte"] == "Pluggy Identity"
    assert calls == [("GET", "/identity", {"itemId": "item-123"})]


def test_company_identity_never_falls_back_to_company_tax_number_as_cpf():
    calls = []
    identity = {"documentType": "CNPJ", "document": "84.429.695/0001-11"}
    ns = {
        "_pluggy_request": lambda *args, **kwargs: identity,
        "_pluggy_results": lambda *args, **kwargs: calls.append("accounts") or [],
        "cpf_from_pluggy_identity": cpf_from_pluggy_identity,
        "cpf_from_pluggy_account": cpf_from_pluggy_account,
        "requests": SimpleNamespace(HTTPError=FakeHTTPError),
    }
    fetch = _load_function("_irpf_fetch_pluggy_holder_identity", ns)
    status, payload = fetch("company-item")
    assert status == "unavailable"
    assert calls == []
    assert "não disponibilizou CPF" in payload["motivo"]


def test_identity_not_found_uses_accounts_only_if_tax_number_validates_as_cpf():
    response_404 = FakeHTTPError(404)
    response_404.response = SimpleNamespace(status_code=404)
    ns = {
        "_pluggy_request": lambda *args, **kwargs: (_ for _ in ()).throw(response_404),
        "_pluggy_results": lambda path, params: [
            {"taxNumber": "111.444.777-35", "owner": "Titular"}
        ],
        "cpf_from_pluggy_identity": cpf_from_pluggy_identity,
        "cpf_from_pluggy_account": cpf_from_pluggy_account,
        "requests": SimpleNamespace(HTTPError=FakeHTTPError),
    }
    fetch = _load_function("_irpf_fetch_pluggy_holder_identity", ns)
    status, payload = fetch("item-404")
    assert status == "found"
    assert payload["cpf"] == "11144477735"
    assert payload["fonte"].startswith("Pluggy Accounts")


def test_dadosb3_company_and_fii_responses_supply_valid_exact_ticker_cnpj():
    expected_url_and_payload = {
        "empresas": (
            "https://dadosb3.com/empresas/WEGE3",
            {"ticker": "WEGE3", "cnpj": "84.429.695/0001-11"},
        ),
        "fiis": (
            "https://dadosb3.com/fiis/MXRF11",
            {"cadastro": {"ticker": "MXRF11", "cnpj": "97.521.225/0001-25"}},
        ),
    }
    for endpoint_type, (expected_url, payload) in expected_url_and_payload.items():
        captured = {}
        ns = {
            "re": re,
            "_get_api_token": lambda provider: "",
            "_provider_get": lambda provider, url, **kwargs: captured.update(
                provider=provider, url=url, kwargs=kwargs
            ) or FakeResponse(payload),
            "valid_cnpj": valid_cnpj,
        }
        lookup = _load_function("_irpf_lookup_issuer_cnpj", ns)
        ticker = "WEGE3" if endpoint_type == "empresas" else "MXRF11"
        cnpj, source = lookup(ticker, endpoint_type)
        assert captured["url"] == expected_url
        assert captured["provider"] == "dadosb3"
        assert valid_cnpj(cnpj)
        assert ticker in source
        assert "fonte de terceiro" in source


def test_etf_lookup_sends_saved_dadosb3_api_key_and_requires_exact_ticker():
    captured = {}
    payload = {"cadastro": {"ticker": "BOVA11", "cnpj": "10406511000161"}}
    ns = {
        "re": re,
        "_get_api_token": lambda provider: "api-token" if provider == "dadosb3" else "",
        "_provider_get": lambda provider, url, **kwargs: captured.update(
            provider=provider, url=url, kwargs=kwargs
        ) or FakeResponse(payload),
        "valid_cnpj": valid_cnpj,
    }
    lookup = _load_function("_irpf_lookup_issuer_cnpj", ns)
    cnpj, _source = lookup("BOVA11", "etfs")
    assert cnpj == "10406511000161"
    assert captured["kwargs"]["headers"]["X-API-Key"] == "api-token"

    ns["_provider_get"] = lambda *args, **kwargs: FakeResponse(
        {"cadastro": {"ticker": "IVVB11", "cnpj": "10406511000161"}}
    )
    lookup = _load_function("_irpf_lookup_issuer_cnpj", ns)
    try:
        lookup("BOVA11", "etfs")
        assert False, "ticker mismatch must be rejected"
    except ValueError as exc:
        assert "correspondência exata" in str(exc)


def test_cnpj_lookup_rejects_invalid_cnpj_and_never_overwrites_existing_value():
    ns = {
        "re": re,
        "_get_api_token": lambda _provider: "",
        "_provider_get": lambda *_args, **_kwargs: FakeResponse({
            "ticker": "WEGE3", "cnpj": "11.111.111/1111-11"
        }),
        "valid_cnpj": valid_cnpj,
    }
    lookup = _load_function("_irpf_lookup_issuer_cnpj", ns)
    try:
        lookup("WEGE3", "empresas")
        assert False, "invalid CNPJ must be rejected"
    except ValueError as exc:
        assert "dígitos verificadores válidos" in str(exc)

    assert "WHERE ticker=? AND (cnpj IS NULL OR trim(cnpj)='')" in MAIN_TEXT
    assert "O valor existente foi preservado" in MAIN_TEXT


def test_identity_cache_encrypts_cpf_and_only_reveals_on_explicit_copy_request():
    assert "_api_fernet().encrypt(json.dumps(safe_payload" in MAIN_TEXT
    assert "_api_fernet().decrypt(row['payload_encrypted'].encode())" in MAIN_TEXT
    assert "if reveal:\n            result['cpf'] = candidate['cpf']" in MAIN_TEXT
    assert "cpf_mascarado" in MAIN_TEXT
    assert "GET /identity" not in MAIN_TEXT  # endpoint and verb remain separate in the implementation
    assert "loadIRPFHolderIdentity(false)" in (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_manual_cnpj_is_not_replaced_and_api_source_is_visible_in_provider_catalogue():
    template = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
    assert "Informado manualmente" in MAIN_TEXT
    assert "cnpj_origem" in MAIN_TEXT
    assert "Consultar CNPJ em cadastro público" in template
    assert "Dados B3 · Cadastros e índices" in MAIN_TEXT
    assert "Consulta cadastral de CNPJ por ticker" in MAIN_TEXT



def test_fiagro_is_not_sent_to_the_fii_endpoint_without_documented_provider_support():
    ns = {
        "unicodedata": unicodedata,
        "build_irpf_declaration": lambda *_args: {"posicoes": []},
        "db": lambda: object(),
        "datetime": datetime,
        "TZ": timezone.utc,
    }
    classify = _load_function("_irpf_classify_for_cnpj_lookup", ns)
    assert classify("FGAA11", {"classificacao": "fiagro"}) == ""
    assert classify("MXRF11", {"classificacao": "fii"}) == "fiis"


def test_holder_identity_is_masked_by_default_and_revealed_only_on_explicit_request():
    items = [
        {"item_id": "item-1", "label": "Conta pessoal", "connector_name": "Banco"}
    ]
    cached = {
        "status": "found",
        "payload": {"cpf": "11144477735", "nome": "Titular", "fonte": "Pluggy Identity"},
        "updated_at": "2026-12-03T10:00:00-03:00",
    }
    ns = {
        "db": lambda: SimpleNamespace(execute=lambda *_args: SimpleNamespace(fetchall=lambda: items)),
        "_irpf_identity_cache_read": lambda _item_id: cached,
        "_irpf_identity_cache_is_fresh": lambda _entry: True,
        "_irpf_fetch_pluggy_holder_identity": lambda *_args: (_ for _ in ()).throw(AssertionError("cache expected")),
        "_irpf_identity_cache_write": lambda *_args: (_ for _ in ()).throw(AssertionError("cache expected")),
        "valid_cpf": valid_cpf,
        "cpf_mask": cpf_mask,
        "re": re,
    }
    response = _load_function("_irpf_holder_identity_response", ns)
    masked = response(force=False, reveal=False)
    assert masked["status"] == "found"
    assert masked["cpf_mascarado"] == "***.***.***-**"
    assert "cpf" not in masked
    revealed = response(force=False, reveal=True)
    assert revealed["cpf"] == "11144477735"


def test_holder_identity_refuses_to_choose_between_different_pluggy_cpfs():
    items = [
        {"item_id": "item-1", "label": "Conta 1", "connector_name": "Banco 1"},
        {"item_id": "item-2", "label": "Conta 2", "connector_name": "Banco 2"},
    ]
    cached_by_item = {
        "item-1": {"status": "found", "payload": {"cpf": "11144477735", "nome": "Titular 1"}, "updated_at": "2026-12-03T10:00:00-03:00"},
        "item-2": {"status": "found", "payload": {"cpf": "52998224725", "nome": "Titular 2"}, "updated_at": "2026-12-03T10:00:00-03:00"},
    }
    ns = {
        "db": lambda: SimpleNamespace(execute=lambda *_args: SimpleNamespace(fetchall=lambda: items)),
        "_irpf_identity_cache_read": lambda item_id: cached_by_item[item_id],
        "_irpf_identity_cache_is_fresh": lambda _entry: True,
        "_irpf_fetch_pluggy_holder_identity": lambda *_args: (_ for _ in ()).throw(AssertionError("cache expected")),
        "_irpf_identity_cache_write": lambda *_args: (_ for _ in ()).throw(AssertionError("cache expected")),
        "valid_cpf": valid_cpf,
        "cpf_mask": cpf_mask,
        "re": re,
    }
    response = _load_function("_irpf_holder_identity_response", ns)(reveal=True)
    assert response["status"] == "conflict"
    assert "cpf" not in response
    assert "CPFs diferentes" in response["mensagem"]
