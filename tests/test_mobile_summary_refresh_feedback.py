from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_summary_refresh_button_keeps_its_existing_action_and_single_instance():
    summary_header = block_after(
        HTML,
        '<section id="page-resumo"',
        '<div class="grid stats',
    )
    assert summary_header.count('class="ghost summary-refresh-button"') == 1
    assert 'onclick="refreshManually()"' in summary_header



def test_summary_refresh_button_has_the_standard_blue_hover_accent():
    css = block_after(
        HTML,
        '<style id="v7-0-37-mobile-summary-refresh-button-feedback">',
        "</style>",
    )
    assert "#page-resumo .summary-refresh-button:hover:not(:disabled)" in css
    assert "border-color:var(--blue)!important" in css
    assert "box-shadow:0 0 0 1px color-mix(in srgb,var(--blue) 38%,transparent)!important" in css


def test_mobile_summary_refresh_has_visible_pointer_press_feedback():
    css = block_after(
        HTML,
        '<style id="v7-0-37-mobile-summary-refresh-button-feedback">',
        "</style>",
    )
    assert "@media(max-width:760px)" in css
    assert ".summary-refresh-button:active:not(:disabled)" in css
    assert ".summary-refresh-button.is-press-feedback" in css
    assert "@keyframes summary-refresh-button-feedback{" in css
    assert "body.light-theme #page-resumo .summary-refresh-button.is-press-feedback" in css
    assert "prefers-reduced-motion:reduce" in css


def test_mobile_summary_refresh_pointer_feedback_is_bound_once_and_cleaned_up():
    script = block_after(
        HTML,
        '<script id="v7-0-37-mobile-summary-refresh-button-feedback-events">',
        "</script>",
    )
    assert "button.dataset.pressFeedbackBound==='1'" in script
    assert "addEventListener('pointerdown'" in script
    assert "button.classList.add('is-press-feedback')" in script
    assert "addEventListener('animationend'" in script
    assert "button.classList.remove('is-press-feedback')" in script


def test_manual_refresh_shows_loader_immediately_then_refreshes_summary_cache_first():
    manual = block_after(HTML, "function refreshManually(){", "async function refresh(){")
    assert manual.index("setDashboardDataWait(") < manual.index("return refresh();")
    assert "refreshAgainShowWait=true" in manual
    assert "Atualizando o cache do Resumo" in manual
    assert "em segundo plano" in manual

    refresh = block_after(HTML, "async function refresh(){", "\\n\\n\\nfunction categoryKeyFromName")
    assert refresh.index("api('/api/dashboard'") < refresh.index("render();")
    assert "if(!refreshAgainShowWait)hideDashboardDataWait();" in refresh
    assert refresh.index("hideDashboardDataWait();") < refresh.index("refreshDashboardInBackground(false)")
    assert "const queuedManualRefresh=refreshAgainShowWait;" in refresh
    assert "queuedManualRefresh?refreshManually():refresh()" in refresh

    background = block_after(
        HTML,
        "async function refreshDashboardInBackground(showWait=true){",
        "\\nfunction showChartEmptyState",
    )
    assert "api('/api/dashboard?full=1'" in background
