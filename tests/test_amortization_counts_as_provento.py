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


def test_official_amortization_counts_without_pluggy_credit(tmp_path, monkeypatch):
    import sqlite3
    from datetime import date
    con = sqlite3.connect(':memory:')
    con.row_factory = sqlite3.Row
    con.execute('CREATE TABLE proventos_api (event_key,ticker,tipo_ativo,tipo_evento,data_com,'
                'data_pagamento,valor_por_ativo,quantidade,valor_total,remarks)')
    rows = [
        ('a', 'RBRR11', 'fii', 'AMORTIZACAO', '2026-12-02', '2026-12-10', 2.2038, 13, 28.65, 'Investidor10'),
        ('b', 'RBRR11', 'fii', 'AMORTIZACAO', '2026-12-02', '2026-12-10', 2.20, 13, 28.60, 'brapi'),
        ('c', 'RBRR11', 'fii', 'AMORTIZACAO', '2027-01-05', '2027-01-12', 1.0, 13, 13.0, ''),
        ('d', 'AAAA11', 'fii', 'AMORTIZACAO', '2026-12-02', '2026-12-10', 1.0, 0, 0, ''),
    ]
    con.executemany('INSERT INTO proventos_api VALUES(?,?,?,?,?,?,?,?,?,?)', rows)
    monkeypatch.setattr(main, 'db', lambda: con)
    today = date(2026, 12, 27)

    added = main._with_official_amortizations([], as_of=today)
    assert [(r['ticker'], r['valor_total'], r['status']) for r in added] == [('RBRR11', 28.65, 'Pago')]

    pluggy = [{'ticker': 'RBRR11', 'data_pagamento': '2026-12-11', 'valor_total': 28.65,
               'tipo_evento': 'RENDIMENTO'}]
    assert main._with_official_amortizations(pluggy, as_of=today) == pluggy
