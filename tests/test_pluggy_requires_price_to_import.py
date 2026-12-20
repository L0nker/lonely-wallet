from pathlib import Path


def test_pluggy_importer_requires_all_estimable_trade_fields_before_operation():
    source = Path(__file__).resolve().parents[1].joinpath('app', 'main.py').read_text(encoding='utf-8')
    start = source.index('def _pluggy_import_investment_transaction')
    end = source.index('# Income is only imported as a provento', start)
    importer = source[start:end]
    assert "qty, unit_value, amount = _pluggy_trade_values(movement)" in importer
    assert "_pluggy_trade_import_reason(" in importer
    assert "if movement_type in ('BUY', 'SELL') and not import_reason:" in importer
    assert "amount_for_match = amount" in importer


def test_pending_movement_reasons_cover_every_required_trade_field():
    source = Path(__file__).resolve().parents[1].joinpath('app', 'main.py').read_text(encoding='utf-8')
    start = source.index('def _pluggy_trade_import_reason(')
    end = source.index('\n\ndef _pluggy_import_investment_transaction', start)
    helper = source[start:end]
    for reason in (
        'Data ausente ou inválida',
        'Ativo/ticker ausente',
        'Operação ausente ou não reconhecida',
        'Quantidade ausente ou inválida',
        'Preço unitário ausente e não estimável',
        'Total ausente e não estimável',
    ):
        assert reason in helper
    assert 'def pluggy_movimentacoes_pendentes(' in source
    assert "movimentacoes_pendentes=pluggy_movimentacoes_pendentes(db())" in source
