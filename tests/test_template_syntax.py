from pathlib import Path

from jinja2 import Environment


ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "app" / "templates"


def test_auth_template_parses_as_valid_jinja():
    source = (TEMPLATES / "auth.html").read_text(encoding="utf-8")
    Environment().parse(source)


def test_main_template_parses_as_valid_jinja():
    source = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    Environment().parse(source)

def test_mobile_summary_refresh_button_has_visible_touch_feedback():
    source = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    start = source.index('<section id="page-resumo"')
    end = source.index("</section>", start)
    summary_header = source[start:end]
    assert 'class="ghost summary-refresh-button"' in summary_header
    assert 'onclick="refreshManually()"' in summary_header

    css_start = source.index('id="v7-0-37-mobile-summary-refresh-button-feedback"')
    css_end = source.index("</style>", css_start)
    feedback_css = source[css_start:css_end]
    assert "@media(max-width:760px)" in feedback_css
    assert ".summary-refresh-button:active:not(:disabled)" in feedback_css
    assert "scale(.97)" in feedback_css
    assert "border-color:var(--blue)" in feedback_css
    assert "body.light-theme" in feedback_css
    assert "prefers-reduced-motion:reduce" in feedback_css
