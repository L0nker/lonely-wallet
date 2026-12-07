from pathlib import Path


def test_disabled_pagination_buttons_keep_the_normal_mouse_cursor():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert '.summary-assets-pagination button:disabled,.operation-group-pagination button:disabled,.my-prov-pagination button:disabled,.opportunity-pagination button:disabled,.modal-pagination button:disabled{opacity:.35;cursor:default}' in source
    assert '.prov-group-pagination button:disabled{opacity:.35;cursor:default}' in source
    assert 'pagination button:disabled{opacity:.35;cursor:not-allowed}' not in source
    assert 'prov-group-pagination button:disabled{opacity:.35;cursor:not-allowed}' not in source