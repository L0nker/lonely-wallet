from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_blue_hover_accent_covers_all_requested_pages():
    css = HTML.split(
        '<style id="v7-0-37-global-hover-accent-pages-and-popups">',
        1,
    )[1].split("</style>", 1)[0]
    for page in (
        "proventos",
        "patrimonio",
        "lancamentos",
        "distribuicao",
        "rankings",
        "favoritos",
        "resumo",
        "seguranca",
    ):
        assert f"#page-{page}" in css
    assert "button:hover:not(:disabled)" in css
    assert "border-color:var(--blue)!important" in css
    assert "box-shadow:0 0 0 1px" in css


def test_blue_hover_accent_covers_filters_and_popups():
    css = HTML.split(
        '<style id="v7-0-37-global-hover-accent-pages-and-popups">',
        1,
    )[1].split("</style>", 1)[0]
    for popup in (
        ".modalback",
        ".utility-modal-back",
        ".modal",
        ".pluggy-manager-overlay",
        ".pluggy-manager-dialog",
        ".pluggy-manager-inline",
    ):
        assert popup in css
    assert ".lw-select-button:hover" in css
    assert "select:hover:not(:disabled)" in css


def test_settings_page_keeps_title_without_manual_refresh_button_or_old_subtitle():
    section = HTML.split('<section id="page-seguranca"', 1)[1].split(
        '<section id="page-lancamentos"', 1
    )[0]
    assert "<h1>Configurações</h1>" in section
    assert 'id="settingsRefreshButton"' not in section
    assert "Gerencie sua conta, PIN, permissões e usuários conforme seu papel." not in section
