from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_analysis_page_is_immediately_before_launches_in_navigation():
    nav_start = HTML.index('<nav class="nav" id="nav"')
    nav = HTML[nav_start:HTML.index("</nav>", nav_start)]
    assert nav.index('data-page="analise"') < nav.index('data-page="lancamentos"')


def test_analysis_page_exists_before_launches_and_is_not_paywall_blurred():
    analysis = HTML.index('<section id="page-analise"')
    launches = HTML.index('<section id="page-lancamentos"')
    assert analysis < launches
    section = HTML[analysis:launches]
    assert 'id="analysisContent"' in section
    assert "blur" not in section.lower()
    assert "bloquear" not in section.lower()


def test_analysis_opportunities_use_graham_only_for_supported_share_data():
    model_start = HTML.index("function buildPortfolioAnalysisModel(")
    model_end = HTML.index("\\nfunction analysisStatusLabel(", model_start)
    model = HTML[model_start:model_end]
    assert "Math.sqrt(22.5*lpa*vpa)" in model
    assert "categoryOf(item)==='acao'" in model
    assert "preco_teto_bazin" not in model
    assert "grahamInputsCount:grahamInputs.length" in model
    assert "grahamActionCount:grahamActions.length" in model


def test_analysis_layout_exposes_graham_opportunities_and_portfolio_panels():
    renderer_start = HTML.index("function analysisStatusLabel(")
    renderer_end = HTML.index("\\nfunction positionReturnPercentage(", renderer_start)
    renderer = HTML[renderer_start:renderer_end]
    for component in (
        "Análise inteligente de carteira",
        "Saúde financeira da carteira",
        "Análise de risco da carteira",
        "Destaques de performance",
        "Preço-teto Graham",
        "Insights da carteira",
        "Pontos de atenção",
    ):
        assert component in renderer
    assert "<details class=" in renderer
