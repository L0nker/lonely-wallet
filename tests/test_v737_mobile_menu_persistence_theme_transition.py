from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_mobile_actions_menu_restores_last_open_state():
    assert "MOBILE_HEADER_MENU_STORAGE_KEY='lonelyWalletMobileHeaderMenuOpenV1'" in HTML
    assert "localStorage.getItem(MOBILE_HEADER_MENU_STORAGE_KEY)==='1'" in HTML
    assert "syncMobileHeaderMenuState();" in HTML
    assert "localStorage.setItem(MOBILE_HEADER_MENU_STORAGE_KEY,mobileHeaderMenuOpenPreference?'1':'0')" in HTML


def test_mobile_actions_menu_stays_open_after_actions_and_closes_only_by_toggle():
    assert "function toggleMobileHeaderMenu(){setMobileHeaderMenuOpen(!mobileHeaderMenuOpenPreference);}" in HTML
    assert "function keepMobileHeaderMenuOpenAfterAction(event)" in HTML
    assert "document.addEventListener('click',keepMobileHeaderMenuOpenAfterAction)" in HTML
    assert "window.addEventListener('pageshow',syncMobileHeaderMenuState)" in HTML
    assert "window.addEventListener('popstate',syncMobileHeaderMenuState)" in HTML
    assert 'onclick="togglePrivacy()"' in HTML
    assert 'onclick="toggleTheme()"' in HTML
    assert 'onclick="showPage(\\'favoritos\\')"' in HTML
    assert 'onclick="showPage(\\'seguranca\\')"' in HTML
    assert 'onclick="openModal(\\'op\\')"' in HTML
    assert "closeMobileHeaderMenu();togglePrivacy()" not in HTML
    assert "closeMobileHeaderMenu();toggleTheme()" not in HTML

def test_mobile_menu_preference_survives_orientation_resize():
    assert "window.addEventListener('resize',syncMobileHeaderMenuState,{passive:true})" in HTML
    assert "mobileHeaderMenuOpenPreference&&isCompactMobileHeaderViewport()" in HTML


def test_theme_switch_uses_short_global_color_transition():
    assert "root.classList.add('lw-theme-transition')" in HTML
    assert "applyTheme(light);" in HTML
    assert "transition-duration:280ms!important" in HTML
    assert "window.setTimeout(()=>{" in HTML
    assert "root?.classList.remove('lw-theme-transition')" in HTML


def test_theme_transition_respects_reduced_motion():
    assert "@media (prefers-reduced-motion: reduce)" in HTML
    patch = HTML.split('id="v7-0-37-mobile-menu-persistence-and-theme-transition"', 1)[1].split("</style>", 1)[0]
    assert "transition-duration:0.01ms!important" in patch
