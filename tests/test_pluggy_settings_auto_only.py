"""Ensure Pluggy synchronization is automatic-only in Settings."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")


def test_pluggy_settings_has_no_manual_sync_all_or_per_connection_button():
    assert 'onclick="syncPluggy()"' not in HTML
    assert "Sincronizar tudo" not in HTML
    assert 'onclick="syncPluggyConnection(this.dataset.itemId,this)"' not in HTML
    assert "async function syncPluggyConnection(" not in HTML
    assert "async function syncPluggy()" not in HTML
    assert 'onclick="removePluggyItem(this.dataset.itemId)"' in HTML


def test_automatic_local_pluggy_polling_remains_enabled():
    assert "PLUGGY_POLL_INTERVAL_SECONDS = 300" in MAIN
    assert "PLUGGY_SCHEDULER_CHECK_SECONDS = 60" in MAIN
    assert "def _pluggy_local_poll_cycle(" in MAIN
    assert "_pluggy_sync_impl()" in MAIN
    assert "_start_pluggy_local_scheduler()" in MAIN
    assert "a cada 5 minutos" in HTML
    assert "automaticamente" in HTML


def test_readme_explains_automatic_sync_without_manual_buttons():
    assert "Sincronizar tudo" not in README
    assert "Não é necessário iniciar a sincronização pela interface" in README
    assert "agendador local automático" in README
