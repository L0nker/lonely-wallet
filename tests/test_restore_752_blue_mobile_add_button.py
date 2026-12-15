from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_blue_mobile_add_launch_shortcut_is_next_to_wallet_picker():
    header = HTML[HTML.index('<header class="top"'):HTML.index('</header>')]
    wallet_end = header.index('</div>', header.index('id="walletPicker"'))
    add_button = header.index('id="mobileAddOperationButton"')
    investor_link = header.index('class="investidor10-link"')
    assert wallet_end < add_button < investor_link

    button_end = header.index('</button>', add_button)
    button = header[add_button:button_end]
    assert 'aria-label="Adicionar lançamento"' in button
    assert 'title="Adicionar lançamento"' in button
    assert 'openModal' in button
    assert '<path d="M12 5v14M5 12h14"' in button

    css_start = HTML.index('<style id="v7-0-37-mobile-add-launch-shortcut">')
    css_end = HTML.index('</style>', css_start)
    css = HTML[css_start:css_end]
    assert '#mobileAddOperationButton{display:none!important}' in css
    assert '@media(max-width:760px)' in css
    assert 'background:#2478d4!important' in css
    assert 'border:1px solid #2478d4!important' in css
    assert '#topActions > .primary{display:none!important}' in css
    assert '@media(max-width:380px)' in css


def test_desktop_add_launch_action_remains_available():
    header = HTML[HTML.index('<header class="top"'):HTML.index('</header>')]
    assert '＋ Adicionar lançamento' in header
    assert 'onclick="openModal(' in header
