"""Durable external-data cache and one-at-a-time background refresh contracts."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
TREE = ast.parse(MAIN)


def function_source(name):
    node = next(
        item for item in TREE.body
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == name
    )
    return ast.get_source_segment(MAIN, node)


def test_provider_get_persists_every_successful_external_response_in_sqlite():
    provider = function_source("_provider_get")
    schema = MAIN[MAIN.index("CREATE TABLE IF NOT EXISTS api_response_cache"):MAIN.index("CREATE TABLE IF NOT EXISTS api_request_log")]
    assert "EXTERNAL_HTTP_REQUEST_LOCK" in provider
    assert "requests.get(" in provider
    assert "_api_cache_row(cache_key)" in provider
    assert "_api_cache_store(cache_key, provider, endpoint, response.content" in provider
    assert "payload BLOB" in schema
    assert "fetched_at REAL" in schema
    assert "stale_until REAL" in schema


def test_wallet_dashboard_and_page_snapshots_are_durable_in_wallet_sqlite():
    writer = function_source("_write_dashboard_snapshot")
    store = function_source("_wallet_snapshot_store")
    assert "_wallet_snapshot_store('dashboard', payload" in writer
    for sidecar in ("positions", "calculated-totals", "proventos-dashboard", "operations-history", "historical-data"):
        assert sidecar in writer
    assert "CREATE TABLE IF NOT EXISTS wallet_snapshot_cache" in MAIN
    assert "INSERT INTO wallet_snapshot_cache" in store
    assert "source TEXT NOT NULL DEFAULT ''" in MAIN


def test_favorite_quotes_have_a_persistent_per_asset_cache():
    schema = MAIN[MAIN.index("CREATE TABLE IF NOT EXISTS favorite_market_cache"):MAIN.index("CREATE INDEX IF NOT EXISTS idx_favorite_market_cache_updated")]
    getter = function_source("_favorite_market_cache_get")
    writer = function_source("_favorite_market_cache_store")
    assert "PRIMARY KEY(tipo,ticker)" in schema
    assert "SELECT payload_json,updated_at FROM favorite_market_cache" in getter
    assert "INSERT INTO favorite_market_cache" in writer
    assert "WHERE EXISTS" in writer


def test_pluggy_data_is_persisted_as_financial_records_and_not_just_http_responses():
    sync = function_source("_pluggy_sync_impl")
    assert "INSERT INTO pluggy_investments" in sync
    assert "raw_json" in sync
    assert "pluggy_investment_transactions" in sync
    assert "_pluggy_fixed_income_snapshot_rows(" in sync
    position_snapshots = function_source("_pluggy_fixed_income_snapshot_rows")
    assert "INSERT OR REPLACE INTO pluggy_position_snapshots" in position_snapshots
    assert "'pluggy:item:' + str(item_id)" in sync
    assert "'pluggy:investments:' + str(item_id)" in sync
    assert "'pluggy:investment-transactions:' + investment_id" in sync
    assert "last_synced_at" in sync
    assert "transaction_id TEXT PRIMARY KEY" in MAIN


def test_sgs_macro_series_are_restored_from_sqlite_and_persisted_back():
    loader = function_source("_load_sgs_cache_from_disk")
    persister = function_source("_persist_sgs_cache")
    assert "_wallet_snapshot_get('macro:sgs')" in loader
    assert "_wallet_snapshot_store('macro:sgs', raw" in loader
    assert "snapshot_store('macro:sgs', snapshot_payload" in persister
    assert "Banco Central do Brasil · SGS" in persister


def test_external_http_requests_from_market_and_pluggy_share_one_global_lock():
    provider = function_source("_provider_get")
    auth = function_source("_pluggy_api_key")
    pluggy_request = function_source("_pluggy_request")
    assert "EXTERNAL_HTTP_REQUEST_LOCK = threading.RLock()" in MAIN
    assert "with EXTERNAL_HTTP_REQUEST_LOCK:" in provider
    assert "with EXTERNAL_HTTP_REQUEST_LOCK:" in auth
    assert "with EXTERNAL_HTTP_REQUEST_LOCK:" in pluggy_request


def test_portfolio_quote_refresh_is_sequential_not_four_parallel_workers():
    portfolio = function_source("carteira")
    assert "for ticker in market_tickers:" in portfolio
    assert "_cotacao_worker(ticker, True)" in portfolio
    assert "ThreadPoolExecutor" not in portfolio
    assert "max_workers=4" not in portfolio

    tasks = function_source("_background_cache_refresh_tasks")
    assert "carteira(use_cached_quotes=True)" in tasks
    assert "('portfolio-quote'," in tasks
    runner = function_source("_run_background_cache_refresh_task")
    assert "cotacao(ticker, force_refresh=True, quote_source=quote_source)" in runner
    assert "'/api/dashboard?full=1&refresh_quotes=0&cache_only=1'" in runner

def test_benchmark_series_are_refreshed_and_persisted_individually():
    builder = function_source("_build_benchmarks_snapshot")
    runner = function_source("_run_background_cache_refresh_task")
    route = function_source("api_benchmarks")
    assert "def _build_benchmarks_snapshot(only_code=None)" in builder
    assert "single_code" in builder
    assert "'benchmark-series:' + benchmark_code" in builder
    assert "_wallet_snapshot_store(" in builder
    assert "_build_benchmarks_snapshot(only_code=code)" in runner
    assert "_wallet_snapshot_get('benchmark-series:' + code)" in runner
    assert "_build_benchmarks_snapshot()" not in route


def test_background_cache_queue_covers_individual_tickers_and_external_datasets():
    tasks = function_source("_background_cache_refresh_tasks")
    runner = function_source("_run_background_cache_refresh_task")
    assert "carteira(use_cached_quotes=True)" in tasks
    assert "('portfolio-quote'," in tasks
    assert "position % 5 == 0" in tasks
    assert "('dashboard', None)" in tasks
    for kind in ("indices", "moedas", "commodities"):
        assert "('market-overview', '" + kind + "')" in tasks
    assert "('asset-rankings', 'acao')" in tasks
    for code in ("CDI", "IPCA", "IBOV", "IFIX", "SMLL", "IDIV", "IVVB11"):
        assert "('benchmark', '" + code + "')" in tasks
    assert "('patrimony-classifications', None)" in tasks
    assert "('favorite', dict(row))" in tasks
    assert "cotacao(ticker, force_refresh=True, quote_source=quote_source)" in runner
    assert "_market_overview_snapshot" in runner
    assert "_investidor10_asset_rankings_snapshot" in runner
    assert "_favorite_asset_quote_worker" in runner
    assert "_build_benchmarks_snapshot(only_code=code)" in runner
    assert "patrimonio_classificacoes(max_external_lookups=1)" in runner
    assert "cache_only=1" in runner
    classifications = function_source("patrimonio_classificacoes")
    assert "fetch_targets = fetch_targets[:lookup_limit]" in classifications


def test_background_cache_scheduler_runs_one_task_and_persists_its_cursor():
    cycle = function_source("_background_cache_refresh_cycle")
    scheduler = function_source("_pluggy_local_scheduler_loop")
    assert "BACKGROUND_CACHE_REFRESH_LOCK.acquire(blocking=False)" in cycle
    assert "_all_wallet_contexts()" in cycle
    assert "_wallet_snapshot_get(BACKGROUND_CACHE_REFRESH_STATE_KEY)" in cycle
    assert "_run_background_cache_refresh_task(task)" in cycle
    assert "_wallet_snapshot_store(" in cycle
    assert "'next_task_index': next_index" in cycle
    assert "PLUGGY_SYNC_LOCK.locked()" in cycle
    assert "DASHBOARD_FULL_REFRESH_LOCK.locked()" in cycle
    assert "_proventos_sync_state().get('status') == 'running'" in cycle
    assert "_performance_history_state().get('status') == 'running'" in cycle
    assert scheduler.count("_background_cache_refresh_cycle()") == 1
    assert "PLUGGY_SCHEDULER_STOP.wait(PLUGGY_SCHEDULER_CHECK_SECONDS)" in scheduler
    assert "PLUGGY_SCHEDULER_CHECK_SECONDS = 60" in MAIN


def test_browser_keeps_summary_updated_from_the_persistent_snapshot_without_a_manual_button():
    summary = HTML[HTML.index('<section id="page-resumo"'):HTML.index('<section id="page-proventos"')]
    assert "summary-refresh-button" not in summary
    assert 'onclick="refresh()"' not in summary
    poller = HTML[HTML.index("async function pollDashboardSnapshotCache()"):HTML.index("function startDashboardSnapshotPolling()")]
    assert "api('/api/dashboard'" in poller
    assert "setInterval(pollDashboardSnapshotCache,15*1000)" in HTML
    assert "dashboardDataRevision" in poller
    assert "summaryVisible" in poller and "proventosVisible" in poller
    assert "render();" in poller
    assert "renderProventosDashboard();" in poller
    initializer = HTML[HTML.index("async function startWalletInitialization()"):HTML.index("startWalletInitialization();")]
    assert "await detectDashboardBoot();" in initializer
    assert "api('/api/dashboard'" in initializer
    assert "cached.cache_info?.cached" in initializer
    assert initializer.count("if(!loadedPersistedSnapshot)await refresh();") == 1
    assert initializer.count("await refresh();") == 1
    assert "startDashboardSnapshotPolling();" in initializer



def test_dashboard_full_refresh_is_shared_by_browser_and_background_worker():
    guard = function_source("_serialize_dashboard_full_refresh")
    assert "DASHBOARD_FULL_REFRESH_LOCK.acquire(blocking=False)" in guard
    assert "_read_dashboard_snapshot()" in guard
    assert "DASHBOARD_FULL_REFRESH_LOCK.release()" in guard
    route = MAIN[MAIN.index("@app.route('/api/dashboard')"):MAIN.index("def dashboard():") + len("def dashboard():")]
    assert "@_serialize_dashboard_full_refresh" in route


def test_background_cache_refresh_waits_after_startup_and_then_runs_from_local_scheduler():
    cycle = function_source("_background_cache_refresh_cycle")
    scheduler = function_source("_pluggy_local_scheduler_loop")
    assert "BACKGROUND_CACHE_REFRESH_STARTUP_GRACE_SECONDS = 120" in MAIN
    assert "time.monotonic() - BACKGROUND_CACHE_REFRESH_STARTED_AT" in cycle
    assert "_background_cache_refresh_cycle()" in scheduler



def test_forced_dashboard_quotes_are_fetched_once_and_reused_in_the_payload():
    portfolio = function_source("carteira")
    assert "refreshed_quotes = {}" in portfolio
    assert "refreshed_quotes[ticker] = _cotacao_worker(ticker, True)" in portfolio
    assert "refreshed_quotes.get(ticker)" in portfolio
    assert "cotacao(ticker, force_refresh=force_refresh_quotes)" not in portfolio


def test_favorite_quote_batches_are_processed_in_sequence():
    route = MAIN[MAIN.index("@app.route('/api/favoritos/cotacoes')"):MAIN.index("@app.route('/api/consulta-ativos/ranking')")]
    assert "for row in rows" in route
    assert "_favorite_asset_quote_worker(row, force_refresh=force_refresh)" in route
    assert "ThreadPoolExecutor" not in route



def test_external_providers_use_persisted_rate_gaps_and_provider_retry_cooldowns():
    wait = function_source("_provider_wait_for_gap")
    assert "BRAPI_REQUEST_GAP_SECONDS" in wait
    assert "PLUGGY_REQUEST_GAP_SECONDS" in wait
    assert "max(BRAPI_SANDBOX_REQUEST_GAP_SECONDS, BRAPI_REQUEST_GAP_SECONDS)" in wait
    assert "gap = 1.0 if has_demo_key else COINGECKO_PUBLIC_REQUEST_GAP_SECONDS" in wait
    assert "BRAPI_SANDBOX_REQUEST_GAP_SECONDS = 4.0" in MAIN
    assert "COINGECKO_PUBLIC_REQUEST_GAP_SECONDS = 12.0" in MAIN
    assert "EXTERNAL_PROVIDER_REQUEST_GAP_SECONDS" in wait
    assert "api_request_log" in wait
    assert "cooldown_until" in wait
    assert "ProviderCooldownError" in wait
    provider = function_source("_provider_get")
    assert "with EXTERNAL_HTTP_REQUEST_LOCK:" in provider
    assert "_provider_set_cooldown(provider" in provider
    assert "response.headers.get('Retry-After')" in provider


def test_compose_declares_conservative_default_gap_for_unconfigured_providers():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert 'EXTERNAL_PROVIDER_REQUEST_GAP_SECONDS: "1.0"' in compose
    assert 'BRAPI_SANDBOX_REQUEST_GAP_SECONDS: "4.0"' in compose
    assert 'COINGECKO_PUBLIC_REQUEST_GAP_SECONDS: "12.0"' in compose
    assert 'EXTERNAL_PROVIDER_REQUEST_GAP_SECONDS: "1.0"' in readme
    assert 'BRAPI_SANDBOX_REQUEST_GAP_SECONDS: "4.0"' in readme
    assert 'COINGECKO_PUBLIC_REQUEST_GAP_SECONDS: "12.0"' in readme



def test_plan_dependent_provider_gaps_cover_public_brapi_and_coingecko():
    wait = function_source("_provider_wait_for_gap")
    assert "has_brapi_token = bool(_brapi_token())" in wait
    assert "max(BRAPI_SANDBOX_REQUEST_GAP_SECONDS, BRAPI_REQUEST_GAP_SECONDS)" in wait
    assert "has_demo_key = bool(_get_api_token('coingecko'))" in wait
    assert "gap = 1.0 if has_demo_key else COINGECKO_PUBLIC_REQUEST_GAP_SECONDS" in wait
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert 'COINGECKO_PUBLIC_REQUEST_GAP_SECONDS: "12.0"' in compose
    assert "EXTERNAL_PROVIDER_REQUEST_GAP_SECONDS" in wait



def test_proventos_page_has_no_manual_refresh_control_and_sync_remains_automatic():
    section = HTML[HTML.index('<section id="page-proventos"'):HTML.index('<section id="page-patrimonio"')]
    assert "syncProventosButton" not in section
    assert "Atualizar histórico" not in section
    assert "syncProventosHistory" not in HTML
    dashboard = function_source("dashboard")
    assert "_queue_proventos_sync(" in dashboard
    scheduler = function_source("_pluggy_local_scheduler_loop")
    assert "_background_cache_refresh_cycle()" in scheduler



def test_external_data_get_calls_use_the_persistent_response_cache():
    parent = {}
    for node in ast.walk(TREE):
        for child in ast.iter_child_nodes(node):
            parent[child] = node

    def caller_name(node):
        current = parent.get(node)
        while current is not None:
            if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return current.name
            current = parent.get(current)
        return ""

    provider_calls = []
    json_calls = []
    for node in ast.walk(TREE):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        if node.func.id in ("_provider_get", "_provider_json_get"):
            (provider_calls if node.func.id == "_provider_get" else json_calls).append(node)

    assert provider_calls and json_calls
    for node in provider_calls:
        owner = caller_name(node)
        if owner == "_provider_json_get":
            # The JSON wrapper forwards the TTL supplied by its caller.
            continue
        kwargs = {item.arg: item.value for item in node.keywords if item.arg}
        assert "cache_ttl" in kwargs, f"_provider_get without TTL at line {node.lineno}"
        value = kwargs["cache_ttl"]
        is_zero = isinstance(value, ast.Constant) and value.value == 0
        if is_zero:
            # Yahoo session bootstrap/crumb and scheduled secondary quote turns
            # deliberately bypass fresh HTTP cache. Secondary turns are at
            # least 30 minutes apart per provider and retain seven days of stale
            # response data as a failure fallback.
            assert owner in ("_yahoo_quote_summary", "_fallback_market_quote", "api_integrations_test"), (owner, node.lineno)
            if owner == "_fallback_market_quote":
                assert "cache_ttl=0, stale_ttl=7 * 86400" in function_source(owner)

    for node in json_calls:
        kwargs = {item.arg: item.value for item in node.keywords if item.arg}
        assert "cache_ttl" in kwargs, f"_provider_json_get without TTL at line {node.lineno}"
        value = kwargs["cache_ttl"]
        assert not (isinstance(value, ast.Constant) and value.value == 0), node.lineno


def test_pluggy_get_payloads_are_normalized_into_persistent_wallet_tables():
    sync = function_source("_pluggy_sync_impl")
    assert "INSERT INTO pluggy_investments" in sync
    assert "raw_json" in sync
    assert "pluggy_investment_transactions" in sync
    assert "_pluggy_fixed_income_snapshot_rows(" in sync
    position_snapshots = function_source("_pluggy_fixed_income_snapshot_rows")
    assert "INSERT OR REPLACE INTO pluggy_position_snapshots" in position_snapshots
    assert "UPDATE pluggy_items SET last_synced_at" in sync
    assert "INSERT INTO pluggy_sync_runs" in sync
    assert "_pluggy_request('GET', '/items/' + item_id)" in sync
    assert "_pluggy_results('/investments', {'itemId':item_id})" in sync


def test_benchmarks_endpoint_never_performs_a_full_external_refresh_inline():
    route = function_source("api_benchmarks")
    assert "_wallet_snapshot_get('benchmarks:' + cache_key)" in route
    assert "_build_benchmarks_snapshot(" not in route
    assert "_queue_benchmarks_refresh(" not in route
    assert "'atualizacao_automatica': True" in route


def test_portfolio_quotes_refresh_as_one_quota_aware_sequential_round():
    cycle = function_source("_background_cache_refresh_cycle")
    quote_cycle = function_source("_background_portfolio_quotes_refresh_cycle")
    runner = function_source("_run_background_cache_refresh_task")
    assert "quote_round_due" not in cycle
    assert "item[0] not in ('portfolio-quote', 'dashboard')" in cycle
    assert "quote_round_due" in quote_cycle
    assert "_quote_rotation_interval_seconds(providers=providers)" in quote_cycle
    assert "quote_round_due = bool(quote_tickers) and _b3_market_session_open() and (" in quote_cycle
    assert "'quote_source': quote_source" in quote_cycle
    assert "EXTERNAL_HTTP_REQUEST_LOCK" in quote_cycle
    assert "PLUGGY_SYNC_LOCK.locked()" not in quote_cycle
    assert "_proventos_sync_state().get('status') == 'running'" not in quote_cycle
    assert "_performance_history_state().get('status') == 'running'" not in quote_cycle
    assert "for ticker in tickers:" in runner
    assert "cotacao(ticker, force_refresh=True, quote_source=quote_source)" in runner
    assert "'portfolio-quote-round:v1'" in runner
    assert "_wallet_snapshot_store(" in runner
    assert "DASHBOARD_FULL_REFRESH_LOCK.locked()" in runner


def test_quote_scheduler_checks_due_rounds_independently_of_the_pluggy_loop():
    scheduler = function_source("_portfolio_quote_scheduler_loop")
    starter = function_source("_start_pluggy_local_scheduler")
    assert "PORTFOLIO_QUOTE_SCHEDULER_CHECK_SECONDS = 15" in MAIN
    assert "PORTFOLIO_QUOTE_SCHEDULER_STOP.wait(PORTFOLIO_QUOTE_SCHEDULER_CHECK_SECONDS)" in scheduler
    assert "_background_portfolio_quotes_refresh_cycle()" in scheduler
    assert "PORTFOLIO_QUOTE_SCHEDULER_THREAD" in starter
    assert "portfolio-quote-refresh" in starter


def test_portfolio_quote_round_does_not_run_quote_requests_in_parallel():
    runner = function_source("_run_background_cache_refresh_task")
    round_start = runner.index("if task_type == 'portfolio-quotes-round':")
    round_end = runner.index("if task_type == 'dashboard':", round_start)
    quote_round = runner[round_start:round_end]
    assert "for ticker in tickers:" in quote_round
    assert "ThreadPoolExecutor" not in quote_round
    assert "requests.get(" not in quote_round



def test_all_configured_market_quote_apis_are_registered_in_rotation_and_connection_tests():
    main = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    for provider in ("brapi", "hgbrasil", "yahoo", "bolsai", "dadosb3"):
        assert f"'{provider}'" in main
    assert "if quote_source not in providers:" in function_source("_run_background_cache_refresh_task")
    assert "'B3:{symbol}'" in function_source("_fallback_market_quote")
    assert "api.usebolsai.com/api/v1/fiis/" in function_source("_fallback_daily_quote_candidate")
    assert "dadosb3.com/empresas/" in function_source("_fallback_daily_quote_candidate")
