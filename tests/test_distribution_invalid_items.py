"""Metas de distribuição inválidas devem ser recusadas com erro de validação, não HTTP 500."""
import pytest

from app import main


@pytest.mark.parametrize('item', [None, 'Ações', 5, {'nome': 'Ações', 'percentual': 'nan'}])
def test_invalid_distribution_item_returns_400(item):
    with main.app.test_request_context('/api/distribuicao', method='PUT', json={'itens': [item]}):
        response, status = main.distribuicao()

    assert status == 400
    assert 'percentuais' in response.get_json()['erro']
