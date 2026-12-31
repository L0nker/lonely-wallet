"""Normalização de respostas de mercado para a página Consulta de ativos.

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
        # Preserve scientific notation used by APIs for very small/large
        # financial values before removing currency/formatting characters.
        scientific = re.fullmatch(
            r"[^0-9+\\-]*([+-]?(?:[0-9][0-9.,]*|[.,][0-9]+)[eE][+-]?[0-9]+)[^0-9]*",
            text,
        )
        if scientific:
            numeric = scientific.group(1)
            exponent_pos = max(numeric.rfind("e"), numeric.rfind("E"))
            mantissa, exponent = numeric[:exponent_pos], numeric[exponent_pos:]
            comma, dot = mantissa.rfind(","), mantissa.rfind(".")
            if comma >= 0 and dot >= 0:
                if comma > dot:
                    mantissa = mantissa.replace(".", "").replace(",", ".")
                else:
                    mantissa = mantissa.replace(",", "")
            elif comma >= 0:
                mantissa = mantissa.replace(",", ".")
            text = mantissa + exponent
        else:
            # A malformed exponent must not be silently stripped (e.g. "1e3"
            # must never degrade to "13").
            if re.search(r"[0-9][0-9.,]*[eE]", text):
                return None
            text = re.sub(r"[^0-9,.+\\-]", "", text)
            comma, dot = text.rfind(","), text.rfind(".")
            if comma >= 0 and dot >= 0:
                if comma > dot:
                    text = text.replace(".", "").replace(",", ".")
                else:
                    text = text.replace(",", "")
            elif comma >= 0:
                text = text.replace(",", ".")
        if not text:
            return None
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



def normalize_stock_timestamp(value):
    """Preserve an actual provider timestamp; keep daily-candle dates date-only."""
    if value in (None, ""):
        return ""
    raw = str(value).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return raw
    try:
        if isinstance(value, (int, float)) or raw.isdigit():
            stamp = float(value)
            if stamp > 10_000_000_000:
                stamp /= 1000.0
            if stamp > 0:
                return datetime.fromtimestamp(stamp, timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError, OverflowError):
        pass
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")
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
        raw_close = finite_number(row.get("close"))
        adjusted_close = finite_number(row.get("adjustedClose"))
        # Preserve the traded close and identify whether the provider actually
        # supplied an adjusted close for total-return calculations.
        close = adjusted_close if adjusted_close is not None and adjusted_close > 0 else raw_close
        if raw_close is None or raw_close <= 0:
            raw_close = close
        if not day or close is None or close <= 0:
            continue
        by_date[day] = {
            "date": day,
            "close": close,
            "raw_close": raw_close,
            "adjusted_close": adjusted_close if adjusted_close is not None and adjusted_close > 0 else close,
            "adjusted_close_available": adjusted_close is not None and adjusted_close > 0,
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
    return events


def normalize_stock_payload(payload):
    """Return normalized quote, profile, statistics, financial, history and dividends."""
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list) or not results:
        wrapped = payload.get("data") if isinstance(payload, dict) else None
        results = wrapped if isinstance(wrapped, list) else []
    result = results[0] if results and isinstance(results[0], dict) else {}
    # Accept either a standard result or a result wrapped in a data object.
    data = result.get("data") if isinstance(result.get("data"), dict) else result
    statement_keys = (
        "balanceSheetHistory", "balanceSheetHistoryQuarterly",
        "incomeStatementHistory", "incomeStatementHistoryQuarterly",
        "cashflowHistory", "cashflowHistoryQuarterly",
        "valueAddedHistory", "valueAddedHistoryQuarterly",
    )
    statements = {key: data.get(key) for key in statement_keys if data.get(key) not in (None, "", [], {})}
    quote = {
        key: value for key, value in data.items()
        if key not in {
            "historicalDataPrice", "historicalData", "dividendsData", "dividends",
            "summaryProfile", "profile", "defaultKeyStatistics", "statistics",
            "financialData", "financial", *statement_keys,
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
        "statements": statements,
        "history": history,
        "dividends": dividends,
        # Keep every provider field not represented by the curated cards.  The
        # UI can expose this payload so a newer API field is never silently lost.
        "raw": {
            "quote": dict(quote),
            "profile": dict(profile),
            "statistics": dict(statistics),
            "financial": dict(financial),
            "statements": dict(statements),
            "dividends": data.get("dividendsData") or data.get("dividends") or {},
            "history_count": len(data.get("historicalDataPrice") or data.get("historicalData") or []),
            "provider_payload": dict(payload) if isinstance(payload, dict) else {},
        },
    }


def _first_list(payload, *keys):
    """Locate list rows without mistaking a single FII record for its child list.

    Some endpoints return ``{"data": {"symbol": "HGLG11", "properties": [...]}}``;
    others return ``{"data": {"items": [...]}}``. The former must remain one
    symbol-scoped record so its summary/reference date are not discarded.
    """
    if not isinstance(payload, dict):
        return []
    record_markers = ('symbol', 'ticker', 'requestedSymbol', 'referenceDate', 'fundName', 'cnpj')
    nested_keys = ('items', 'results', 'data', 'fiis', 'reports', 'dividends', 'properties')
    for key in keys:
        value = payload.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            if any(value.get(marker) not in (None, '') for marker in record_markers):
                return [value]
            for nested in nested_keys:
                candidate = value.get(nested)
                if isinstance(candidate, list):
                    return candidate
            # A direct object response with a ticker-less single record is
            # accepted only when it contains recognizable FII payload fields.
            if any(isinstance(value.get(field), (dict, list)) for field in ('summary', 'indicators', 'historicalDataPrice')):
                return [value]
    return []


def _match_symbol_row(rows, symbol='', aliases=('symbol', 'ticker', 'requestedSymbol')):
    """Select only the requested asset; never leak the first item of another ticker."""
    valid_rows = [item for item in rows if isinstance(item, dict)] if isinstance(rows, list) else []
    wanted = str(symbol or '').strip().upper()
    if not valid_rows:
        return {}
    if not wanted:
        return dict(valid_rows[0]) if len(valid_rows) == 1 else {}
    for item in valid_rows:
        candidate = next((item.get(key) for key in aliases if item.get(key) not in (None, '')), '')
        if str(candidate).strip().upper() == wanted:
            return dict(item)
    # Some per-symbol endpoints wrap a single object and omit its ticker.
    # This is safe only when there is exactly one symbol-less object.
    if len(valid_rows) == 1:
        item = valid_rows[0]
        has_symbol = any(item.get(key) not in (None, '') for key in aliases)
        if not has_symbol:
            return dict(item)
    return {}


def normalize_fii_indicators(payload, symbol=''):
    rows = _first_list(payload, 'fiis', 'results', 'data', 'items')
    row = _match_symbol_row(rows, symbol)
    if not row and isinstance(payload, dict):
        # Some API variants return one object directly rather than a list.
        candidate = payload.get('data') if isinstance(payload.get('data'), dict) else payload
        candidate_symbol = candidate.get('symbol') or candidate.get('ticker') or candidate.get('requestedSymbol')
        if candidate_symbol and str(candidate_symbol).strip().upper() == str(symbol or '').strip().upper():
            row = dict(candidate)
    for nested_key in ('indicators', 'fundamentals', 'data'):
        nested = row.get(nested_key) if isinstance(row, dict) else None
        if isinstance(nested, dict):
            merged = dict(row)
            merged.update({key: value for key, value in nested.items() if value not in (None, '')})
            row = merged
    return row


def normalize_fii_properties(payload, symbol=''):
    rows = _first_list(payload, 'fiis', 'results', 'data', 'items')
    wanted = str(symbol or '').strip().upper()
    row = _match_symbol_row(rows, symbol)
    summary = row.get('summary') if isinstance(row.get('summary'), dict) else {}
    properties = row.get('properties') if isinstance(row.get('properties'), list) else []
    return {'symbol': row.get('symbol') or wanted, 'referenceDate': row.get('referenceDate'),
            'summary': dict(summary), 'properties': [dict(item) for item in properties if isinstance(item, dict)],
            'raw': dict(row)}


def normalize_fii_reports(payload, symbol=''):
    rows = _first_list(payload, 'reports', 'fiis', 'results', 'data', 'items')
    if len(rows) == 1 and isinstance(rows[0], dict) and isinstance(rows[0].get('reports'), list):
        rows = rows[0].get('reports') or []
    wanted = str(symbol or '').strip().upper()
    valid_rows = [dict(item) for item in rows if isinstance(item, dict)]
    if wanted:
        matched = [item for item in valid_rows if str(item.get('symbol') or item.get('ticker') or '').strip().upper() == wanted]
        if matched:
            valid_rows = matched
        elif len(valid_rows) == 1 and not any(valid_rows[0].get(key) for key in ('symbol', 'ticker')):
            valid_rows = valid_rows
        else:
            valid_rows = []
    valid_rows.sort(key=lambda item: normalize_stock_date(item.get('referenceDate') or item.get('date')), reverse=True)
    return valid_rows


def normalize_fii_dividends(payload, symbol=''):
    rows = _first_list(payload, 'dividends', 'events', 'fiis', 'results', 'data', 'items')
    wanted = str(symbol or '').strip().upper()
    flattened = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if isinstance(row.get('dividends'), list):
            if wanted and str(row.get('symbol') or '').upper() not in ('', wanted):
                continue
            flattened.extend(row.get('dividends'))
        elif isinstance(row.get('events'), list):
            if wanted and str(row.get('symbol') or '').upper() not in ('', wanted):
                continue
            flattened.extend(row.get('events'))
        elif not wanted or str(row.get('symbol') or wanted).upper() == wanted:
            flattened.append(row)
    events = []
    for row in flattened:
        if not isinstance(row, dict):
            continue
        events.append({
            'type': str(row.get('label') or row.get('type') or 'Rendimento'),
            'date': normalize_stock_date(row.get('paymentDate') or row.get('date')),
            'ex_date': normalize_stock_date(row.get('exDate')),
            'record_date': normalize_stock_date(row.get('lastDatePrior') or row.get('recordDate')),
            'approved_date': normalize_stock_date(row.get('approvedOn')),
            'value': finite_number(row.get('rawRate') if row.get('rawRate') is not None else row.get('rate') or row.get('value')),
            'adjusted_value': finite_number(row.get('rate')),
            'currency': 'BRL',
            'remarks': str(row.get('remarks') or ''),
            'isin': str(row.get('isin') or row.get('isinCode') or ''),
            'raw': dict(row),
        })
    events.sort(key=lambda item: item.get('date') or item.get('record_date') or '', reverse=True)
    return events



def normalize_fii_history(payload, symbol=''):
    rows = _first_list(payload, 'fiis', 'results', 'data', 'items')
    row = _match_symbol_row(rows, symbol)
    nested = row.get('data') if isinstance(row.get('data'), dict) else {}
    history = (row.get('historicalDataPrice') or row.get('historicalData') or row.get('history') or row.get('prices')
               or nested.get('historicalDataPrice') or nested.get('historicalData') or nested.get('history') or nested.get('prices') or [])
    if not history and isinstance(payload, dict):
        # Some versions return a flat series under `historicalDataPrice`.
        history = payload.get('historicalDataPrice') or payload.get('history') or []
    return normalize_stock_history(history)

def normalize_yahoo_chart(payload, symbol=''):
    chart_data = (payload or {}).get('chart', {}) if isinstance(payload, dict) else {}
    raw_results = chart_data.get('result') if isinstance(chart_data, dict) else None
    result = raw_results[0] if isinstance(raw_results, list) and raw_results else {}
    if not isinstance(result, dict):
        result = {}
    meta = result.get('meta') if isinstance(result.get('meta'), dict) else {}
    timestamps = result.get('timestamp') if isinstance(result.get('timestamp'), list) else []
    indicators = result.get('indicators') if isinstance(result.get('indicators'), dict) else {}
    quote_rows = indicators.get('quote')
    quote = quote_rows[0] if isinstance(quote_rows, list) and quote_rows and isinstance(quote_rows[0], dict) else {}
    adjusted_rows = indicators.get('adjclose')
    adjusted_row = adjusted_rows[0] if isinstance(adjusted_rows, list) and adjusted_rows and isinstance(adjusted_rows[0], dict) else {}
    adjusted = adjusted_row.get('adjclose')
    adjusted = adjusted if isinstance(adjusted, list) else []

    def quote_series(name):
        values = quote.get(name)
        return values if isinstance(values, list) else []

    closes = quote_series('close')
    volumes = quote_series('volume')
    opens = quote_series('open')
    highs = quote_series('high')
    lows = quote_series('low')
    history = []
    for idx, stamp in enumerate(timestamps):
        day = normalize_stock_date(stamp)
        if not day:
            continue
        close = finite_number(closes[idx]) if idx < len(closes) else None
        adj = finite_number(adjusted[idx]) if idx < len(adjusted) else None
        value = adj if adj is not None and adj > 0 else close
        if value is None or value <= 0:
            continue
        if close is None or close <= 0:
            close = value
        history.append({
            'date': day, 'close': value,
            'raw_close': close, 'adjusted_close': value,
            'adjusted_close_available': adj is not None and adj > 0,
            'volume': finite_number(volumes[idx]) if idx < len(volumes) else None,
            'open': finite_number(opens[idx]) if idx < len(opens) else None,
            'high': finite_number(highs[idx]) if idx < len(highs) else None,
            'low': finite_number(lows[idx]) if idx < len(lows) else None,
        })
    history.sort(key=lambda row: row['date'])
    # O endpoint Chart do Yahoo devolve eventos em um mapa indexado por timestamp.
    # Convertemos somente dividendos em dinheiro; desdobramentos são eventos
    # corporativos, não proventos, e não devem aparecer como rendimento.
    events = result.get('events') if isinstance(result.get('events'), dict) else {}
    raw_dividends = events.get('dividends') if isinstance(events.get('dividends'), dict) else {}
    dividends = []
    for stamp, event in raw_dividends.items():
        if not isinstance(event, dict):
            continue
        amount = finite_number(event.get('amount'))
        day = normalize_stock_date(event.get('date') or stamp)
        if amount is None or amount <= 0 or not day:
            continue
        dividends.append({
            'type': 'Rendimento', 'date': day,
            'ex_date': day, 'record_date': '',
            'value': amount, 'currency': str(meta.get('currency') or 'BRL'),
            'remarks': 'Evento informado pelo Yahoo Finance; data de pagamento não separada pela fonte.',
        })
    dividends.sort(key=lambda row: row['date'], reverse=True)
    current = finite_number(meta.get('regularMarketPrice'))
    previous = finite_number(meta.get('chartPreviousClose') or meta.get('previousClose'))
    change = ((current / previous) - 1) * 100 if current and previous and previous > 0 else None
    return {
        'symbol': str(meta.get('symbol') or symbol).upper(),
        'quote': {
            'regularMarketPrice': current or (history[-1]['close'] if history else None),
            'regularMarketChangePercent': change,
            'regularMarketVolume': finite_number(meta.get('regularMarketVolume')),
            'marketCap': finite_number(meta.get('marketCap')),
            'longName': meta.get('longName') or meta.get('shortName') or symbol,
            'currency': meta.get('currency'), 'exchangeName': meta.get('fullExchangeName') or meta.get('exchangeName'),
            'quoteLastUpdated': normalize_stock_timestamp(meta.get('regularMarketTime')),
        },
        'history': history, 'profile': {}, 'statistics': {}, 'financial': {}, 'dividends': dividends,
        'raw': {'meta': dict(meta), 'quote': dict(quote), 'events': dict(events),
                'chart_error': chart_data.get('error') if isinstance(chart_data, dict) else None,
                'provider_payload': dict(payload) if isinstance(payload, dict) else {}},
    }


def normalize_crypto_payload(payload, symbol=''):
    coins = _first_list(payload, 'coins', 'results', 'data')
    wanted = str(symbol or '').strip().upper()
    row = _match_symbol_row(coins, wanted, aliases=('coin', 'symbol', 'requestedSymbol'))
    raw_history = row.get('historicalDataPrice') or row.get('history') or []
    # Brapi crypto histórico has used `price` in some responses, while the stock
    # normalizer intentionally expects `close`. Normalize aliases explicitly so
    # a valid crypto series is not discarded as an empty history.
    normalized_rows = []
    for item in raw_history if isinstance(raw_history, list) else []:
        if not isinstance(item, dict):
            continue
        normalized_rows.append({
            **item,
            'date': item.get('date') or item.get('datetime') or item.get('timestamp'),
            'close': item.get('close') if item.get('close') is not None else (
                item.get('price') if item.get('price') is not None else item.get('value')),
            'volume': item.get('volume') if item.get('volume') is not None else item.get('totalVolume'),
        })
    history = normalize_stock_history(normalized_rows)
    return {
        'symbol': str(row.get('coin') or row.get('symbol') or wanted).upper(),
        'quote': {key: value for key, value in row.items() if key not in ('historicalDataPrice', 'history')},
        'history': history, 'profile': {}, 'statistics': {}, 'financial': {}, 'dividends': [],
        'raw': {'provider_payload': dict(payload) if isinstance(payload, dict) else {}, 'asset': dict(row)},
    }


def calculate_bazin(events, minimum_yield_percent=6.0, reference_date=None):
    """Bazin price ceiling from cash dividends/JCP per share over five completed years.

    Uses the average of years with verified cash-event data. The response flags partial
    coverage rather than silently treating missing years as zero. Amortizations and
    non-cash corporate actions are excluded.
    """
    try:
        target = float(minimum_yield_percent)
    except (TypeError, ValueError):
        return {'available': False, 'reason': 'Informe um dividend yield mínimo válido.'}
    if not math.isfinite(target) or target <= 0 or target > 100:
        return {'available': False, 'reason': 'O dividend yield mínimo deve ficar entre 0,01% e 100%.'}
    if reference_date is None:
        reference_date = datetime.now(timezone.utc).date()
    elif isinstance(reference_date, str):
        try:
            reference_date = datetime.fromisoformat(reference_date[:10]).date()
        except ValueError:
            reference_date = datetime.now(timezone.utc).date()
    elif isinstance(reference_date, datetime):
        reference_date = reference_date.date()
    first_year = reference_date.year - 5
    # Cinco últimos anos-calendário completos, evitando comparar um ano parcial com anos cheios.
    yearly = {year: 0.0 for year in range(first_year, reference_date.year)}
    event_count = 0
    for event in events if isinstance(events, list) else []:
        if not isinstance(event, dict):
            continue
        label = str(event.get('type') or '').strip().casefold()
        if any(word in label for word in ('amortiza', 'bonifica', 'desdobr', 'grupamento', 'split', 'subscri', 'rendimento em cotas')):
            continue
        # Um evento sem classificação explícita não pode ser presumido como
        # dividendo/JCP: isso inflaria a média anual e o preço-teto do Bazin.
        if not label or not any(word in label for word in ('divid', 'jcp', 'jscp', 'juros', 'rend')):
            continue
        day = normalize_stock_date(event.get('date') or event.get('paymentDate') or event.get('record_date') or event.get('ex_date'))
        if not day:
            continue
        year = int(day[:4])
        if year not in yearly:
            continue
        amount = finite_number(event.get('value'))
        if amount is None:
            amount = finite_number(event.get('adjusted_value'))
        if amount is not None and amount > 0:
            yearly[year] += amount
            event_count += 1
    observed_years = [year for year, total in yearly.items() if total > 0]
    if not observed_years:
        return {
            'available': False,
            'reason': 'A fonte não retornou dividendos ou JCP em dinheiro no período necessário para calcular o Bazin.',
            'years_observed': 0, 'years_requested': 5,
            'years': {str(year): round(value, 6) for year, value in yearly.items()},
        }
    # Bazin usa a média dos cinco anos-calendário completos, não apenas dos
    # anos em que houve pagamento. Isso evita inflar o preço-teto quando faltam
    # eventos em um ou mais anos do histórico retornado.
    average = sum(yearly.values()) / 5.0
    price_ceiling = average / (target / 100.0)
    complete = len(observed_years) == 5
    return {
        'available': True,
        'average_annual_dividend': round(average, 6),
        'price_ceiling': round(price_ceiling, 2),
        'minimum_yield_percent': target,
        'years_observed': len(observed_years),
        'years_requested': 5,
        'event_count': event_count,
        'years': {str(year): round(value, 6) for year, value in yearly.items()},
        'coverage_complete': complete,
        'note': (
            'Média anual de dividendos/JCP em dinheiro dos cinco últimos anos completos, dividida pelo yield mínimo.'
            if complete else
            f'Cobertura parcial: há proventos retornados em {len(observed_years)} de 5 anos. A média foi dividida por cinco anos; anos sem eventos retornados entram como zero, por isso o preço-teto é provisório e depende da completude do histórico.'
        ),
    }


def normalize_fii_portfolio(payload, symbol=''):
    """Normaliza a composição da carteira CVM do endpoint /v2/fii/portfolio.

    A API devolve listas diferentes (allocations, properties, financialAssets,
    fundHoldings, lands e rights); não existe uma lista genérica `positions`.
    Mantemos as listas originais e também criamos uma coleção compacta para a UI.
    """
    rows = _first_list(payload, 'fiis', 'portfolios', 'portfolio', 'results', 'data', 'items')
    wanted = str(symbol or '').strip().upper()
    row = _match_symbol_row(rows, wanted, aliases=('symbol', 'ticker', 'requestedSymbol'))
    # A sole symbol-less object is accepted by _match_symbol_row; unrelated symbols are not.
    row = dict(row or {})
    list_fields = ('allocations', 'properties', 'financialAssets', 'fundHoldings', 'lands', 'rights')
    normalized_lists = {}
    for field in list_fields:
        value = row.get(field)
        normalized_lists[field] = [dict(item) for item in value if isinstance(item, dict)] if isinstance(value, list) else []
    labels = {
        'real_estate': 'Imóveis', 'cri': 'CRIs', 'fii': 'Cotas de outros FIIs',
        'fund': 'Fundos', 'cash': 'Caixa', 'government_bonds': 'Títulos públicos',
        'private_bonds': 'Títulos privados', 'fixed_income_funds': 'Fundos de renda fixa',
        'lci': 'LCI', 'receivables': 'Recebíveis', 'lands': 'Terrenos', 'rights': 'Direitos',
    }
    positions = []
    for item in normalized_lists['allocations']:
        asset_class = str(item.get('assetClass') or item.get('type') or '').strip()
        positions.append({
            'name': labels.get(asset_class.lower(), asset_class.replace('_', ' ').title() or 'Classe de ativo'),
            'type': asset_class, 'count': item.get('count'), 'value': finite_number(item.get('value')),
            'percentage': finite_number(item.get('percentage') or item.get('weight')),
        })
    for field, default_type in (('financialAssets', 'Ativo financeiro'), ('fundHoldings', 'Cota de fundo'),
                                ('properties', 'Imóvel'), ('lands', 'Terreno'), ('rights', 'Direito')):
        for item in normalized_lists[field]:
            positions.append({
                'name': item.get('name') or item.get('issuer') or item.get('assetName') or item.get('description') or default_type,
                'type': item.get('assetClass') or default_type,
                'value': finite_number(item.get('value') or item.get('declaredValue')),
                'percentage': finite_number(item.get('percentage') or item.get('weight') or item.get('revenueShare')),
                'ticker': item.get('ticker') or item.get('symbol'),
            })
    summary = row.get('summary') if isinstance(row.get('summary'), dict) else {}
    return {
        'symbol': row.get('symbol') or wanted,
        'referenceDate': row.get('referenceDate') or row.get('date'),
        'version': row.get('version'),
        'summary': dict(summary),
        'allocations': normalized_lists['allocations'],
        'properties': normalized_lists['properties'],
        'financialAssets': normalized_lists['financialAssets'],
        'fundHoldings': normalized_lists['fundHoldings'],
        'lands': normalized_lists['lands'],
        'rights': normalized_lists['rights'],
        'positions': positions,
        'raw': row,
    }


def normalize_fii_records(payload, symbol='', *collection_keys):
    """Return every record for one FII without discarding provider-specific fields.

    The brapi endpoints use different collection names and some wrap arrays in
    ``data``.  This helper recognizes both shapes and filters by the requested
    ticker whenever the response includes one.
    """
    if not isinstance(payload, dict):
        return []
    keys = tuple(collection_keys) or ('history', 'reports', 'annualReports', 'financials', 'data', 'items')
    containers = [payload]
    nested_data = payload.get('data')
    if isinstance(nested_data, dict):
        containers.append(nested_data)
    rows = []
    for container in containers:
        for key in keys:
            value = container.get(key) if isinstance(container, dict) else None
            if isinstance(value, list):
                rows = [dict(item) for item in value if isinstance(item, dict)]
                if rows:
                    break
            elif isinstance(value, dict):
                # A symbol-scoped record is itself one row, not a collection.
                if any(value.get(field) not in (None, '') for field in ('symbol', 'ticker', 'requestedSymbol', 'referenceDate', 'year', 'cnpj')):
                    rows = [dict(value)]
                    break
                for child_key in ('items', 'results', 'history', 'reports', 'annualReports', 'financials', 'records'):
                    child = value.get(child_key)
                    if isinstance(child, list):
                        rows = [dict(item) for item in child if isinstance(item, dict)]
                        if rows:
                            break
                if rows:
                    break
        if rows:
            break
    wanted = str(symbol or '').strip().upper()
    if not wanted:
        return rows
    matched = []
    for row in rows:
        candidate = str(row.get('symbol') or row.get('ticker') or row.get('requestedSymbol') or '').strip().upper()
        if candidate == wanted:
            matched.append(row)
        elif not candidate and len(rows) == 1:
            matched.append(row)
    return matched


def normalize_fii_list(payload):
    """Normaliza a lista/screener oficial de FIIs da brapi."""
    rows = _first_list(payload, 'fiis', 'results', 'data', 'items')
    result = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get('symbol') or row.get('ticker') or '').strip().upper()
        if not symbol:
            continue
        result.append({
            'ticker': symbol,
            'nome': str(row.get('name') or row.get('fundName') or symbol),
            'logo': str(row.get('logourl') or row.get('logo') or row.get('logoUrl') or ''),
            'preco': finite_number(row.get('price') if row.get('price') is not None else row.get('lastPrice')),
            'variacao': finite_number(row.get('changePercent') if row.get('changePercent') is not None else row.get('change')),
            'volume': finite_number(row.get('volume') if row.get('volume') is not None else row.get('tradedVolume')),
            'valor_mercado': finite_number(row.get('marketCap') if row.get('marketCap') is not None else row.get('equity')),
            'pvp': finite_number(row.get('priceToNav') if row.get('priceToNav') is not None else row.get('priceToNAV') if row.get('priceToNAV') is not None else row.get('price_to_nav') if row.get('price_to_nav') is not None else row.get('pvp')),
            'dy12m': finite_number(row.get('dividendYield12m') if row.get('dividendYield12m') is not None else row.get('dividendYield') if row.get('dividendYield') is not None else row.get('dividend_yield_12m') if row.get('dividend_yield_12m') is not None else row.get('dy12m')),
            'nav_per_share': finite_number(row.get('navPerShare') if row.get('navPerShare') is not None else row.get('netAssetValuePerShare') if row.get('netAssetValuePerShare') is not None else row.get('nav_per_share')),
            'cotistas': finite_number(row.get('totalInvestors') if row.get('totalInvestors') is not None else row.get('investors') if row.get('investors') is not None else row.get('total_investors') if row.get('total_investors') is not None else row.get('cotistas')),
            'segmento': str(row.get('segmentType') or row.get('segment') or row.get('segmentoAtuacao') or ''),
            'administrador': str(row.get('administratorName') or row.get('administrator') or ''),
            'cnpj': str(row.get('cnpj') or ''),
        })
    return result
