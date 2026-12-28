from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_mobile_popup_back_is_checked_before_page_navigation():
    handler = "window.addEventListener('popstate',event=>{if(window.handleLonelyWalletMobilePopupBack&&window.handleLonelyWalletMobilePopupBack(event))return;"
    assert handler in HTML


def test_mobile_popup_manager_tracks_modal_backdrops_and_pushes_history():
    runtime = HTML.split('id="v7-0-37-mobile-popup-back-navigation"', 1)[1].split("</script>", 1)[0]
    assert "const selector='.modalback, [id$=\"Back\"]'" in runtime
    assert "history.pushState(next,'',window.location.href)" in runtime
    assert "window.matchMedia('(max-width: 760px)')" in runtime


def test_mobile_back_closes_the_top_popup_through_its_close_button():
    runtime = HTML.split('id="v7-0-37-mobile-popup-back-navigation"', 1)[1].split("</script>", 1)[0]
    assert "const entry=stack.pop()" in runtime
    assert "entry.element.__lwPopupBackEntry=null" in runtime
    assert "element.querySelector('[data-popup-close], .modalhead .close, button.close, .close')" in runtime
    assert "closeButton.click()" in runtime


def test_clicking_x_removes_only_the_popup_history_entry():
    runtime = HTML.split('id="v7-0-37-mobile-popup-back-navigation"', 1)[1].split("</script>", 1)[0]
    assert "ignoreNextPop++" in runtime
    assert "history.back()" in runtime
    assert "if(ignoreNextPop>0){ignoreNextPop--;return true;}" in runtime


def test_proventos_distribution_popup_is_included_in_modal_back_manager():
    assert 'id="provDistributionBack"' in HTML
    runtime = HTML.split('id="v7-0-37-mobile-popup-back-navigation"', 1)[1].split("</script>", 1)[0]
    assert "const selector='.modalback, [id$=\"Back\"]'" in runtime
