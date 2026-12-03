from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app/main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_backend_monthly_average_uses_only_months_with_confirmed_receipts():
    assert "def _received_proventos_monthly_average(received_by_month, month_keys):" in MAIN
    assert "available_months.append(amount)" in MAIN
    assert "'average': round(total / count, 2) if count else 0.0" in MAIN
    assert "'media_mensal':received_monthly_average['average']" in MAIN
    assert "'media_mensal_meses':received_monthly_average['months']" in MAIN
    assert "'media_mensal':round(total_12m/12,2)" not in MAIN


def test_summary_and_proventos_page_recalculate_monthly_average_from_snapshot_months():
    assert "function receivedProventosMonthlyAverage(dashboard){" in HTML
    assert "monthly.filter(row=>" in HTML
    assert "const count=monthsWithReceipts.length" in HTML
    assert "receivedProventosMonthlyAverage(provDash)" in HTML
    assert "receivedProventosMonthlyAverage(d)" in HTML


def test_proventos_summary_pair_is_horizontal_with_left_and_right_values():
    start = HTML.index('>Proventos recebidos (12M)')
    end = HTML.index('</div></div>', start) + len('</div></div>')
    card = HTML[start:end]
    assert 'class="statdetail proventos-summary-pair"' in card
    assert '<div class="proventos-summary-item"><span>Média mensal</span>' in card
    assert '<div class="proventos-summary-item"><span>Total confirmado</span>' in card
    assert "proventosMonthlyAverage.value" in card
    assert 'O Total confirmado soma os recebimentos aos proventos já anunciados' in card
    assert '.proventos-summary-pair{' in HTML
    assert 'grid-template-columns:minmax(0,1fr) minmax(0,1fr)' in HTML


def test_patrimony_with_proventos_uses_total_plus_confirmed_received_income():
    assert "const summaryPatrimonyWithProventos=Number((summaryPatrimony+summaryReceivedProventos).toFixed(2));" in HTML
    assert '>Patrimônio com proventos</span>' in HTML
    assert 'brl(summaryPatrimonyWithProventos)' in HTML
    assert "summaryPatrimonyWithDiscounts+summaryReceivedProventos" in HTML
    assert "Patrimônio total com descontos" in HTML
    assert "Patrimônio com proventos" in HTML
    assert "Patrimônio com descontos e proventos" in HTML
    assert "patrimonyDiscountTooltip" in HTML
    assert "patrimonyDiscountWithProventosTooltip" in HTML
    assert "summaryPatrimonyWithDiscounts+summaryReceivedProventos" in HTML
    assert 'class="statdetail-value-inline patrimony-proventos-tooltip"' in HTML
    assert '<span>Patrimônio com proventos</span><b class="statdetail-value-inline patrimony-proventos-tooltip"' in HTML


def test_patrimony_total_uses_project_themed_tooltip_and_no_native_title():
    start = HTML.index('class="card stat patrimony-stat-card"')
    end = HTML.index('</div></div>', start) + len('</div></div>')
    card = HTML[start:end]
    assert 'class="patrimony-total-value-hint"' in card
    assert 'data-app-tooltip="${escapeHTML(patrimonyDiscountTooltip)}"' in card
    assert 'tabindex="0"' in card
    assert 'class="value-hint patrimony-total-value-hint"' not in card
    assert 'border-bottom:0!important' in HTML
    assert 'title="Ganho de capital' not in card
    assert 'cursor:default!important' in HTML
    assert '<span>Patrimônio total com descontos</span>' not in card


def test_opportunity_action_uses_profit_button_corner_radius_without_changing_color():
    style_start = HTML.index('<style id="v7-0-29-summary-card-details">')
    style_end = HTML.index('</style>', style_start)
    css = HTML[style_start:style_end]
    assert '.insight-card .insight-action{' in css
    assert 'border-radius:5px' in css
    assert 'padding:5px 9px' in css
    assert 'background:transparent' not in css  # keep color supplied by the existing component rule
    base_start = HTML.index('.insight-action{')
    base = HTML[base_start:HTML.index('}', base_start)]
    assert 'background:transparent' in base
    assert 'color:var(--text)' in base


def test_tooltips_use_project_theme_and_normal_cursor():
    assert '<style id="v7-0-28-global-themed-tooltips">' in HTML
    global_styles = HTML[HTML.index('<style id="v7-0-28-global-themed-tooltips">'):]
    cursor_rules = global_styles[:global_styles.index('</style>')]
    for selector in ('.value-hint', '.info-tip', '.variation-money-trigger', '.profitability-money-trigger'):
        assert selector in cursor_rules
    assert 'cursor: default !important;' in cursor_rules


def test_release_version_remains_729():
    assert (ROOT / 'VERSION').read_text(encoding='utf-8').strip() == '7.0.29'
