"""Origin verification must reject cross-origin writes even without Origin."""
import ast
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
NODE = next(
    item for item in TREE.body
    if isinstance(item, ast.FunctionDef) and item.name == "_origin_is_same_host"
)


class Headers(dict):
    def get(self, name, default=None):
        return super().get(name, default)


def _check(headers, host="wallet.example:8085", scheme="https"):
    namespace = {
        "request": SimpleNamespace(headers=Headers(headers), host=host, scheme=scheme)
    }
    exec(compile(ast.Module(body=[NODE], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), namespace)
    return namespace["_origin_is_same_host"]()


def test_origin_must_match_the_request_host_and_http_scheme():
    assert _check({"Origin": "https://wallet.example:8085"}, scheme="https") is True
    assert _check({"Origin": "http://wallet.example:8085"}, scheme="http") is True
    assert _check({"Origin": "http://wallet.example:8085"}, scheme="https") is False
    assert _check({"Origin": "https://wallet.example:8085"}, scheme="http") is False
    assert _check({"Origin": "https://attacker.example"}, scheme="https") is False
    assert _check({"Origin": "ftp://wallet.example:8085"}) is False
    assert _check({"Origin": "null"}) is False
    assert _check({"Origin": "https://wallet.example:8085/path"}) is False


def test_referer_is_checked_when_origin_is_missing():
    assert _check({"Referer": "https://wallet.example:8085/settings?tab=security"}, scheme="https") is True
    assert _check({"Referer": "http://wallet.example:8085/settings"}, scheme="https") is False
    assert _check({"Referer": "https://attacker.example/submit"}, scheme="https") is False
    assert _check({"Referer": "javascript:alert(1)"}) is False


def test_fetch_metadata_blocks_cross_site_writes_without_origin_or_referer():
    assert _check({"Sec-Fetch-Site": "cross-site"}) is False
    assert _check({"Sec-Fetch-Site": "same-site"}) is False
    assert _check({"Sec-Fetch-Site": "same-origin"}) is True
    assert _check({"Sec-Fetch-Site": "none"}) is True


def test_non_browser_api_clients_without_origin_metadata_remain_supported():
    assert _check({}) is True


def test_origin_guard_stays_before_authentication_on_all_unsafe_methods():
    guard_start = SOURCE.index("def require_user_authentication():")
    guard = SOURCE[guard_start:guard_start + 500]
    assert "request.method in ('POST', 'PUT', 'PATCH', 'DELETE')" in guard
    assert "not _origin_is_same_host()" in guard
