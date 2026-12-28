from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_patrimony_filters_match_proventos_size_on_desktop():
    assert 'id="page-patrimonio"' in HTML
    assert "#page-patrimonio .patrimony-filter-switch{min-height:40px" in HTML
    assert "#page-patrimonio .patrimony-filter-switch .patrimony-filter-button{min-height:32px;padding:7px 12px!important;font-size:12px!important}" in HTML
