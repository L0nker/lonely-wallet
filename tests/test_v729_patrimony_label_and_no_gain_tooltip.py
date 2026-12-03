from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app/templates/index.html").read_text(encoding="utf-8")


def test_patrimony_discount_label_is_patrimonio_real():
    marker = '<div class="card stat patrimony-stat-card">'
    start = HTML.index(marker)
    end = HTML.index('</div>\n <div class="card stat">', start)
    card = HTML[start:end]
    assert '<span>Patrimônio real</span>' in card
    assert 'Patrimônio total com descontos' not in card


def test_total_capital_gain_percentage_has_no_native_title_tooltip():
    marker = '<div class="card stat patrimony-stat-card">'
    start = HTML.index(marker)
    end = HTML.index('</div>\n <div class="card stat">', start)
    card = HTML[start:end]
    assert '${pct(portfolioReturn)}' in card
    assert 'Ganho de capital de' not in card
    assert 'title=' not in card
