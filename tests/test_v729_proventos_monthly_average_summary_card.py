from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "app/main.py").read_text(encoding="utf-8")


def test_summary_proventos_card_places_monthly_average_and_confirmed_total_side_by_side():
    card_start = HTML.index('>Proventos recebidos (12M)')
    card_end = HTML.index('</div></div>', card_start) + len('</div></div>')
    card = HTML[card_start:card_end]
    assert 'class="statdetail proventos-summary-pair"' in card
    assert '<div class="proventos-summary-item"><span>Média mensal</span>' in card
    assert '<div class="proventos-summary-item"><span>Total confirmado</span>' in card
    assert card.index('<span>Média mensal</span>') < card.index('<span>Total confirmado</span>')
    assert 'proventosMonthlyAverage.value' in card


def test_monthly_average_is_received_total_divided_by_months_with_receipts():
    assert "def _received_proventos_monthly_average(received_by_month, month_keys):" in MAIN
    assert "'media_mensal':received_monthly_average['average']" in MAIN
    assert "'media_mensal_meses':received_monthly_average['months']" in MAIN
    assert "'media_mensal':round(total_12m/12,2)" not in MAIN
    assert 'function receivedProventosMonthlyAverage(dashboard){' in HTML
    assert 'const count=monthsWithReceipts.length' in HTML


def test_monthly_average_is_not_based_on_upcoming_confirmed_payments():
    payload_start = MAIN.index('proventos_dashboard={')
    payload_end = MAIN.index('})', payload_start)
    payload = MAIN[payload_start:payload_end]
    assert "'media_mensal':received_monthly_average['average']" in payload
    assert "'total_confirmado_12m':total_confirmed_12m" in payload
    # Average uses the received_by_month aggregation, while future events are
    # added only to total_confirmed_12m.
    assert 'received_monthly_average = _received_proventos_monthly_average(received_by_month, month_keys)' in MAIN
