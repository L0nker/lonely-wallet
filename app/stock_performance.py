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
    """Total return from dividend/corporate-action adjusted historical prices.

    The current quote is compared with adjusted historical closes when the
    provider explicitly supplies them. This captures cash distributions and
    splits/bonifications reflected in the adjusted series. If no adjusted
    series exists, raw close is used as a clearly identified price-only
    fallback. Inflation is applied over completed IPCA mensal (BRL) or CPI-U
    mensal (USD) observations. Missing observations are not interpolated.
    """
    normalized_rows = []
    for row in history or []:
        if not isinstance(row, dict) or not row.get("date"):
            continue
        raw_close = finite_number(row.get("raw_close"))
        if raw_close is None or raw_close <= 0:
            raw_close = finite_number(row.get("close"))
        adjusted_close = finite_number(row.get("adjusted_close"))
        has_adjusted = bool(row.get("adjusted_close_available"))
        # Compatibility with older normalized payloads which exposed an
        # adjusted_close field but did not yet include the availability flag.
        if "adjusted_close_available" not in row and adjusted_close is not None and adjusted_close > 0:
            has_adjusted = True
        if raw_close is None or raw_close <= 0:
            continue
        try:
            day = date.fromisoformat(str(row["date"])[:10])
            normalized_rows.append((day, raw_close, adjusted_close, has_adjusted))
        except (ValueError, TypeError):
            continue
    normalized_rows.sort(key=lambda item: item[0])
    # Never mix raw and adjusted prices in one return series: use the adjusted
    # series only when it is complete for all usable observations.
    adjusted_complete = bool(normalized_rows) and all(
        flag and adjusted is not None and adjusted > 0
        for _, _, adjusted, flag in normalized_rows
    )
    parsed = [(day, adjusted if adjusted_complete else raw)
              for day, raw, adjusted, _ in normalized_rows]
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
    live_price = finite_number(current_price)
    if requested_end and requested_end > date.today():
        # Uma cotação não pode ter data de referência futura. Descartar também
        # o preço pareado evita apresentar um valor atual como se fosse futuro.
        requested_end = None
        live_price = None
    history_end_day, history_end_price = parsed[-1]
    reference_end = requested_end or history_end_day
    end_price = live_price if live_price is not None and live_price > 0 else history_end_price
    # Never label a quote with a future or unverified date.
    if reference_end > date.today() and not requested_end:
        reference_end = history_end_day

    currency = str(currency or "BRL").upper()
    uses_inflation_index = currency in ("BRL", "R$") or bool(inflation_source)
    inflation_rates = ipca_rates if isinstance(ipca_rates, dict) else {}
    valid_months = sorted(
        key for key, value in inflation_rates.items()
        if isinstance(key, str) and len(key) == 6 and key.isdigit()
        and 1 <= int(key[4:6]) <= 12
        and finite_number(value) is not None
    )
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
    if adjusted_complete:
        message = ("Rentabilidade total calculada com preços históricos ajustados por proventos e eventos societários quando disponibilizados pela fonte. A rentabilidade real desconta a inflação acumulada no intervalo, usando competências mensais publicadas." if real_any else
                   "A rentabilidade nominal utiliza a série histórica ajustada por proventos e eventos societários. A rentabilidade real não foi calculada porque o índice de inflação correspondente não possui cobertura suficiente.")
    else:
        message = ("A fonte não disponibilizou série histórica ajustada completa. O resultado nominal representa somente a variação do preço e não inclui integralmente proventos/eventos societários. A rentabilidade real desconta a inflação mensal publicada disponível." if real_any else
                   "A fonte não disponibilizou série histórica ajustada completa. O resultado nominal representa somente a variação do preço e não inclui integralmente proventos/eventos societários. A rentabilidade real também está indisponível por falta de índice completo.")
    return {
        "periods": periods,
        "reference_date": reference_end.isoformat(),
        "reference_price": round(end_price, 8) if end_price is not None else None,
        "currency": currency,
        "real_available": real_any,
        "inflation_source": (inflation_source or "IBGE/SIDRA · IPCA mensal (tabela 1737, variável 63)") if uses_inflation_index and latest_inflation_month else "",
        "inflation_reference": latest_inflation_month or None,
        "return_basis": "total_return_adjusted" if adjusted_complete else "price_only_fallback",
        "message": message,
    }
