from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_my_proventos_period_menu_has_high_contrast_active_selection():
    marker = "/* v7.0.29 — seleção visível do período em Meus proventos no tema escuro */"
    assert marker in HTML
    assert "#page-proventos .my-provents-toolbar .my-prov-period-menu .period-option.active" in HTML
    assert "background:#9ecbff!important" in HTML
    assert "color:#172033!important" in HTML


def test_selected_period_text_and_radio_are_styled_together():
    assert "#page-proventos .my-provents-toolbar .my-prov-period-menu .period-option.active span" in HTML
    assert "#page-proventos .my-provents-toolbar .my-prov-period-menu .period-option.active input" in HTML
    assert "accent-color:#245b91!important" in HTML


def test_period_filter_logic_and_selection_class_are_preserved():
    assert "class=\"period-option ${myProvPeriod===value?'active':''}\"" in HTML
    assert "checked:''" not in HTML
    assert "function setMyProvPeriod(value){myProvPeriod=value;myProvPage=1;renderProventosDashboard();}" in HTML
    assert "function filterMyProvents(rows,eventType)" in HTML


def test_chart_history_and_my_proventos_use_same_selected_color():
    chart_active = ".prov-history-menu .native-dropdown-option:hover,.prov-history-menu .native-dropdown-option.active"
    assert chart_active in HTML
    assert "background:#9ecbff!important;color:#172033!important" in HTML
    assert "#page-proventos .my-provents-toolbar .my-prov-period-menu .period-option.active" in HTML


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
    end = HTML.index("\\nfunction openProvDistributionModal(", start)
    filter_source = HTML[start:end]
    assert "['todos','Todos os status']" in filter_source
