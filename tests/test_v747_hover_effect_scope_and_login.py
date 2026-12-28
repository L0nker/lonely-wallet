from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
AUTH = (ROOT / "app/templates/auth.html").read_text(encoding="utf-8")


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_new_blue_button_hover_does_not_override_summary_asset_category_cards():
    css = block_after(
        HTML,
        '<style id="v7-0-37-global-hover-accent-pages-and-popups">',
        "/* Os filtros do Resumo",
    )
    assert "#page-resumo" not in css

    summary_hover = block_after(
        HTML,
        "#page-resumo .asset-category-head:hover,",
        "#page-resumo .position-category-arrow:hover",
    )
    assert "box-shadow:none!important" in summary_hover
    assert ".asset-category-head:hover{background:#272c37}" in HTML
    assert ".summary-position-groups .summary-category-toggle:hover{background:transparent}" in HTML


def test_new_blue_hover_is_kept_on_asset_move_arrows_only_in_summary():
    css = block_after(
        HTML,
        "#page-resumo .position-category-arrow:hover",
        "/* Efeito também nos botões",
    )
    assert "border-color:var(--blue)!important" in css
    assert "box-shadow:0 0 0 1px" in css


def test_proventos_monthly_history_and_my_dividends_filters_get_blue_hover():
    css = block_after(
        HTML,
        "/* Filtros especiais de Histórico mensal",
        "/* Em Meus ativos",
    )
    assert "#page-proventos .earnings-history-toolbar .prov-history-trigger:hover" in css
    assert "#page-proventos .my-provents-toolbar .prov-history-trigger:hover" in css
    assert "#page-proventos .prov-chart-period-trigger:hover" in css
    assert "border-color:var(--blue)!important" in css
    assert "box-shadow:0 0 0 1px" in css


def test_top_header_buttons_receive_the_blue_hover_accent():
    css = block_after(
        HTML,
        "/* Efeito também nos botões e atalhos da faixa superior. */",
        "</style>",
    )
    assert ".top .topright button:hover:not(:disabled)" in css
    assert ".top .wallet-picker-trigger:hover" in css
    assert ".top .investidor10-link:hover" in css
    assert "border-color:var(--blue)!important" in css
    assert "box-shadow:0 0 0 1px" in css


def test_login_enter_button_has_the_same_hover_feedback():
    assert '<button id="submit" type="submit">Entrar</button>' in AUTH
    css = block_after(AUTH, "/* Mesmo destaque de hover azul", "</style>")
    assert "#submit:hover:not(:disabled)" in css
    assert "border-color:#78b7f5" in css
    assert "box-shadow:0 0 0 2px rgba(36,120,212,.28)" in css
    assert "#submit:focus-visible" in css
