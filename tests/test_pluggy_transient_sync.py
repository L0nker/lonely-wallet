"""Regression coverage for transient Pluggy cooldowns and timeouts."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
TREE = ast.parse(SOURCE)


def _node(name, kind=ast.FunctionDef):
    return next(item for item in TREE.body if isinstance(item, kind) and item.name == name)


class PluggyTransientSyncTests(unittest.TestCase):
    def test_provider_cooldown_exception_keeps_provider_and_remaining_seconds(self):
        cls = _node('ProviderCooldownError', ast.ClassDef)
        namespace = {}
        exec(compile(ast.Module(body=[cls], type_ignores=[]), '<cooldown-error>', 'exec'), namespace)
        error = namespace['ProviderCooldownError']('pluggy', 7.8, 0)
        self.assertEqual(error.provider, 'pluggy')
        self.assertEqual(error.retry_after, 7)
        self.assertEqual(error.http_status, 503)
        rate_limited = namespace['ProviderCooldownError']('pluggy', 45, 429)
        self.assertEqual(rate_limited.http_status, 429)
        self.assertIn('7s', str(error))

    def test_provider_wait_raises_typed_cooldown_instead_of_value_error(self):
        node = _node('_provider_wait_for_gap')
        source = ast.get_source_segment(SOURCE, node)
        self.assertIn('raise ProviderCooldownError(provider, math.ceil(cooldown_until - now), last_status_code)', source)
        self.assertNotIn('raise ValueError(f\'Consultas ao provedor', source)

    def test_sync_handles_cooldown_as_http_429_with_retry_after(self):
        node = _node('_pluggy_sync_impl')
        handlers = {
            ast.unparse(handler.type) if handler.type else 'Exception'
            for block in ast.walk(node) if isinstance(block, ast.Try)
            for handler in block.handlers
        }
        self.assertIn('ProviderCooldownError', handlers)
        source = ast.get_source_segment(SOURCE, node)
        self.assertIn("'A Pluggy está temporariamente em pausa", source)
        self.assertIn('_pluggy_retry_error(', source)
        self.assertIn('exc.http_status, exc.retry_after', source)

    def test_sync_handles_network_timeout_as_http_503(self):
        node = _node('_pluggy_sync_impl')
        handlers = {
            ast.unparse(handler.type) if handler.type else 'Exception'
            for block in ast.walk(node) if isinstance(block, ast.Try)
            for handler in block.handlers
        }
        self.assertIn('requests.Timeout', handlers)
        self.assertIn('requests.RequestException', handlers)
        source = ast.get_source_segment(SOURCE, node)
        self.assertIn("_provider_set_cooldown('pluggy', 30, 0, 'network_timeout')", source)
        self.assertIn("503, 30", source)

    def test_failed_run_helper_only_closes_unfinished_checkpoints(self):
        source = ast.get_source_segment(SOURCE, _node('_pluggy_finish_failed_run'))
        self.assertIn("WHERE run_id LIKE ? AND status='running'", source)
        self.assertIn("status='failed'", source)

    def test_retry_error_exposes_retry_after_header(self):
        node = _node('_pluggy_retry_error')
        source = ast.get_source_segment(SOURCE, node)
        self.assertIn("response.headers['Retry-After'] = str(delay)", source)
        self.assertIn('retry_after=delay', source)

    def test_webhook_worker_honors_provider_retry_after_for_transient_errors(self):
        node = _node('_pluggy_process_webhook_event')
        source = ast.get_source_segment(SOURCE, node)
        self.assertIn("if status_code not in (429, 503)", source)
        self.assertIn("getattr(response, 'headers', {}).get('Retry-After')", source)
        self.assertIn('_retry_after_seconds(', source)
        self.assertIn('time.sleep(delay)', source)
        self.assertNotIn('def pluggy_server_scheduler_loop', SOURCE)

    def test_completed_checkpoints_are_not_replaced_by_generic_failure_handler(self):
        source = ast.get_source_segment(SOURCE, _node('_pluggy_finish_failed_run'))
        self.assertNotIn("WHERE run_id LIKE ?'", source)
        self.assertIn("AND status='running'", source)


if __name__ == '__main__':
    unittest.main()
