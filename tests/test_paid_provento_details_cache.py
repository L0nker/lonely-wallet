"""Detalhes de proventos pagos permanecem gravados."""
import ast
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

MAIN = (Path(__file__).resolve().parents[1] / "app" / "main.py").read_text(encoding="utf-8")


def _setup():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    start = MAIN.index("CREATE TABLE IF NOT EXISTS proventos_pagos_detalhes")
    connection.execute(MAIN[start:MAIN.index(");", start) + 2])
    node = next(
        n for n in ast.parse(MAIN).body
        if isinstance(n, ast.FunctionDef) and n.name == "_persist_received_provento_details"
    )
    namespace = {"db": lambda: connection, "datetime": datetime, "TZ": timezone.utc}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "<cache>", "exec"), namespace)
    return namespace["_persist_received_provento_details"]


def _details(data_com=None, quantidade=None, valor=None, remarks="", fonte=""):
    return {"data_com": data_com, "quantidade": quantidade, "valor_por_ativo": valor,
            "remarks": remarks, "fonte_detalhes": fonte}


def test_saved_details_survive_when_the_source_disappears():
    save = _setup()
    save("t1", "PETR4", "2026-12-22", 52.04, _details("2026-12-07", 43.0, 1.21, fonte="Investidor10"))
    result = save("t1", "PETR4", "2026-12-22", 52.04, _details())
    assert (result["data_com"], result["quantidade"], result["valor_por_ativo"]) == ("2026-12-07", 43.0, 1.21)
    assert result["fonte_detalhes"] == "Investidor10"


def test_estimate_never_replaces_known_value_but_known_value_replaces_estimate():
    save = _setup()
    estimate = _details("2026-11-30", 10.0, 1.0, "Data-com estimada: x. Quantidade estimada: y.")
    assert save("t1", "KNRI11", "2026-12-15", 10.0, estimate)["data_com_estimada"] == 1
    official = save("t1", "KNRI11", "2026-12-15", 10.0, _details("2026-12-01", 8.0, 1.25))
    assert (official["data_com"], official["quantidade"], official["data_com_estimada"]) == ("2026-12-01", 8.0, 0)
    again = save("t1", "KNRI11", "2026-12-15", 10.0, estimate)
    assert (again["data_com"], again["quantidade"], again["valores_estimados"]) == ("2026-12-01", 8.0, 0)


def test_changed_receipt_does_not_reuse_old_details():
    save = _setup()
    save("t1", "PETR4", "2026-12-22", 52.04, _details("2026-12-07", 43.0, 1.21))
    assert save("t1", "PETR4", "2026-12-22", 99.0, _details())["quantidade"] is None
