import pytest

from app import main as app_wallet


@pytest.mark.parametrize('ticker', ['WAB', 'WAT', 'LHX', 'LCID', 'LFUS', 'COEP', 'CCBG', 'CDAY'])
def test_codigo_de_acao_nao_vira_renda_fixa(ticker):
    assert app_wallet._irpf_resolve_kind(ticker, 'outros') != 'renda_fixa'


@pytest.mark.parametrize('nome', ['CDB1', 'LCA BANCO X', 'LH CAIXA', 'WA 123', 'LC FINANCEIRA', 'DEBENTURE X', 'Poupança', 'TESOURO SELIC'])
def test_titulos_continuam_como_renda_fixa(nome):
    assert app_wallet._irpf_resolve_kind(nome, '') == 'renda_fixa'
