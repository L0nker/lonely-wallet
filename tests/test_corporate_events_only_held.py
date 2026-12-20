import json
import app.main as m


def _events():
    with m.app.test_request_context('/api/corporate-events'):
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


def test_b3_import_has_progress_bar():
    from pathlib import Path
    html = (Path(m.__file__).parent / 'templates' / 'index.html').read_text(encoding='utf-8')
    assert 'id="b3Progress"' in html and 'xhr.upload.onprogress' in html
