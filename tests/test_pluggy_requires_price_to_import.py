from pathlib import Path


def test_pluggy_importer_requires_estimable_price_before_creating_operation():
    source = Path(__file__).resolve().parents[1].joinpath('app', 'main.py').read_text(encoding='utf-8')
    start = source.index('def _pluggy_import_investment_transaction')
    end = source.index('# Income is only imported as a provento', start)
    importer = source[start:end]
    assert 'has_estimable_price = unit_value > 0 or (amount > 0 and qty > 0)' in importer
    assert ("if movement_type in ('BUY', 'SELL') and ticker and trade_date and qty > 0 "
            "and has_estimable_price:") in importer
