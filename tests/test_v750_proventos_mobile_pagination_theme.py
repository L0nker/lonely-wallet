from pathlib import Path


def test_my_proventos_mobile_pagination_matches_operations_button_theme():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert '.summary-assets-pagination button,.operation-group-pagination button,.my-prov-pagination button,.opportunity-pagination button,.modal-pagination button{min-width:32px;padding:6px 10px;border:1px solid var(--line);border-radius:5px;' in source
    assert '@media(max-width:650px){.my-prov-pagination{flex-wrap:wrap;gap:4px}.my-prov-pagination button{border:1px solid var(--line);border-radius:5px!important;' in source
    assert '.my-prov-pagination button{border:1px solid var(--line);border-radius:0!important;' not in source


def test_proventos_active_mobile_page_keeps_the_same_blue_outline():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert '.my-prov-pagination button.active' in source
    assert '.operation-group-pagination button.active' in source
    assert 'border-color:var(--blue)' in source