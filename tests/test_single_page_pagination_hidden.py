from pathlib import Path
import re

HTML = Path("app/templates/index.html").read_text(encoding="utf-8")


def block_after(start_marker, end_marker):
    start = HTML.index(start_marker)
    end = HTML.index(end_marker, start)
    return HTML[start:end]


def test_every_shared_pagination_helper_hides_single_page_controls():
    summary = block_after("function summaryCategoryPagination(", "function assetLogoMarkup(")
    operations = block_after("function operationGroupPagination(", "function renderOperationsByType(")
    my_provents = block_after("function myProvPaginationMarkup(", "function standardTablePagination(")
    standard = block_after("function standardTablePagination(", "function renderOperationsByType(")

    assert "if(totalPages<=1)return '';" in summary
    assert "if(totalPages<=1)return '';" in operations
    assert "if(totalPages<=1)return '';" in my_provents
    assert "if(totalPages<=1)return '';" in standard
    assert "alwaysShow" not in my_provents
    assert "alwaysShow" not in standard


def test_historical_and_consolidation_tables_do_not_force_one_page_controls():
    assert "myProvPaginationMarkup(historyPages,provHistoryPage,page=>'setProvHistoryPage('+page+')')" in HTML
    assert "myProvPaginationMarkup(totalPages,launchConsolidationPage,page=>'setLaunchConsolidationPage('+page+')')" in HTML
    assert not re.search(r"myProvPaginationMarkup\\([^;\\n]*,\\s*true\\s*\\)", HTML)
    assert not re.search(r"standardTablePagination\\([^;\\n]*,\\s*true\\s*\\)", HTML)


def test_custom_modal_pagination_is_also_conditional_on_multiple_pages():
    assert "${totalPages>1?\x60<div class=\\"modal-pagination\\"" in HTML
    assert "document.getElementById('opportunityPagination').innerHTML=totalPages>1" in HTML
    assert "document.getElementById('profitPositionsPagination').innerHTML=totalPages>1" in HTML
