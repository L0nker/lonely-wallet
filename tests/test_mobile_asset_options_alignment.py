from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def _mobile_asset_options_block():
    style = HTML.split('<style id="v7-0-2-mobile-assets-layout">', 1)[1].split("</style>", 1)[0]
    return style.split("@media (max-width: 760px){", 1)[1].split(
        "\n}\n@media (min-width: 480px) and (max-width: 760px){", 1
    )[0]


@pytest.mark.parametrize("viewport_width", [360, 390, 430])
def test_asset_options_button_is_right_aligned_on_mobile_cards(viewport_width):
    # These viewport sizes all use the existing mobile card breakpoint.
    assert viewport_width <= 760
    block = _mobile_asset_options_block().split("mobile-asset-options-right-alignment", 1)[1]

    cell = block.split(
        '#summaryGroups .asset-category .data.proportional-assets-table tbody tr>td[data-col="opcoes"]{',
        1,
    )[1].split("}", 1)[0]
    label = block.split(
        '#summaryGroups .asset-category .data.proportional-assets-table tbody tr>td[data-col="opcoes"]::before{',
        1,
    )[1].split("}", 1)[0]
    button = block.split(
        '#summaryGroups .asset-category .data.proportional-assets-table tbody tr>td[data-col="opcoes"] .asset-options-trigger{',
        1,
    )[1].split("}", 1)[0]

    assert "justify-content:flex-end!important" in cell
    assert "text-align:right!important" in cell
    assert "margin-left:auto!important" in label
    assert "text-align:right!important" in label
    assert "flex:0 0 auto!important" in button
    assert "width:auto!important" in button
    assert "margin-right:0!important" in button


@pytest.mark.parametrize("viewport_width", [360, 390, 430])
def test_asset_options_dropdown_stays_inside_mobile_viewport_and_tracks_card_right(viewport_width):
    start = HTML.index("function openAssetMenu(event,ticker){")
    end = HTML.index("\n}", start) + 2
    menu = HTML[start:end]

    # The popup's right edge follows the action button, with a 10px viewport gutter.
    assert "const width=228, height=menu.offsetHeight;" in menu
    assert "Math.min(window.innerWidth-width-10,Math.max(10,rect.right-width))" in menu

    anchor_right = viewport_width - 18
    menu_width = 228
    left = min(viewport_width - menu_width - 10, max(10, anchor_right - menu_width))
    assert left >= 10
    assert left + menu_width == anchor_right
    assert left + menu_width <= viewport_width - 10


def test_asset_options_mobile_alignment_does_not_add_desktop_rules():
    block = _mobile_asset_options_block()
    assert "mobile-asset-options-right-alignment" in block
    assert "width:auto!important" in block
    assert "justify-content:flex-end!important" in block
    assert "@media (min-width:" not in block
