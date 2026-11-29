"""Pure calculations for variable-asset performance tables."""
from datetime import date
import calendar

from app.stock_data import finite_number


def _month_key(value: date) -> str:
    return f"{value.year:04d}{value.month:02d}"


def _subtract_months(value: date, months: int) -> date:
    index = value.year * 12 + (value.month - 1) - int(months)
    year, month0 = divmod(index, 12)
    month = month0 + 1
    return date(year, month, min(value.day, calendar.monthrange(year, month)[1]))


def _month_range(start_key: str, end_key: str):
    start = int(start_key[:4]) * 12 + int(start_key[4:6]) - 1
    end = int(end_key[:4]) * 12 + int(end_key[4:6]) - 1
    for index in range(start + 1, end + 1):
        year, month0 = divmod(index, 12)
        yield f"{year:04d}{month0 + 1:02d}"


def _previous_month_key(value: date) -> str:
    index = value.year * 12 + (value.month - 1) - 1
    year, month0 = divmod(index, 12)
    return f"{year:04d}{month0 + 1:02d}"


def calculate_asset_performance(history, ipca_rates, currency="BRL", end_date=None,
                                 inflation_source=None, current_price=None):
    """Price-only return versus each historical trading price.

    The end point is the latest market quote/date supplied by the caller (or the
    latest historical close as a fallback), never the last published inflation
    month. Raw closes are preferred so cash-dividend adjustment is not mistaken
    for share-price appreciation. Monthly inflation is applied over completed
    calendar months between the reference dates.
    """
    parsed = []
    for row in history or []:
        if not isinstance(row, dict) or not row.get("date"):
            continue
        # raw_close is the actual traded close. Legacy providers only expose
        # close, so it remains the safe fallback for those series.
        price = finite_number(row.get("raw_close"))
        if price is None or price <= 0:
            price = finite_number(row.get("close"))
        if price is None or price <= 0:
            continue
        try:
            day = date.fromisoformat(str(row["date"])[:10])
            parsed.append((day, price))
        except (ValueError, TypeError):
            continue
    parsed.sort(key=lambda item: item[0])
    if not parsed:
        return {"periods": [], "reference_date": None, "real_available": False,
                "message": "Histórico de preços insuficiente para calcular rentabilidade."}

    requested_end = None
    if end_date:
        try:
            requested_end = date.fromisoformat(str(end_date)[:10])
        except (ValueError, TypeError):
            requested_end = None
    if requested_end:
        parsed_until_end = [item for item in parsed if item[0] <= requested_end]
        if parsed_until_end:
            parsed = parsed_until_end
    history_end_day, history_end_price = parsed[-1]
    reference_end = requested_end or history_end_day
    live_price = finite_number(current_price)
    end_price = live_price if live_price is not None and live_price > 0 else history_end_price
    # Never label a quote with a future or unverified date.
    if reference_end > date.today() and not requested_end:
        reference_end = history_end_day

    currency = str(currency or "BRL").upper()
    uses_inflation_index = currency in ("BRL", "R$") or bool(inflation_source)
    inflation_rates = ipca_rates if isinstance(ipca_rates, dict) else {}
    valid_months = sorted(key for key, value in inflation_rates.items()
                          if isinstance(key, str) and len(key) == 6 and key.isdigit()
                          and finite_number(value) is not None)
    latest_inflation_month = valid_months[-1] if valid_months else ""

    periods = []
    for months, label in ((1, "1 mês"), (3, "3 meses"), (12, "1 ano"),
                          (24, "2 anos"), (60, "5 anos"), (120, "10 anos")):
        target = _subtract_months(reference_end, months)
        # Use the last traded close on or before the target date. For weekends
        # and holidays this avoids accidentally using a price from the future.
        eligible = [item for item in parsed if item[0] <= target]
        start_item = eligible[-1] if eligible else None
        nominal = real = None
        reason = ""
        real_reason = ""
        start_day = None
        if start_item and end_price and abs((start_item[0] - target).days) <= 7:
            start_day, start_price = start_item
            if start_price and start_price > 0:
                nominal = ((end_price / start_price) - 1.0) * 100.0
                if uses_inflation_index and latest_inflation_month:
                    # Monthly CPI/IPCA indexes are published with a lag. Compare
                    # the month before the starting observation with the month
                    # before the ending observation, so a Nov quote uses Oct's
                    # latest completed inflation month rather than moving the
                    # share-price endpoint back to October.
                    inflation_start = _previous_month_key(start_day)
                    inflation_end = min(_previous_month_key(reference_end), latest_inflation_month)
                    keys = list(_month_range(inflation_start, inflation_end)) if inflation_end > inflation_start else []
                    missing = [key for key in keys if key not in inflation_rates]
                    if keys and not missing:
                        inflation_factor = 1.0
                        for key in keys:
                            monthly_rate = finite_number(inflation_rates[key])
                            if monthly_rate is None:
                                missing.append(key)
                                break
                            inflation_factor *= 1.0 + monthly_rate / 100.0
                        if not missing and inflation_factor > 0:
                            real = ((1.0 + nominal / 100.0) / inflation_factor - 1.0) * 100.0
                            if inflation_end < _previous_month_key(reference_end):
                                real_reason = f"Inflação calculada parcialmente até {inflation_end[4:6]}/{inflation_end[:4]}, última competência publicada."
                        else:
                            real_reason = "Série do índice de inflação incompleta no período."
                    elif missing:
                        real_reason = "Série do índice de inflação incompleta no período."
                    else:
                        real_reason = "Não há competências publicadas suficientes para descontar a inflação deste período."
                elif not uses_inflation_index:
                    real_reason = "Índice de inflação da moeda do ativo não configurado."
                elif currency in ("BRL", "R$"):
                    real_reason = "IPCA indisponível no IBGE/SIDRA."
                elif currency in ("USD", "US$"):
                    real_reason = "CPI-U indisponível no U.S. Bureau of Labor Statistics."
                else:
                    real_reason = "Índice de inflação correspondente indisponível."
        else:
            reason = "Histórico insuficiente para localizar a cotação do período."
        periods.append({
            "key": f"{months}m", "label": label,
            "nominal": round(nominal, 4) if nominal is not None else None,
            "real": round(real, 4) if real is not None else None,
            "start_date": start_day.isoformat() if start_day else None,
            "end_date": reference_end.isoformat(),
            "start_price": round(start_item[1], 8) if start_item and start_day else None,
            "end_price": round(end_price, 8) if end_price is not None else None,
            "reason": reason,
            "real_reason": real_reason,
        })
    real_any = any(item["real"] is not None for item in periods)
    return {
        "periods": periods,
        "reference_date": reference_end.isoformat(),
        "reference_price": round(end_price, 8) if end_price is not None else None,
        "currency": currency,
        "real_available": real_any,
        "inflation_source": (inflation_source or "IBGE/SIDRA · IPCA mensal (tabela 1737, variável 63)") if uses_inflation_index and latest_inflation_month else "",
        "inflation_reference": latest_inflation_month or None,
        "message": ("Rentabilidade nominal calculada pela variação da cotação entre o preço atual/de referência e a cotação histórica de cada período. Não inclui dividendos ou JCP. Rentabilidade real desconta a inflação mensal publicada disponível.")
                   if real_any else
                   "Rentabilidade nominal calculada pela variação da cotação entre o preço atual/de referência e a cotação histórica de cada período. Não inclui dividendos ou JCP. Rentabilidade real indisponível quando não há índice completo; nenhum valor foi estimado.",
    }
