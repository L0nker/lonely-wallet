from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_my_proventos_period_menu_has_the_shared_active_selection_style():
    marker = "/* v7.0.29 — hover e seleção do primeiro filtro de Meus proventos usam o destaque global. */"
    assert marker in HTML
    start = HTML.index(marker)
    end = HTML.index("</style>", start)
    menu_style = HTML[start:end]
    assert ".my-prov-period-menu .period-option:hover" in menu_style
    assert ".my-prov-period-menu .period-option.active" in menu_style
    assert ".my-prov-period-menu .period-option:focus-visible" in menu_style
    assert "--lw-filter-option-highlight:color-mix(in srgb,var(--blue) 21%,var(--panel2))" in HTML
    assert "background:var(--lw-filter-option-highlight)!important;" in menu_style
    assert "color:var(--text)!important;" in menu_style
    assert "#9ecbff" not in menu_style
    assert "#172033" not in menu_style


def test_selected_period_text_and_button_are_styled_together():
    assert '#page-proventos .my-provents-toolbar .my-prov-period-menu .period-option.active span' in HTML
    assert '<button type="button" role="option"' in HTML
    assert 'class="period-option ' in HTML
    assert 'native-dropdown-option' in HTML
    assert "aria-pressed=\"${myProvPeriod===value?'true':'false'}\"" in HTML
    assert '<input type="radio" name="myProvPeriodChoice"' not in HTML


def test_period_filter_logic_and_selection_class_are_preserved():
    assert 'class="period-option ' in HTML
    assert "myProvPeriod===value?" in HTML
    assert 'native-dropdown-option' in HTML
    assert "checked:''" not in HTML
    assert "function setMyProvPeriod(value){myProvPeriod=value;myProvPage=1;renderProventosDashboard();}" in HTML
    assert "function filterMyProvents(rows,eventType)" in HTML


def test_chart_history_and_my_proventos_use_the_unified_filter_highlight():
    chart_active = ".prov-history-menu .native-dropdown-option:hover,.prov-history-menu .native-dropdown-option.active"
    assert chart_active in HTML
    assert "background:var(--lw-filter-option-highlight)!important;color:var(--text)!important;" in HTML
    assert "#page-proventos .my-provents-toolbar .my-prov-period-menu .period-option.active" in HTML
    assert "body #page-proventos :is(" in HTML


def test_my_proventos_defaults_to_all_payment_dates():
    marker = "let myProvPeriod='todos',myProvMonthYear=new Date().getFullYear()"
    assert marker in HTML
    start = HTML.index("function filterMyProvents(rows,eventType){")
    end = HTML.index("\nfunction renderMyProvFilters(", start)
    filter_source = HTML[start:end]
    assert "let inPeriod=true;" in filter_source
    assert "if(myProvPeriod==='ano_atual')" in filter_source
    assert "else if(myProvPeriod==='recebidos')" in filter_source

def test_my_proventos_all_status_label_is_explicit():
    start = HTML.index("function renderMyProvFilters(rows,eventType){")
    end = HTML.index("\nfunction openProvDistributionModal(", start)
    filter_source = HTML[start:end]
    assert "['todos','Todos os status']" in filter_source


def test_my_proventos_period_choices_are_buttons_without_radio_bullets():
    start = HTML.index("function renderMyProvFilters(rows,eventType){")
    end = HTML.index("\nfunction openProvDistributionModal(", start)
    filter_source = HTML[start:end]
    assert '<button type="button" role="option"' in filter_source
    assert 'class="period-option ' in filter_source
    assert 'native-dropdown-option' in filter_source
    assert '<input type="radio" name="myProvPeriodChoice"' not in filter_source
    assert 'aria-pressed="' in filter_source
    assert '.my-prov-period-menu .period-option{display:flex;align-items:center;gap:0;' in HTML


def test_my_proventos_period_menu_hides_redundant_period_and_quick_filter_headings():
    start = HTML.index("function renderMyProvFilters(rows,eventType){")
    end = HTML.index("\nfunction openProvDistributionModal(", start)
    filter_source = HTML[start:end]
    assert '<div class="period-title">Período</div>' not in filter_source
    assert '<div class="period-title">Filtros rápidos</div>' not in filter_source
    assert '<div class="period-section">' in filter_source
    assert "['todos','Todos os status']" in filter_source


def test_my_proventos_period_options_use_the_shared_dropdown_style():
    start = HTML.index("function renderMyProvFilters(rows,eventType){")
    end = HTML.index("\nfunction openProvDistributionModal(", start)
    filter_source = HTML[start:end]
    assert 'native-dropdown-option' in filter_source
    assert 'role="option"' in filter_source
    assert '.my-prov-period-menu .native-dropdown-option' in HTML


def test_my_proventos_period_menu_matches_evolution_spacing_and_shared_hover_style():
    assert '#page-proventos .my-provents-toolbar .my-prov-period-menu{' in HTML
    assert 'width:285px!important;max-width:min(285px,calc(100vw - 40px))!important;' in HTML
    assert 'padding:12px 14px!important;gap:9px!important;' in HTML
    assert '#page-proventos .my-provents-toolbar .my-prov-period-menu .period-section{' in HTML
    assert 'display:grid!important;gap:8px!important;' in HTML
    assert '.my-prov-period-menu .period-option' in HTML
    assert 'body #page-proventos :is(' in HTML
    assert 'background:var(--lw-filter-option-highlight)!important;color:var(--text)!important;' in HTML
    assert 'background:#151821!important' not in HTML[HTML.index('v7.0.44 — todos os filtros compartilham'):]


def test_proventos_filter_chevrons_share_evolution_right_spacing():
    assert '#page-proventos .prov-chart-period-trigger{padding:0 12px!important}' in HTML
    trigger_rule = (
        '#page-proventos .earnings-history-toolbar .prov-history-trigger,' + chr(10)
        + '#page-proventos .my-provents-toolbar .prov-history-trigger{'
    )
    start = HTML.rindex(trigger_rule)
    end = HTML.index('}', start)
    assert 'padding:0 12px!important' in HTML[start:end]
    assert 'padding:0 36px 0 12px!important' not in HTML[start:end]
    chevron_rule = '.prov-history-trigger .prov-total-chevron,.prov-chart-period-trigger .prov-total-chevron'
    assert chevron_rule in HTML
    assert 'margin:0 0 0 auto!important' in HTML
