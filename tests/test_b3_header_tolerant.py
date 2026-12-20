import io
from openpyxl import Workbook
from werkzeug.datastructures import FileStorage
import app.main as m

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
