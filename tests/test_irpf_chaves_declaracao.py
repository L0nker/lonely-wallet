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


def test_lancamentos_manuais_recebem_codigo_conforme_a_natureza(wallet):
    _lancar(wallet, 'Companhia A', 100.00, 'Dividendos', 'isento')
    _lancar(wallet, 'Banco B', 80.00, 'Rendimentos de LCI', 'isento')
    _lancar(wallet, 'Fundo C', 60.00, 'Rendimentos de FII', 'isento')
    _lancar(wallet, 'Companhia D', 40.00, 'JCP', 'exclusiva')
    _lancar(wallet, 'Banco E', 30.00, 'Rendimentos de CDB', 'exclusiva')
    _lancar(wallet, 'Empresa F', 20.00, 'Participação nos lucros (PLR)', 'exclusiva')
    _lancar(wallet, 'Instituição G', 10.00, 'Prêmio de capitalização', 'exclusiva')

    declaration = wallet.build_irpf_declaration(2025)
    by_source = {row['fonte']: row['codigo'] for row in declaration['rendimentos']}

    assert by_source == {
        'Companhia A': '09',
        'Banco B': '12',
        'Fundo C': '26',
        'Companhia D': '10',
        'Banco E': '06',
        'Empresa F': '11',
        'Instituição G': '99',
    }



def test_debenture_manual_so_recebe_codigo_12_quando_incentivada(wallet):
    classify = app_wallet._irpf_manual_income_code
    assert classify('isento', 'Debênture Incentivada') == '12'
    assert classify('isento', 'Debênture de Infraestrutura (Lei 12.431)') == '12'
    assert classify('isento', 'Debênture comum') == '06'
    assert classify('isento', 'Debênture de Infraestrutura (Lei 14.801)') == '06'


def test_irpf_manual_code_classifier_normalizes_accents_and_case(wallet):
    classify = wallet._irpf_manual_income_code
    assert classify('isento', 'LUCROS E DIVIDENDOS') == '09'
    assert classify('isento', 'Rendimento de Poupança') == '12'
    assert classify('exclusiva', 'Juros sobre Capital Próprio') == '10'
    assert classify('exclusiva', 'Décimo Terceiro Salário') == '01'
    assert classify('exclusiva', 'Outros juros') == '06'
