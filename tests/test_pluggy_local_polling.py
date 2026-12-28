"""Regression coverage for local-only Pluggy polling on the ZimaOS server."""
import ast
from datetime import datetime, timedelta
from pathlib import Path
import unittest
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
TZ = ZoneInfo("America/Sao_Paulo")


def _function(name):
    return next(item for item in TREE.body if isinstance(item, ast.FunctionDef) and item.name == name)


def _due_helper():
    node = _function("_pluggy_sync_is_due")
    namespace = {"datetime": datetime, "TZ": TZ, "PLUGGY_POLL_INTERVAL_SECONDS": 3600}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "<pluggy-poll-due>", "exec"), namespace)
    return namespace[node.name]


class PluggyLocalPollingTests(unittest.TestCase):
    def test_sync_due_helper_uses_one_hour_and_handles_missing_or_invalid_dates(self):
        due = _due_helper()
        now = datetime(2026, 12, 8, 12, 0, tzinfo=TZ)
        self.assertTrue(due(""))
        self.assertTrue(due(None))
        self.assertFalse(due(now.isoformat(), now))
        self.assertFalse(due((now - timedelta(seconds=3599)).isoformat(), now))
        self.assertTrue(due((now - timedelta(seconds=3600)).isoformat(), now))
        self.assertTrue(due("not-a-timestamp", now))

    def test_server_scheduler_checks_all_wallets_and_active_items(self):
        source = ast.get_source_segment(SOURCE, _function("_pluggy_local_poll_cycle"))
        self.assertIn("_all_wallet_contexts()", source)
        self.assertIn("_pluggy_is_configured()", source)
        self.assertIn("WHERE active=1 ORDER BY created_at", source)
        self.assertIn("_pluggy_sync_is_due(", source)
        self.assertIn("'source':'local_scheduler'", source)
        self.assertIn("_pluggy_sync_impl()", source)
        self.assertIn("last_attempt_at", source)
        self.assertIn("_pluggy_sync_is_due(local_item['last_attempt_at'], cycle_now)", source)
        self.assertIn("MAX(started_at)", source)
        self.assertIn("No máximo um Item Pluggy", source)
        self.assertIn("'pluggy:item:' + str(item_id)", ast.get_source_segment(SOURCE, _function("_pluggy_sync_impl")))
        self.assertIn("'pluggy:investments:' + str(item_id)", ast.get_source_segment(SOURCE, _function("_pluggy_sync_impl")))
        self.assertIn("'pluggy:investment-transactions:' + investment_id", ast.get_source_segment(SOURCE, _function("_pluggy_sync_impl")))

    def test_scheduler_runs_immediately_then_checks_due_items_in_background(self):
        source = ast.get_source_segment(SOURCE, _function("_pluggy_local_scheduler_loop"))
        self.assertIn("_pluggy_local_poll_cycle()", source)
        self.assertIn("pluggy_work_started = bool(_pluggy_local_poll_cycle())", source)
        self.assertIn("if not pluggy_work_started:", source)
        self.assertIn("PLUGGY_SCHEDULER_STOP.wait(PLUGGY_SCHEDULER_CHECK_SECONDS)", source)
        self.assertIn("_start_pluggy_local_scheduler()", SOURCE)
        self.assertIn("PLUGGY_POLL_INTERVAL_SECONDS = 3600", SOURCE)
        self.assertIn("EXTERNAL_PROVIDER_REQUEST_GAP_SECONDS = 1.0", SOURCE)

    def test_automatic_and_manual_sync_share_a_lock(self):
        source = ast.get_source_segment(SOURCE, _function("_pluggy_local_poll_cycle"))
        self.assertIn("PLUGGY_SYNC_LOCK.acquire(blocking=False)", source)
        self.assertIn("PLUGGY_SYNC_LOCK.release()", source)
        self.assertIn("def pluggy_sync():", SOURCE)

    def test_importer_keeps_external_transaction_id_deduplication(self):
        self.assertIn("transaction_id TEXT PRIMARY KEY", SOURCE)
        self.assertIn("ON CONFLICT(transaction_id) DO UPDATE", SOURCE)
        self.assertIn("import_state IN ('imported_operation','imported_provento','matched_existing')", SOURCE)
        self.assertIn("prior_owned_operation", SOURCE)
        self.assertIn("UPDATE operacoes SET ticker=?,tipo=?,lado=?,quantidade=?,preco=?,data=?", SOURCE)
        self.assertIn("WHERE transaction_id=?", SOURCE)

    def test_no_public_webhook_or_signing_secret_is_required_anywhere(self):
        self.assertNotIn("/api/pluggy/webhook", SOURCE + HTML + README)
        self.assertNotIn("webhook_secret", SOURCE + HTML + README)
        self.assertNotIn("apiPluggyWebhookSecret", HTML)
        self.assertIn("a cada 1 hora", HTML)
        self.assertIn("container Docker no ZimaOS", README)

    def test_credentials_still_use_client_id_and_client_secret(self):
        credentials = ast.get_source_segment(SOURCE, _function("_get_pluggy_credentials"))
        self.assertIn("client_id", credentials)
        self.assertIn("client_secret", credentials)
        self.assertNotIn("webhook", credentials)


if __name__ == "__main__":
    unittest.main()
