import io
from pathlib import Path
from openpyxl import Workbook
from werkzeug.datastructures import FileStorage
import app.main as m

SOURCE = Path(m.__file__).read_text(encoding='utf-8')

HDR = ['Entrada/Saída', 'Data', 'Movimentação', 'Produto', 'Instituição', 'Quantidade', 'Preço unitário', 'Valor da Operação']


def _upload(sheets):
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets:
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return FileStorage(stream=buf, filename='movimentacao.xlsx')


ROW = ['Credito', '19/12/2026', 'Transferência - Liquidação', 'ITSA4 - ITAUSA S.A.', 'XP', 10, 'R$ 10,00', 'R$ 100,00']


def _parse(f):
    with m.app.test_request_context('/'):
        return m._parse_b3_workbook(f)


def test_header_first_row():
    out = _parse(_upload([('Movimentação', [HDR, ROW])]))
    assert len(out) == 1 and out[0]['registro']['ticker'] == 'ITSA4'


def test_title_rows_nbsp_and_other_active_sheet():
    hdr = ['Entrada/Saída ', 'Data', 'Movimentação', 'Produto', 'Instituição', 'Quantidade', 'Preço\xa0unitário', 'Valor da Operação']
    out = _parse(_upload([('Capa', [['Relatório']]), ('Dados', [['Extrato B3'], [], hdr, ROW])]))
    assert len(out) == 1


def test_unknown_format_still_rejected():
    import pytest
    with pytest.raises(ValueError):
        _parse(_upload([('X', [['a', 'b'], [1, 2]])]))


def test_semantic_duplicate_matches_pluggy_op_with_different_price():
    import json
    with m.app.test_request_context('/'):
        con = m.db()
        con.execute("DELETE FROM operacoes WHERE ticker='ZZZZ3'")
        con.execute("INSERT INTO operacoes (ticker,tipo,lado,quantidade,preco,data,custos,status,detalhes) VALUES (?,?,?,?,?,?,?,?,?)",
                    ('ZZZZ3', 'acao', 'compra', 5, 10.05, '2026-12-19', 0, 'executada', json.dumps({'origem': 'Pluggy'})))
        con.commit()
        item = {'categoria': 'operacao', 'registro': {'ticker': 'ZZZZ3', 'tipo': 'acao', 'lado': 'compra',
                'quantidade': 5, 'preco': 10.0, 'data': '2026-12-19'}}
        assert m._b3_semantic_duplicate(item)
        item['registro']['quantidade'] = 6
        assert not m._b3_semantic_duplicate(item)
        con.execute("DELETE FROM operacoes WHERE ticker='ZZZZ3'"); con.commit()


def test_wrong_dimension_ref_a1_still_reads_all_columns():
    import zipfile, re
    src = _upload([('Movimentação', [HDR, ROW])])
    raw = src.stream.read()
    zin = zipfile.ZipFile(io.BytesIO(raw))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zout:
        for n in zin.namelist():
            data = zin.read(n)
            if n.startswith('xl/worksheets/sheet'):
                data = re.sub(rb'<dimension ref="[^"]*"/>', b'<dimension ref="A1"/>', data)
            zout.writestr(n, data)
    out.seek(0)
    parsed = _parse(FileStorage(stream=out, filename='m.xlsx'))
    assert len(parsed) == 1


def test_ticker_is_first_token_even_when_fund_name_has_dashes():
  with m.app.test_request_context('/'):
    assert m._b3_asset('MXRF11 - MAXI RENDA FDO INV IMOB - FII')[0] == 'MXRF11'
    assert m._b3_asset('KNSC11 - KINEA SECURITIES FDO. DE INV. IMOB. - FII')[0] == 'KNSC11'
    assert m._b3_asset('CPTS11 - CAPITANIA SECURITIES II FUNDO')[0] == 'CPTS11'


def test_subscription_rights_are_not_imported_as_assets():
    for product in ('MXRF12 - MAXI RENDA FDO INV IMOB - FII', 'BBDC2 - BANCO BRADESCO S/A', 'XPML12 - XP MALLS FDO INV IMOB FII'):
        assert m._b3_asset(product)[0] == ''


def test_fingerprints_do_not_depend_on_row_position():
    r1 = ['Credito', '19/12/2026', 'Transferência - Liquidação', 'MXRF11 - MAXI RENDA FDO INV IMOB - FII', 'XP', 3, 'R$ 9,00', 'R$ 27,00']
    junk = ['Credito', '18/12/2026', 'Transferência - Liquidação', 'ITSA4 - ITAUSA', 'XP', 1, 10, 10]
    a = _parse(_upload([('M', [HDR, r1, r1])]))
    b = _parse(_upload([('M', [HDR, junk, r1, r1])]))
    fa = [x['fingerprint'] for x in a]
    fb = [x['fingerprint'] for x in b if x['registro']['ticker'] == 'MXRF11']
    assert fa == fb and len(set(fa)) == 2


def test_duplicate_matching_consumes_each_existing_record_once():
    import json
    with m.app.test_request_context('/'):
        con = m.db()
        con.execute("DELETE FROM operacoes WHERE ticker='ZZZZ3'")
        con.execute("INSERT INTO operacoes (ticker,tipo,lado,quantidade,preco,data,custos,status,detalhes) VALUES ('ZZZZ3','acao','compra',5,10,'2026-12-19',0,'executada','{}')")
        con.commit()
        item = {'categoria': 'operacao', 'registro': {'ticker': 'ZZZZ3', 'tipo': 'acao', 'lado': 'compra',
                'quantidade': 5, 'preco': 10.0, 'data': '2026-12-19'}}
        used = set()
        assert m._b3_semantic_duplicate(item, used)
        assert not m._b3_semantic_duplicate(item, used)   # segunda execução igual é nova
        con.execute("DELETE FROM operacoes WHERE ticker='ZZZZ3'"); con.commit()



def test_b3_ambiguous_11_ticker_is_not_guessed_as_etf(monkeypatch):
    monkeypatch.setattr(m, "_brapi_asset_type_for_ticker", lambda ticker: "")
    assert m._b3_asset("ABCD11 - INSTRUMENTO SEM CLASSE")[1] == "outros"
    assert m._b3_asset("ABCD11 - FUNDO IMOBILIARIO FII")[1] == "fii"
    assert m._b3_asset("ABCD11 - ETF DE INDICE")[1] == "etf"


def test_deleting_b3_batch_releases_pluggy_operation_and_provento_links():
    import ast
    import json
    import sqlite3
    from flask import Flask, jsonify

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE b3_import_lotes(id TEXT PRIMARY KEY,arquivo TEXT,importado_em TEXT,operacoes INTEGER,proventos INTEGER);
        CREATE TABLE b3_importados(id INTEGER PRIMARY KEY,lote_id TEXT,categoria TEXT,registro_id INTEGER);
        CREATE TABLE operacoes(id INTEGER PRIMARY KEY,detalhes TEXT);
        CREATE TABLE proventos(id INTEGER PRIMARY KEY,ticker TEXT,valor_total REAL,data TEXT);
        CREATE TABLE pluggy_investment_transactions(
            transaction_id TEXT PRIMARY KEY,import_state TEXT,imported_operation_id INTEGER,import_reason TEXT
        );
        CREATE TABLE pluggy_imported_events(
            external_id TEXT PRIMARY KEY,event_type TEXT,target_id INTEGER,import_state TEXT
        );
    """)
    con.execute("INSERT INTO b3_import_lotes VALUES('batch-1','b3.xlsx','2026-12-19',1,1)")
    con.execute("INSERT INTO operacoes VALUES(10,?)", ('{"origem":"Importação B3"}',))
    con.execute("INSERT INTO proventos VALUES(20,'PETR4',10,'2026-12-19')")
    con.execute("INSERT INTO b3_importados(lote_id,categoria,registro_id) VALUES('batch-1','operacao',10)")
    con.execute("INSERT INTO b3_importados(lote_id,categoria,registro_id) VALUES('batch-1','provento',20)")
    con.execute("INSERT INTO pluggy_investment_transactions VALUES('tx-op','matched_existing',10,'')")
    con.execute("INSERT INTO pluggy_investment_transactions VALUES('tx-div','imported_provento',NULL,'')")
    con.execute("INSERT INTO pluggy_imported_events VALUES('tx-div','provento',20,'imported')")
    con.commit()

    app = Flask("b3-batch-delete-test")
    invalidations = []
    namespace = {
        "app": app,
        "db": lambda: con,
        "jsonify": jsonify,
        "clear_seed_snapshot_when_empty": lambda: None,
        "_invalidate_operation_dashboard_snapshot": lambda _con=None: invalidations.append(True),
    }
    node = next(item for item in ast.parse(SOURCE).body
                if isinstance(item, ast.FunctionDef) and item.name == "excluir_lote_b3")
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    with app.test_request_context("/api/importar-b3/lotes/batch-1", method="DELETE"):
        response = namespace["excluir_lote_b3"]("batch-1")
    body = response.get_json()
    assert body["ok"] is True and body["operacoes"] == 1 and body["proventos"] == 1
    assert invalidations == [True]
    assert tuple(con.execute(
        "SELECT import_state,imported_operation_id FROM pluggy_investment_transactions WHERE transaction_id='tx-op'"
    ).fetchone()) == ("imported_only", None)
    assert tuple(con.execute(
        "SELECT import_state,imported_operation_id FROM pluggy_investment_transactions WHERE transaction_id='tx-div'"
    ).fetchone()) == ("imported_only", None)
    assert tuple(con.execute(
        "SELECT target_id,import_state FROM pluggy_imported_events WHERE external_id='tx-div'"
    ).fetchone()) == (None, "pending")
    con.close()

def test_semantic_duplicate_matches_pluggy_with_settlement_date_and_small_quantity_difference():
    import json
    with m.app.test_request_context('/'):
        con = m.db()
        con.execute("DELETE FROM operacoes WHERE ticker='ZZZZ3'")
        con.execute(
            "INSERT INTO operacoes (ticker,tipo,lado,quantidade,preco,data,custos,status,detalhes) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            ('ZZZZ3', 'acao', 'compra', 1000.2, 0.50, '2026-12-19', 0, 'executada',
             json.dumps({'origem': 'Pluggy', 'pluggy_transaction_id': 'tx-b3-match'}))
        )
        con.commit()
        item = {'categoria': 'operacao', 'registro': {
            'ticker': 'ZZZZ3', 'tipo': 'acao', 'lado': 'compra',
            'quantidade': 1000, 'preco': 0.52, 'data': '2026-12-21'
        }}
        assert m._b3_semantic_duplicate(item)
        con.execute("DELETE FROM operacoes WHERE ticker='ZZZZ3'")
        con.commit()


def test_reconcile_existing_pluggy_b3_duplicates_accepts_unit_price_match(monkeypatch):
    import json
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE operacoes(
            id INTEGER PRIMARY KEY,ticker TEXT,tipo TEXT,lado TEXT,quantidade REAL,
            preco REAL,data TEXT,custos REAL,status TEXT,data_registro TEXT,
            data_execucao TEXT,detalhes TEXT
        );
        CREATE TABLE pluggy_investment_transactions(
            transaction_id TEXT PRIMARY KEY,import_state TEXT,imported_operation_id INTEGER,updated_at TEXT
        );
        CREATE TABLE pluggy_items(item_id TEXT PRIMARY KEY,active INTEGER);
    """)
    pluggy_details = json.dumps({
        'origem': 'Pluggy', 'pluggy_transaction_id': 'tx-1', 'item_id': 'item-1'
    })
    b3_details = json.dumps({'origem': 'Importação B3'}, ensure_ascii=False)
    con.execute(
        "INSERT INTO operacoes VALUES(1,'ZZZZ3','acao','compra',1000.2,0.50,'2026-12-19',0,'executada','2026-12-19','2026-12-19T10:00:00-03:00',?)",
        (pluggy_details,)
    )
    con.execute(
        "INSERT INTO operacoes VALUES(2,'ZZZZ3','acao','compra',1000,0.52,'2026-12-21',0,'executada','2026-12-21','2026-12-21T10:00:00-03:00',?)",
        (b3_details,)
    )
    con.execute("INSERT INTO pluggy_items VALUES('item-1',1)")
    con.execute("INSERT INTO pluggy_investment_transactions VALUES('tx-1','imported_operation',1,'')")
    con.commit()

    monkeypatch.setattr(m, "db", lambda: con)
    try:
        with m.app.app_context():
            removed = m._reconcile_existing_pluggy_b3_duplicates('item-1')
        assert removed == 1
        assert con.execute("SELECT id FROM operacoes").fetchone()[0] == 2
        assert tuple(con.execute(
            "SELECT import_state,imported_operation_id FROM pluggy_investment_transactions WHERE transaction_id='tx-1'"
        ).fetchone()) == ('matched_existing', 2)
    finally:
        con.close()
