from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'app/templates/index.html').read_text(encoding='utf-8')
MAIN = (ROOT / 'app/main.py').read_text(encoding='utf-8')


def test_legacy_manual_proventos_and_goal_forms_are_removed():
    for retired_id in ('provForm', 'metaForm', 'goalWizard', 'goalRows'):
        assert f'id="{retired_id}"' not in HTML
    assert 'function openGoalWizard' not in HTML
    assert 'function removeGoal' not in HTML
    assert 'state.metas' not in HTML


def test_goal_api_and_dashboard_payload_are_removed():
    assert "@app.route('/api/metas'" not in MAIN
    assert 'def metas(' not in MAIN
    assert 'def delete_meta(' not in MAIN
    assert 'metas=[dict(r)' not in MAIN


def test_retired_goal_and_favorites_tables_are_cleaned_from_old_wallet_databases():
    for table in ('metas', 'favoritos', 'favorites', 'favoritos_ativos', 'ativos_favoritos', 'favorite_assets'):
        assert repr(table) in MAIN
    assert "DROP TABLE {quoted_name}" in MAIN
    # Active distribution targets and financial dividend history are not retired.
    assert 'CREATE TABLE IF NOT EXISTS distribuicao_alvo' in MAIN
    assert 'CREATE TABLE IF NOT EXISTS proventos_api' in MAIN
    assert 'CREATE TABLE IF NOT EXISTS proventos (' in MAIN


def test_manual_proventos_entry_is_disabled_but_imported_history_is_retained():
    assert "@app.route('/api/proventos', methods=['GET'])" in MAIN
    assert "@app.route('/api/proventos', methods=['GET','POST'])" not in MAIN
    assert 'INSERT INTO proventos(ticker,valor_total,data)' in MAIN
    assert 'DELETE FROM proventos' in MAIN


def test_operation_save_has_single_confirmed_post_and_no_duplicate_refresh():
    start = HTML.index('async function submitForm(id,url){')
    end = HTML.index('\nfunction isPluggyOperation', start)
    fn = HTML[start:end]
    assert "const confirmed=await appConfirm(label,message,'Confirmar');" in fn
    assert 'if(!confirmed)return;' in fn
    assert 'skipAutoRefresh:true' in fn
    assert "await refresh();" in fn
    assert "toast('Lançamento salvo. Não foi possível atualizar o painel agora; atualize a página para conferir.');" in fn
    assert "data.data=String(data.data_hora||'').slice(0,10);" in fn


def test_dashboard_cache_is_wallet_scoped_in_sqlite_and_migrates_legacy_json():
    snapshot_reader = MAIN[MAIN.index('def _read_dashboard_snapshot()'):MAIN.index('def _write_dashboard_snapshot(')]
    assert "_wallet_snapshot_get('dashboard')" in snapshot_reader
    assert "_wallet_snapshot_store('dashboard', payload, source='Migração do cache JSON')" in snapshot_reader
    writer = MAIN[MAIN.index('def _write_dashboard_snapshot('):MAIN.index('def _checkpoint_dashboard_cache_sources(')] if 'def _checkpoint_dashboard_cache_sources(' in MAIN else MAIN[MAIN.index('def _write_dashboard_snapshot('):MAIN.index('def _dashboard_cache_signature(')]
    assert "_wallet_snapshot_store('dashboard', payload, source='Dashboard')" in writer
    history = MAIN[MAIN.index('def _persist_performance_history_snapshot'):MAIN.index('def _performance_history_worker')]
    assert "_wallet_snapshot_store(cache_key, result, source='Histórico patrimonial')" in history


def test_database_cleanup_drops_only_retired_feature_tables():
    import ast
    import logging
    import sqlite3
    from types import SimpleNamespace

    tree = ast.parse(MAIN)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_drop_retired_feature_tables")
    source = ast.Module(body=[node], type_ignores=[])
    namespace = {"sqlite3": sqlite3, "app": SimpleNamespace(logger=logging.getLogger("retired-feature-test"))}
    exec(compile(source, "<retired-feature-cleanup>", "exec"), namespace)

    connection = sqlite3.connect(":memory:")
    connection.executescript("""
        CREATE TABLE metas(id INTEGER PRIMARY KEY, nome TEXT);
        CREATE TABLE favoritos(id INTEGER PRIMARY KEY, ticker TEXT);
        CREATE TABLE favorites(id INTEGER PRIMARY KEY, ticker TEXT);
        CREATE TABLE operacoes(id INTEGER PRIMARY KEY, ticker TEXT);
        CREATE TABLE proventos(id INTEGER PRIMARY KEY, ticker TEXT, valor_total REAL);
        CREATE TABLE distribuicao_alvo(id INTEGER PRIMARY KEY, nome TEXT, percentual REAL);
        CREATE TABLE proventos_api(event_key TEXT PRIMARY KEY, ticker TEXT);
        INSERT INTO metas(nome) VALUES('meta antiga');
        INSERT INTO favoritos(ticker) VALUES('PETR4');
        INSERT INTO favorites(ticker) VALUES('VALE3');
        INSERT INTO operacoes(ticker) VALUES('ITUB4');
        INSERT INTO proventos(ticker,valor_total) VALUES('PETR4',10.0);
        INSERT INTO distribuicao_alvo(nome,percentual) VALUES('Ações',40);
        INSERT INTO proventos_api(event_key,ticker) VALUES('event-1','PETR4');
    """)

    namespace["_drop_retired_feature_tables"](connection)
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not (tables & {"metas", "favoritos", "favorites"})
    for table in ("operacoes", "proventos", "distribuicao_alvo", "proventos_api"):
        assert table in tables
    assert connection.execute("SELECT ticker FROM operacoes").fetchone()[0] == "ITUB4"
    assert connection.execute("SELECT ticker,valor_total FROM proventos").fetchone() == ("PETR4",10.0)
    assert connection.execute("SELECT nome,percentual FROM distribuicao_alvo").fetchone() == ("Ações",40.0)
    assert connection.execute("SELECT event_key FROM proventos_api").fetchone()[0] == "event-1"
    connection.close()


def test_readme_documents_only_active_features_and_get_only_proventos_api():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Destaques da versão" not in readme
    assert not re.search(r"Lonely Wallet v\d+\.\d+\.\d+|versão 6\.1\.\d+", readme, re.I)
    assert "| `/api/proventos` | GET |" in readme
    assert "| `/api/proventos` | GET, POST |" not in readme
    assert "Nome da meta" not in readme
    assert "A soma dos percentuais-alvo" in readme
