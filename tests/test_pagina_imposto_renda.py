from pathlib import Path

from datetime import date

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
    ('acao', 'DIVIDENDO', ('isento', '09', False)),
    ('acao', 'JCP', ('exclusiva', '10', False)),
    ('acao', 'RENDIMENTO', ('exclusiva', '06', False)),
    ('acao', 'PROVENTO', ('isento', '09', True)),
    ('fii', 'PROVENTO', ('isento', '99', False)),
    ('etf', 'PROVENTO', ('exclusiva', '06', False)),
    ('bdr', 'DIVIDENDO', ('carne_leao', 'Carnê-Leão', False)),
    ('reit', 'PROVENTO', ('exterior', 'Lei 14.754', False)),
])
def test_ficha_dos_rendimentos(wallet, kind, category, expected):
    group, code, label, estimated = wallet._irpf_classify_income('XPTO3', kind, category)
    assert (group, code, estimated) == expected
    assert 'onfir' not in label and code not in ('', '—')


@pytest.mark.parametrize('ticker,category,expected', [
    ('PETR4', '', 'acao'), ('AAPL34', '', 'bdr'), ('MXRF11', 'RENDIMENTO', 'fii'),
    ('TAEE11', 'DIVIDENDO', 'acao'), ('CDB BANCO', '', 'renda_fixa'),
])
def test_classe_vazia_e_deduzida_pelo_codigo(wallet, ticker, category, expected):
    assert wallet._irpf_resolve_kind(ticker, 'outros', category) == expected


@pytest.mark.parametrize('today,year', [
    (date(2027, 1, 1), 2026), (date(2027, 5, 31), 2026),
    (date(2027, 6, 1), 2027), (date(2027, 12, 31), 2027),
])
def test_ano_aberto_por_padrao(wallet, today, year):
    assert wallet._irpf_default_year(today) == year


def test_pagina_abre_no_ano_padrao(wallet):
    year = wallet._irpf_default_year(wallet.datetime.now(wallet.TZ).date())
    with wallet.app.test_request_context('/api/irpf/declaracao'):
        assert wallet.irpf_declaracao().get_json()['ano'] == year
    assert "if(name==='imposto')loadIRDeclaration();" in HTML


def test_regime_de_lci_lca_em_2027_respeita_emissao_e_integralizacao(wallet):
    con = wallet.db()
    def purchase(ticker, day, details):
        con.execute(
            "INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,detalhes) "
            "VALUES(?,'renda_fixa','compra',1,100,?,0,'executada',?)",
            (ticker, day, __import__('json').dumps(details))
        )
    purchase('LCA ANTIGA', '2026-12-31', {'titulo': 'LCA'})
    purchase('LCA NOVA', '2027-01-02', {'titulo': 'LCA'})
    purchase('LCI SECUNDARIA', '2027-01-10', {
        'titulo': 'LCI', 'data_emissao': '2026-12-20', 'data_integralizacao': '2026-12-22'
    })
    purchase('CRI NOVO', '2027-01-15', {
        'titulo': 'CRI', 'data_emissao': '2027-01-14', 'data_integralizacao': '2027-01-15'
    })
    con.commit()

    assert wallet._irpf_is_exempt_fixed_income('LCA ANTIGA', 2027) is True
    assert wallet._irpf_is_exempt_fixed_income('LCA NOVA', 2027) is False
    assert wallet._irpf_is_exempt_fixed_income('LCI SECUNDARIA', 2027) is True
    assert wallet._irpf_is_exempt_fixed_income('CRI NOVO', 2027) is False
    assert wallet._irpf_classify_income('LCA ANTIGA', 'renda_fixa', 'RENDIMENTO', 2027)[:2] == ('isento', '12')
    assert wallet._irpf_classify_income('LCA NOVA', 'renda_fixa', 'RENDIMENTO', 2027)[:2] == ('exclusiva', '06')
    assert wallet._irpf_classify_asset('LCA NOVA', 'renda_fixa', 2027)['codigo'] == '02'



@pytest.mark.parametrize('ticker', ['CDCA BANCO', 'LH BANCO', 'CDA ARMAZEM', 'WA ARMAZEM', 'LCD BANCO'])
def test_cdca_lh_e_lcd_permanecem_isentos_no_irpf(ticker, wallet):
    assert wallet._irpf_resolve_kind(ticker, 'outros') == 'renda_fixa'
    assert wallet._irpf_is_exempt_fixed_income(ticker, 2027) is True
    group, code, _label, estimated = wallet._irpf_classify_income(
        ticker, 'renda_fixa', 'RENDIMENTO', 2027
    )
    assert (group, code, estimated) == ('isento', '12', False)
    asset = wallet._irpf_classify_asset(ticker, 'renda_fixa', 2027)
    assert (asset['grupo'], asset['codigo']) == ('04', '03')


def test_rendimentos_manuais_de_titulos_isentos_usam_codigo_12(wallet):
    for nature in ('Letra Hipotecária', 'Certificado de Depósito Agropecuário', 'Warrant Agropecuário', 'Debênture Incentivada'):
        assert wallet._irpf_manual_income_code('isento', nature) == '12'




@pytest.mark.parametrize('ticker', [
    'DEBENTURE INCENTIVADA', 'DEBENTURE LEI 12431'
])
def test_debenture_incentivada_permanece_isenta_no_irpf(ticker, wallet):
    assert wallet._irpf_resolve_kind(ticker, 'outros') == 'renda_fixa'
    assert wallet._irpf_is_exempt_fixed_income(ticker, 2027) is True
    assert wallet._irpf_classify_income(ticker, 'renda_fixa', 'RENDIMENTO', 2027)[:2] == ('isento', '12')
    assert wallet._irpf_classify_asset(ticker, 'renda_fixa', 2027)['codigo'] == '03'



def test_debenture_infraestrutura_lei_14801_e_tributavel(wallet):
    ticker = 'DEBENTURE INFRAESTRUTURA LEI 14801'
    assert wallet._irpf_resolve_kind(ticker, 'outros') == 'renda_fixa'
    assert wallet._irpf_is_exempt_fixed_income(ticker, 2027) is False
    assert wallet._irpf_classify_income(ticker, 'renda_fixa', 'RENDIMENTO', 2027)[:2] == ('exclusiva', '06')
    assert wallet._irpf_classify_asset(ticker, 'renda_fixa', 2027)['codigo'] == '02'


def test_debenture_comum_continua_tributavel(wallet):
    assert wallet._irpf_is_exempt_fixed_income('DEBENTURE BANCO', 2027) is False
    assert wallet._irpf_classify_income('DEBENTURE BANCO', 'renda_fixa', 'RENDIMENTO', 2027)[:2] == ('exclusiva', '06')
    assert wallet._irpf_classify_asset('DEBENTURE BANCO', 'renda_fixa', 2027)['codigo'] == '02'


@pytest.mark.parametrize('ticker', ['POUPANÇA BANCO', 'POUPANCA BANCO'])
def test_poupanca_usa_codigo_de_bem_04_01_e_rendimento_isento_12(ticker, wallet):
    assert wallet._irpf_resolve_kind(ticker, 'outros') == 'renda_fixa'
    assert wallet._irpf_is_exempt_fixed_income(ticker, 2027) is True
    group, code, _label, estimated = wallet._irpf_classify_income(
        ticker, 'renda_fixa', 'RENDIMENTO', 2027
    )
    assert (group, code, estimated) == ('isento', '12', False)
    asset = wallet._irpf_classify_asset(ticker, 'renda_fixa', 2027)
    assert (asset['grupo'], asset['codigo']) == ('04', '01')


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


def test_day_trade_nao_entra_na_isencao_nem_mistura_o_custo(wallet):
    con = wallet.db()
    con.executemany(
        'INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data) VALUES(?,?,?,?,?,?)', [
            ('PETR4', 'acao', 'compra', 100, 10, '2025-01-10'),
            ('PETR4', 'acao', 'compra', 100, 20, '2025-03-10'),
            ('PETR4', 'acao', 'venda', 100, 21, '2025-03-10'),
        ])
    con.commit()
    data = wallet.build_irpf_declaration(2025)
    month = data['vendas'][0]
    monthly = next(line for line in data['mensal']['comuns'] if line['mes'] == '2025-03')
    assert (month['resultado'], month['isento'], month['tributavel']) == (100, 0, 0)
    assert month['resultado_day_trade'] == 100
    assert monthly['base'] == 0 and monthly['day_trade_base'] == 100
    assert monthly['day_trade_imposto'] == 20 and monthly['imposto'] == 20
    assert 'Day trade separado' in month['situacao']
    assert data['bens'][0]['valor_atual'] == 1000


def test_mes_misto_mantem_base_comum_e_apura_day_trade_separadamente(wallet):
    con = wallet.db()
    con.executemany(
        'INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data) VALUES(?,?,?,?,?,?)', [
            ('PETR4', 'acao', 'compra', 3000, 10, '2025-01-10'),
            ('PETR4', 'acao', 'compra', 100, 20, '2025-03-10'),
            ('PETR4', 'acao', 'venda', 100, 21, '2025-03-10'),
            ('PETR4', 'acao', 'venda', 2000, 11.5, '2025-03-10'),
        ])
    con.commit()
    data = wallet.build_irpf_declaration(2025)
    month = data['vendas'][0]
    monthly = next(line for line in data['mensal']['comuns'] if line['mes'] == '2025-03')
    assert month['resultado'] == 3100
    assert month['resultado_comum'] == 3000
    assert month['resultado_day_trade'] == 100
    assert month['isento'] == 0 and month['tributavel'] == 3000
    assert monthly['base'] == 3000 and monthly['imposto_comum'] == 450
    assert monthly['day_trade_base'] == 100 and monthly['day_trade_imposto'] == 20
    assert monthly['imposto'] == 470 and monthly['darf'] == 470
    assert data['criterios'][3]['valor'] == 3100


def test_prejuizo_day_trade_nao_compensa_operacao_comum_em_ano_seguinte(wallet):
    con = wallet.db()
    con.executemany(
        'INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data) VALUES(?,?,?,?,?,?)', [
            ('PETR4', 'acao', 'compra', 100, 20, '2025-03-10'),
            ('PETR4', 'acao', 'venda', 100, 18, '2025-03-10'),
            ('PETR4', 'acao', 'compra', 3000, 10, '2026-01-10'),
            ('PETR4', 'acao', 'compra', 100, 20, '2026-02-10'),
            ('PETR4', 'acao', 'venda', 100, 21, '2026-02-10'),
            ('PETR4', 'acao', 'venda', 2000, 11.5, '2026-02-10'),
        ])
    con.commit()
    data = wallet.build_irpf_declaration(2026)
    monthly = next(line for line in data['mensal']['comuns'] if line['mes'] == '2026-02')
    assert monthly['resultado'] == 3000
    assert monthly['base'] == 3000 and monthly['imposto_comum'] == 450
    assert monthly['resultado_day_trade'] == 100
    assert monthly['day_trade_acumulado'] == -200
    assert monthly['day_trade_base'] == 0
    assert monthly['day_trade_compensar'] == -100
    assert monthly['day_trade_imposto'] == 0


def test_regras_irpf_2027_informam_nova_tributacao_e_transicao_dos_titulos(wallet):
    rules = wallet._irpf_rules(2027, date(2026, 12, 31))
    text = ' '.join(rules['itens'])
    assert '5%' in text
    assert '01/01/2027' in text
    assert '31/12/2026' in text
    assert 'mercado secundário' in text
    assert rules['desatualizada'] is True
    assert rules['limites_provisorios'] is True

@pytest.mark.parametrize('year,today,expected', [
    (2025, '2026-12-30', False), (2026, '2026-12-30', False),
    (2026, '2027-03-01', True), (2027, '2027-01-02', True),
])

def test_aviso_de_regras_desatualizadas(wallet, year, today, expected):
    rules = wallet._irpf_rules(year, wallet.date.fromisoformat(today))
    assert rules['desatualizada'] is expected and rules['itens']


def test_troca_de_ticker_nao_vira_day_trade(wallet):
    con = wallet.db()
    conversion = '{"origem":"EventoCorporativo","conversao":true}'
    con.executemany(
        'INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,detalhes) VALUES(?,?,?,?,?,?,?)', [
            ('NOVO3', 'acao', 'compra', 100, 10, '2025-03-10', conversion),
            ('NOVO3', 'acao', 'venda', 100, 12, '2025-03-10', '{}'),
        ])
    con.commit()
    month = wallet.build_irpf_declaration(2025)['vendas'][0]
    assert month['isento'] == 200 and 'day trade' not in month['situacao']


def test_marcacao_de_declarado_e_salva_por_ano(wallet):
    def put(body):
        with wallet.app.test_request_context('/api/irpf/declarados', method='PUT', json=body):
            result = wallet.irpf_declarados()
        return result[1] if isinstance(result, tuple) else result.status_code

    mark = {'ano': 2025, 'chave': 'bem|PETR4', 'valor': 3000, 'declarado': True}
    assert put(mark) == 200
    assert wallet.build_irpf_declaration(2025)['declarados'] == {'bem|PETR4': 3000}
    assert wallet.build_irpf_declaration(2026)['declarados'] == {}
    assert put({**mark, 'declarado': False}) == 200
    assert wallet.build_irpf_declaration(2025)['declarados'] == {}
    for bad in ({**mark, 'ano': '2025'}, {**mark, 'chave': 'x'}, {**mark, 'declarado': 'sim'},
                {**mark, 'valor': 'abc'}, [1]):
        assert put(bad) == 400


def test_pagina_mantem_topicos_de_obrigatoriedade_e_regras_fora_do_filtro():
    # Os painéis e atalhos continuam disponíveis, mas os itens não aparecem no seletor.
    filter_start = HTML.index('<select id="irView"')
    filter_end = HTML.index('</select>', filter_start)
    filter_html = HTML[filter_start:filter_end]
    assert 'value="obrigado"' not in filter_html
    assert 'value="regras"' not in filter_html
    assert 'data-ir-view="obrigado"' in HTML
    assert 'data-ir-view="regras"' in HTML
    assert "Sou obrigado a declarar?" in HTML
    assert "Regras aplicadas" in HTML
    assert 'id="irCriteria"' in HTML
    assert 'id="irRules"' in HTML
    assert "document.getElementById('irCriteria')" in HTML
    assert "document.getElementById('irRules')" in HTML


def test_linhas_do_irpf_tem_titulo_a_esquerda_e_acoes_a_direita():
    assert '.ir-row{display:flex;align-items:center;flex-wrap:wrap;' in HTML
    assert '.ir-row>b{flex:999 1 220px;' in HTML
    assert '.ir-row-actions{display:flex;flex:1 0 auto;' in HTML

def test_irpf_debenture_classification_uses_contract_law_metadata(wallet, monkeypatch):
    import json

    ticker = 'DEBENTURE INCENTIVADA'
    wallet.db().execute(
        "INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,detalhes) "
        "VALUES(?,'renda_fixa','compra',1,1000,'2026-02-10',0,'executada',?)",
        (ticker, json.dumps({'titulo': 'Debênture Incentivada', 'lei': 'Lei 14.801/2024'}))
    )
    wallet.db().commit()
    monkeypatch.setattr(wallet, '_received_proventos_records', lambda: [{
        'ticker': ticker, 'data_pagamento': '2026-06-15', 'tipo_evento': 'RENDIMENTO',
        'valor_total': 50.0, 'tipo_ativo': 'renda_fixa',
    }])

    declaration = wallet.build_irpf_declaration(2026)
    asset = next(row for row in declaration['bens'] if row['ticker'] == ticker)
    income = next(row for row in declaration['rendimentos'] if row['fonte'] == ticker)

    assert asset['grupo'] == '04' and asset['codigo'] == '02'
    assert income['grupo'] == 'exclusiva' and income['codigo'] == '06'



def test_prejuizo_comum_nao_compensa_ganho_de_day_trade(wallet):
    con = wallet.db()
    con.executemany(
        'INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data) VALUES(?,?,?,?,?,?)', [
            ('PETR4', 'acao', 'compra', 100, 20, '2024-03-10'),
            ('PETR4', 'acao', 'venda', 100, 18, '2025-03-10'),
            ('PETR4', 'acao', 'compra', 100, 20, '2026-02-10'),
            ('PETR4', 'acao', 'venda', 100, 21, '2026-02-10'),
        ])
    con.commit()
    data = wallet.build_irpf_declaration(2026)
    monthly = next(line for line in data['mensal']['comuns'] if line['mes'] == '2026-02')
    assert monthly['acumulado'] == -200
    assert monthly['base'] == 0 and monthly['imposto_comum'] == 0
    assert monthly['resultado_day_trade'] == 100
    assert monthly['day_trade_base'] == 100 and monthly['day_trade_imposto'] == 20
    assert monthly['imposto'] == 20


def test_day_trade_de_fii_permanece_no_unico_regime_de_20_por_cento(wallet):
    con = wallet.db()
    con.executemany(
        'INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data) VALUES(?,?,?,?,?,?)', [
            ('HGLG11', 'fii', 'compra', 100, 10, '2025-03-10'),
            ('HGLG11', 'fii', 'venda', 100, 11, '2025-03-10'),
        ])
    con.commit()
    data = wallet.build_irpf_declaration(2025)
    month = next(line for line in data['mensal']['fiis'] if line['mes'] == '2025-03')
    assert month['resultado'] == 100
    assert month['resultado_day_trade'] == 0
    assert month['base'] == 100 and month['aliquota'] == 20
    assert month['imposto'] == 20 and month['day_trade'] is False


def _situacoes(wallet, operacoes):
    con = wallet.db()
    con.executemany('INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data) VALUES(?,?,?,?,?,?)', operacoes)
    con.commit()
    return {venda['mes']: venda['situacao'] for venda in wallet.build_irpf_declaration(2025)['vendas']}


def test_situacao_da_venda_considera_prejuizo_anterior_e_darf_minimo(wallet):
    situacao = _situacoes(wallet, [
        ('HGLG11', 'fii', 'compra', 100, 100, '2025-01-10'),
        ('HGLG11', 'fii', 'venda', 10, 50, '2025-02-10'),   # prejuízo de 500
        ('HGLG11', 'fii', 'venda', 10, 130, '2025-03-10'),  # ganho de 300, todo compensado
        ('HGLG11', 'fii', 'venda', 10, 124, '2025-04-10'),  # ganho de 240: base 40, imposto 8
    ])
    assert situacao['2025-03'] == 'Ganho das operações comuns compensado por prejuízo anterior'
    assert situacao['2025-04'] == 'Ganho tributável: imposto abaixo de R$ 10, acumula para o próximo DARF'


def test_situacao_so_com_day_trade_nao_diz_que_nao_houve_ganho(wallet):
    situacao = _situacoes(wallet, [
        ('PETR4', 'acao', 'compra', 100, 20, '2025-03-10'),
        ('PETR4', 'acao', 'venda', 100, 21, '2025-03-10'),
    ])
    assert situacao['2025-03'].startswith('Day trade separado')


def test_situacao_nao_afirma_nada_a_pagar_quando_day_trade_gera_darf(wallet):
    con = wallet.db()
    con.executemany(
        'INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data) VALUES(?,?,?,?,?,?)', [
            ('PETR4', 'acao', 'compra', 100, 20, '2024-03-10'),
            ('PETR4', 'acao', 'venda', 100, 18, '2025-03-10'),  # prejuízo comum de 200
            ('BOVA11', 'etf', 'compra', 100, 20, '2026-01-10'),  # ETF: sem a isenção de R$ 20 mil
            ('BOVA11', 'etf', 'venda', 100, 21, '2026-02-10'),  # ganho comum de 100, compensado
            ('PETR4', 'acao', 'compra', 100, 20, '2026-02-10'),
            ('PETR4', 'acao', 'venda', 100, 22, '2026-02-10'),  # day trade tributável de 200
        ]
    )
    con.commit()
    declaration = wallet.build_irpf_declaration(2026)
    sale = next(row for row in declaration['vendas'] if row['mes'] == '2026-02' and row['grupo'] == 'comuns')

    assert sale['tributavel'] == 100
    assert sale['base_day_trade'] == 200
    assert sale['imposto_day_trade'] == 40
    assert 'Ganho das operações comuns compensado por prejuízo anterior' in sale['situacao']
    assert 'IR calculado R$ 40,00' in sale['situacao']
    assert 'DARF devido pela apuração total do mês' in sale['situacao']
    assert 'nada a pagar' not in sale['situacao']


def test_situacao_day_trade_informa_acumulo_quando_imposto_fica_abaixo_de_dez(wallet):
    con = wallet.db()
    con.executemany(
        'INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data) VALUES(?,?,?,?,?,?)', [
            ('PETR4', 'acao', 'compra', 100, 10, '2025-03-10'),
            ('PETR4', 'acao', 'venda', 100, 10.4, '2025-03-10'),
        ]
    )
    con.commit()
    declaration = wallet.build_irpf_declaration(2025)
    sale = next(row for row in declaration['vendas'] if row['mes'] == '2025-03' and row['grupo'] == 'comuns')

    assert sale['imposto_day_trade'] == 8
    assert 'IR calculado R$ 8,00' in sale['situacao']
    assert 'imposto do mês abaixo de R$ 10, acumula para o próximo DARF' in sale['situacao']

