from pathlib import Path

import pytest

from app import main as app_wallet

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')


@pytest.fixture
def wallet(tmp_path, monkeypatch):
    monkeypatch.setattr(app_wallet, 'active_db_path', lambda *a, **k: tmp_path / 'carteira.db')
    with app_wallet.app.test_request_context():
        app_wallet.init_db()
        yield app_wallet


def test_declaracao_separa_minimos_fichas_e_isencao(wallet):
    con = wallet.db()
    ops = [
        ('PETR4', 'acao', 'compra', 100, 30, '2024-05-10'),
        ('PETR4', 'acao', 'venda', 50, 40, '2025-03-10'),
        ('VALE3', 'acao', 'compra', 5, 60, '2025-02-01'),
        ('HGLG11', 'fii', 'compra', 1, 150, '2025-02-01'),
        ('BTC', 'cripto', 'compra', 0.001, 300000, '2025-02-01'),
        ('LCI BANCO', 'renda_fixa', 'compra', 1, 500, '2025-02-01'),
        ('MXRF11', 'fii', 'compra', 100, 10, '2026-01-05'),
    ]
    con.executemany(
        'INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data) VALUES(?,?,?,?,?,?)', ops)
    con.commit()
    data = wallet.build_irpf_declaration(2025)

    assets = {a['ticker']: a for a in data['bens']}
    assert 'MXRF11' not in assets
    assert (assets['PETR4']['grupo'], assets['PETR4']['codigo']) == ('03', '01')
    assert assets['PETR4']['valor_anterior'] == 3000 and assets['PETR4']['valor_atual'] == 1500
    assert assets['PETR4']['declarar'] is True
    assert assets['VALE3']['declarar'] is False
    assert assets['HGLG11']['declarar'] is True and assets['HGLG11']['codigo'] == '03'
    assert assets['BTC']['declarar'] is False and assets['BTC']['codigo'] == '01'
    assert assets['LCI BANCO']['codigo'] == '03' and assets['LCI BANCO']['grupo'] == '04'
    assert data['vendas'][0]['isento'] == 500 and data['vendas'][0]['tributavel'] == 0
    assert data['resumo']['isentos'] == 500


@pytest.mark.parametrize('kind,category,expected', [
    ('acao', 'DIVIDENDO', ('isento', '09')),
    ('acao', 'JCP', ('exclusiva', '10')),
    ('fii', 'RENDIMENTO', ('isento', '26')),
    ('acao', 'RENDIMENTO', ('exclusiva', '06')),
    ('bdr', 'DIVIDENDO', ('conferir', '—')),
    ('acao', 'PROVENTO', ('conferir', '—')),
])
def test_ficha_dos_rendimentos(wallet, kind, category, expected):
    assert wallet._irpf_classify_income('XPTO3', kind, category)[:2] == expected


def test_minimos_nas_fronteiras(wallet):
    fii = wallet._irpf_classify_asset('HGLG11', 'fii')
    share = wallet._irpf_classify_asset('PETR4', 'acao')
    assert not wallet._irpf_reaches_minimum(140, fii)
    assert wallet._irpf_reaches_minimum(140.01, fii)
    assert wallet._irpf_reaches_minimum(1000, share)
    assert not wallet._irpf_reaches_minimum(999.99, share)


def test_pagina_fica_logo_depois_de_rankings():
    nav = HTML[HTML.index('<nav class="nav"'):HTML.index('</nav>', HTML.index('<nav class="nav"'))]
    assert nav.index('data-page="rankings"') < nav.index('data-page="imposto"')
    assert HTML.count('id="page-imposto"') == 1
    assert "if(name==='imposto')loadIRDeclaration" in HTML


def test_template_continua_renderizando():
    # "{#" abre comentário no Jinja e derruba a página inteira com erro 500.
    app_wallet.app.jinja_env.parse(HTML)


def test_venda_sem_compra_registrada_conta_no_limite_e_e_avisada(wallet):
    con = wallet.db()
    con.executemany(
        'INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data) VALUES(?,?,?,?,?,?)', [
            ('PETR4', 'acao', 'compra', 100, 30, '2024-05-10'),
            ('PETR4', 'acao', 'venda', 100, 40, '2025-03-10'),
            # Venda sem nenhuma compra no app: passa o mês do limite de R$ 20 mil.
            ('VALE3', 'acao', 'venda', 1000, 50, '2025-03-11'),
        ])
    con.commit()
    data = wallet.build_irpf_declaration(2025)
    assert data['vendas'][0]['isento'] == 0
    assert data['vendas'][0]['tributavel'] == 1000
    assert data['vendas_sem_compra'] == ['VALE3']
    assert data['criterios'][2]['valor'] == 54000
