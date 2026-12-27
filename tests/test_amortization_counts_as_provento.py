"""Amortização aparece nos proventos, como no Investidor10; compra e venda não."""
from app import main, market_overview


def test_pluggy_amortization_credit_is_a_receipt():
    assert main._is_pluggy_income_movement('AMORTIZATION', 'Amortização')
    assert main._is_pluggy_income_movement('INTEREST', 'Credito', {'movementType': 'AMORTIZATION'})
    for kind in ('BUY', 'SELL', 'TAX', 'TRANSFER'):
        assert not main._is_pluggy_income_movement(kind, 'Amortização')


def test_investidor10_amortization_row_keeps_its_label():
    html = ('<h2>Histórico de dividendos RBRR11</h2><table><tr><td>Amortização</td>'
            '<td>02/12/2026</td><td>10/12/2026</td><td>2,20</td></tr></table>')
    rows = market_overview.parse_favorite_asset_calculator_data(html, 'fii')['dividends']
    assert [row['type'] for row in rows] == ['amortizacao']
