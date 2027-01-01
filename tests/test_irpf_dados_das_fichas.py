import pytest

from app import main as app_wallet


@pytest.fixture
def wallet(tmp_path, monkeypatch):
    monkeypatch.setattr(app_wallet, 'active_db_path', lambda *a, **k: tmp_path / 'carteira.db')
    with app_wallet.app.test_request_context():
        app_wallet.init_db()
        yield app_wallet


def _operar(wallet, ticker, tipo, lado, quantidade, preco, data):
    con = wallet.db()
    con.execute('INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data) VALUES(?,?,?,?,?,?)',
                (ticker, tipo, lado, quantidade, preco, data))
    con.commit()


def _salvar(wallet, corpo):
    with wallet.app.test_request_context(method='PUT', json=corpo):
        return wallet.irpf_empresas()


def test_bem_traz_empresa_cnpj_e_descricao(wallet):
    _operar(wallet, 'PETR4', 'acao', 'compra', 10, 30, '2026-03-10')
    bem = wallet.build_irpf_declaration(2026)['bens'][0]
    assert (bem['empresa'], bem['cnpj']) == ('Petrobras', '33.000.167/0001-01')
    assert bem['discriminacao'] == ('Em 31/12/2026, possuía 10 ações de PETR4 (CNPJ: 33.000.167/0001-01), '
                                    'adquiridas a custo médio de R$ 30,00, totalizando R$ 300,00.')


def test_cnpj_informado_pelo_usuario_e_validado(wallet):
    _operar(wallet, 'XPTO3', 'acao', 'compra', 100, 20, '2026-03-10')
    resposta = _salvar(wallet, {'ticker': 'XPTO3', 'empresa': 'Xpto', 'cnpj': '11.111.111/1111-12'})
    assert resposta[1] == 400
    _salvar(wallet, {'ticker': 'XPTO3', 'empresa': 'Xpto SA', 'cnpj': '33000167000101'})
    bem = wallet.build_irpf_declaration(2026)['bens'][0]
    assert (bem['empresa'], bem['cnpj']) == ('Xpto SA', '33.000.167/0001-01')


def test_cnpjs_da_lista_padrao_sao_validos(wallet):
    import json
    from pathlib import Path
    seed = json.loads((Path(wallet.app.root_path) / 'data' / 'irpf_empresas.json').read_text(encoding='utf-8'))
    for grupo in seed.values():
        for item in grupo.values():
            assert wallet._irpf_format_cnpj(item['cnpj']) == item['cnpj'], item


def test_jcp_creditado_e_nao_pago_vira_bem_99_07(wallet):
    _operar(wallet, 'BBDC4', 'acao', 'compra', 100, 15, '2026-02-02')
    con = wallet.db()
    con.execute(
        'INSERT INTO proventos_api(event_key,ticker,tipo_evento,data_com,data_pagamento,valor_por_ativo,sincronizado_em) '
        "VALUES('a','BBDC4','JCP','2026-12-20','2027-02-01',1,'2026-12-20')")
    con.commit()
    bens = {(b['grupo'], b['codigo']): b for b in wallet.build_irpf_declaration(2026)['bens']}
    assert bens[('99', '07')]['valor_atual'] == 82.5
    assert bens[('99', '07')]['chave'] != bens[('03', '01')]['chave']


def test_quadro_mensal_compensa_prejuizo_do_ano_anterior(wallet):
    _operar(wallet, 'MXRF11', 'fii', 'compra', 200, 10, '2025-01-10')
    _operar(wallet, 'MXRF11', 'fii', 'venda', 100, 9, '2025-06-10')
    _operar(wallet, 'MXRF11', 'fii', 'venda', 100, 13, '2026-02-10')
    meses = wallet.build_irpf_declaration(2026)['mensal']['fiis']
    assert (meses[0]['acumulado'], meses[0]['compensar']) == (-100, -100)
    fevereiro = meses[1]
    assert (fevereiro['resultado'], fevereiro['base'], fevereiro['compensar']) == (300, 200, 0)
    assert (fevereiro['imposto'], fevereiro['darf']) == (40, 40)


def test_marcacao_antiga_de_fii_continua_valendo(wallet):
    con = wallet.db()
    con.execute("INSERT INTO irpf_declarados(ano,chave,valor,marcado_em) VALUES(2026,'rend|isento|26|MXRF11',5,'x')")
    con.commit()
    assert wallet.build_irpf_declaration(2026)['declarados']['rend|isento|99|MXRF11'] == 5


class _Pagina:
    status_code = 200
    text = ('<html><head><title>ABCD3 - Empresa Abcd - Resultados, Dividendos - Investidor10</title></head>'
            '<body><div><span>CNPJ:</span> <b>61.532.644/0001-15</b></div></body></html>')


def _buscar(wallet, ativos):
    with wallet.app.test_request_context(method='POST', json={'ativos': ativos}):
        return wallet.irpf_empresas_buscar().get_json()


def test_cnpj_ausente_e_buscado_no_investidor10(wallet, monkeypatch):
    enderecos = []

    def pagina(provider, url, **kwargs):
        enderecos.append(url)
        return _Pagina()

    monkeypatch.setattr(wallet, '_provider_get', pagina)
    _operar(wallet, 'ABCD3', 'acao', 'compra', 100, 20, '2026-03-10')
    pedido = [{'ticker': 'ABCD3', 'tipo': 'acao'}, {'ticker': '../X', 'tipo': 'acao'}]
    assert _buscar(wallet, pedido)['encontrados'] == 1
    assert _buscar(wallet, pedido)['encontrados'] == 0
    assert enderecos == ['https://investidor10.com.br/acoes/abcd3/']
    bem = wallet.build_irpf_declaration(2026)['bens'][0]
    assert (bem['empresa'], bem['cnpj']) == ('Empresa Abcd', '61.532.644/0001-15')
    # O que o usuário informar continua prevalecendo.
    _salvar(wallet, {'ticker': 'ABCD3', 'empresa': 'Minha', 'cnpj': '33000167000101'})
    assert wallet.build_irpf_declaration(2026)['bens'][0]['cnpj'] == '33.000.167/0001-01'


def test_pagina_de_outro_ativo_nao_fornece_cnpj(wallet):
    assert wallet.parse_investidor10_company(_Pagina.text, 'ABCD4') == ('', '')
