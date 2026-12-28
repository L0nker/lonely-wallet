"""Regression tests for monthly benchmark closing-price selection."""
import ast
import math
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


def _monthly_prices():
    tree = ast.parse(SOURCE)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "_benchmark_monthly_prices"
    )
    namespace = {"date": date, "datetime": datetime, "math": math}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace["_benchmark_monthly_prices"]


def test_monthly_series_uses_latest_daily_close_regardless_of_provider_order():
    monthly = _monthly_prices()
    points = [
        (date(2026, 1, 30), 100.0),
        (date(2026, 1, 2), 80.0),
        (date(2026, 2, 27), 110.0),
        (date(2026, 2, 1), 90.0),
    ]

    result = monthly(points)

    assert result == [
        {"mes": "2026-01", "valor": 0.0},
        {"mes": "2026-02", "valor": 10.0},
    ]


def test_monthly_series_ignores_non_finite_and_non_positive_closes():
    monthly = _monthly_prices()
    points = [
        (date(2026, 1, 30), 100.0),
        (date(2026, 2, 27), float("inf")),
        (date(2026, 2, 20), float("nan")),
        (date(2026, 2, 10), -1.0),
        (date(2026, 3, 31), 110.0),
    ]

    result = monthly(points)

    assert result == [
        {"mes": "2026-01", "valor": 0.0},
        {"mes": "2026-03", "valor": 10.0},
    ]


def test_monthly_series_normalizes_datetime_values_before_comparing_dates():
    monthly = _monthly_prices()
    points = [
        (datetime(2026, 1, 30, 17, 0), 100.0),
        (datetime(2026, 1, 5, 17, 0), 80.0),
        (datetime(2026, 2, 27, 17, 0), 110.0),
        (datetime(2026, 2, 2, 17, 0), 90.0),
    ]

    result = monthly(points)

    assert result == [
        {"mes": "2026-01", "valor": 0.0},
        {"mes": "2026-02", "valor": 10.0},
    ]
