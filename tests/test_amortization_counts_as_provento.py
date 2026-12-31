"""Amortização aparece nos proventos e usa a quantidade histórica do FII."""
from __future__ import annotations

import sqlite3
from datetime import date

from app import main, market_overview


def _amortization_db():
    con = sqlite3.connect(':memory:')
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE proventos_api (
            event_key TEXT PRIMARY KEY,ticker TEXT,tipo_ativo TEXT,tipo_evento TEXT,
            data_com TEXT,data_pagamento TEXT,valor_por_ativo REAL,quantidade REAL,
            valor_total REAL,remarks TEXT,status TEXT DEFAULT 'A receber'
        );
        CREATE TABLE pluggy_items (item_id TEXT PRIMARY KEY,active INTEGER);
        CREATE TABLE pluggy_position_snapshots (
            item_id TEXT,investment_id TEXT,ticker TEXT,asset_type TEXT,quantity REAL,
            amount_original REAL,balance REAL,snapshot_at TEXT,baseline_at TEXT
        );
        CREATE TABLE pluggy_investment_transactions (
            transaction_id TEXT PRIMARY KEY,item_id TEXT,investment_id TEXT,ticker TEXT,
            transaction_date TEXT,movement_type TEXT,quantity REAL,raw_json TEXT
        );
        CREATE TABLE operacoes (
            id INTEGER PRIMARY KEY,ticker TEXT,tipo TEXT,lado TEXT,quantidade REAL,
            preco REAL,data TEXT,custos REAL,status TEXT,data_registro TEXT,
            data_execucao TEXT,detalhes TEXT
        );
        CREATE TABLE saldos_importados (
            ticker TEXT,tipo TEXT,quantidade REAL,preco_medio REAL,data_base TEXT
        );
        CREATE TABLE pluggy_investments (
            investment_id TEXT,item_id TEXT,code TEXT,name TEXT,
            investment_type TEXT,subtype TEXT,quantity REAL,amount_original REAL,
            balance REAL,unit_value REAL,status TEXT,raw_json TEXT,updated_at TEXT
        );
    """)
    return con


def test_pluggy_amortization_credit_is_a_receipt():
    assert main._is_pluggy_income_movement('AMORTIZATION', 'Amortização')
    assert main._is_pluggy_income_movement('INTEREST', 'Credito', {'movementType': 'AMORTIZATION'})
    for kind in ('BUY', 'SELL', 'TAX', 'TRANSFER'):
        assert not main._is_pluggy_income_movement(kind, 'Amortização')


def test_investidor10_amortization_row_keeps_its_label():
    html = ('<h2>Histórico de dividendos RBRR11</h2><table><tr><td>Amortização</td>'
            '<td>02/12/2026</td><td>10/12/2026</td><td>2,203663</td></tr></table>')
    rows = market_overview.parse_favorite_asset_calculator_data(html, 'fii')['dividends']
    assert [row['type'] for row in rows] == ['amortizacao']
    assert rows[0]['value'] == 2.203663


def test_historical_fii_tickers_include_closed_pluggy_and_previous_provento_positions(monkeypatch):
    con = _amortization_db()
    con.execute(
        """INSERT INTO proventos_api
           (event_key,ticker,tipo_ativo,tipo_evento,data_com,data_pagamento,
            valor_por_ativo,quantidade,valor_total,remarks,status)
           VALUES('old-rbrr','RBRR11','fii','RENDIMENTO','2026-11-11',
                  '2026-11-18',0.59,13,7.67,'Investidor10','Pago')"""
    )
    # O snapshot do fundo liquidado não precisa estar ativo nem ter cotas atuais:
    # ele ainda é evidência histórica de que o ticker era um FII da carteira.
    con.execute(
        """INSERT INTO pluggy_position_snapshots
           VALUES('item-closed','investment-closed','PCIP11','FII',0,0,0,
                  '2026-12-27T10:00:00-03:00','2026-10-31T10:00:00-03:00')"""
    )
    con.execute(
        """INSERT INTO pluggy_investments
           (investment_id,item_id,code,investment_type,subtype,quantity,amount_original,
            balance,unit_value,status,raw_json,updated_at)
           VALUES('investment-2','item-2','VISC11','FUND','FII',0,0,0,0,'CLOSED','{}','')"""
    )
    con.commit()
    monkeypatch.setattr(main, 'db', lambda: con)

    assert main._historical_fii_tickers() == ['PCIP11', 'RBRR11', 'VISC11']
    con.close()


def test_investidor10_ticker_heading_format_parses_amortization():
    html = (
        '<h2>RBRR11 DIVIDENDOS</h2><table><tr><td>Amortização</td>'
        '<td>02/12/2026</td><td>10/12/2026</td><td>2,20366300</td></tr></table>'
    )
    rows = market_overview.parse_favorite_asset_calculator_data(html, 'fii')['dividends']
    assert [(row['type'], row['record_date'], row['paymentDate'], row['value'])
            for row in rows] == [('amortizacao', '2026-12-02', '2026-12-10', 2.203663)]


def test_paid_amortization_recovers_quantity_from_pluggy_snapshot(monkeypatch):
    con = _amortization_db()
    con.execute("INSERT INTO pluggy_items VALUES('item-1',1)")
    con.execute(
        """INSERT INTO pluggy_position_snapshots
           VALUES('item-1','investment-1','RBRR11','fii',13,1200,1200,
                  '2026-12-27T10:00:00-03:00','2026-10-31T10:00:00-03:00')"""
    )
    con.execute(
        """INSERT INTO proventos_api
           VALUES('rbrr11-amortization','RBRR11','fii','AMORTIZACAO',
                  '2026-12-02','2026-12-10',2.203663,0,0,
                  'Fonte oficial do evento e do valor por ativo: Investidor10.','A receber')"""
    )
    con.commit()
    monkeypatch.setattr(main, 'db', lambda: con)
    monkeypatch.setattr(main, 'position_quantity_on_date_details', lambda *_args: (
        0.0, 'sem saldo-base; quantidade depende do histórico de operações'
    ))

    added = main._with_official_amortizations([], as_of=date(2026, 12, 27))

    assert len(added) == 1
    assert added[0]['ticker'] == 'RBRR11'
    assert added[0]['data_com'] == '2026-12-02'
    assert added[0]['data_pagamento'] == '2026-12-10'
    assert added[0]['quantidade'] == 13
    assert added[0]['valor_por_ativo'] == 2.203663
    assert added[0]['valor_total'] == 28.65
    assert added[0]['status'] == 'Pago'
    assert added[0]['valores_estimados'] is True
    saved = con.execute(
        "SELECT quantidade,valor_total,status,remarks FROM proventos_api "
        "WHERE event_key='rbrr11-amortization'"
    ).fetchone()
    assert tuple(saved[:3]) == (13, 28.65, 'Pago')
    assert 'Quantidade estimada' in saved['remarks']
    con.close()


def test_paid_amortization_recovers_closed_position_from_previous_distribution(monkeypatch):
    con = _amortization_db()
    con.execute("INSERT INTO pluggy_items VALUES('item-1',1)")
    # O snapshot atual já mostra o fundo liquidado/zerado, embora o cotista
    # ainda tivesse 13 cotas na data-com da amortização.
    con.execute(
        """INSERT INTO pluggy_position_snapshots
           VALUES('item-1','investment-1','RBRR11','fii',0,1200,0,
                  '2026-12-27T10:00:00-03:00','2026-10-31T10:00:00-03:00')"""
    )
    con.executemany(
        """INSERT INTO proventos_api
           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        [
            ('rbrr11-rendimento-nov','RBRR11','fii','RENDIMENTO',
             '2026-11-11','2026-11-18',0.59,13,7.67,'brapi','Pago'),
            ('rbrr11-amortization','RBRR11','fii','AMORTIZACAO',
             '2026-12-02','2026-12-10',2.203663,0,0,
             'Fonte oficial do evento e do valor por ativo: Investidor10.','A receber'),
        ]
    )
    con.commit()
    monkeypatch.setattr(main, 'db', lambda: con)
    monkeypatch.setattr(main, 'position_quantity_on_date_details', lambda *_args: (
        0.0, 'sem saldo-base; quantidade depende do histórico de operações'
    ))

    added = main._with_official_amortizations([], as_of=date(2026, 12, 27))

    assert len(added) == 1
    assert added[0]['quantidade'] == 13
    assert added[0]['valor_total'] == 28.65
    saved = con.execute(
        "SELECT quantidade,valor_total FROM proventos_api "
        "WHERE event_key='rbrr11-amortization'"
    ).fetchone()
    assert tuple(saved) == (13, 28.65)
    con.close()


def test_pluggy_snapshot_reverses_trades_after_the_record_date():
    con = _amortization_db()
    con.execute("INSERT INTO pluggy_items VALUES('item-1',1)")
    con.execute(
        """INSERT INTO pluggy_position_snapshots
           VALUES('item-1','investment-1','RBRR11','fii',13,1200,1200,
                  '2026-12-27T10:00:00-03:00','2026-10-31T10:00:00-03:00')"""
    )
    con.executemany(
        """INSERT INTO pluggy_investment_transactions
           (transaction_id,item_id,investment_id,ticker,transaction_date,movement_type,quantity,raw_json)
           VALUES(?,?,?,?,?,?,?,?)""",
        [
            ('buy-after-record','item-1','investment-1','RBRR11','2026-12-05',
             'BUY',2,'{"type":"BUY","tradeDate":"2026-12-05T00:00:00Z","quantity":2}'),
            ('sell-after-record','item-1','investment-1','RBRR11','2026-12-08',
             'SELL',1,'{"type":"SELL","tradeDate":"2026-12-08T00:00:00Z","quantity":1}'),
        ]
    )
    con.commit()
    monkeypatch_db = main.db
    main.db = lambda: con
    try:
        quantity, method = main._pluggy_snapshot_quantity_on_date('RBRR11', '2026-12-02')
        assert quantity == 12
        assert 'fotografia Pluggy' in method
    finally:
        main.db = monkeypatch_db
        con.close()


def test_official_amortization_prefers_pluggy_credit_and_does_not_duplicate(monkeypatch):
    con = _amortization_db()
    con.execute("INSERT INTO pluggy_items VALUES('item-1',1)")
    con.execute(
        """INSERT INTO proventos_api
           VALUES('rbrr11-amortization','RBRR11','fii','AMORTIZACAO',
                  '2026-12-02','2026-12-10',2.203663,13,28.65,'Investidor10','Pago')"""
    )
    con.commit()
    monkeypatch.setattr(main, 'db', lambda: con)
    pluggy = [{
        'ticker': 'RBRR11','data_pagamento': '2026-12-10','valor_total': 28.65,
        'tipo_evento': 'RENDIMENTO','status': 'Pago'
    }]

    result = main._with_official_amortizations(pluggy, as_of=date(2026, 12, 27))

    assert result == pluggy
    con.close()


def test_official_amortization_only_counts_paid_events_with_recoverable_quantity(monkeypatch):
    con = _amortization_db()
    con.execute("INSERT INTO pluggy_items VALUES('item-1',1)")
    con.execute(
        """INSERT INTO pluggy_position_snapshots
           VALUES('item-1','investment-1','RBRR11','fii',13,1200,1200,
                  '2026-12-27T10:00:00-03:00','2026-10-31T10:00:00-03:00')"""
    )
    con.executemany(
        """INSERT INTO proventos_api
           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        [
            ('paid','RBRR11','fii','AMORTIZACAO','2026-12-02','2026-12-10',2.203663,0,0,'Investidor10','A receber'),
            ('future','RBRR11','fii','AMORTIZACAO','2027-01-05','2027-01-12',1.0,0,0,'Investidor10','A receber'),
            ('no-rate','AAAA11','fii','AMORTIZACAO','2026-12-02','2026-12-10',0,0,0,'Investidor10','A receber'),
        ]
    )
    con.commit()
    monkeypatch.setattr(main, 'db', lambda: con)
    monkeypatch.setattr(main, 'position_quantity_on_date_details', lambda *_args: (
        0.0, 'sem saldo-base; quantidade depende do histórico de operações'
    ))

    added = main._with_official_amortizations([], as_of=date(2026, 12, 27))

    assert [(row['ticker'], row['valor_total']) for row in added] == [('RBRR11', 28.65)]
    con.close()



def test_different_amortizations_for_same_fii_with_nearby_payment_dates_are_both_counted(monkeypatch):
    con = _amortization_db()
    con.executemany(
        """INSERT INTO proventos_api
           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        [
            ('rbrr-amort-1','RBRR11','fii','AMORTIZACAO',
             '2026-12-02','2026-12-10',2.20,10,22.00,'Investidor10','A receber'),
            ('rbrr-amort-2','RBRR11','fii','AMORTIZACAO',
             '2026-12-04','2026-12-12',1.50,10,15.00,'Investidor10','A receber'),
            ('rbrr-amort-3','RBRR11','fii','AMORTIZACAO',
             '2026-12-05','2026-12-13',1.10,20,22.00,'Investidor10','A receber'),
        ]
    )
    con.commit()
    monkeypatch.setattr(main, 'db', lambda: con)

    added = main._with_official_amortizations([], as_of=date(2026, 12, 27))

    assert len(added) == 3
    assert [(row['data_com'], row['data_pagamento'], row['quantidade'], row['valor_por_ativo'], row['valor_total']) for row in added] == [
        ('2026-12-02', '2026-12-10', 10, 2.20, 22.00),
        ('2026-12-04', '2026-12-12', 10, 1.50, 15.00),
        ('2026-12-05', '2026-12-13', 20, 1.10, 22.00),
    ]
    con.close()


def test_investidor10_amortization_does_not_duplicate_multiple_source_rows(monkeypatch):
    con = _amortization_db()
    con.execute("INSERT INTO pluggy_items VALUES('item-1',1)")
    con.execute(
        """INSERT INTO pluggy_position_snapshots
           VALUES('item-1','investment-1','RBRR11','fii',13,1200,1200,
                  '2026-12-27T10:00:00-03:00','2026-10-31T10:00:00-03:00')"""
    )
    con.executemany(
        """INSERT INTO proventos_api
           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        [
            ('investidor10','RBRR11','fii','AMORTIZACAO','2026-12-02','2026-12-10',2.203663,0,0,'Investidor10','A receber'),
            ('brapi','RBRR11','fii','AMORTIZACAO','2026-12-02','2026-12-10',2.203663,0,0,'brapi','A receber'),
        ]
    )
    con.commit()
    monkeypatch.setattr(main, 'db', lambda: con)
    monkeypatch.setattr(main, 'position_quantity_on_date_details', lambda *_args: (
        0.0, 'sem saldo-base; quantidade depende do histórico de operações'
    ))

    added = main._with_official_amortizations([], as_of=date(2026, 12, 27))

    assert len(added) == 1
    assert added[0]['valor_total'] == 28.65
    con.close()
