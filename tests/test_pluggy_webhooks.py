"""Security and event-driven synchronization tests for Pluggy webhooks."""
import ast
import hashlib
import hmac
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def _signature_verifier():
    node = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "_pluggy_verify_webhook_signature"
    )
    namespace = {"hashlib": hashlib, "hmac": hmac, "re": re, "time": time}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "<pluggy-webhook-signature>", "exec"), namespace)
    return namespace[node.name]


def test_pluggy_webhook_signature_uses_timestamp_and_exact_raw_body():
    verify = _signature_verifier()
    secret = "whsec_" + ("a" * 64)
    timestamp = str(int(time.time()))
    raw_body = b'{"event":"item/updated","eventId":"event-1","clientId":"client-1","itemId":"item-1"}'
    digest = hmac.new(
        secret.encode("utf-8"),
        timestamp.encode("ascii") + b"." + raw_body,
        hashlib.sha256,
    ).hexdigest()
    header = f"t={timestamp},v1={digest}"

    assert verify(raw_body, header, secret)
    assert not verify(raw_body + b" ", header, secret)
    assert not verify(raw_body, header, "whsec_" + ("b" * 64))


def test_pluggy_webhook_rejects_stale_signatures_and_malformed_headers():
    verify = _signature_verifier()
    secret = "whsec_" + ("a" * 64)
    timestamp = str(int(time.time()) - 301)
    raw_body = b'{"event":"item/updated"}'
    digest = hmac.new(
        secret.encode("utf-8"),
        timestamp.encode("ascii") + b"." + raw_body,
        hashlib.sha256,
    ).hexdigest()

    assert not verify(raw_body, f"t={timestamp},v1={digest}", secret)
    assert not verify(raw_body, "t=not-a-time,v1=invalid", secret)
    assert not verify(raw_body, "", secret)


def test_webhook_endpoint_is_public_but_validates_client_signature_and_event_identity():
    route_start = SOURCE.index("@app.route('/api/pluggy/webhook', methods=['POST'])")
    route_end = SOURCE.index("\ndef _pluggy_retry_error", route_start)
    route = SOURCE[route_start:route_end]

    assert "'pluggy_webhook'" in SOURCE[SOURCE.index("def require_user_authentication"):SOURCE.index("@app.route('/api/auth/status')")]
    assert "request.get_data(cache=True, as_text=False)" in route
    assert "X-Pluggy-Signature" in route
    assert "_pluggy_verify_webhook_signature(" in route
    assert "credentials.get('client_id') != client_id" in route
    assert "payload.get('eventId')" in route
    assert "payload.get('itemId')" in route
    assert "_submit_with_wallet_context(" in route
    assert "INSERT INTO pluggy_webhook_events" in route


def test_webhook_events_are_deduplicated_and_failed_deliveries_can_be_retried():
    assert "CREATE TABLE IF NOT EXISTS pluggy_webhook_events" in SOURCE
    schema = SOURCE[SOURCE.index("CREATE TABLE IF NOT EXISTS pluggy_webhook_events"):SOURCE.index("CREATE TABLE IF NOT EXISTS pluggy_transactions")]
    assert "event_id TEXT PRIMARY KEY" in schema

    route_start = SOURCE.index("@app.route('/api/pluggy/webhook', methods=['POST'])")
    route_end = SOURCE.index("\ndef _pluggy_retry_error", route_start)
    route = SOURCE[route_start:route_end]
    assert "ON CONFLICT(event_id) DO UPDATE SET" in route
    assert "WHERE pluggy_webhook_events.status='failed'" in route
    assert "duplicate=not inserted" in route


def test_only_completed_item_events_trigger_investment_import_and_no_polling_remains():
    assert "PLUGGY_WEBHOOK_EVENTS_TO_SYNC = frozenset({'item/created', 'item/updated'})" in SOURCE
    assert "def pluggy_server_scheduler_loop" not in SOURCE
    assert "PLUGGY_SCHEDULER_STOP" not in SOURCE
    assert "def _pluggy_sync_interval" not in SOURCE
    assert "@app.route('/api/pluggy/settings'" not in SOURCE
    assert "def autoSyncPluggyOnPageLoad" not in HTML
    assert "schedulePluggySyncAfterDashboardIdle" not in HTML
    assert "pluggyAutoSyncInterval" not in HTML
    assert "/api/pluggy/settings" not in HTML


def test_pluggy_webhook_secret_is_stored_and_displayed_only_as_configured_flag():
    assert "'webhook_secret':str(value.get('webhook_secret') or '')" in SOURCE
    assert "'webhook_secret_configured':bool(pluggy_credentials.get('webhook_secret'))" in SOURCE
    assert "whsec_[0-9a-fA-F]{64}" in SOURCE
    assert "apiPluggyWebhookSecret" in HTML
    assert "savePluggyWebhookSecret()" in HTML


def test_event_triggered_sync_keeps_existing_external_transaction_id_deduplication():
    assert "transaction_id TEXT PRIMARY KEY" in SOURCE
    assert "ON CONFLICT(transaction_id) DO UPDATE" in SOURCE
    assert "'imported_operation','imported_provento','matched_existing','provento_duplicado_ignorado'" in SOURCE
    assert "pluggy_webhook_events" in SOURCE
    assert "ThreadPoolExecutor(max_workers=1, thread_name_prefix='pluggy-webhook')" in SOURCE


def test_public_webhook_bypasses_browser_origin_guard_but_keeps_signature_validation():
    auth_start = SOURCE.index("def require_user_authentication():")
    auth_end = SOURCE.index("@app.route('/api/auth/status')", auth_start)
    auth = SOURCE[auth_start:auth_end]
    assert "request.endpoint != 'pluggy_webhook'" in auth
    assert "public_endpoints = {'auth_status', 'auth_setup', 'auth_login', 'health', 'static', 'pluggy_webhook'}" in auth
    route_start = SOURCE.index("@app.route('/api/pluggy/webhook', methods=['POST'])")
    route_end = SOURCE.index("\ndef _pluggy_retry_error", route_start)
    route = SOURCE[route_start:route_end]
    assert "_pluggy_verify_webhook_signature(" in route
    assert "credentials.get('client_id') != client_id" in route
