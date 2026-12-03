from pathlib import Path
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / 'app/main.py'


def _load_function():
    source = MAIN.read_text(encoding='utf-8')
    start = source.index('def _received_proventos_monthly_average(')
    end = source.index('\n\ndef _filter_current_future_proventos', start)
    namespace = {'math': __import__('math')}
    exec(source[start:end], namespace)
    return namespace['_received_proventos_monthly_average']


def test_average_divides_by_months_with_received_payments_not_all_12_months():
    average = _load_function()
    keys = [f'2026-{month:02d}' for month in range(1, 13)]
    values = {'2026-01': 30, '2026-02': 0, '2026-03': 60, '2026-11': 0}
    assert average(values, keys) == {'total': 90.0, 'months': 2, 'average': 45.0}


def test_average_uses_one_available_month_when_only_one_month_has_receipts():
    average = _load_function()
    keys = [f'2026-{month:02d}' for month in range(1, 13)]
    assert average({'2026-08': 38.17}, keys) == {'total': 38.17, 'months': 1, 'average': 38.17}


def test_average_returns_zero_when_there_were_no_receipts():
    average = _load_function()
    keys = [f'2026-{month:02d}' for month in range(1, 13)]
    assert average({}, keys) == {'total': 0, 'months': 0, 'average': 0.0}
