import json
import app.main as m


def _events(path='/api/corporate-events'):
    with m.app.test_request_context(path):
        m.init_db()
        resp = m.corporate_events_collection()
        return json.loads(resp.get_data(as_text=True))['events']


def test_events_hidden_for_unheld_tickers_and_shown_when_held():
    with m.app.test_request_context('/'):
        m.init_db()
        con = m.db()
        con.execute("DELETE FROM operacoes WHERE ticker IN ('RPRI11','RBRR11','VCJR11','PCIP11')")
        con.commit()
    assert [e for e in _events() if e['ticker_antigo'] in ('RPRI11', 'RBRR11', 'VCJR11')] == []
    with m.app.test_request_context('/'):
        con = m.db()
        con.execute("INSERT INTO operacoes (ticker,tipo,lado,quantidade,preco,data,custos,status,detalhes) "
                    "VALUES ('RPRI11','fii','compra',3,70,'2026-01-10',0,'executada','{}')")
        con.commit()
    try:
        shown = {e['ticker_antigo'] for e in _events()}
        assert 'RPRI11' in shown and 'VCJR11' not in shown
    finally:
        with m.app.test_request_context('/'):
            con = m.db()
            con.execute("DELETE FROM operacoes WHERE ticker='RPRI11'")
            con.commit()


def test_ignored_events_are_not_listed():
    with m.app.test_request_context('/'):
        m.init_db()
        con = m.db()
        con.execute("INSERT INTO operacoes (ticker,tipo,lado,quantidade,preco,data,custos,status,detalhes) "
                    "VALUES ('VCJR11','fii','compra',3,70,'2026-01-10',0,'executada','{}')")
        con.execute("UPDATE corporate_events SET ignorado_em='2026-12-20T10:00:00-03:00' WHERE ticker_antigo='VCJR11'")
        con.commit()
    try:
        assert 'VCJR11' not in {e['ticker_antigo'] for e in _events()}
    finally:
        with m.app.test_request_context('/'):
            con = m.db()
            con.execute("DELETE FROM operacoes WHERE ticker='VCJR11'")
            con.execute("UPDATE corporate_events SET ignorado_em='' WHERE ticker_antigo='VCJR11'")
            con.commit()


def test_corporate_events_card_lives_in_lancamentos_with_pagination():
    from pathlib import Path
    html = (Path(m.__file__).parent / 'templates' / 'index.html').read_text(encoding='utf-8')
    lanc = html[html.index('id="page-lancamentos"'):html.index('id="page-seguranca"')] if html.index('id="page-lancamentos"') < html.index('id="page-seguranca"') else ''
    seg_start = html.index('id="page-seguranca"')
    assert 'id="corporateEventsSettings"' in html
    pos = html.index('id="corporateEventsSettings"')
    assert html.index('id="operationGroups"') < pos < html.index('id="page-favoritos"')
    assert 'CORPORATE_EVENT_PAGE_SIZE=5' in html and 'id="corporateEventPagination"' in html



def test_ignored_events_are_hidden_by_default_but_available_when_settings_requests_them():
    with m.app.test_request_context('/'):
        m.init_db()
        con = m.db()
        con.execute(
            "INSERT INTO operacoes (ticker,tipo,lado,quantidade,preco,data,custos,status,detalhes) "
            "VALUES ('VCJR11','fii','compra',3,70,'2026-01-10',0,'executada','{}')"
        )
        con.execute(
            "UPDATE corporate_events SET ignorado_em='2026-12-20T10:00:00-03:00' WHERE ticker_antigo='VCJR11'"
        )
        con.commit()
    try:
        assert 'VCJR11' not in {e['ticker_antigo'] for e in _events()}
        settings_events = _events('/api/corporate-events?incluir_ignorados=1')
        assert 'VCJR11' in {e['ticker_antigo'] for e in settings_events}
        ignored = next(e for e in settings_events if e['ticker_antigo'] == 'VCJR11')
        assert ignored['status'] == 'ignorado'
    finally:
        with m.app.test_request_context('/'):
            con = m.db()
            con.execute("DELETE FROM operacoes WHERE ticker='VCJR11'")
            con.execute("UPDATE corporate_events SET ignorado_em='' WHERE ticker_antigo='VCJR11'")
            con.commit()
