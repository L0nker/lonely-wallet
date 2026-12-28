"""Regression coverage for retiring the B3 spreadsheet importer safely."""
import json
import sqlite3
from pathlib import Path

import app.main as m

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_b3_spreadsheet_import_routes_parser_and_tracking_tables_are_removed():
    assert "def _parse_b3_workbook(" not in MAIN
    assert "MAX_B3_UPLOAD_BYTES" not in MAIN
    assert "@app.route('/api/importar-b3'" not in MAIN
    assert "@app.route('/api/importar-b3/lotes'" not in MAIN
    assert "CREATE TABLE IF NOT EXISTS b3_importados" not in MAIN
    assert "CREATE TABLE IF NOT EXISTS b3_import_lotes" not in MAIN
    assert MAIN.count("DROP TABLE IF EXISTS b3_importados") == 1
    assert MAIN.count("DROP TABLE IF EXISTS b3_import_lotes") == 1


def test_removing_importer_drops_only_its_tracking_tables_and_keeps_financial_history():
    migration = MAIN[
        MAIN.index("# O importador de planilhas B3 foi removido."):
        MAIN.index("# Upgrade older persistent installations", MAIN.index("# O importador de planilhas B3 foi removido."))
    ]
    assert "DROP TABLE IF EXISTS b3_importados" in migration
    assert "DROP TABLE IF EXISTS b3_import_lotes" in migration
    assert "DELETE FROM operacoes" not in migration
    assert "DELETE FROM proventos" not in migration
    assert "_reconcile_existing_pluggy_b3_duplicates(item_id)" in MAIN
    assert "b3.detalhes LIKE '%Importação B3%'" in MAIN


def test_launchings_page_keeps_export_and_operation_manager_but_removes_spreadsheet_importer():
    start = HTML.index('<section id="page-lancamentos"')
    end = HTML.index('<section id="page-favoritos"', start)
    launchings = HTML[start:end]
    for removed in (
        "Importar tabela da B3", "Editar importações da B3",
        "openB3Import()", "openB3ImportsManager()",
        "b3ImportBack", "b3ImportsManagerBack", "/api/importar-b3"
    ):
        assert removed not in HTML
        assert removed not in launchings
    assert 'onclick="exportOperations()"' in launchings
    assert 'onclick="openOperationManager()"' in launchings


def test_operation_manager_modal_uses_consistent_outer_and_inner_spacing():
    assert 'class="modal utility-modal operation-manager-modal"' in HTML
    assert 'class="operation-manager-content"' in HTML
    assert 'class="modalactions operation-manager-actions"' in HTML
    assert "width:min(1240px,calc(100vw - 64px))!important" in HTML
    assert "padding:20px 26px 17px" in HTML
    assert "padding:19px 26px 16px" in HTML
    assert "padding:14px 26px 19px" in HTML
    assert "@media(max-width:760px)" in HTML
    assert "grid-template-columns:minmax(0,1fr);gap:10px" in HTML


def test_legacy_spreadsheet_operation_still_reconciles_with_pluggy(monkeypatch):
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE operacoes(
            id INTEGER PRIMARY KEY,ticker TEXT,tipo TEXT,lado TEXT,quantidade REAL,
            preco REAL,data TEXT,custos REAL,status TEXT,data_registro TEXT,
            data_execucao TEXT,detalhes TEXT
        );
        CREATE TABLE pluggy_investment_transactions(
            transaction_id TEXT PRIMARY KEY,import_state TEXT,
            imported_operation_id INTEGER,updated_at TEXT
        );
        CREATE TABLE pluggy_items(item_id TEXT PRIMARY KEY,active INTEGER);
    """)
    pluggy_details = json.dumps({
        "origem": "Pluggy", "pluggy_transaction_id": "tx-legacy", "item_id": "item-legacy"
    })
    b3_details = json.dumps({"origem": "Importação B3"}, ensure_ascii=False)
    con.execute(
        """INSERT INTO operacoes VALUES(
           1,'ZZZZ3','acao','compra',1000.2,0.50,'2026-12-19',0,
           'executada','2026-12-19','2026-12-19T10:00:00-03:00',?)""",
        (pluggy_details,)
    )
    con.execute(
        """INSERT INTO operacoes VALUES(
           2,'ZZZZ3','acao','compra',1000,0.52,'2026-12-21',0,
           'executada','2026-12-21','2026-12-21T10:00:00-03:00',?)""",
        (b3_details,)
    )
    con.execute("INSERT INTO pluggy_items VALUES('item-legacy',1)")
    con.execute(
        "INSERT INTO pluggy_investment_transactions VALUES('tx-legacy','imported_operation',1,'')"
    )
    con.commit()

    monkeypatch.setattr(m, "db", lambda: con)
    try:
        with m.app.app_context():
            removed = m._reconcile_existing_pluggy_b3_duplicates("item-legacy")
        assert removed == 1
        assert con.execute("SELECT id FROM operacoes").fetchone()[0] == 2
        transaction = con.execute(
            "SELECT import_state,imported_operation_id "
            "FROM pluggy_investment_transactions WHERE transaction_id='tx-legacy'"
        ).fetchone()
        assert tuple(transaction) == ("matched_existing", 2)
    finally:
        con.close()
