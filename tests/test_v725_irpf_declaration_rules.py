from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.irpf import _asset_group, _month_rows, valid_cnpj


def _confirmed_adjustment(**extra):
    data = {
        'mes': 1,
        'grupo': 'comuns',
        'resultado_manual': 1000.0,
        'resultado_confirmado': 1,
        'prejuizo_anterior': 0.0,
        'prejuizo_confirmado': 1,
        'irrf': 0.0,
        'irrf_confirmado': 1,
        'imposto_pago': 0.0,
        'imposto_pago_confirmado': 1,
        'isencao_20000_confirmada': 0,
    }
    data.update(extra)
    return data


def test_monthly_share_sales_exemption_requires_all_brokerages_confirmation():
    sale_map = {
        ('comuns', '2026-01'): {
            'vendas': 10000.0, 'custo': 9000.0, 'resultado': 1000.0,
            'tipos_venda': ['acao'], 'daytrade_detectado': False, 'operacoes': 1,
        }
    }
    result = _month_rows([], 2026, 1, [_confirmed_adjustment()], sale_map)['comuns'][0]
    assert result['imposto_calculado'] == 150.0
    assert result['isencao_20000_confirmada'] is False
    assert any('todas as corretoras' in item for item in result['faltas'])

    confirmed = _month_rows([], 2026, 1, [_confirmed_adjustment(isencao_20000_confirmada=1)], sale_map)['comuns'][0]
    assert confirmed['imposto_calculado'] == 0.0
    assert confirmed['isencao_20000_confirmada'] is True
    assert not any('todas as corretoras' in item for item in confirmed['faltas'])


def test_share_exemption_does_not_apply_to_etfs_or_day_trade():
    base_sale = {
        'vendas': 10000.0, 'custo': 9000.0, 'resultado': 1000.0,
        'tipos_venda': ['etf'], 'daytrade_detectado': False, 'operacoes': 1,
    }
    etf = _month_rows([], 2026, 1, [_confirmed_adjustment(isencao_20000_confirmada=1)], {('comuns', '2026-01'): base_sale})['comuns'][0]
    assert etf['imposto_calculado'] == 150.0

    action_daytrade = dict(base_sale, tipos_venda=['acao'], daytrade_detectado=True)
    daytrade = _month_rows([], 2026, 1, [_confirmed_adjustment(isencao_20000_confirmada=1)], {('comuns', '2026-01'): action_daytrade})['comuns'][0]
    assert daytrade['imposto_calculado'] == 150.0


def test_fii_aliases_are_separated_from_common_operations():
    assert _asset_group('FII') == 'fiis'
    assert _asset_group('FIIs') == 'fiis'
    assert _asset_group('Fiagro') == 'fiis'
    assert _asset_group('Ações') == 'comuns'


def test_cnpj_validator_accepts_numeric_and_official_alphanumeric_format():
    assert valid_cnpj('00.000.000/0001-91')
    # Public Receita Federal example of an alphanumeric CNPJ issued on 31/07/2026.
    assert valid_cnpj('00.000.000/E08G-12')
    assert not valid_cnpj('00.000.000/E08G-13')
    assert not valid_cnpj('00.000.000/0001-00')


def test_irpf_tab_and_copy_controls_are_integrated_without_investidor10_branding():
    html = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')
    nav = html[html.index('<nav class="nav"'):html.index('</nav>', html.index('<nav class="nav"'))]
    assert nav.index('data-page="apis"') < nav.index('data-page="irpf"')
    assert 'id="page-irpf"' in html
    from app.irpf import build_irpf_declaration
    source_module = (ROOT / 'app' / 'irpf.py').read_text(encoding='utf-8')
    for section in ('Bens e Direitos', 'Rendimentos Isentos e Não Tributáveis',
                    'Rendimentos Sujeitos à Tributação Exclusiva/Definitiva',
                    'Operações Comuns / Day Trade', 'Operações em FII ou Fiagro'):
        assert section in source_module
    assert 'function irpfCopyField' not in html  # copy controls use the single shared button handler
    assert 'function irpfField(' in html and 'function irpfCopyCell(' in html
    assert 'Investidor10' not in html[html.index('id="page-irpf"'):html.index('id="page-seguranca"')]


def test_cnpj_field_and_official_references_support_alphanumeric_cnpj():
    html = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')
    assert 'id="irpfMetaCnpj" maxlength="18"' in html
    from app.irpf import OFFICIAL_SOURCES
    assert any('CNPJ Alfanumérico' in item['titulo'] for item in OFFICIAL_SOURCES)
    assert any('Perguntas e Respostas IRPF 2026' in item['titulo'] for item in OFFICIAL_SOURCES)


def _minimal_irpf_connection():
    import sqlite3
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    connection.executescript('''
    CREATE TABLE saldos_importados(ticker TEXT,tipo TEXT,quantidade REAL,preco_medio REAL,preco_base REAL,data_base TEXT,nome TEXT,origem TEXT,PRIMARY KEY(ticker,data_base));
    CREATE TABLE operacoes(id INTEGER PRIMARY KEY,ticker TEXT,tipo TEXT,lado TEXT,quantidade REAL,preco REAL,data TEXT,custos REAL,status TEXT,data_execucao TEXT,detalhes TEXT);
    CREATE TABLE irpf_eventos_corporativos(id INTEGER PRIMARY KEY,ticker TEXT,data TEXT,tipo_evento TEXT,fator REAL,quantidade_adicional REAL,custo_adicional REAL,custo_confirmado INTEGER,fonte TEXT,observacoes TEXT,criado_em TEXT);
    CREATE TABLE irpf_ativos_meta(ticker TEXT PRIMARY KEY,nome TEXT,cnpj TEXT,classificacao TEXT,grupo TEXT,codigo TEXT,fii_isencao TEXT,eventos_conferidos INTEGER,observacoes TEXT,updated_at TEXT);
    CREATE TABLE proventos_api(event_key TEXT PRIMARY KEY,ticker TEXT,tipo_ativo TEXT,tipo_evento TEXT,data_pagamento TEXT,valor_total REAL,status TEXT,remarks TEXT);
    CREATE TABLE proventos(ticker TEXT,valor_total REAL,data TEXT);
    CREATE TABLE irpf_lancamentos(id INTEGER PRIMARY KEY,grupo TEXT,natureza TEXT,fonte_pagadora TEXT,documento TEXT,valor REAL,irrf REAL,data TEXT,observacoes TEXT);
    CREATE TABLE irpf_rv_ajustes(id INTEGER PRIMARY KEY,ano INTEGER,mes INTEGER,grupo TEXT,resultado_manual REAL,resultado_confirmado INTEGER,prejuizo_anterior REAL,prejuizo_confirmado INTEGER,irrf REAL,irrf_confirmado INTEGER,imposto_pago REAL,imposto_pago_confirmado INTEGER,isencao_20000_confirmada INTEGER,observacoes TEXT,atualizado_em TEXT,UNIQUE(ano,mes,grupo));
    ''')
    return connection


def test_declaration_reconstructs_cost_basis_and_keeps_sale_fees_separate():
    from datetime import date
    from app.irpf import build_irpf_declaration

    connection = _minimal_irpf_connection()
    connection.execute("INSERT INTO saldos_importados VALUES('PETR4','acao',100,10,10,'2025-12-31','Petrobras','B3')")
    connection.execute("INSERT INTO operacoes VALUES(1,'PETR4','acao','compra',20,12,'2026-02-01',5,'executada','2026-02-01T10:00:00','{}')")
    connection.execute("INSERT INTO operacoes VALUES(2,'PETR4','acao','venda',10,15,'2026-03-15',2,'executada','2026-03-15T10:00:00','{}')")
    connection.execute("INSERT INTO irpf_ativos_meta VALUES('PETR4','Petrobras','00.000.000/0001-91','acao','03','01','nao_verificada',1,'','')")

    declaration = build_irpf_declaration(connection, 2026, date(2026, 12, 3))
    march = next(row for row in declaration['operacoes']['comuns'] if row['mes'] == '2026-03')
    position = next(row for row in declaration['posicoes'] if row['ticker'] == 'PETR4')

    assert declaration['parcial'] is True
    assert declaration['exercicio'] == 2027
    assert march['vendas'] == 150.0  # gross sales, used for the R$ 20k limit
    assert march['receita_liquida'] == 148.0  # sale fee reduces net proceeds
    assert march['custo'] == 103.75  # average cost includes purchase fees
    assert march['resultado'] == 44.25
    assert position['quantidade_atual'] == 110.0
    assert position['custo_atual'] == 1141.25
    connection.close()


def test_dividends_over_50k_same_issuer_month_are_not_assumed_exempt():
    from datetime import date
    from app.irpf import build_irpf_declaration

    connection = _minimal_irpf_connection()
    connection.execute("INSERT INTO irpf_ativos_meta VALUES('ABCD3','Emissor A','00.000.000/0001-91','acao','','','nao_verificada',1,'','')")
    connection.execute("INSERT INTO proventos_api VALUES('e1','ABCD3','Ações','Dividendos','2026-04-10',30000,'pago','')")
    connection.execute("INSERT INTO proventos_api VALUES('e2','ABCD3','Ações','Dividendos','2026-04-20',25001,'pago','')")

    declaration = build_irpf_declaration(connection, 2026, date(2026, 12, 3))
    assert len(declaration['dividendos_lei_15270']) == 1
    alert = declaration['dividendos_lei_15270'][0]
    assert alert['total'] == 55001.0
    assert 'irrf_legal_estimado' not in alert  # synced paid amount may not be the gross taxable base
    assert all(item['grupo'] == 'unknown' for item in declaration['rendimentos'])
    assert all('R$ 50.000' in ' '.join(item['faltas']) for item in declaration['rendimentos'])
    connection.close()


def test_release_metadata_targets_v725():
    import json
    assert (ROOT / 'VERSION').read_text(encoding='utf-8').strip() == '7.0.25'
    compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
    assert 'version: "7.0.25"' in compose
    assert compose.count('v=7.0.25') == 2
    status = json.loads((ROOT / 'app/static/vendor/chartjs-build-status.json').read_text(encoding='utf-8'))
    assert status['application_version'] == '7.0.25'


def test_manual_dividends_participate_in_same_issuer_month_threshold():
    from datetime import date
    from app.irpf import build_irpf_declaration

    connection = _minimal_irpf_connection()
    connection.execute(
        "INSERT INTO irpf_lancamentos VALUES(1,'isento','Dividendos','Emissor A','00.000.000/0001-91',51000,0,'2026-05-15','Informe de rendimentos')"
    )
    declaration = build_irpf_declaration(connection, 2026, date(2026, 12, 3))
    assert len(declaration['dividendos_lei_15270']) == 1
    assert declaration['dividendos_lei_15270'][0]['total'] == 51000.0
    assert declaration['rendimentos'][0]['grupo'] == 'unknown'
    connection.close()


def test_irpf_engine_rejects_years_without_a_verified_rule_set():
    from datetime import date
    import pytest
    from app.irpf import build_irpf_declaration

    connection = _minimal_irpf_connection()
    with pytest.raises(ValueError, match='somente para o ano-base 2026'):
        build_irpf_declaration(connection, 2025, date(2026, 12, 3))
    connection.close()
