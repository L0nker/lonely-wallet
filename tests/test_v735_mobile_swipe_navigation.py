from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")


def test_mobile_swipe_navigation_uses_the_existing_primary_navigation_order():
    nav_start = HTML.index('<nav class="nav" id="nav"')
    nav_end = HTML.index('</nav>', nav_start)
    nav = HTML[nav_start:nav_end]
    pages = ("resumo", "proventos", "patrimonio", "lancamentos", "distribuicao", "rankings")
    positions = [nav.index(f'data-page="{page}"') for page in pages]
    assert positions == sorted(positions)
    assert "installMobileSwipePageNavigation" in HTML
    assert "deltaX<0?1:-1" in HTML
    assert "showPage(nextLink.dataset.page,'push')" in HTML


def test_mobile_swipe_navigation_respects_vertical_scroll_and_interactive_regions():
    start = HTML.index("/* v7.0.35: navegação entre páginas por gesto horizontal no mobile. */")
    end = HTML.index("function renderSpecificFields", start)
    script = HTML[start:end]
    assert "Math.abs(deltaX)<Math.abs(deltaY)*1.25" in script
    assert "SWIPE_THRESHOLD=56" in script
    assert "canvas" not in script and ".tablewrap" in script and "button" in script
    assert "overflowX==='auto'||overflowX==='scroll'" in script
    assert "lw-main-modal-open" in script
    assert "touchcancel" in script
    assert "touchmove" in script and "event.preventDefault()" in script


def test_proventos_evolution_card_matches_mobile_page_gutters():
    start = HTML.index('<style id="v7-0-35-mobile-proventos-card-alignment">')
    end = HTML.index("</style>", start)
    css = HTML[start:end]
    assert "#page-proventos .earnings-dashboard" in css
    assert "#page-proventos .earnings-main{display:block!important;padding:0!important;}" in css
    assert "#page-proventos .earnings-main>.panel" in css
    assert "width:100%!important;max-width:100%!important;min-width:0!important" in css
    assert "margin-left:0!important;margin-right:0!important" in css


def test_version_metadata_is_consistent_for_v7035():
    assert VERSION == CURRENT_VERSION
    assert f'version: "{CURRENT_VERSION}"' in COMPOSE
    assert COMPOSE.count(f"v={CURRENT_VERSION}") == 2
    assert f'"application_version": "{CURRENT_VERSION}"' in (ROOT / "app/static/vendor/chartjs-build-status.json").read_text(encoding="utf-8")
