"""Regression checks for the active provider catalogue and first-run defaults."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
TREE = ast.parse(MAIN)

RETIRED_PROVIDERS = {"fred", "tesouro", "cvm", "b3"}
ACTIVE_PROVIDERS = {
    "pluggy", "brapi", "hgbrasil", "bcb", "ibge",
    "yahoo", "coingecko", "dadosb3", "bolsai",
}


def _top_level_function(name):
    return next(
        node for node in TREE.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    )


def _provider_catalog():
    node = next(
        node for node in TREE.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "API_PROVIDERS" for target in node.targets)
    )
    return ast.literal_eval(node.value)


def test_catalog_contains_only_providers_with_real_application_usage():
    providers = _provider_catalog()
    assert ACTIVE_PROVIDERS <= set(providers)
    assert RETIRED_PROVIDERS.isdisjoint(providers)


def test_retired_provider_credentials_are_removed_during_upgrade():
    cleanup = ast.unparse(_top_level_function("remove_retired_api_credentials"))
    assert "'fred'" in cleanup


def test_retired_provider_connection_tests_are_removed():
    route = ast.unparse(_top_level_function("api_integrations_test"))
    configured_ids = set()
    for line in route.splitlines():
        if "provider == '" in line:
            configured_ids.add(line.split("provider == '", 1)[1].split("'", 1)[0])
        if "provider in (" in line:
            group = line.split("provider in (", 1)[1].split(")", 1)[0]
            configured_ids.update(re.findall(r"'([a-z0-9_]+)'", group))
    assert RETIRED_PROVIDERS.isdisjoint(configured_ids)


def test_providers_retained_for_real_data_flows_remain_implemented():
    assert "api.bcb.gov.br/dados/serie/bcdata.sgs." in MAIN
    assert "apisidra.ibge.gov.br/values" in MAIN
    assert "QUOTE_HTTP_PROVIDERS" in MAIN
    assert "def coingecko_batch_candidates" in (ROOT / "app" / "quote_engine.py").read_text(encoding="utf-8")


def test_new_installation_does_not_seed_distribution_targets():
    init_db = ast.unparse(_top_level_function("init_db"))
    assert "CREATE TABLE IF NOT EXISTS distribuicao_alvo" in init_db
    assert "seed_legacy_targets" not in init_db
    assert "INSERT INTO distribuicao_alvo(nome,percentual,ordem)" not in init_db


def test_existing_distribution_save_is_preserved_and_api_setup_is_offered_once():
    assert "async function saveDistribution()" in HTML
    save_start = HTML.index("async function saveDistribution()")
    save_end = HTML.index("async function exportOperations()", save_start)
    save = HTML[save_start:save_end]
    assert "await recommendApiSetupAfterFirstDistributionSave();" in save
    assert "lonelyWalletApiSetupRecommendationShownV1" in HTML
    assert "'Agora não'" in HTML
    assert "if(shouldConfigure)showPage('seguranca');" in HTML


def test_retired_providers_are_not_shown_in_client_catalog_or_logos():
    start = HTML.index("const API_PROVIDER_FALLBACK=[")
    end = HTML.index("\n];", start)
    fallback = HTML[start:end]
    brand_start = HTML.index("const API_PROVIDER_BRAND_ASSETS={")
    brand_end = HTML.index("\n};", brand_start)
    brand_assets = HTML[brand_start:brand_end]
    brand_keys = {line.strip().split(":", 1)[0] for line in brand_assets.splitlines()[1:] if ":" in line}
    for provider in RETIRED_PROVIDERS:
        assert "{id:'" + provider + "'" not in fallback
        assert provider not in brand_keys


def test_first_run_tutorial_redirects_to_distribution_without_replaying_redirect():
    runtime = HTML.split('<script id="lw-getting-started-tutorial-runtime">', 1)[1].split("</script>", 1)[0]
    assert "firstRunTutorialActive=true" in runtime
    assert "window.showPage('distribuicao')" in runtime
    assert "if(goToDistribution&&typeof window.showPage==='function')" in runtime
