import pytest
from werkzeug.exceptions import NotFound

from app import main as app_wallet


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(app_wallet, 'active_db_path', lambda *a, **k: tmp_path / 'carteira.db')
    with app_wallet.app.test_request_context():
        app_wallet.init_db()
    app_wallet.app.config.update(TESTING=True)
    return app_wallet


@pytest.mark.parametrize('path', [
    '/api/operacoes/999999999999999999999',
    '/api/darfs/999999999999999999999',
    '/api/irpf/lancamentos/999999999999999999999',
])
def test_id_gigante_nao_casa_com_a_rota(client, path):
    adapter = client.app.url_map.bind('localhost')
    with pytest.raises(NotFound):
        adapter.match(path, method='PUT')
    assert adapter.match(path.rsplit('/', 1)[0] + '/7', method='PUT')


def test_favorito_com_caractere_invalido_no_nome_e_salvo(client):
    with client.app.test_request_context(
            method='POST', data=b'{"tipo":"acao","ticker":"PETR4","nome":"Petro\\ud800"}',
            content_type='application/json'):
        client.manage_asset_favorites()
        row = client.db().execute('SELECT nome FROM watchlist_assets').fetchone()
    assert row['nome'] == 'Petro'


def test_posicao_gigante_nos_favoritos_nao_quebra(client):
    with client.app.test_request_context('/api/favoritos/cotacoes?offset=99999999999999999999'):
        response = client.favorite_asset_quotes()
    assert response.get_json()['itens'] == []


@pytest.mark.parametrize('year', ['²', '２０２６', '99999'])
def test_ano_darf_com_digitos_unicode_ou_tamanho_invalido_retorna_400(client, year):
    with client.app.test_request_context(f'/api/darfs?ano={year}'):
        response, status = client.darfs()
    assert status == 400
    assert response.get_json()['erro'] == 'Informe um ano válido.'
