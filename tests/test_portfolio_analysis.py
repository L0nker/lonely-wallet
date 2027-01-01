
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_analysis_page_is_immediately_before_launches_in_navigation():
    nav = HTML[HTML.index('<nav class="nav" id="nav"'):HTML.index("</nav>", HTML.index('<nav class="nav" id="nav"'))]
    assert nav.index('data-page="analise"') < nav.index('data-page="lancamentos"')
    assert nav.index('data-page="analise"') + len('data-page="analise"') < nav.index('data-page="lancamentos"')


def test_analysis_page_exists_before_launches_and_is_not_paywall_blurred():
    analysis = HTML.index('<section id="page-analise"')
    launches = HTML.index('<section id="page-lancamentos"')
    assert analysis < launches
    section = HTML[analysis:launches]
    assert 'id="analysisContent"' in section
    assert "blur" not in section.lower()
    assert "bloquear" not in section.lower()


def test_analysis_uses_only_existing_dashboard_metrics_and_explains_limitations():
    for token in (
        "buildPortfolioAnalysisModel",
        "analysisMoney",
        "rentabilidade_parcial",
        "avaliacao",
        "total_12m",
        "grahamCalculations",
        "Math.sqrt(22.5*lpa*vpa)",
        "Preço-teto Graham",
        "ROE",
        "Superar o CDI em 12 meses",
        "não será estimada",
        "Número de Graham",
        "LPA e VPA",
        "O Número de Graham combina LPA e VPA",
        "não substitui",
        "índice informativo considera apenas diversificação",
    ):
        assert token in HTML
