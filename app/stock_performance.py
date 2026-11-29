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


def calculate_asset_performance(history, ipca_rates, currency="BRL", end_date=None, inflation_source=None):
    """Nominal and inflation-adjusted returns using adjusted closing prices.

    Missing observations are not interpolated. If the available history does not
    reach the requested start date, that period is returned as unavailable.
    BRL assets use IPCA; USD assets may pass the official monthly CPI-U series.
    """
    rows = sorted(
        [row for row in history if isinstance(row, dict) and row.get("date")
         and finite_number(row.get("close")) is not None and finite_number(row.get("close")) > 0],
        key=lambda row: row["date"],
    )
    if not rows:
        return {"periods": [], "reference_date": None, "real_available": False,
                "message": "Histórico de preços insuficiente para calcular rentabilidade."}

    parsed = []
    for row in rows:
        try:
            day = date.fromisoformat(str(row["date"])[:10])
            parsed.append((day, finite_number(row.get("close"))))
        except (ValueError, TypeError):
            continue
    if not parsed:
        return {"periods": [], "reference_date": None, "real_available": False,
                "message": "As datas do histórico não puderam ser interpretadas."}

    currency = str(currency or "BRL").upper()
    uses_inflation_index = currency in ("BRL", "R$") or bool(inflation_source)
    ipca_rates = ipca_rates if isinstance(ipca_rates, dict) else {}
    latest_ipca_month = max(ipca_rates) if uses_inflation_index and ipca_rates else ""
    if end_date is None and latest_ipca_month:
        year, month = int(latest_ipca_month[:4]), int(latest_ipca_month[4:6])
        reference_end = date(year, month, calendar.monthrange(year, month)[1])
        available = [item for item in parsed if item[0] <= reference_end]
        if not available:
            uses_inflation_index = False
            latest_ipca_month = ""
            available = parsed
    else:
        reference_end = date.fromisoformat(str(end_date)[:10]) if end_date else parsed[-1][0]
        available = [item for item in parsed if item[0] <= reference_end]
    if not available:
        available = parsed
    end_day, end_price = available[-1]

    periods = []
    for months, label in ((1, "1 mês"), (3, "3 meses"), (12, "1 ano"),
                         (24, "2 anos"), (60, "5 anos"), (120, "10 anos")):
        target = _subtract_months(end_day, months)
        candidates = [item for item in parsed if item[0] <= target]
        start_item = candidates[-1] if candidates else None
        nominal = real = None
        reason = ""
        start_day = None
        if start_item and end_price:
            start_day, start_price = start_item
            # A nearby prior trading day is accepted; older gaps are not silently
            # promoted to a full-period return.
            if (target - start_day).days <= 10 and start_price and start_price > 0:
                nominal = ((end_price / start_price) - 1) * 100
                if uses_inflation_index and latest_ipca_month:
                    keys = list(_month_range(_month_key(start_day), _month_key(end_day)))
                    missing = [key for key in keys if key not in ipca_rates]
                    if not missing:
                        inflation_factor = 1.0
                        for key in keys:
                            monthly_rate = finite_number(ipca_rates[key])
                            if monthly_rate is None:
                                missing.append(key)
                                break
                            inflation_factor *= 1.0 + monthly_rate / 100.0
                        if not missing and inflation_factor > 0:
                            real = ((1.0 + nominal / 100.0) / inflation_factor - 1.0) * 100.0
                        else:
                            reason = "Série do índice de inflação incompleta no período."
                    else:
                        reason = "Série do índice de inflação incompleta no período."
                elif not uses_inflation_index:
                    reason = "Índice de inflação da moeda do ativo não configurado."
                elif currency in ("BRL", "R$"):
                    reason = "IPCA indisponível no IBGE/SIDRA."
                elif currency in ("USD", "US$"):
                    reason = "CPI-U indisponível no U.S. Bureau of Labor Statistics."
                else:
                    reason = "Índice de inflação correspondente indisponível."
            else:
                start_day = None
        if nominal is None and not reason:
            reason = "Histórico insuficiente para este período."
        periods.append({
            "key": f"{months}m", "label": label,
            "nominal": round(nominal, 4) if nominal is not None else None,
            "real": round(real, 4) if real is not None else None,
            "start_date": start_day.isoformat() if start_day else None,
            "end_date": end_day.isoformat(),
            "reason": reason,
        })
    real_any = any(item["real"] is not None for item in periods)
    return {
        "periods": periods,
        "reference_date": end_day.isoformat(),
        "currency": currency,
        "real_available": real_any,
        "inflation_source": (inflation_source or "IBGE/SIDRA · IPCA mensal (tabela 1737, variável 63)") if uses_inflation_index and latest_ipca_month else "",
        "inflation_reference": latest_ipca_month or None,
        "message": (("Rentabilidade real calculada com o índice de inflação correspondente até a última competência publicada.") if real_any else
                    "Rentabilidade real indisponível para a moeda ou período selecionado; nenhum índice foi estimado."),
    }
