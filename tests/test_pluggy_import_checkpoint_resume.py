"""Regression coverage for resumable and efficient Pluggy investment imports."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def _function(name):
    return next(
        node for node in TREE.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    )


def test_resume_index_skips_only_the_last_committed_investment():
    node = _function("_pluggy_resume_index")
    namespace = {}
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    exec(compile(module, "<pluggy-resume-index>", "exec"), namespace)
    investments = [{"id": "inv-1"}, {"id": "inv-2"}, {"id": "inv-3"}]
    resume_index = namespace["_pluggy_resume_index"]
    assert resume_index(investments, "") == 0
    assert resume_index(investments, "inv-2") == 2
    assert resume_index(investments, "removed-investment") == 0


def test_sync_persists_a_checkpoint_after_each_complete_investment():
    start = SOURCE.index("def _pluggy_sync_impl():")
    end = SOURCE.index("# Local-only polling:", start)
    sync = SOURCE[start:end]
    checkpoint = sync.index("UPDATE pluggy_sync_runs SET last_investment_id=?")
    commit = sync.index("db().commit()", checkpoint)
    next_stage = sync.index("fixed_cleanup=", checkpoint)
    assert commit < next_stage
    assert "ORDER BY started_at DESC LIMIT 1" in sync
    assert "previous_status in ('failed', 'running')" in sync
    assert "resume_after_by_item" in sync
    assert "investment_index <= resume_count" in sync
    assert "last_investment_id=?" in sync


def test_fixed_income_import_does_not_make_per_investment_transactions_requests():
    start = SOURCE.index("def _pluggy_sync_impl():")
    end = SOURCE.index("# Local-only polling:", start)
    sync = SOURCE[start:end]
    branch = sync.index("if asset_type == 'renda_fixa':", sync.index("summary['investments'] += 1"))
    request = sync.index("_pluggy_results('/investments/' + investment_id + '/transactions')", branch)
    fixed_branch = sync[branch:request]
    assert "inv_transactions = []" in fixed_branch
    assert "Consolidando renda fixa" in fixed_branch
    assert "else:" in fixed_branch


def test_failed_sync_updates_the_progress_status_instead_of_leaving_it_running():
    start = SOURCE.index("def _pluggy_sync_impl():")
    end = SOURCE.index("# Local-only polling:", start)
    sync = SOURCE[start:end]
    assert "_pluggy_mark_progress_failed(connection_progress_item_id, exc" in sync
    assert "status='failed'" in SOURCE[SOURCE.index("def _pluggy_mark_progress_failed("):SOURCE.index("def _pluggy_sync_impl():")]


def test_scheduler_resumes_orphaned_running_checkpoints_after_process_restart():
    start = SOURCE.index("def _pluggy_local_poll_cycle(")
    end = SOURCE.index("BACKGROUND_CACHE_REFRESH_STATE_KEY", start)
    scheduler = SOURCE[start:end]
    assert "last_attempt_status" in scheduler
    assert "if last_attempt_status != 'running':" in scheduler
    assert "previous_status in ('failed', 'running')" in SOURCE[
        SOURCE.index("def _pluggy_sync_impl():"):SOURCE.index("# Local-only polling:")
    ]
