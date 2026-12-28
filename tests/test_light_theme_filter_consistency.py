from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def _style():
    marker = "v7.0.45 — filtros no tema claro usam exclusivamente"
    start = HTML.index(marker)
    end = HTML.index("</style>", start)
    return HTML[start:end]


def test_light_theme_filter_triggers_and_menus_use_theme_tokens():
    style = _style()
    for selector in (
        "body.light-theme .lw-select-button",
        "body.light-theme .lw-select-menu",
        ".prov-history-trigger",
        ".prov-chart-period-trigger",
        ".prov-total-trigger",
        ".prov-history-menu",
        ".my-prov-period-menu",
        ".prov-chart-period-menu",
        ".prov-total-menu",
    ):
        assert selector in style
    assert "background:var(--panel2)!important;" in style
    assert "color:var(--text)!important;" in style
    assert "border-color:var(--line)!important;" in style


def test_light_theme_filter_options_share_one_hover_and_selection_color():
    style = _style()
    for selector in (
        ".lw-select-menu .lw-select-option",
        ".native-dropdown-option",
        ".history-option",
        ".period-option",
        ".prov-total-menu",
    ):
        assert selector in style
    assert ':is(:hover,:focus-visible,.active,[aria-selected="true"],[aria-pressed="true"])' in style
    assert "background:var(--lw-filter-option-highlight)!important;" in style
    assert "color:var(--text)!important;" in style


def test_light_theme_nested_period_controls_keep_readable_colors():
    style = _style()
    assert ".history-search" in style
    assert ".my-prov-month-nav" in style
    assert ".period-title" in style
    assert "color:var(--muted)!important;" in style
