"""Regression tests for confirmed corporate events and per-wallet conversion ledger writes."""
import ast
import json
import math
import re
import sqlite3
import uuid
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, request

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
SEED_PATH = ROOT / "app" / "data" / "corporate_events_seed.json"
TREE = ast.parse(SOURCE)


def _nodes(*names):
    wanted = set(names)
    return [node for node in TREE.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in wanted]


def _schema(con):
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE corporate_events(
            event_key TEXT PRIMARY KEY,tipo TEXT,ticker_antigo TEXT,ticker_novo TEXT,
            fator REAL,dinheiro_por_cota REAL,data_efetiva TEXT,confirmado INTEGER,
            fonte_url TEXT,observacao TEXT,origem TEXT,ativo INTEGER,ignorado_em TEXT,
            preco_ref_novo REAL,criado_em TEXT,atualizado_em TEXT
        );
        CREATE TABLE corporate_event_applications(
            id INTEGER PRIMARY KEY AUTOINCREMENT,event_key TEXT UNIQUE,aplicado_em TEXT,
            qtd_antiga REAL,custo_antigo REAL,qtd_nova_inteira REAL,fracao REAL,
            dinheiro_total REAL,custo_modo TEXT,operacao_ids TEXT,desfeito_em TEXT,
            data_efetiva TEXT,custo_novo REAL,compra_ignorada INTEGER,
            motivo_compra_ignorada TEXT,operacoes_snapshot_json TEXT
        );
        CREATE TABLE operacoes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,ticker TEXT NOT NULL,tipo TEXT NOT NULL,
            lado TEXT NOT NULL,quantidade REAL NOT NULL,preco REAL NOT NULL,data TEXT NOT NULL,
            custos REAL NOT NULL DEFAULT 0,status TEXT NOT NULL DEFAULT 'executada',
            data_registro TEXT,data_execucao TEXT,detalhes TEXT NOT NULL DEFAULT '{}'
        );
        CREATE TABLE pluggy_items(item_id TEXT PRIMARY KEY,active INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE pluggy_position_snapshots(
            item_id TEXT,investment_id TEXT,ticker TEXT,asset_type TEXT,quantity REAL,
            amount_original REAL,balance REAL,snapshot_at TEXT,baseline_at TEXT
        );
        CREATE TABLE saldos_importados(
            ticker TEXT,tipo TEXT,quantidade REAL,preco_medio REAL,preco_base REAL,
            data_base TEXT,nome TEXT,origem TEXT
        );
    """)


def _db():
    con = sqlite3.connect(":memory:")
    _schema(con)
    return con


def _event(**changes):
    row = {
        "event_key": "rbrr11_pcip11_test", "tipo": "conversao",
        "ticker_antigo": "RBRR11", "ticker_novo": "PCIP11",
        "fator": 0.97470380, "dinheiro_por_cota": 2.20366300,
        "data_efetiva": "2026-12-02", "confirmado": 1,
        "fonte_url": "https://fnet.bmfbovespa.com.br/",
        "observacao": "Fato relevante oficial", "origem": "seed",
        "ativo": 1, "ignorado_em": "", "preco_ref_novo": 68.60,
        "criado_em": "2026-12-01T10:00:00-03:00",
        "atualizado_em": "2026-12-01T10:00:00-03:00",
    }
    row.update(changes)
    return row


def _insert_event(con, **changes):
    row = _event(**changes)
    columns = list(row)
    con.execute("INSERT INTO corporate_events(" + ",".join(columns) + ") VALUES(" +
                ",".join("?" for _ in columns) + ")", [row[column] for column in columns])
    con.commit()
    return row


def _migration_namespace():
    namespace = {"json": json, "math": math, "datetime": datetime,
                 "TZ": ZoneInfo("America/Sao_Paulo"), "Path": Path}
    exec(compile(ast.Module(body=_nodes("_ensure_corporate_event_tables", "_seed_corporate_events"),
                            type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace


def _preview_namespace():
    namespace = {"math": math}
    exec(compile(ast.Module(body=_nodes("corporate_event_calculate_preview"), type_ignores=[]),
                 "app/main.py", "exec"), namespace)
    return namespace


def _suggestion_namespace():
    namespace = {"math": math, "datetime": datetime, "TZ": ZoneInfo("America/Sao_Paulo")}
    exec(compile(ast.Module(body=_nodes("corporate_event_calculate_preview", "_corporate_event_new_snapshot_baseline", "corporate_event_suggestions"),
                            type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace


def _route_harness(con, position=None, wallet_db=None, wallet_context=None, sale_guard=None):
    app = Flask("corporate-event-tests")
    wallet_context = wallet_context or ContextVar("corporate_event_wallet", default="wallet-a")
    wallet_db = wallet_db or {"wallet-a": con}
    position = position or {
        "quantidade": 100.0, "custo_total": 10000.0,
        "custo_conhecido": True, "quantidade_com_custo": 100.0,
    }
    def active_db():
        return wallet_db[wallet_context.get()]
    def position_info(ticker):
        result = dict(position)
        result["ticker"] = ticker
        return result
    namespace = {
        "app": app, "db": active_db, "request": request, "jsonify": jsonify,
        "json": json, "math": math, "date": datetime.fromisoformat("2026-12-19").date().__class__,
        "datetime": datetime, "TZ": ZoneInfo("America/Sao_Paulo"),
        "sqlite3": sqlite3, "re": re, "uuid": uuid,
        "_corporate_event_position_info": position_info,
        "sale_breaks_future_position": sale_guard or (lambda *_args, **_kwargs: False),
    }
    names = (
        "corporate_event_calculate_preview", "_corporate_event_snapshot_info",
        "_corporate_event_new_snapshot_baseline", "_corporate_event_pluggy_duplicate",
        "_corporate_event_parse_date", "_corporate_event_insert_operation",
        "corporate_events_collection", "corporate_event_confirm", "corporate_event_ignore",
        "corporate_event_reactivate", "corporate_event_apply", "corporate_event_undo",
    )
    exec(compile(ast.Module(body=_nodes(*names), type_ignores=[]), "app/main.py", "exec"), namespace)
    return app, namespace, wallet_context


def _call(app, function, path, payload=None, *args):
    data = json.dumps(payload or {})
    with app.test_request_context(path, method="POST", data=data, content_type="application/json"):
        result = function(*args)
    response, status = result if isinstance(result, tuple) else (result, 200)
    return response.get_json(), status


def _add_old_holding(con, ticker="RBRR11", quantity=100, price=100):
    con.execute(
        "INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) "
        "VALUES(?,?,?,?,?,?,0,'executada',?,?,?)",
        (ticker, "fii", "compra", quantity, price, "2026-01-10",
         "2026-01-10T10:00:00-03:00", "2026-01-10T10:00:00-03:00", '{"origem":"Manual"}')
    )
    con.commit()


def test_schema_and_seed_are_idempotent_and_never_overwrite_wallet_edits():
    con = sqlite3.connect(":memory:")
    migrate = _migration_namespace()
    migrate["_ensure_corporate_event_tables"](con)
    migrate["_ensure_corporate_event_tables"](con)
    assert migrate["_seed_corporate_events"](con, SEED_PATH) == 3
    assert migrate["_seed_corporate_events"](con, SEED_PATH) == 0
    columns = {row[1] for row in con.execute("PRAGMA table_info(corporate_events)")}
    assert {"event_key", "tipo", "ticker_antigo", "ticker_novo", "fator",
            "dinheiro_por_cota", "data_efetiva", "confirmado", "fonte_url",
            "observacao", "origem", "ativo", "ignorado_em", "preco_ref_novo"} <= columns
    con.execute("UPDATE corporate_events SET fator=1.2345,observacao='edição local' "
                "WHERE event_key='rbrr11_pcip11_2026-12'")
    con.commit()
    assert migrate["_seed_corporate_events"](con, SEED_PATH) == 0
    assert tuple(con.execute("SELECT fator,observacao FROM corporate_events "
                             "WHERE event_key='rbrr11_pcip11_2026-12'").fetchone()) == (1.2345, "edição local")
    con.close()


def test_seed_uses_verified_fnet_values_and_keeps_two_events_unconfirmed_until_user_confirms():
    rows = {row["ticker_antigo"]: row for row in json.loads(SEED_PATH.read_text(encoding="utf-8"))["events"]}
    assert rows["RBRR11"]["fator"] == 0.97470380
    assert rows["RBRR11"]["dinheiro_por_cota"] == 2.20366300
    assert rows["RBRR11"]["data_efetiva"] == "2026-12-02" and rows["RBRR11"]["confirmado"] == 1
    assert rows["RPRI11"]["fator"] == 1.02882771
    assert rows["RPRI11"]["dinheiro_por_cota"] == 4.09905350
    assert rows["RPRI11"]["data_efetiva"] == "" and rows["RPRI11"]["confirmado"] == 0
    assert rows["VCJR11"]["fator"] == 0.99855405
    assert rows["VCJR11"]["dinheiro_por_cota"] == 2.43167674
    assert rows["VCJR11"]["data_efetiva"] == "" and rows["VCJR11"]["confirmado"] == 0
    assert all("fnet.bmfbovespa.com.br" in row["fonte_url"] for row in rows.values())


def test_preview_calculates_integer_shares_fraction_cash_and_both_cost_modes():
    calculate = _preview_namespace()["corporate_event_calculate_preview"]
    event = _event()
    proportional = calculate(event, 100, 10000, "proporcional", has_known_cost=True)
    integral = calculate(event, 100, 10000, "integral", has_known_cost=True)
    assert proportional["qtd_nova_inteira"] == 97
    assert math.isclose(proportional["fracao"], 0.47038, abs_tol=1e-8)
    assert math.isclose(proportional["dinheiro_total"], 220.3663, abs_tol=1e-6)
    weight = event["fator"] * event["preco_ref_novo"]
    expected = 10000 * weight / (weight + event["dinheiro_por_cota"])
    assert math.isclose(proportional["custo_novo"], expected, rel_tol=1e-10)
    assert math.isclose(proportional["preco_medio_novo"], expected / 97, rel_tol=1e-10)
    assert math.isclose(integral["custo_novo"], 10000, rel_tol=1e-10)
    assert math.isclose(integral["preco_medio_novo"], 10000 / 97, rel_tol=1e-10)
    assert proportional["pode_aplicar"] and integral["pode_aplicar"]


def test_unknown_cost_requires_positive_manual_cost_and_no_preview_price_is_zero():
    calculate = _preview_namespace()["corporate_event_calculate_preview"]
    event = _event()
    unknown = calculate(event, 100, None, "integral", has_known_cost=False)
    assert unknown["custo_antigo"] is None and unknown["preco_venda_antigo"] is None
    assert not unknown["pode_aplicar"]
    manual = calculate(event, 100, None, "integral", manual_cost=10000, has_known_cost=False)
    assert manual["custo_origem"] == "manual" and manual["preco_venda_antigo"] == 100
    assert manual["preco_medio_novo"] > 0 and manual["pode_aplicar"]
    assert not calculate(event, 100, 0, "integral", has_known_cost=True)["pode_aplicar"]


def test_detection_supports_both_triggers_and_excludes_applied_ignored_or_inactive_events():
    suggest = _suggestion_namespace()["corporate_event_suggestions"]
    event = _event()
    positions = {"RBRR11": {"quantidade": 100, "custo_total": 10000, "custo_conhecido": True}}
    snapshots = {"RBRR11": {"quantity": 0}, "PCIP11": {"quantity": 0}}
    first = suggest([event], positions, snapshots, set(), today="2026-12-19")
    assert len(first) == 1 and first[0]["gatilho"] == "posicao_antiga"
    second_event = _event(data_efetiva="", confirmado=0)
    no_old = {"RBRR11": {"quantidade": 0, "quantidade_bruta": 100, "custo_conhecido": False}}
    new_snapshot = {"RBRR11": {"quantity": 0}, "PCIP11": {"quantity": 97, "amount_original": 9000}}
    second = suggest([second_event], no_old, new_snapshot, set(), today="2026-12-19")
    assert len(second) == 1 and second[0]["gatilho"] == "snapshot_novo"
    assert not second[0]["previsao"]["pode_aplicar"]
    terminal = suggest([
        _event(ignorado_em="2026-12-19T12:00:00-03:00"),
        _event(event_key="inactive", ativo=0), event
    ], positions, snapshots, {"rbrr11_pcip11_test"}, today="2026-12-19")
    assert terminal == []



def _ledger_calculation_namespace():
    names = ("_position_purchase_cost", "_position_priced_quantity", "_position_average_purchase_price")
    namespace = {}
    exec(compile(ast.Module(body=_nodes(*names), type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace


def _snapshot_quantity_namespace(con):
    names = ("_operation_after_pluggy_snapshot", "_quantity_as_of_excluding")
    namespace = {
        "json": json, "db": lambda: con, "datetime": datetime,
        "TZ": ZoneInfo("America/Sao_Paulo"),
        "snapshot_date_for": lambda _cutoff=None: None,
        "imported_balance": lambda *_args: None,
        "_timestamp_after": lambda value, checkpoint: str(value) > str(checkpoint),
    }
    exec(compile(ast.Module(body=_nodes(*names), type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace


def test_apply_creates_old_sale_and_new_buy_and_second_apply_fails_then_undo_restores():
    con = _db()
    _add_old_holding(con)
    _insert_event(con)
    app, ns, _wallet = _route_harness(con)
    body, status = _call(app, ns["corporate_event_apply"], "/api/corporate-events/rbrr11_pcip11_test/apply",
                         {"custo_modo": "integral", "data_efetiva": "2026-12-02"}, "rbrr11_pcip11_test")
    assert status == 200 and body["ok"] is True
    rows = con.execute(
        "SELECT ticker,lado,quantidade,preco,data,detalhes FROM operacoes "
        "WHERE json_extract(detalhes,'$.origem')='EventoCorporativo' ORDER BY id"
    ).fetchall()
    assert [(r["ticker"],r["lado"],r["quantidade"],r["data"]) for r in rows] == [
        ("RBRR11","venda",100,"2026-12-02"),("PCIP11","compra",97,"2026-12-02")
    ]
    assert all(r["preco"] > 0 for r in rows)
    assert all(json.loads(r["detalhes"])["conversao"] is True for r in rows)
    ledger=_ledger_calculation_namespace()
    old_ops=con.execute("SELECT * FROM operacoes WHERE UPPER(ticker)='RBRR11' ORDER BY id").fetchall()
    old_q,old_cost=ledger["_position_purchase_cost"](0,0,old_ops)
    old_priced=ledger["_position_priced_quantity"](0,0,old_ops)
    assert old_q==0 and old_priced==0
    assert ledger["_position_average_purchase_price"](old_q,old_cost,known_cost_quantity=old_priced)==0
    new_ops=con.execute("SELECT * FROM operacoes WHERE UPPER(ticker)='PCIP11' ORDER BY id").fetchall()
    new_q,new_cost=ledger["_position_purchase_cost"](0,0,new_ops)
    new_priced=ledger["_position_priced_quantity"](0,0,new_ops)
    new_average=ledger["_position_average_purchase_price"](new_q,new_cost,known_cost_quantity=new_priced)
    assert new_q==97 and new_priced==97
    assert math.isclose(new_average,10000/97,rel_tol=1e-10)
    body2,status2=_call(app,ns["corporate_event_apply"],"/apply",{"custo_modo":"integral"},"rbrr11_pcip11_test")
    assert status2==409 and "já foi aplicado" in body2["error"].lower()
    application=con.execute("SELECT id,operacao_ids FROM corporate_event_applications").fetchone()
    ids=json.loads(application["operacao_ids"])
    undone,undo_status=_call(app,ns["corporate_event_undo"],"/undo",{},application["id"])
    assert undo_status==200 and undone["ok"] is True
    assert con.execute("SELECT COUNT(*) FROM operacoes WHERE id IN (?,?)",ids).fetchone()[0]==0
    assert con.execute("SELECT desfeito_em FROM corporate_event_applications").fetchone()["desfeito_em"]
    con.close()


def test_undo_refuses_to_remove_an_edited_event_operation():
    con=_db()
    _add_old_holding(con);_insert_event(con)
    app,ns,_wallet=_route_harness(con)
    assert _call(app,ns["corporate_event_apply"],"/apply",{"custo_modo":"integral"},"rbrr11_pcip11_test")[1]==200
    application=con.execute("SELECT id,operacao_ids FROM corporate_event_applications").fetchone()
    op_id=json.loads(application["operacao_ids"])[0]
    con.execute("UPDATE operacoes SET preco=123.45 WHERE id=?",(op_id,));con.commit()
    result,status=_call(app,ns["corporate_event_undo"],"/undo",{},application["id"])
    assert status==409 and con.execute("SELECT COUNT(*) FROM operacoes WHERE id=?",(op_id,)).fetchone()[0]==1
    con.close()


def test_apply_blocks_missing_confirmation_unknown_cost_and_zero_price():
    con=_db()
    _add_old_holding(con)
    _insert_event(con,confirmado=0,data_efetiva="")
    app,ns,_wallet=_route_harness(con)
    result,status=_call(app,ns["corporate_event_apply"],"/apply",{"custo_modo":"integral"},"rbrr11_pcip11_test")
    assert status==409 and "data efetiva" in result["error"].lower()

    _insert_event(con,event_key="unknown_cost",ticker_antigo="SEMCA5")
    position={"quantidade":10,"custo_total":None,"custo_conhecido":False,"quantidade_com_custo":0}
    app,ns,_wallet=_route_harness(con,position=position)
    result,status=_call(app,ns["corporate_event_apply"],"/apply",{"custo_modo":"integral"},"unknown_cost")
    assert status==409 and "custo de aquisição não é conhecido" in result["error"].lower()
    result,status=_call(app,ns["corporate_event_apply"],"/apply",{"custo_modo":"integral","custo_manual":0},"unknown_cost")
    assert status==409
    result,status=_call(app,ns["corporate_event_apply"],"/apply",{"custo_modo":"integral","custo_manual":1000},"unknown_cost")
    assert status==200
    assert con.execute("SELECT MIN(preco) FROM operacoes WHERE json_extract(detalhes,'$.event_key')='unknown_cost'").fetchone()[0] > 0
    con.close()


def test_pluggy_duplicate_needs_user_confirmation_then_skips_second_buy():
    con=_db();_add_old_holding(con);_insert_event(con)
    con.execute(
        "INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) "
        "VALUES(?,?,?,?,?,'2026-12-02',0,'executada','2026-12-02T10:00:00-03:00','2026-12-02T10:00:00-03:00',?)",
        ("PCIP11", "fii", "compra", 97, 68,
         json.dumps({"origem": "Pluggy", "pluggy_transaction_id": "p-tx",
                     "event_key": "rbrr11_pcip11_test"})),
    )
    con.commit()
    app,ns,_wallet=_route_harness(con)
    body,status=_call(app,ns["corporate_event_apply"],"/apply",{"custo_modo":"integral"},"rbrr11_pcip11_test")
    assert status==409 and body["requires_confirmation"]
    body,status=_call(app,ns["corporate_event_apply"],"/apply",{"custo_modo":"integral","confirmar_sem_compra":True},"rbrr11_pcip11_test")
    assert status==200 and body["compra_criada"] is False
    assert con.execute("SELECT COUNT(*) FROM operacoes WHERE UPPER(ticker)='PCIP11' AND json_extract(detalhes,'$.origem')='EventoCorporativo'").fetchone()[0]==0
    assert con.execute("SELECT compra_ignorada FROM corporate_event_applications").fetchone()[0]==1
    con.close()


def test_snapshot_with_incomplete_cost_does_not_suppress_the_manual_conversion_buy():
    helper = next(node for node in TREE.body if isinstance(node, ast.FunctionDef)
                  and node.name == "_corporate_event_new_snapshot_baseline")
    namespace = {}
    exec(compile(ast.Module(body=[helper], type_ignores=[]), "app/main.py", "exec"), namespace)
    baseline = namespace["_corporate_event_new_snapshot_baseline"]
    event = _event()
    assert baseline(event, {
        "quantity": 97, "amount_original": 9000, "cost_quantity": 97,
        "snapshot_at": "2026-12-03T10:00:00-03:00"
    }, expected_quantity=97)
    assert not baseline(event, {
        "quantity": 120, "amount_original": 9000, "cost_quantity": 120,
        "snapshot_at": "2026-12-03T10:00:00-03:00"
    }, expected_quantity=97)
    assert not baseline(event, {
        "quantity": 97, "amount_original": 4500, "cost_quantity": 48,
        "snapshot_at": "2026-12-03T10:00:00-03:00"
    })


def test_partial_snapshot_cost_keeps_entire_quantity_reviewable_and_requires_manual_cost():
    node = next(item for item in TREE.body if isinstance(item, ast.FunctionDef)
                and item.name == "_corporate_event_position_info")
    namespace = {
        "datetime": datetime, "TZ": ZoneInfo("America/Sao_Paulo"),
        "_position_purchase_cost_for_ticker": lambda *_args: (10, 1000, 10),
        "_corporate_event_snapshot_info": lambda _ticker: {
            "quantity": 19, "amount_original": 1000, "cost_quantity": 10,
            "snapshot_at": "2026-12-03T10:00:00-03:00",
        },
        "_quantity_as_of_excluding": lambda *_args: 19,
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    position=namespace["_corporate_event_position_info"]("RBRR11")
    assert position["quantidade"]==19
    assert position["custo_conhecido"] is False
    assert position["custo_total"] is None


def test_costed_new_ticker_snapshot_suppresses_event_buy_to_prevent_double_quantity():
    con=_db();_add_old_holding(con);_insert_event(con)
    con.execute("INSERT INTO pluggy_items(item_id,active) VALUES('item-1',1)")
    con.execute("INSERT INTO pluggy_position_snapshots VALUES('item-1','pcip','PCIP11','fii',97,9000,9200,'2026-12-03T10:00:00-03:00','2026-12-02T10:00:00-03:00')")
    con.commit()
    app,ns,_wallet=_route_harness(con)
    body,status=_call(app,ns["corporate_event_apply"],"/apply",{"custo_modo":"integral"},"rbrr11_pcip11_test")
    assert status==200 and body["compra_criada"] is False
    assert con.execute("SELECT COUNT(*) FROM operacoes WHERE UPPER(ticker)='PCIP11' AND json_extract(detalhes,'$.origem')='EventoCorporativo'").fetchone()[0]==0
    quantities=_snapshot_quantity_namespace(con)
    assert quantities["_quantity_as_of_excluding"]("PCIP11","2026-12-19")==97
    assert quantities["_quantity_as_of_excluding"]("RBRR11","2026-12-19")==0
    con.close()


def test_applications_are_isolated_by_active_wallet_database():
    first,second=_db(),_db()
    _add_old_holding(first);_add_old_holding(second)
    _insert_event(first);_insert_event(second)
    wallet=ContextVar("event_wallet_isolation",default="first")
    app,ns,_=_route_harness(first,wallet_db={"first":first,"second":second},wallet_context=wallet)
    assert _call(app,ns["corporate_event_apply"],"/apply",{"custo_modo":"integral"},"rbrr11_pcip11_test")[1]==200
    assert first.execute("SELECT COUNT(*) FROM corporate_event_applications").fetchone()[0]==1
    assert second.execute("SELECT COUNT(*) FROM corporate_event_applications").fetchone()[0]==0
    wallet.set("second")
    assert _call(app,ns["corporate_event_apply"],"/apply",{"custo_modo":"integral"},"rbrr11_pcip11_test")[1]==200
    assert second.execute("SELECT COUNT(*) FROM corporate_event_applications").fetchone()[0]==1
    first.close();second.close()


def test_api_routes_share_authenticated_origin_guard_and_event_operations_are_readonly_and_excluded_from_totals():
    assert "@app.before_request\ndef require_user_authentication():" in SOURCE
    guard=SOURCE[SOURCE.index("def require_user_authentication():"):SOURCE.index("def require_user_authentication():")+1200]
    assert "not _origin_is_same_host()" in guard
    assert "authenticated = bool(session.get('authenticated') and user_id)" in SOURCE
    assert "@app.route('/api/corporate-events', methods=['GET', 'POST'])" in SOURCE
    assert "@app.route('/api/corporate-events/<event_key>/apply', methods=['POST'])" in SOURCE
    assert "@app.route('/api/corporate-events/<event_key>/ignore', methods=['POST'])" in SOURCE
    assert "@app.route('/api/corporate-events/applications/<int:application_id>/undo', methods=['POST'])" in SOURCE
    assert "function operationGroupTotals(rows){" in HTML
    assert "metadata.origem==='EventoCorporativo'?'Origem · Evento corporativo'" in HTML
    assert "const locked=metadata.origem==='EventoCorporativo';" in HTML
    assert "metadata.origem==='Pluggy'" in HTML and "Origem · Pluggy · " in HTML
    totals=HTML[HTML.index("function operationGroupTotals(rows){"):HTML.index("function renderOperationsByType(allOps){")]
    assert "eventocorporativo" in totals.lower()



def test_pluggy_purchase_after_effective_date_without_conversion_marker_is_not_treated_as_duplicate():
    con = _db()
    _insert_event(con)
    con.execute(
        "INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,detalhes) "
        "VALUES(?,?,?,?,?,'2026-12-02',0,'executada',?)",
        ("PCIP11", "fii", "compra", 97, 68,
         json.dumps({"origem": "Pluggy", "pluggy_transaction_id": "ordinary-buy"})),
    )
    con.commit()
    namespace = {
        "db": lambda: con, "json": json,
    }
    helper = next(node for node in TREE.body if isinstance(node, ast.FunctionDef)
                  and node.name == "_corporate_event_pluggy_duplicate")
    exec(compile(ast.Module(body=[helper], type_ignores=[]), "app/main.py", "exec"), namespace)
    assert namespace["_corporate_event_pluggy_duplicate"](_event(), 97) is None
    con.close()



def test_apply_refuses_conversion_that_would_leave_an_existing_future_sale_negative():
    con = _db()
    _add_old_holding(con)
    _insert_event(con)
    con.execute(
        "INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,"
        "data_registro,data_execucao,detalhes) "
        "VALUES('RBRR11','fii','venda',100,100,'2026-12-20',0,'executada',"
        "'2026-12-20T10:00:00-03:00','2026-12-20T10:00:00-03:00','{}')"
    )
    con.commit()
    calls = []

    def guard(ticker, operation_date, quantity_delta=0.0, exclude_ids=None):
        calls.append((ticker, operation_date, quantity_delta, set(exclude_ids or [])))
        return str(ticker).upper() == "RBRR11" and float(quantity_delta) < 0

    app, ns, _wallet = _route_harness(con, sale_guard=guard)
    result, status = _call(
        app, ns["corporate_event_apply"], "/apply",
        {"custo_modo": "integral"}, "rbrr11_pcip11_test"
    )
    assert status == 409
    assert "venda posterior" in result["error"].lower()
    assert calls == [("RBRR11", "2026-12-02", -100.0, set())]
    assert con.execute("SELECT COUNT(*) FROM corporate_event_applications").fetchone()[0] == 0
    assert con.execute(
        "SELECT COUNT(*) FROM operacoes WHERE json_extract(detalhes,'$.origem')='EventoCorporativo'"
    ).fetchone()[0] == 0
    con.close()


def test_undo_refuses_to_remove_conversion_purchase_when_future_sale_depends_on_it():
    con = _db()
    _add_old_holding(con)
    _insert_event(con)
    block_new_ticker = {"enabled": False}
    calls = []

    def guard(ticker, operation_date, quantity_delta=0.0, exclude_ids=None):
        calls.append((str(ticker).upper(), operation_date, float(quantity_delta), set(exclude_ids or [])))
        return (
            block_new_ticker["enabled"]
            and str(ticker).upper() == "PCIP11"
            and bool(exclude_ids)
        )

    app, ns, _wallet = _route_harness(con, sale_guard=guard)
    applied, apply_status = _call(
        app, ns["corporate_event_apply"], "/apply",
        {"custo_modo": "integral"}, "rbrr11_pcip11_test"
    )
    assert apply_status == 200 and applied["ok"] is True
    application = con.execute(
        "SELECT id,operacao_ids FROM corporate_event_applications"
    ).fetchone()
    event_ids = json.loads(application["operacao_ids"])
    con.execute(
        "INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,"
        "data_registro,data_execucao,detalhes) "
        "VALUES('PCIP11','fii','venda',97,100,'2026-12-20',0,'executada',"
        "'2026-12-20T10:00:00-03:00','2026-12-20T10:00:00-03:00','{}')"
    )
    con.commit()
    block_new_ticker["enabled"] = True

    result, status = _call(
        app, ns["corporate_event_undo"], "/undo", {}, int(application["id"])
    )
    assert status == 409
    assert "venda posterior" in result["error"].lower()
    assert con.execute(
        "SELECT COUNT(*) FROM operacoes WHERE id IN (?,?)", event_ids
    ).fetchone()[0] == 2
    assert con.execute(
        "SELECT desfeito_em FROM corporate_event_applications"
    ).fetchone()[0] == ""
    assert any(call[0] == "PCIP11" and call[2] == 0.0 and call[3] == set(event_ids) for call in calls)
    con.close()


def test_undo_works_with_the_real_position_guard(monkeypatch):
    from app import main

    con = _db()
    _add_old_holding(con)
    _insert_event(con)
    monkeypatch.setattr(main, "db", lambda: con)
    app, ns, _wallet = _route_harness(con, sale_guard=main.sale_breaks_future_position)
    applied, status = _call(app, ns["corporate_event_apply"], "/apply",
                            {"custo_modo": "integral"}, "rbrr11_pcip11_test")
    assert status == 200 and applied["ok"] is True

    result, status = _call(app, ns["corporate_event_undo"], "/undo", {}, applied["application_id"])

    assert status == 200 and result["ok"] is True
    assert con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0] == 1
    con.close()


def test_corporate_event_confirm_and_ignore_are_atomic_and_reject_applied_events():
    con = _db()
    _add_old_holding(con)
    _insert_event(con)
    app, ns, _wallet = _route_harness(con)

    confirmed, confirm_status = _call(
        app, ns["corporate_event_confirm"], "/confirm",
        {"data_efetiva": "2026-12-03"}, "rbrr11_pcip11_test"
    )
    assert confirm_status == 200 and confirmed["confirmado"] is True
    assert con.execute(
        "SELECT data_efetiva,confirmado FROM corporate_events WHERE event_key=?",
        ("rbrr11_pcip11_test",)
    ).fetchone()[:] == ("2026-12-03", 1)

    applied, apply_status = _call(
        app, ns["corporate_event_apply"], "/apply",
        {"custo_modo": "integral"}, "rbrr11_pcip11_test"
    )
    assert apply_status == 200 and applied["ok"] is True

    rejected_confirm, confirm_status = _call(
        app, ns["corporate_event_confirm"], "/confirm",
        {"data_efetiva": "2026-12-04"}, "rbrr11_pcip11_test"
    )
    rejected_ignore, ignore_status = _call(
        app, ns["corporate_event_ignore"], "/ignore", {}, "rbrr11_pcip11_test"
    )
    assert confirm_status == 409 and ignore_status == 409
    assert con.execute(
        "SELECT data_efetiva,confirmado,ignorado_em FROM corporate_events WHERE event_key=?",
        ("rbrr11_pcip11_test",)
    ).fetchone()[:] == ("2026-12-03", 1, "")
    assert rejected_confirm["ok"] is False and rejected_ignore["ok"] is False
    con.close()


def test_corporate_event_confirm_and_ignore_acquire_write_transactions():
    confirm = next(node for node in TREE.body if isinstance(node, ast.FunctionDef)
                   and node.name == "corporate_event_confirm")
    ignore = next(node for node in TREE.body if isinstance(node, ast.FunctionDef)
                  and node.name == "corporate_event_ignore")
    assert "BEGIN IMMEDIATE" in ast.unparse(confirm)
    assert "BEGIN IMMEDIATE" in ast.unparse(ignore)



def test_ignored_corporate_event_can_be_reactivated_and_confirmed_again():
    con = _db()
    _insert_event(con, ignorado_em="2026-12-20T10:00:00-03:00", confirmado=0, data_efetiva="")
    app, ns, _wallet = _route_harness(con)

    reactivated, status = _call(
        app, ns["corporate_event_reactivate"], "/reactivate", {},
        "rbrr11_pcip11_test"
    )
    assert status == 200 and reactivated["reativado"] is True
    row = con.execute(
        "SELECT ignorado_em,confirmado,data_efetiva FROM corporate_events WHERE event_key=?",
        ("rbrr11_pcip11_test",)
    ).fetchone()
    assert row["ignorado_em"] == ""
    assert row["confirmado"] == 0
    assert row["data_efetiva"] == ""

    confirmed, confirm_status = _call(
        app, ns["corporate_event_confirm"], "/confirm",
        {"data_efetiva": "2026-12-03"}, "rbrr11_pcip11_test"
    )
    assert confirm_status == 200 and confirmed["confirmado"] is True
    con.close()


def test_applied_corporate_event_cannot_be_reactivated():
    con = _db()
    _add_old_holding(con)
    _insert_event(con)
    app, ns, _wallet = _route_harness(con)
    confirmed, confirm_status = _call(
        app, ns["corporate_event_confirm"], "/confirm",
        {"data_efetiva": "2026-12-03"}, "rbrr11_pcip11_test"
    )
    assert confirm_status == 200
    applied, apply_status = _call(
        app, ns["corporate_event_apply"], "/apply",
        {"custo_modo": "integral"}, "rbrr11_pcip11_test"
    )
    assert apply_status == 200 and applied["ok"] is True
    reactivated, status = _call(
        app, ns["corporate_event_reactivate"], "/reactivate", {},
        "rbrr11_pcip11_test"
    )
    assert status == 409
    assert reactivated["ok"] is False
    con.close()


def test_ignored_corporate_events_remain_in_settings_and_have_reactivate_action():
    route = SOURCE.split("@app.route('/api/corporate-events', methods=['GET', 'POST'])", 1)[1].split(
        "@app.route('/api/corporate-events/<event_key>/confirm'", 1
    )[0]
    assert "if output['status'] == 'ignorado':" in route
    assert "if include_ignored_events:" in route
    assert "event_payload.append(output)" in route
    assert "status==='ignorado'?" in HTML
    assert "onclick=\"reactivateCorporateEvent(this.dataset.eventKey)\"" in HTML
    assert "api('/api/corporate-events?incluir_ignorados=1'" in HTML


def test_reactivation_is_serialized_and_cannot_mutate_an_applied_event():
    node = next(item for item in TREE.body if isinstance(item, ast.FunctionDef)
                and item.name == "corporate_event_reactivate")
    source = ast.unparse(node)
    assert "BEGIN IMMEDIATE" in source
    assert "corporate_event_applications" in source
    assert "ignorado_em=''" in source

def test_corporate_event_creation_rejects_string_boolean_and_accepts_json_boolean():
    con = _db()
    app, ns, _wallet = _route_harness(con)
    payload = {
        "event_key": "manual_boolean_test",
        "ticker_antigo": "RBRR11",
        "ticker_novo": "PCIP11",
        "fator": 1.0,
        "dinheiro_por_cota": 0,
        "preco_ref_novo": 68.6,
        "data_efetiva": "2026-12-03",
        "confirmado": "false",
    }

    result, status = _call(app, ns["corporate_events_collection"], "/api/corporate-events", payload)
    assert status == 400
    assert "confirmado" in result["error"].lower()
    assert con.execute(
        "SELECT COUNT(*) FROM corporate_events WHERE event_key='manual_boolean_test'"
    ).fetchone()[0] == 0

    payload["confirmado"] = False
    result, status = _call(app, ns["corporate_events_collection"], "/api/corporate-events", payload)
    assert status == 201 and result["ok"] is True
    assert con.execute(
        "SELECT confirmado FROM corporate_events WHERE event_key='manual_boolean_test'"
    ).fetchone()[0] == 0
    con.close()


def test_corporate_event_apply_does_not_accept_truthy_string_as_duplicate_confirmation():
    con = _db()
    _add_old_holding(con)
    _insert_event(con)
    app, ns, _wallet = _route_harness(con)
    ns["_corporate_event_pluggy_duplicate"] = lambda _event, _quantity: {
        "ticker": "PCIP11", "data": "2026-12-02"
    }

    result, status = _call(
        app, ns["corporate_event_apply"], "/apply",
        {"custo_modo": "integral", "confirmar_sem_compra": "false"},
        "rbrr11_pcip11_test"
    )
    assert status == 400
    assert "confirmar_sem_compra" in result["error"].lower()
    assert con.execute("SELECT COUNT(*) FROM corporate_event_applications").fetchone()[0] == 0

    result, status = _call(
        app, ns["corporate_event_apply"], "/apply",
        {"custo_modo": "integral", "confirmar_sem_compra": False},
        "rbrr11_pcip11_test"
    )
    assert status == 409 and result["requires_confirmation"] is True
    assert con.execute("SELECT COUNT(*) FROM corporate_event_applications").fetchone()[0] == 0
    con.close()


def test_api_provider_enabled_flag_rejects_non_boolean_json_values():
    api_node = next(
        node for node in TREE.body
        if isinstance(node, ast.FunctionDef) and node.name == "api_integrations_save"
    )
    app = Flask("api-enabled-boolean-tests")
    namespace = {
        "app": app,
        "request": request,
        "jsonify": jsonify,
        "API_PROVIDERS": {"brapi": {"auth": True}},
    }
    exec(compile(ast.Module(body=[api_node], type_ignores=[]), "app/main.py", "exec"), namespace)
    invalid_values = ("false", "true", 0, 1, None, [], {})
    for value in invalid_values:
        with app.test_request_context(
            "/api/integracoes/brapi",
            method="POST",
            json={"enabled": value},
        ):
            response, status = namespace["api_integrations_save"]("brapi")
            assert status == 400, f"enabled={value!r} should be rejected"
            assert "enabled" in response.get_json()["error"].lower()

    with app.test_request_context(
        "/api/integracoes/brapi",
        method="POST",
        json={"token": "secret", "enabled": "false"},
    ):
        response, status = namespace["api_integrations_save"]("brapi")
        assert status == 400
        assert "enabled" in response.get_json()["error"].lower()
