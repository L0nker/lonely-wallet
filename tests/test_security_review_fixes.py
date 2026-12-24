"""PIN, backups, thread auxiliar de cotações e encerramento de sessão."""
import importlib
import os
import sys
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def wallet(tmp_path_factory):
    data = tmp_path_factory.mktemp("security")
    env = {
        "DATA_DIR": data, "DB_PATH": data / "c.db", "ASSETS_DB_PATH": data / "a.db",
        "TOKEN_DB_PATH": data / "t.db", "USER_DB_PATH": data / "u.db",
        "SESSION_SECRET_FILE": data / "s.key", "API_KEYS_KEY_FILE": data / "k.key",
        "BACKUP_DIR": data / "backups",
    }
    patcher = pytest.MonkeyPatch()
    for key, value in env.items():
        patcher.setenv(key, str(value))
    saved = {name: sys.modules.pop(name) for name in list(sys.modules) if name == "app.main"}
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    module = importlib.import_module("app.main")
    yield module
    sys.modules.pop("app.main", None)
    sys.modules.update(saved)
    patcher.undo()


def _login(client, username="dono", pin="483920"):
    return client.post("/api/auth/login", json={"username": username, "pin": pin})


def test_logout_revokes_a_copied_session_cookie(wallet):
    client = wallet.app.test_client()
    created = client.post("/api/auth/setup", json={"username": "dono", "pin": "483920", "confirm": "483920"})
    assert created.status_code == 200, created.get_data(as_text=True)
    cookie = client.get_cookie("session").value
    assert client.get("/api/wallets").status_code == 200
    assert client.post("/api/auth/logout").status_code == 200
    thief = wallet.app.test_client()
    thief.set_cookie("session", cookie)
    assert thief.get("/api/wallets").status_code == 401
    again = wallet.app.test_client()
    assert _login(again).status_code == 200
    assert again.get("/api/wallets").status_code == 200


def test_account_is_locked_even_when_the_attacker_rotates_ips(wallet):
    client = wallet.app.test_client()
    codes = [
        client.post("/api/auth/login", json={"username": "alvo", "pin": "000000"},
                    environ_base={"REMOTE_ADDR": f"10.0.{i}.1"}).status_code
        for i in range(31)
    ]
    assert codes[:29] == [401] * 29 and codes[29:] == [429, 429]


def test_a_valid_login_does_not_reset_the_ip_counter(wallet):
    client = wallet.app.test_client()
    origin = {"REMOTE_ADDR": "192.0.2.50"}
    codes = []
    for i in range(24):
        codes.append(client.post("/api/auth/login", json={"username": f"visitante{i}", "pin": "000000"},
                                 environ_base=origin).status_code)
        if i == 10:
            assert client.post("/api/auth/login", json={"username": "dono", "pin": "483920"},
                               environ_base=origin).status_code == 200
    assert 429 in codes


def test_each_wallet_rotates_only_its_own_backups(wallet, tmp_path, monkeypatch):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    folders = {}
    for user in ("master", "comum"):
        context = {"user_id": user, "id": "w1", "assets_db_path": str(tmp_path / f"{user}.db"),
                   "token_db_path": str(tmp_path / f"{user}-t.db")}
        token = wallet.ACTIVE_WALLET_CONTEXT.set(context)
        try:
            with wallet.app.app_context():
                made = [wallet.create_predelete_backup() for _ in range(1 if user == "master" else 12)]
        finally:
            wallet.ACTIVE_WALLET_CONTEXT.reset(token)
        folders[user] = made
    assert Path(folders["master"][0]).is_dir()
    assert len(list((tmp_path / "backups" / "comum" / "w1").iterdir())) == 10


def test_helper_thread_keeps_app_context_and_wallet(wallet):
    from concurrent.futures import ThreadPoolExecutor
    token = wallet.ACTIVE_WALLET_CONTEXT.set({"user_id": "u", "id": "w"})
    try:
        def probe(_):
            return wallet.has_app_context(), wallet._active_wallet_context()["user_id"]
        with ThreadPoolExecutor(2) as pool:
            assert list(pool.map(wallet._bind_wallet_to_thread(probe), range(3))) == [(True, "u")] * 3
    finally:
        wallet.ACTIVE_WALLET_CONTEXT.reset(token)
