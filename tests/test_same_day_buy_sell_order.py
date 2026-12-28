"""Compra e venda no mesmo dia não podem deixar posição fantasma, mesmo com a venda gravada antes (id menor)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(tempfile.mkdtemp(prefix='lonely-wallet-same-day-'))
for key, name in {
    'ASSETS_DB_PATH': 'ativos.db', 'DB_PATH': 'legacy.db', 'TOKEN_DB_PATH': 'tokens.db',
    'SESSION_SECRET_FILE': '.session.key', 'API_KEYS_KEY_FILE': '.api.key',
    'DATA_DIR': 'data', 'SGS_CACHE_PATH': 'sgs_cache.json',
}.items():
    os.environ[key] = str(ROOT / name)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main as wallet  # noqa: E402


class SameDayBuySellOrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wallet.prepare_database_files()
        wallet.init_db()

    def _insert(self, rows):
        con = wallet.db()
        con.execute("DELETE FROM operacoes WHERE UPPER(ticker)='SAMEDAY11'")
        for lado, qty, price in rows:
            con.execute(
                "INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) "
                "VALUES('SAMEDAY11','acao',?,?,?,'2026-07-06',0,'executada','2026-07-06',NULL,?)",
                (lado, qty, price, json.dumps({'origem': 'Pluggy'})),
            )
        con.commit()

    def test_sell_with_lower_id_than_buy_leaves_no_phantom_position(self):
        with wallet.app.app_context():
            self._insert([('venda', 1, 26.35), ('compra', 1, 26.84)])
            quantity, _cost, _priced = wallet._position_purchase_cost_for_ticker('SAMEDAY11', '2026-12-20')
            self.assertAlmostEqual(quantity, 0.0)
            self.assertEqual(wallet._portfolio_quantity_for_ticker('SAMEDAY11'), 0.0)

    def test_same_result_regardless_of_insert_order(self):
        with wallet.app.app_context():
            self._insert([('compra', 1, 26.84), ('venda', 1, 26.35)])
            quantity, _cost, _priced = wallet._position_purchase_cost_for_ticker('SAMEDAY11', '2026-12-20')
            self.assertAlmostEqual(quantity, 0.0)

    def test_partial_sell_keeps_remaining_quantity(self):
        with wallet.app.app_context():
            self._insert([('venda', 1, 27.0), ('compra', 3, 26.0)])
            quantity, _cost, _priced = wallet._position_purchase_cost_for_ticker('SAMEDAY11', '2026-12-20')
            self.assertAlmostEqual(quantity, 2.0)


if __name__ == '__main__':
    unittest.main()
