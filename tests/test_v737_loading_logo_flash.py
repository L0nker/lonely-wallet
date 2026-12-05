from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_loading_screen_has_no_image_that_can_flash_at_intrinsic_size():
    loader_start = HTML.index('<div id="loadingScreen"')
    loader_end = HTML.index("</div></div>", loader_start) + len("</div></div>")
    loader = HTML[loader_start:loader_end]
    assert "<img" not in loader
    assert 'class="loading-spinner"' in loader
    assert "Carregando sua carteira…" in loader


def test_critical_head_css_hides_legacy_loading_logo_before_body_paints():
    head_style = HTML.split("<head>", 1)[1].split("</head>", 1)[0]
    assert "#loadingScreen .loading-logo{display:none!important;width:0!important" in head_style


def test_theme_switcher_no_longer_changes_loading_logo_image():
    theme_start = HTML.index("function setThemeBrandAssets(light)")
    theme_end = HTML.index("function applyTheme(light)", theme_start)
    theme_script = HTML[theme_start:theme_end]
    assert "loading" not in theme_script.lower()
    assert "/static/lonely-wallet-logo${suffix}.png" not in theme_script
    assert "/static/lonely-wallet-logotype${suffix}.png" in theme_script
    assert "brand" in theme_script and "favicon" in theme_script


def test_loading_screen_keeps_only_the_spinner_animation_and_accessible_status():
    assert '<div id="loadingScreen" aria-live="polite" aria-label="Carregando sua carteira">' in HTML
    assert "#loadingScreen .loading-spinner{" in HTML
    assert "#loadingScreen .loading-label{" in HTML
    assert "loadingBar 1.15s" in HTML
