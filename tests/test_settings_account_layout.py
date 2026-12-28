"""Layout e apresentação somente de leitura dos painéis de conta nas Configurações."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_account_and_add_user_panels_use_a_two_column_desktop_layout():
    assert 'class="security-account-layout' in HTML
    assert 'has-user-admin-tools{% endif %}"><div class="security-account-main"><div class="panel security-panel security-account-card" id="securityAccountPanel">' in HTML
    assert '<div class="security-account-side">' in HTML
    assert "has-user-admin-tools" in HTML
    assert "#page-seguranca .security-account-layout:not(.has-user-admin-tools)>.security-account-main{grid-column:1/-1;}" in HTML
    assert 'grid-template-columns:minmax(0,1.1fr) minmax(320px,.9fr)' in HTML
    assert '@media(max-width:900px)' in HTML
    assert '#page-seguranca .security-account-layout{grid-template-columns:minmax(0,1fr);}' in HTML


def test_add_user_and_user_management_are_in_the_side_column():
    side_start = HTML.index('<div class="security-account-side">')
    add_user = HTML.index('id="securityAddUserPanel"')
    users = HTML.index('id="securityUsersPanel"')
    settings_end = HTML.index('</section>', HTML.index('<section id="page-seguranca"'))
    assert side_start < add_user < users < settings_end
    assert 'data-creator-role="{{ current_user_role }}"' in HTML
    assert 'id="securityAddUserPanel" data-creator-role="{{ current_user_role }}" hidden' in HTML


def test_current_user_is_rendered_as_static_identity_not_an_editable_input():
    assert '<div class="security-current-user-value"><strong id="securityCurrentUsername"></strong>' in HTML
    assert 'id="securityCurrentUsername" type="text"' not in HTML
    assert "document.getElementById('securityCurrentUsername').textContent=d.username||'';" in HTML
    assert "document.getElementById('securityCurrentUsername').textContent=d.username;" in HTML

def test_account_deletion_card_is_below_user_management_inside_the_side_column():
    import re

    page_start = HTML.index('<section id="page-seguranca"')
    page_end = HTML.index('</section>', page_start)
    side_start = HTML.index('<div class="security-account-side">', page_start)
    manage_start = HTML.index('<div id="securityUsersPanel"', side_start)
    delete_start = HTML.index(
        '<div class="panel security-delete-zone security-account-card" id="securityDeleteAccountPanel">',
        side_start,
    )
    assert side_start < manage_start < delete_start < page_end

    depth = 0
    side_end = None
    for match in re.finditer(r'</?div\b[^>]*>', HTML[side_start:]):
        if match.group(0).startswith('</'):
            depth -= 1
        else:
            depth += 1
        if depth == 0:
            side_end = side_start + match.end()
            break

    assert side_end is not None
    assert delete_start < side_end
    assert '#page-seguranca .security-delete-zone.security-account-card{\n  margin-top:0;' in HTML
    assert '#page-seguranca .security-account-layout:not(.has-user-admin-tools)>.security-account-side{grid-column:1/-1;}' in HTML

def test_account_pin_add_manage_and_delete_are_independent_matching_cards():
    assert '<div class="panel security-panel security-account-card" id="securityAccountPanel">' in HTML
    assert '<div class="panel security-panel security-account-card" id="securityPinPanel">' in HTML
    assert '<div class="panel security-add-user security-account-card" id="securityAddUserPanel"' in HTML
    assert '<div id="securityUsersPanel" class="panel security-users-panel security-account-card" hidden>' in HTML
    assert '<div class="panel security-delete-zone security-account-card" id="securityDeleteAccountPanel">' in HTML
    assert '#page-seguranca .security-account-card{' in HTML
    assert 'background:var(--panel);' in HTML
    assert 'border:1px solid var(--line);' in HTML


def test_no_horizontal_dividers_remain_inside_standalone_settings_cards():
    assert '<div class="security-divider"></div><div class="panelhead"><h2>Proteção por PIN</h2>' not in HTML
    assert '<div id="securityUsersPanel" class="panel security-users-panel" hidden><div class="security-divider"></div>' not in HTML
    assert '<div id="securityUsersPanel" class="panel security-users-panel security-account-card" hidden><div class="security-divider"></div>' not in HTML
    assert '<div class="panel security-delete-zone security-account-card" id="securityDeleteAccountPanel"><div class="security-divider"></div>' not in HTML

def test_settings_page_div_containers_are_balanced():
    import re

    page_start = HTML.index('<section id="page-seguranca"')
    page_end = HTML.index('</section>', page_start)
    section = HTML[page_start:page_end]
    depth = 0
    for match in re.finditer(r'</?div\b[^>]*>', section):
        if match.group(0).startswith('</'):
            depth -= 1
            assert depth >= 0, 'closing div without a matching opening div'
        else:
            depth += 1
    assert depth == 0, 'settings page has unclosed div containers'
