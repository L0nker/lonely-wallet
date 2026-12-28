"""Os textos dos cards de Rentabilidade precisam descrever a conta exibida."""
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_twelve_month_card_is_described_as_accumulated_not_average():
    start = HTML.index("function renderRentabilidadePage(")
    card = HTML[start:start + 4000]
    assert "factor*(1+Number(row.monthly)/100)" in card
    assert "Acumulado dos últimos 12 meses fechados, sem proventos" in card
    assert "Média mensal de" not in card


def test_total_comparison_states_the_value_without_dividends():
    assert "' (sem proventos: '+pct(range.portfolio)+')'" in HTML
