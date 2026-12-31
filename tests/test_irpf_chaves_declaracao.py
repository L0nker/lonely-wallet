import pytest

from app import main as app_wallet


@pytest.fixture
def wallet(tmp_path, monkeypatch):
    monkeypatch.setattr(app_wallet, 'active_db_path', lambda *a, **k: tmp_path / 'carteira.db')
    with app_wallet.app.test_request_context():
        app_wallet.init_db()
        yield app_wallet


def _lancar(wallet, fonte, valor, natureza='Juros', grupo='exclusiva'):
    wallet.db().execute(
        'INSERT INTO irpf_lancamentos(grupo,natureza,fonte_pagadora,documento,valor,data,observacoes) '
        "VALUES(?,?,?,'',?,'2025-06-10','')", (grupo, natureza, fonte, valor))
    wallet.db().commit()


def test_lancamentos_da_mesma_fonte_viram_um_item_so(wallet):
    # Duas linhas com a mesma chave nunca ficavam marcadas juntas como declaradas.
    _lancar(wallet, 'Banco X', 100.10, 'Juros de CDB')
    _lancar(wallet, 'Banco X', 50.20, 'Juros de CDB')
    _lancar(wallet, 'Banco X', 10, 'Outros juros')
    data = wallet.build_irpf_declaration(2025)
    linhas = [r for r in data['rendimentos'] if r['fonte'] == 'Banco X']
    assert len(linhas) == 1
    assert linhas[0]['valor'] == 160.30
    assert 'Juros de CDB' in linhas[0]['ficha'] and linhas[0]['ficha'].count('Juros de CDB') == 1
    assert 'Outros juros' in linhas[0]['ficha']
    assert data['resumo']['exclusivos'] == 160.30


def test_fonte_pagadora_longa_pode_ser_marcada_como_declarada(wallet):
    chave = 'rend|exclusiva|12|' + 'N' * 160
    with wallet.app.test_request_context(method='PUT', json={'ano': 2025, 'chave': chave, 'valor': 1, 'declarado': True}):
        response = wallet.irpf_declarados()
    assert getattr(response, 'status_code', None) == 200
