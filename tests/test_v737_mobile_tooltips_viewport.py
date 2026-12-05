from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_mobile_info_tooltips_use_the_viewport_clamped_global_tooltip():
    assert "window.matchMedia('(max-width: 720px)')" in HTML
    assert ".info-tip[data-tip], .position-category-arrow[data-tip]" in HTML
    assert "element.setAttribute('data-app-tooltip', legacyTip.trim())" in HTML
    assert "attributeFilter: ['title', 'data-tip']" in HTML


def test_mobile_legacy_tooltip_pseudo_elements_are_disabled():
    mobile_patch = HTML.split('id="v7-0-37-mobile-tooltip-viewport-clamp"', 1)[1].split("</style>", 1)[0]
    assert "@media (max-width: 720px)" in mobile_patch
    assert ".info-tip[data-tip]::after" in mobile_patch
    assert ".position-category-arrow[data-tip]::after" in mobile_patch
    assert "content: none !important" in mobile_patch


def test_global_tooltip_clamps_its_horizontal_position():
    runtime = HTML.split('id="v7-0-28-global-themed-tooltip-runtime"', 1)[1]
    assert "const margin = 8;" in runtime
    assert "left = Math.max(margin, Math.min(left, viewportWidth - box.width - margin));" in runtime
    assert "tooltip.style.left =" in runtime
