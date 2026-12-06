from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def block_after(text, start, end):
    start_at = text.index(start)
    end_at = text.index(end, start_at + len(start))
    return text[start_at:end_at]


def test_pluggy_dashboard_enablement_is_persisted_in_wallet_settings():
    assert "def _pluggy_dashboard_enabled():" in MAIN
    assert "key='pluggy_dashboard_enabled'" in MAIN
    assert "'dashboard_enabled':" in MAIN or "dashboard_enabled=dashboard_enabled" in MAIN
    settings = block_after(MAIN, "@app.route('/api/pluggy/settings'", "@app.route('/api/pluggy/state'")
    assert "dashboard_enabled" in settings
    assert "BEGIN IMMEDIATE" in settings


def test_pluggy_dashboard_api_is_gated_and_returns_sanitized_data():
    route = block_after(MAIN, "@app.route('/api/pluggy/dashboard'", "@app.route('/api/pluggy/items', methods=['POST'])")
    assert "if not _pluggy_dashboard_enabled()" in route
    assert "enabled=False" in route
    assert "accounts=accounts" in route
    assert "investments=investments" in route
    assert "transactions=transactions" in route
    assert "'taxNumber'" not in route
    assert "raw_json" not in route


def test_pluggy_sync_uses_v2_cursor_transactions_for_each_account():
    helper = block_after(MAIN, "def _pluggy_cursor_results(", "def _pluggy_date(")
    sync = block_after(MAIN, "def _pluggy_sync_impl():", "PLUGGY_SCHEDULER_STOP =")
    assert "data.get('next')" in helper
    assert "request_path = str(path) + next_query" in helper
    assert "'/v2/transactions'" in sync
    assert "transactions_by_account" in sync
    assert "DELETE FROM pluggy_transactions WHERE item_id=?" in sync
    assert "DELETE FROM pluggy_accounts WHERE item_id=?" in sync


def test_meu_pluggy_navigation_is_after_distribution_and_hidden_by_default():
    nav = block_after(HTML, '<nav class="nav" id="nav"', "</nav>")
    distribution = nav.index('data-page="distribuicao"')
    meu_pluggy = nav.index('data-page="meu-pluggy"')
    rankings = nav.index('data-page="rankings"')
    assert distribution < meu_pluggy < rankings
    link = block_after(nav, 'id="navMeuPluggy"', "</a>")
    assert "hidden" in link
    assert "syncPluggyDashboardNavigation" in HTML


def test_meu_pluggy_page_has_overview_and_cashflow_tabs():
    distribution = HTML.index('<section id="page-distribuicao"')
    page_start = HTML.index('<section id="page-meu-pluggy"', distribution)
    rankings = HTML.index('<section id="page-rankings"', page_start)
    assert page_start < rankings
    page = HTML[page_start:rankings]
    assert 'class="page hidden"' in page
    assert 'data-pluggy-dashboard-tab="overview"' in page
    assert 'data-pluggy-dashboard-tab="cashflow"' in page
    assert 'data-pluggy-dashboard-panel="overview"' in page
    assert 'data-pluggy-dashboard-panel="cashflow"' in page
    assert "loadPluggyDashboard" in HTML
    assert "/api/pluggy/dashboard" in HTML


def test_connection_management_and_page_toggle_live_inside_gerenciar_api():
    card = block_after(HTML, "id=\"pluggyManageModal\"", "id=\"pluggyClearItemSelect\"")
    # The manager markup is generated inside the Pluggy provider card template.
    assert 'id="pluggyDashboardEnabled"' in card
    assert 'id="pluggyItemLabel"' in card
    assert 'id="pluggyItemId"' in card
    assert 'id="pluggyState"' in HTML
    assert "Gerenciar API" in HTML
    assert "savePluggyDashboardEnabled(this)" in HTML


def test_meu_pluggy_styles_are_theme_based_and_mobile_responsive():
    css = block_after(HTML, '<style id="v8-0-0-pluggy-dashboard">', "</style>")
    assert "var(--panel)" in css
    assert "var(--line)" in css
    assert "var(--text)" in css
    assert "@media(max-width:760px)" in css
    assert "@media(max-width:390px)" in css
