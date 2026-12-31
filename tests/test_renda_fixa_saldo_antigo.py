"""LCA/CRA que já estava na carteira em 2026 não pode depender de data de emissão informada."""
import pytest

from app import main as app_wallet


@pytest.fixture
def wallet(tmp_path, monkeypatch):
    monkeypatch.setattr(app_wallet, 'active_db_path', lambda *a, **k: tmp_path / 'carteira.db')
    with app_wallet.app.test_request_context():
        app_wallet.init_db()
        yield app_wallet


def _saldo(wallet, data_base, quantidade=1.0, ticker='LCA BANCO X'):
    wallet.db().execute(
        "INSERT INTO saldos_importados(ticker,tipo,quantidade,preco_medio,data_base) "
        "VALUES(?,'renda_fixa',?,1000,?)", (ticker, quantidade, data_base))
    wallet.db().commit()


def test_saldo_importado_de_2026_segue_isento(wallet):
    _saldo(wallet, '2026-06-30')
    result = wallet._fixed_income_net_balance_estimate('LCA BANCO X', 1100, '2026-12-31')
    assert (result['saldo'], result['ir']) == (1100, 0)


def test_nova_sincronizacao_em_2027_nao_apaga_a_prova_de_2026(wallet):
    _saldo(wallet, '2026-06-30')
    _saldo(wallet, '2027-01-15')
    result = wallet._fixed_income_net_balance_estimate('LCA BANCO X', 1100, '2027-02-01')
    assert (result['saldo'], result['ir']) == (1100, 0)


def test_aporte_maior_em_2027_continua_pedindo_as_datas(wallet):
    _saldo(wallet, '2026-06-30')
    _saldo(wallet, '2027-01-15', quantidade=2)
    result = wallet._fixed_income_net_balance_estimate('LCA BANCO X', 2200, '2027-02-01')
    assert result['saldo'] is None


def test_titulo_que_so_aparece_em_2027_continua_pedindo_as_datas(wallet):
    _saldo(wallet, '2027-01-15')
    result = wallet._fixed_income_net_balance_estimate('LCA BANCO X', 1100, '2027-02-01')
    assert result['saldo'] is None


def test_lancamento_da_pluggy_anterior_a_2027_segue_isento(wallet):
    profile = wallet._fixed_income_tax_profile({'titulo': 'LCA', 'origem': 'pluggy'}, 'LCA', '2026-03-10')
    assert profile['ir'] is False and 'regime_unknown' not in profile
    profile = wallet._fixed_income_tax_profile({'titulo': 'LCA', 'origem': 'pluggy'}, 'LCA', '2027-03-10')
    assert profile['regime_unknown'] is True
