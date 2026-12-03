from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "app/main.py").read_text(encoding="utf-8")


def test_summary_proventos_card_shows_monthly_average_between_total_and_confirmed():
    card_start = HTML.index('>Proventos recebidos (12M)')
    card_end = HTML.index('</div></div>', card_start) + len('</div></div>')
    card = HTML[card_start:card_end]

    assert '<span>Média mensal</span>' in card
    assert 'brl(provDash.media_mensal??(Number(provDash.total_12m||0)/12))' in card
    assert 'brl(provDash.total_12m||0)' in card
    assert 'brl(provDash.total_confirmado_12m??provDash.total_12m??0)' in card
    assert card.index('<span>Média mensal</span>') < card.index('<span>Total confirmado</span>')


def test_monthly_average_uses_received_last_12_months_not_confirmed_total():
    # The dashboard API exposes media_mensal as received total for the last
    # twelve months divided by twelve. Future announced income is not included.
    assert "'media_mensal':round(total_12m/12,2)" in MAIN
    assert "'total_confirmado_12m':total_confirmed_12m" in MAIN
