from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app/templates/index.html").read_text(encoding="utf-8")


def test_fixed_income_total_uses_project_tooltip_for_real_total():
    assert 'const fixedIncomeRealTooltip=fixedIncomeDiscountSummary.complete' in HTML
    assert '`Valor total com desconto\\n${brl(fixedIncomeDiscountSummary.total)}`' in HTML
    assert 'class="fixed-income-total-value-tooltip" data-app-tooltip=' in HTML
    assert 'fixedIncomeDiscountSubmetric' not in HTML
    assert 'Com descontos:' not in HTML


def test_patrimony_total_value_has_no_tooltip_or_hint_decoration():
    card_start = HTML.index('class="card stat patrimony-stat-card"')
    card_end = HTML.index('</div>\n <div class="card stat">', card_start)
    card = HTML[card_start:card_end]
    assert '<div class="statvalue statvalue-inline"><span>${brl(summaryPatrimony)}</span>' in card
    assert 'data-app-tooltip' not in card
    assert 'tabindex="0"' not in card
    assert 'patrimony-total-value-hint' not in HTML


def test_class_tooltip_helpers_return_only_question_and_amount():
    assert 'return `Quanto uma variação de ${pct(percentage)} representa?\\n${brl(result.amount)}`;' in HTML
    assert 'return `Quanto uma rentabilidade de ${pct(percentage)} representa?\\n${brl(result.amount)}`;' in HTML


def test_fixed_income_total_label_and_value_keep_separate_vertical_lines():
    assert '<span class="asset-category-metric metric-total">Valor total${totalValueMarkup}</span>' in HTML
    assert '.fixed-income-total-value-tooltip{display:block!important' in HTML
    assert 'Valor total com desconto\\n${brl(fixedIncomeDiscountSummary.total)}' in HTML


def test_real_patrimony_is_the_discounted_total_without_proventos_or_tooltips():
    assert "const summaryPatrimonyWithDiscounts=calculatePatrimonyWithDiscountedFixedIncome(state.itens||[],summaryPatrimony);" in HTML
    assert "const summaryPatrimonyRealReturn=calculatePatrimonyDiscountReturn(summaryPatrimonyWithDiscounts,summaryApplied);" in HTML
    card_start = HTML.index('class="card stat patrimony-stat-card"')
    card_end = HTML.index('</div>\n <div class="card stat">', card_start)
    card = HTML[card_start:card_end]
    assert '<span>Patrimônio real</span><b class="statdetail-value-inline">' in card
    assert "${summaryPatrimonyWithDiscounts===null?'—':brl(summaryPatrimonyWithDiscounts)}" in card
    assert 'summaryPatrimonyRealReturn' in card
    assert 'Patrimônio com proventos' not in HTML
    assert 'summaryPatrimonyWithProventos' not in HTML
    assert 'patrimonyDiscountTooltip' not in HTML
    assert 'patrimonyDiscountWithProventosTooltip' not in HTML
    assert 'data-app-tooltip' not in card
    assert 'patrimony-proventos-tooltip' not in HTML

