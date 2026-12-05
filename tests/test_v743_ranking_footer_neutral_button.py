from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_full_ranking_link_uses_neutral_project_button_theme():
    css = HTML.split(
        '<style id="v7-0-37-ranking-footer-neutral-button-theme">',
        1,
    )[1].split("</style>", 1)[0]

    assert ".asset-ranking-footer a," in css
    assert "background:#222631!important" in css
    assert "border:1px solid var(--line)!important" in css
    assert "color:var(--text)!important" in css
    assert "background:#2478d4!important" not in css


def test_full_ranking_link_has_neutral_light_theme_and_blue_hover():
    css = HTML.split(
        '<style id="v7-0-37-ranking-footer-neutral-button-theme">',
        1,
    )[1].split("</style>", 1)[0]

    assert "body.light-theme .asset-ranking-footer a" in css
    assert "background:#f5f7fa!important" in css
    assert "color:#26364d!important" in css
    assert ".asset-ranking-footer a:hover" in css
    assert "border-color:var(--blue)!important" in css
