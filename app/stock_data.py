"""Normalização de respostas brapi para a página de consulta de ações.

Este módulo não faz chamadas externas e pode ser testado isoladamente.
"""
from datetime import datetime, timezone
import math
import re


def finite_number(value):
    if isinstance(value, dict):
        source = value
        value = source.get("raw")
        if value is None:
            value = source.get("value")
        if value is None:
            value = source.get("fmt")
    if value is None or value == "":
        return None
    if isinstance(value, str):
        text = value.strip().replace(" ", "")
        text = re.sub(r"[^0-9,.+\\-]", "", text)
        if not text:
            return None
        comma, dot = text.rfind(","), text.rfind(".")
        if comma >= 0 and dot >= 0:
            if comma > dot:
                text = text.replace(".", "").replace(",", ".")
            else:
                text = text.replace(",", "")
        elif comma >= 0:
            text = text.replace(",", ".")
        value = text
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def normalize_stock_date(value):
    if value in (None, ""):
        return ""
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().isdigit()):
            stamp = float(value)
            if stamp > 10_000_000_000:
                stamp /= 1000.0
            if stamp > 0:
                return datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        pass
    try:
        return datetime.fromisoformat(str(value).strip().replace("Z", "+00:00")).date().isoformat()
    except (TypeError, ValueError, OverflowError):
        return ""


def normalize_stock_history(rows):
    if not isinstance(rows, list):
        return []
    by_date = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        day = normalize_stock_date(row.get("date") or row.get("datetime") or row.get("timestamp"))
        close = finite_number(row.get("adjustedClose"))
        if close is None or close <= 0:
            close = finite_number(row.get("close"))
        if not day or close is None or close <= 0:
            continue
        by_date[day] = {
            "date": day,
            "close": close,
            "volume": finite_number(row.get("volume")),
            "open": finite_number(row.get("open")),
            "high": finite_number(row.get("high")),
            "low": finite_number(row.get("low")),
        }
    return [by_date[key] for key in sorted(by_date)]


def normalize_stock_dividends(value):
    if not value:
        return []
    events = []
    if isinstance(value, list):
        cash = value
        stock = []
    elif isinstance(value, dict):
        cash = value.get("cashDividends") or value.get("dividends") or []
        stock = value.get("stockDividends") or []
    else:
        return []
    for row in cash if isinstance(cash, list) else []:
        if not isinstance(row, dict):
            continue
        events.append({
            "type": str(row.get("label") or row.get("type") or "Provento"),
            "date": normalize_stock_date(row.get("paymentDate") or row.get("date")),
            "ex_date": normalize_stock_date(row.get("exDate")),
            "record_date": normalize_stock_date(row.get("lastDatePrior") or row.get("recordDate")),
            "value": finite_number(row.get("rate") or row.get("value") or row.get("amount")),
            "currency": str(row.get("currency") or "BRL"),
            "remarks": str(row.get("remarks") or ""),
        })
    for row in stock if isinstance(stock, list) else []:
        if not isinstance(row, dict):
            continue
        events.append({
            "type": str(row.get("label") or "Evento em ações"),
            "date": normalize_stock_date(row.get("approvedOn") or row.get("exDate")),
            "ex_date": normalize_stock_date(row.get("exDate")),
            "record_date": normalize_stock_date(row.get("lastDatePrior")),
            "value": finite_number(row.get("factor")),
            "currency": "",
            "remarks": str(row.get("completeFactor") or row.get("remarks") or ""),
        })
    events.sort(key=lambda item: item.get("date") or item.get("record_date") or "", reverse=True)
    return events[:100]


def normalize_stock_payload(payload):
    """Return normalized quote, profile, statistics, financial, history and dividends."""
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list) or not results:
        wrapped = payload.get("data") if isinstance(payload, dict) else None
        results = wrapped if isinstance(wrapped, list) else []
    result = results[0] if results and isinstance(results[0], dict) else {}
    # Accept either a standard result or a result wrapped in a data object.
    data = result.get("data") if isinstance(result.get("data"), dict) else result
    quote = {
        key: value for key, value in data.items()
        if key not in {
            "historicalDataPrice", "historicalData", "dividendsData", "dividends",
            "summaryProfile", "profile", "defaultKeyStatistics", "statistics",
            "financialData", "financial",
        }
    }
    profile = data.get("summaryProfile") or data.get("profile") or {}
    statistics = data.get("defaultKeyStatistics") or data.get("statistics") or {}
    financial = data.get("financialData") or data.get("financial") or {}
    if not isinstance(profile, dict):
        profile = {}
    if not isinstance(statistics, dict):
        statistics = {}
    if not isinstance(financial, dict):
        financial = {}
    history = normalize_stock_history(
        data.get("historicalDataPrice") or data.get("historicalData") or []
    )
    dividends = normalize_stock_dividends(
        data.get("dividendsData") or data.get("dividends") or {}
    )
    symbol = str(result.get("symbol") or result.get("requestedSymbol") or data.get("symbol") or data.get("requestedSymbol") or quote.get("stock") or "").upper()
    return {
        "symbol": symbol,
        "quote": quote,
        "profile": profile,
        "statistics": statistics,
        "financial": financial,
        "history": history,
        "dividends": dividends,
    }
