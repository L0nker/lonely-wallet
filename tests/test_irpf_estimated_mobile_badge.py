from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_estimated_income_badge_has_dedicated_class():
    assert 'ir-badge no ir-income-estimated">Estimado</span>' in HTML


def test_estimated_badge_moves_below_description_only_on_mobile():
    mobile_start = HTML.index("@media(max-width:640px){ #page-imposto table.data")
    mobile_end = HTML.index("</style>", mobile_start)
    mobile_css = HTML[mobile_start:mobile_end]
    assert "#page-imposto table.data td.ir-text{display:block!important;width:100%!important;" in mobile_css
    assert "#page-imposto table.data td.ir-text::before{display:block;width:100%;" in mobile_css
    assert "#page-imposto table.data td.ir-text>span.ir-private{display:block;width:100%;" in mobile_css
    assert "box-sizing:border-box!important;text-align:left!important" in mobile_css
    assert "#page-imposto table.data td.ir-text .ir-income-estimated{display:inline-flex;" in mobile_css
    assert "margin-top:6px" in mobile_css
    assert ".ir-income-estimated" not in HTML[:mobile_start]
