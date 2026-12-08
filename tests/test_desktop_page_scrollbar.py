from pathlib import Path

HTML = Path("app/templates/index.html").read_text(encoding="utf-8")


def test_desktop_uses_a_visible_native_page_scrollbar():
    styles = HTML.split("/* v12 — layout responsivo: barra principal do desktop visível", 1)[1].split(".nav{", 1)[0]
    assert "@media(min-width:761px)" in styles
    assert "html{overflow-y:scroll" in styles
    assert "scrollbar-width:thin" in styles
    assert "html::-webkit-scrollbar,body::-webkit-scrollbar" in styles
    assert "width:13px!important" in styles
    assert "scrollbar-gutter:stable" in styles


def test_internal_scroll_areas_and_mobile_scrollbar_behavior_are_preserved():
    styles = HTML.split("/* v12 — layout responsivo: barra principal do desktop visível", 1)[1].split(".nav{", 1)[0]
    assert "@media(max-width:760px)" in styles
    assert "html::-webkit-scrollbar,body::-webkit-scrollbar{display:none;width:0;height:0}" in styles
    assert "*:not(html):not(body)::-webkit-scrollbar{display:none;width:0;height:0}" in styles
