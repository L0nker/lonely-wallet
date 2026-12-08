"""Global scrollbar visibility policy: only the page scrollbar remains visible."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_main_page_scrollbar_remains_visible_on_desktop_and_mobile():
    policy = HTML[HTML.rindex('<style id="global-scrollbar-policy">'):]
    assert "html{" in policy
    assert "overflow-y:scroll!important" in policy
    assert "scrollbar-width:thin!important" in policy
    assert "html::-webkit-scrollbar," in policy
    assert "display:block!important" in policy
    assert "width:7px!important;height:7px!important" in policy


def test_nested_scrollbars_are_hidden_without_disabling_scrolling():
    policy = HTML[HTML.rindex('<style id="global-scrollbar-policy">'):]
    assert "*:not(html):not(body){" in policy
    assert "scrollbar-width:none!important" in policy
    assert "-ms-overflow-style:none!important" in policy
    assert "*:not(html):not(body)::-webkit-scrollbar{" in policy
    assert "display:none!important" in policy
    assert "overflow:hidden" not in policy


def test_internal_scrollable_elements_keep_their_overflow_rules():
    assert ".tablewrap{overflow:auto" in HTML
    assert ".wallet-picker-menu{" in HTML and "overflow-y:auto" in HTML
    assert ".pluggy-manager-overlay{" in HTML and "overflow:auto" in HTML
