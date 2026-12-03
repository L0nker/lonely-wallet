from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app/templates/index.html").read_text(encoding="utf-8")


def test_fixed_income_total_uses_project_tooltip_for_real_total():
    assert 'const fixedIncomeRealTooltip=fixedIncomeDiscountSummary.complete' in HTML
    assert '`Valor total com desconto\\n${brl(fixedIncomeDiscountSummary.total)}`' in HTML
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


def test_fixed_income_total_label_and_value_keep_separate_vertical_lines():
    assert '<span class="asset-category-metric metric-total">Valor total${totalValueMarkup}</span>' in HTML
    assert '.fixed-income-total-value-tooltip{display:block!important' in HTML
    assert 'Valor total com desconto\\n${brl(fixedIncomeDiscountSummary.total)}' in HTML


def test_patrimony_tooltips_show_discounted_total_and_discounted_total_plus_received_proventos():
    assert "const patrimonyDiscountTooltip=summaryPatrimonyWithDiscounts===null" in HTML
    assert '`Patrimônio total com descontos\\n${brl(summaryPatrimonyWithDiscounts)}`' in HTML
    assert "const patrimonyDiscountWithProventosTooltip=summaryRealWithProventos===null" in HTML
    assert '`Patrimônio com descontos e proventos\\n${brl(summaryRealWithProventos)}`' in HTML
    assert 'data-app-tooltip="${escapeHTML(patrimonyDiscountTooltip)}"' in HTML
    assert 'data-app-tooltip="${escapeHTML(patrimonyDiscountWithProventosTooltip)}"' in HTML
    assert '`Patrimônio com descontos e proventos\\n${brl(summaryRealWithProventos)}`' in HTML
    card_start = HTML.index('class="card stat patrimony-stat-card"')
    card_end = HTML.index('</div></div>', card_start) + len('</div></div>')
    card = HTML[card_start:card_end]
    assert '<span>Patrimônio com proventos</span><b class="statdetail-value-inline patrimony-proventos-tooltip"' in card
    assert card.count('data-app-tooltip="${escapeHTML(patrimonyDiscountWithProventosTooltip)}"') == 1
    assert 'patrimony-proventos-tooltip" tabindex="0"' in card
