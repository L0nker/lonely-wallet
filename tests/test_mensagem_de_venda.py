from app import main as app_wallet

VENDA = {'ticker': 'XPTO3', 'tipo': 'acao', 'lado': 'venda', 'quantidade': 1, 'preco': 10, 'data': '2025-03-10'}


def test_venda_sem_compra_diz_o_que_falta_e_categoria_errada_continua_avisada(tmp_path, monkeypatch):
    monkeypatch.setattr(app_wallet, 'active_db_path', lambda *a, **k: tmp_path / 'carteira.db')
    monkeypatch.setattr(app_wallet, '_brapi_asset_type_for_ticker', lambda *a, **k: None)
    with app_wallet.app.test_request_context():
        app_wallet.init_db()
        assert 'Registre a compra' in app_wallet.valid_operation(VENDA)[1]
        con = app_wallet.db()
        con.execute("INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data) VALUES('XPTO3','fii','compra',5,10,'2025-01-10')")
        con.commit()
        assert 'categoria' in app_wallet.valid_operation(VENDA)[1]
