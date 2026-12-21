from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")




def test_mobile_hides_only_duplicate_summary_add_operation_button():
    assert 'class="primary summary-mobile-duplicate-action"' in HTML
    css_start = HTML.index('<style id="v6-1-16-mobile-summary-action">')
    css_end = HTML.index('</style>', css_start)
    mobile_css = HTML[css_start:css_end]
    assert "@media (max-width: 760px)" in mobile_css
    assert "#page-resumo .summary-mobile-duplicate-action { display: none !important; }" in mobile_css
    # Header action remains available; the manual summary refresh control is removed.
    header = HTML[HTML.index('<header class="top"'):HTML.index('</header>')]
    summary = HTML[HTML.index('<section id="page-resumo"'):HTML.index('<section id="page-proventos"')]
    assert 'onclick="openModal(\'op\')"' in header
    assert 'onclick="refresh()"' not in summary




def test_release_version_metadata_is_consistent():
    assert VERSION
    assert f'version: "{VERSION}"' in COMPOSE
    assert f'v={VERSION}' in COMPOSE
    assert f"Versão {VERSION}" not in README
    assert "Destaques da versão" not in README
