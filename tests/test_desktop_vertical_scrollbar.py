from pathlib import Path

HTML = Path("app/templates/index.html").read_text(encoding="utf-8")


def test_desktop_document_scrollbar_is_visible_and_draggable():
    hidden_rule = HTML.index("html::-webkit-scrollbar,body::-webkit-scrollbar,*::-webkit-scrollbar{display:none;width:0;height:0}")
    override_start = HTML.index('<style id="v7-0-38-desktop-vertical-scrollbar">')
    override_end = HTML.index("</style>", override_start)
    override = HTML[override_start:override_end]

    assert override_start > hidden_rule
    assert "@media (min-width:701px)" in override
    assert "overflow-y:auto!important" in override
    assert "scrollbar-width:thin!important" in override
    assert "html::-webkit-scrollbar" in override
    assert "width:12px!important" in override
    assert "html::-webkit-scrollbar-thumb" in override
    assert "html.light-theme::-webkit-scrollbar-thumb" in override
    assert HTML.index("</body></html>") > override_end


def test_mobile_scrollbar_behavior_is_not_overridden():
    override_start = HTML.index('<style id="v7-0-38-desktop-vertical-scrollbar">')
    override_end = HTML.index("</style>", override_start)
    override = HTML[override_start:override_end]

    assert "@media (min-width:701px)" in override
    assert "@media (max-width:" not in override
