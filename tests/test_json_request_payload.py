"""All write APIs require a JSON object when they receive JSON bodies."""
import ast
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
NODE = next(
    item for item in TREE.body
    if isinstance(item, ast.FunctionDef) and item.name == "_unsafe_json_payload_is_object"
)


def _check(method, is_json, raw_body, parsed_payload):
    request = SimpleNamespace(
        method=method,
        is_json=is_json,
        get_data=lambda cache=True: raw_body,
        get_json=lambda silent=True: parsed_payload,
    )
    namespace = {"request": request}
    exec(compile(ast.Module(body=[NODE], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)
    return namespace["_unsafe_json_payload_is_object"]()


def test_write_routes_accept_object_json_payloads():
    assert _check("POST", True, b'{"ticker":"PETR4"}', {"ticker": "PETR4"})
    assert _check("PUT", True, b'{}', {})
    assert _check("PATCH", True, b'{"active":false}', {"active": False})
    assert _check("DELETE", True, b'{"current_pin":"123456"}', {"current_pin": "123456"})


def test_write_routes_reject_non_object_json_payloads():
    for body, parsed in (
        (b"[]", []),
        (b"null", None),
        (b'"texto"', "texto"),
        (b"123", 123),
        (b"true", True),
        (b"[", None),
    ):
        assert _check("POST", True, body, parsed) is False


def test_guard_does_not_restrict_read_requests_form_bodies_or_empty_write_bodies():
    assert _check("GET", True, b"[]", []) is True
    assert _check("POST", False, b"field=value", None) is True
    assert _check("POST", True, b"", None) is True


def test_write_middleware_returns_a_bad_request_for_non_object_json():
    start = SOURCE.index("def require_user_authentication():")
    middleware = SOURCE[start:start + 900]
    assert "if not _unsafe_json_payload_is_object():" in middleware
    assert "O corpo da requisição deve ser um objeto JSON válido." in middleware
    assert "return jsonify(ok=False, error='O corpo da requisição deve ser um objeto JSON válido.'), 400" in middleware
