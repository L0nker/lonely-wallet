import pytest

from app import main as app_wallet


@pytest.mark.parametrize('ticker', ['WAB', 'WAT', 'LHX', 'LCID', 'LFUS', 'COEP', 'CCBG', 'CDAY'])
def test_codigo_de_acao_nao_vira_renda_fixa(ticker):
    assert app_wallet._irpf_resolve_kind(ticker, 'outros') != 'renda_fixa'


@pytest.mark.parametrize('nome', ['CDB1', 'LCA BANCO X', 'LH CAIXA', 'WA 123', 'LC FINANCEIRA', 'DEBENTURE X', 'Poupança', 'TESOURO SELIC'])
def test_titulos_continuam_como_renda_fixa(nome):
    assert app_wallet._irpf_resolve_kind(nome, '') == 'renda_fixa'

@pytest.mark.parametrize('ticker', ['DEBT', 'DEBENTUREX', 'XDEBENTURE', 'XCDB', 'CDBX'])
def test_prefixos_de_siglas_nao_transformam_tickers_em_renda_fixa(ticker):
    assert app_wallet._irpf_resolve_kind(ticker, 'outros') == 'outros'


@pytest.mark.parametrize('nome', ['DEB', 'DEBENTURE X', 'DEBENTURES INCENTIVADAS', 'CDB1', 'LFT', 'LTN', 'NTN-B', 'NTNB 2035', 'NTNF', 'NTNC1', 'LFT2029'])
def test_siglas_e_nomes_completos_de_titulos_sao_reconhecidos(nome):
    assert app_wallet._irpf_resolve_kind(nome, '') == 'renda_fixa'
