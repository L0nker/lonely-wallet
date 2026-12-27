from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
STYLE_START = HTML.index("v7.0.44 — todos os filtros compartilham")
STYLE = HTML[STYLE_START:HTML.index("</style>", STYLE_START)]


def test_every_custom_filter_uses_one_highlight_for_hover_focus_and_selection():
    assert "--lw-filter-option-highlight:color-mix(in srgb,var(--blue) 21%,var(--panel2))" in STYLE
    for selector in (
        ".lw-select-menu .lw-select-option",
        ".prov-history-menu .native-dropdown-option",
        ".prov-history-menu .history-option",
        ".my-prov-period-menu .native-dropdown-option",
        ".my-prov-period-menu .period-option",
        ".prov-chart-period-menu .native-dropdown-option",
        ".prov-chart-period-menu .period-option",
        ".prov-total-menu button",
    ):
        assert selector in STYLE
    for state in (":hover", ":focus-visible", ".active", '[aria-selected="true"]', '[aria-pressed="true"]'):
        assert state in STYLE
    assert "background:var(--lw-filter-option-highlight)!important;" in STYLE
    assert "color:var(--text)!important;" in STYLE


def test_proventos_specific_filter_menus_cannot_override_the_shared_highlight():
    assert "body #page-proventos :is(" in STYLE
    for selector in (
        ".prov-chart-period-menu .native-dropdown-option",
        ".prov-history-menu .native-dropdown-option",
        ".my-prov-period-menu .native-dropdown-option",
        ".my-prov-period-menu .period-option",
        ".prov-total-menu button",
    ):
        assert selector in STYLE
    assert "background:#9ecbff" not in STYLE
    assert "color:#172033" not in STYLE


def test_selected_and_hovered_filter_options_keep_theme_aware_contrast():
    assert "var(--blue)" in STYLE
    assert "var(--panel2)" in STYLE
    assert "var(--text)" in STYLE
    assert "body.light-theme" not in STYLE or "body{" in STYLE


def test_first_my_proventos_status_filter_does_not_keep_a_legacy_blue_active_state():
    marker = "/* v7.0.29 — hover e seleção do primeiro filtro de Meus proventos usam o destaque global. */"
    start = HTML.index(marker)
    end = HTML.index("</style>", start)
    rule = HTML[start:end]
    assert ".period-option:hover" in rule
    assert ".period-option.active" in rule
    assert ".period-option[aria-selected=\"true\"]" in rule
    assert ".period-option:focus-visible" in rule
    assert "background:var(--lw-filter-option-highlight)!important;" in rule
    assert "background:#9ecbff" not in rule
    assert "background:rgba(158,203,255,.13)" not in rule
