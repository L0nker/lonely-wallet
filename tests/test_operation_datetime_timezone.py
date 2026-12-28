"""Timezone normalization for manually entered and edited operation timestamps."""
import ast
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
TZ = ZoneInfo("America/Sao_Paulo")


def _load_helper():
    node = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef)
        and item.name == "_operation_datetime_in_sao_paulo"
    )
    namespace = {"datetime": datetime, "TZ": TZ}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace[node.name]


def test_utc_operation_timestamp_is_converted_before_market_date_is_selected():
    parse = _load_helper()
    parsed = parse("2026-12-21T02:00:00Z", "2026-12-21")
    assert parsed.isoformat(timespec="seconds") == "2026-12-20T23:00:00-03:00"
    assert parsed.date().isoformat() == "2026-12-20"


def test_naive_operation_timestamp_keeps_sao_paulo_wall_clock_time():
    parse = _load_helper()
    parsed = parse("2026-12-21T10:15", "2026-12-21")
    assert parsed.isoformat(timespec="seconds") == "2026-12-21T10:15:00-03:00"


def test_non_sao_paulo_offset_is_converted_to_local_market_time():
    parse = _load_helper()
    parsed = parse("2026-12-21T08:00:00-05:00", "2026-12-21")
    assert parsed.isoformat(timespec="seconds") == "2026-12-21T10:00:00-03:00"


def test_create_and_edit_operation_paths_share_the_timezone_normalizer():
    create = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "valid_operation"
    )
    edit = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == "delete_operacao"
    )
    assert "_operation_datetime_in_sao_paulo" in ast.unparse(create)
    assert "_operation_datetime_in_sao_paulo" in ast.unparse(edit)
