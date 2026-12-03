from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app/templates/index.html").read_text(encoding="utf-8")


def test_fixed_income_total_uses_project_tooltip_for_real_total():
    assert 'const fixedIncomeRealTooltip=fixedIncomeDiscountSummary.complete' in HTML
    assert '`Valor total real\\n${brl(fixedIncomeDiscountSummary.total)}`' in HTML
    assert 'class="fixed-income-total-value-tooltip" data-app-tooltip=' in HTML
    assert 'fixedIncomeDiscountSubmetric' not in HTML
    assert 'Com descontos:' not in HTML


def test_patrimony_total_uses_floating_tooltip_without_dotted_underline():
    assert 'class="patrimony-total-value-hint" tabindex="0" role="note" data-app-tooltip=' in HTML
    assert 'class="value-hint patrimony-total-value-hint"' not in HTML
    assert '.patrimony-total-value-hint{display:inline-block!important;cursor:default!important;text-decoration:none!important;border-bottom:0!important' in HTML


def test_class_tooltip_helpers_return_only_question_and_amount():
    assert 'return `Quanto uma variação de ${pct(percentage)} representa?\\n${brl(result.amount)}`;' in HTML
    assert 'return `Quanto uma rentabilidade de ${pct(percentage)} representa?\\n${brl(result.amount)}`;' in HTML
