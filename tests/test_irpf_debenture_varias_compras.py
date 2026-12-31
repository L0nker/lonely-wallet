"""Duas compras com o mesmo contrato precisam dar o mesmo resultado que uma."""
import pytest

from app import main as app_wallet


@pytest.mark.parametrize('valor', [True, 'sim', 'isento', '1'])
@pytest.mark.parametrize('compras', [1, 2, 3])
def test_flag_de_isencao_repetida_continua_valendo(valor, compras):
    details = [{'titulo': 'Debênture', 'ir_isento': valor}] * compras
    assert app_wallet._irpf_is_exempt_fixed_income('DEBENTURE X', 2026, details) is True
