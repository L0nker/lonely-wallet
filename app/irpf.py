"""IRPF helpers: conservative fiscal reconstruction from persisted wallet records.

This module intentionally avoids inventing issuer identifiers, tax codes, missing
brokerage withholding, or unrecorded corporate actions. Figures based only on
wallet records are explicitly marked as partial estimates until reconciled.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import defaultdict
from datetime import date

OFFICIAL_SOURCES = [
    {
        "titulo": "Receita Federal · Manual IRPF · Rendimentos do Capital",
        "url": "https://www.gov.br/receitafederal/pt-br/assuntos/meu-imposto-de-renda/preenchimento/manual-mir/rendimentos/rendimentos-do-capital",
        "nota": "Orientações de preenchimento, renda variável e isenção de vendas de ações.",
    },
    {
        "titulo": "Receita Federal · Bolsa de Valores · alíquotas e apuração",
        "url": "https://www.gov.br/receitafederal/pt-br/assuntos/meu-imposto-de-renda/pagamento/renda-variavel/bolsa-de-valores-1/bolsa-de-valores",
        "nota": "15% operações comuns e 20% day trade; ganho líquido e compensação.",
    },
    {
        "titulo": "Receita Federal · Retenções em renda variável",
        "url": "https://www.gov.br/receitafederal/pt-br/assuntos/meu-imposto-de-renda/pagamento/renda-variavel/bolsa-de-valores-1/retencoes",
        "nota": "IRRF de 0,005% em operações comuns e 1% em day trade, como antecipações.",
    },
    {
        "titulo": "Receita Federal · Fundos de Investimento no Brasil",
        "url": "https://www.gov.br/receitafederal/pt-br/assuntos/meu-imposto-de-renda/pagamento/renda-variavel/fundos-de-investimento-no-brasil",
        "nota": "Tratamento de rendimentos e ganhos de FII.",
    },
    {
        "titulo": "Lei nº 15.270/2025 · Portal do Planalto",
        "url": "https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2025/lei/l15270.htm",
        "nota": "Retenção de 10% sobre lucros/dividendos acima de R$ 50 mil mensais por mesma PJ e tributação mínima anual de altas rendas a partir do exercício 2027.",
    },
    {
        "titulo": "Receita Federal · Perguntas e Respostas sobre lucros e dividendos",
        "url": "https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/perguntas-e-respostas/dirf/perguntas-e-respostas-sobre-tributacao-de-altas-rendas_consideracoes-sobre-lucros-e-dividendos2025.pdf",
        "nota": "Esclarece limite mensal, alíquota, exceção para lucros apurados até 2025 e aprovação até 31/12/2025.",
    },
    {
        "titulo": "Receita Federal · Consulta pública da regulamentação de altas rendas (27/11/2026)",
        "url": "https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/novembro/receita-federal-abre-consulta-publica-sobre-regulamentacao-da-tributacao-minima-das-altas-rendas-e-da-tributacao-dos-lucros-e-dividendos-distribuidos",
        "nota": "Em 03/12/2026 a minuta ainda estava em consulta pública, com prazo de contribuições até 09/12/2026.",
    },
    {
        "titulo": "Lei nº 8.668/1993 · regras de FII e Fiagro (Planalto)",
        "url": "https://www.planalto.gov.br/ccivil_03/leis/l8668.htm",
        "nota": "Arts. 20-C e 20-D: incidência de 20% sobre rendimentos e ganhos na alienação/resgate de cotas de Fiagro; conferir exceções legais aplicáveis a cada informe.",
    },
    {
        "titulo": "Receita Federal · Manual de utilização do ReVar",
        "url": "https://www.gov.br/receitafederal/pt-br/assuntos/meu-imposto-de-renda/pagamento/renda-variavel/manual",
        "nota": "Apuração mensal por grupo/modalidade, prejuízos anteriores, custos, IRRF e imposto devido.",
    },
    {
        "titulo": "Receita Federal · Perguntas e Respostas IRPF 2026 (renda variável)",
        "url": "https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/perguntas-e-respostas/dirpf/p-r-irpf-2026-v1-00-2026-04-23.pdf#page=326",
        "nota": "Referência oficial disponível em 03/12/2026 para alíquotas, IRRF e condições da isenção mensal de ações; conferir o programa/instruções do exercício 2027 quando publicados.",
    },
    {
        "titulo": "Receita Federal · CNPJ Alfanumérico e cálculo do dígito verificador",
        "url": "https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/acoes-e-programas/programas-e-atividades/cnpj-alfanumerico/cnpj-alfa",
        "nota": "Desde julho de 2026 novas inscrições podem ser alfanuméricas; os 12 primeiros caracteres aceitam letras/números e os dois verificadores seguem numéricos.",
    },
    {
        "titulo": "CVM · Dados abertos de companhias e fundos",
        "url": "https://dados.cvm.gov.br/",
        "nota": "Bases cadastrais públicas para conferência de CNPJ de companhias abertas e fundos; a identificação da classe/fundo deve ser confirmada pelo ticker e cadastro correspondente.",
    },
    {
        "titulo": "Pluggy · API Identity (document/documentType)",
        "url": "https://docs.pluggy.ai/pt/reference/identity/identity-find-by-item",
        "nota": "O endpoint GET /identity?itemId pode retornar o documento principal e seu tipo (CPF/CNPJ), quando disponibilizados pelo conector/instituição. O CPF é dado do titular, não CNPJ do emissor.",
    },
    {
        "titulo": "Pluggy · API Accounts (taxNumber)",
        "url": "https://docs.pluggy.ai/pt/docs/products/accounts",
        "nota": "taxNumber pode ser CPF ou CNPJ e varia por conector; para contas PAYMENT_ACCOUNT representa o CNPJ da empresa. O app só o aceita como CPF após validação dos 11 dígitos verificadores.",
    },
    {
        "titulo": "Dados B3 · API pública de cadastro (terceiro independente)",
        "url": "https://dadosb3.com/api?lang=pt",
        "nota": "Endpoints /empresas/{ticker}, /fiis/{ticker} e /etfs/{ticker} agregam dados públicos CVM/B3 e retornam CNPJ cadastral. Serviço de terceiro, não é API oficial da B3; resposta precisa validar ticker e dígitos verificadores.",
    },
]


def _num(value, default=0.0):
    try:
        result = float(value if value not in (None, "") else default)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _normal(value):
    raw = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(ch for ch in raw if not unicodedata.combining(ch)).strip().lower()


def _cnpj_digits(value):
    # Preserve the 12 alphanumeric base positions introduced by RFB in 2026.
    return re.sub(r"[^0-9A-Z]", "", str(value or "").upper())


def _cpf_digits(value):
    return re.sub(r"\D", "", str(value or ""))


def valid_cpf(value):
    """Validate a Brazilian CPF, including both check digits."""
    cpf = _cpf_digits(value)
    if len(cpf) != 11 or len(set(cpf)) == 1:
        return False

    def check_digit(numbers, weights):
        total = sum(int(number) * weight for number, weight in zip(numbers, weights))
        remainder = total % 11
        return "0" if remainder < 2 else str(11 - remainder)

    first = check_digit(cpf[:9], range(10, 1, -1))
    second = check_digit(cpf[:9] + first, range(11, 1, -1))
    return cpf[-2:] == first + second


def cpf_mask(value):
    cpf = _cpf_digits(value)
    return "***.***.***-**" if valid_cpf(cpf) else ""


def cpf_from_pluggy_identity(payload):
    """Accept only the primary identity document explicitly typed as CPF."""
    if not isinstance(payload, dict) or str(payload.get("documentType") or "").strip().upper() != "CPF":
        return None
    cpf = _cpf_digits(payload.get("document"))
    if not valid_cpf(cpf):
        return None
    return {"cpf": cpf, "nome": str(payload.get("fullName") or "").strip()[:180]}


def cpf_from_pluggy_account(payload):
    """Use account taxNumber only when its value validates as an 11-digit CPF."""
    if not isinstance(payload, dict):
        return None
    cpf = _cpf_digits(payload.get("taxNumber"))
    if not valid_cpf(cpf):
        return None
    return {"cpf": cpf, "nome": str(payload.get("owner") or "").strip()[:180]}


def valid_cnpj(value):
    identifier = _cnpj_digits(value)
    if len(identifier) != 14 or not identifier[:12].isalnum() or not identifier[-2:].isdigit():
        return False
    if len(set(identifier)) == 1:
        return False

    def numeric_value(character):
        # Official alphanumeric CNPJ conversion: ASCII decimal minus 48
        # (A=17, B=18, ..., Z=42); legacy numeric CNPJs remain unchanged.
        return ord(character) - 48

    def check(base, weights):
        total = sum(numeric_value(char) * weight for char, weight in zip(base, weights))
        remainder = total % 11
        return "0" if remainder < 2 else str(11 - remainder)

    first = check(identifier[:12], [5,4,3,2,9,8,7,6,5,4,3,2])
    second = check(identifier[:12] + first, [6,5,4,3,2,9,8,7,6,5,4,3,2])
    return identifier[-2:] == first + second


def _json_dict(value):
    if isinstance(value, dict):
        return value
    try:
        obj = json.loads(value or "{}")
        return obj if isinstance(obj, dict) else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}


def _asset_group(tipo, meta=None):
    meta = meta or {}
    classification = _normal(meta.get("classificacao"))
    kind = _normal(tipo)
    if classification in ("fii", "fiis", "fiagro") or kind in ("fii", "fiis", "fiagro", "fundos imobiliarios"):
        return "fiis"
    return "comuns"


def _is_share_type(value):
    return _normal(value) in {"acao", "acoes", "acao a vista", "acoes a vista"}


def _load_meta(connection):
    try:
        rows = connection.execute("SELECT * FROM irpf_ativos_meta").fetchall()
    except Exception:
        rows = []
    return {str(row["ticker"] or "").upper(): dict(row) for row in rows}


def _load_events(connection, cutoff):
    try:
        rows = connection.execute(
            "SELECT * FROM irpf_eventos_corporativos WHERE date(data)<=date(?) ORDER BY data,id",
            (cutoff,),
        ).fetchall()
    except Exception:
        rows = []
    return [dict(row) for row in rows]


def _reconstruct_holdings(connection, cutoff, start_of_year=None, collect_sales=False, snapshot_cutoff=None):
    """Rebuild positions at cutoff from latest full snapshot + later executions.

    Purchase fees increase tax basis; sale fees reduce net proceeds. The average
    cost is tracked per ticker. Corporate actions saved by the user are applied
    after the opening snapshot. Unconfirmed corporate actions are returned as
    explicit pending checks, never guessed from market quotations.
    """
    # For year-to-date realized results, the opening snapshot must be no later
    # than 31/12 of the prior year. A more recent in-year snapshot would hide
    # sales already made before that import and understate monthly results.
    snapshot_limit = snapshot_cutoff or cutoff
    snapshot_rows = connection.execute(
        "SELECT DISTINCT data_base FROM saldos_importados WHERE date(data_base)<=date(?) ORDER BY data_base",
        (snapshot_limit,),
    ).fetchall()
    snapshot_dates = [str(row[0]) for row in snapshot_rows if row[0]]
    snapshot_date = max(snapshot_dates) if snapshot_dates else None
    holdings = {}
    if snapshot_date:
        rows = connection.execute(
            "SELECT * FROM saldos_importados WHERE data_base=? ORDER BY ticker", (snapshot_date,)
        ).fetchall()
        for row in rows:
            ticker = str(row["ticker"] or "").strip().upper()
            if not ticker:
                continue
            quantity = max(0.0, _num(row["quantidade"]))
            avg = max(0.0, _num(row["preco_medio"]))
            holdings[ticker] = {
                "ticker": ticker, "tipo": str(row["tipo"] or "outros"),
                "nome": str(row["nome"] or ticker), "quantidade": quantity,
                "custo_total": quantity * avg, "custo_de_origem": "snapshot",
            }
        lower_date = snapshot_date
        coverage = True
        coverage_note = f"Snapshot completo de {snapshot_date}."
    else:
        lower_date = "0001-01-01"
        coverage = False
        coverage_note = "Não existe saldo-base completo anterior à data de corte; posições históricas podem estar ausentes."

    operations = connection.execute(
        """SELECT id,ticker,tipo,lado,quantidade,preco,data,custos,status,data_execucao,detalhes
           FROM operacoes
           WHERE lower(coalesce(status,'executada'))='executada'
             AND date(data)>date(?) AND date(data)<=date(?)
           ORDER BY date(data),COALESCE(data_execucao,data),id""",
        (lower_date, cutoff),
    ).fetchall()
    events = _load_events(connection, cutoff)
    events_by_date = defaultdict(list)
    for event in events:
        event_date = str(event.get("data") or "")[:10]
        if event_date and event_date > (snapshot_date or "0001-01-01"):
            events_by_date[event_date].append(event)

    ops_by_date = defaultdict(list)
    for raw in operations:
        ops_by_date[str(raw["data"] or "")[:10]].append(dict(raw))

    sale_buckets = {}
    missing_lots = []
    all_dates = sorted(set(ops_by_date) | set(events_by_date))
    for op_date in all_dates:
        day_ops = ops_by_date.get(op_date, [])
        day_side_by_ticker = defaultdict(set)
        for op in day_ops:
            day_side_by_ticker[str(op.get("ticker") or "").upper()].add(str(op.get("lado") or "").lower())
        for op in day_ops:
            ticker = str(op.get("ticker") or "").strip().upper()
            if not ticker:
                continue
            kind = str(op.get("tipo") or "outros")
            quantity = max(0.0, _num(op.get("quantidade")))
            price = max(0.0, _num(op.get("preco")))
            costs = max(0.0, _num(op.get("custos")))
            if quantity <= 0 or price < 0:
                continue
            item = holdings.setdefault(ticker, {
                "ticker": ticker, "tipo": kind, "nome": ticker,
                "quantidade": 0.0, "custo_total": 0.0, "custo_de_origem": "operacoes",
            })
            if item.get("tipo") in (None, "", "outros") and kind:
                item["tipo"] = kind
            if str(op.get("lado") or "").lower() == "compra":
                item["quantidade"] += quantity
                item["custo_total"] += quantity * price + costs
            elif str(op.get("lado") or "").lower() == "venda":
                available = max(0.0, _num(item.get("quantidade")))
                sold = min(quantity, available)
                average = item["custo_total"] / available if available > 0 else 0.0
                basis = average * sold
                proceeds = max(0.0, quantity * price - costs)
                if sold + 1e-8 < quantity:
                    missing_lots.append(f"{ticker} em {op_date}: venda excede a quantidade/custo reconstruídos em {quantity-sold:.8f} unidade(s).")
                if collect_sales and start_of_year and str(start_of_year) <= op_date <= cutoff:
                    group = "fiis" if _asset_group(kind) == "fiis" else "comuns"
                    key = (group, op_date[:7])
                    bucket = sale_buckets.setdefault(key, {
                        "grupo": group, "mes": op_date[:7], "vendas": 0.0, "receita_liquida": 0.0, "custo": 0.0,
                        "resultado": 0.0, "operacoes": 0, "daytrade_candidato": 0.0,
                        "daytrade_detectado": False, "tipos_venda": set(), "faltas": [],
                    })
                    bucket["vendas"] += quantity * price
                    bucket["receita_liquida"] += proceeds
                    bucket["custo"] += basis
                    bucket["resultado"] += proceeds - basis
                    bucket["operacoes"] += 1
                    bucket["tipos_venda"].add(_normal(kind))
                    if day_side_by_ticker.get(ticker) == {"compra", "venda"}:
                        bucket["daytrade_candidato"] += proceeds - basis
                        bucket["daytrade_detectado"] = True
                        bucket["faltas"].append(f"{ticker} em {op_date}: compra e venda no mesmo dia; confirmar modalidade comum/day trade na nota/ReVar.")
                item["quantidade"] = max(0.0, available - sold)
                item["custo_total"] = max(0.0, _num(item.get("custo_total")) - basis)
        # Corporate actions are applied after that day's operations because the
        # saved event record has date but no exchange timestamp. User must verify.
        for event in events_by_date.get(op_date, []):
            ticker = str(event.get("ticker") or "").upper()
            item = holdings.setdefault(ticker, {
                "ticker": ticker, "tipo": "outros", "nome": ticker,
                "quantidade": 0.0, "custo_total": 0.0, "custo_de_origem": "evento",
            })
            event_type = str(event.get("tipo_evento") or "").lower()
            if event_type in ("desdobramento", "grupamento"):
                factor = _num(event.get("fator"), 1.0)
                if factor > 0:
                    item["quantidade"] *= factor
            elif event_type == "bonificacao":
                extra_qty = max(0.0, _num(event.get("quantidade_adicional")))
                extra_cost = max(0.0, _num(event.get("custo_adicional")))
                item["quantidade"] += extra_qty
                item["custo_total"] += extra_cost

    sales = []
    for _, bucket in sorted(sale_buckets.items()):
        bucket["vendas"] = round(bucket["vendas"], 2)
        bucket["receita_liquida"] = round(bucket.get("receita_liquida", bucket["vendas"]), 2)
        bucket["custo"] = round(bucket["custo"], 2)
        bucket["resultado"] = round(bucket["resultado"], 2)
        bucket["daytrade_candidato"] = round(bucket["daytrade_candidato"], 2)
        bucket["tipos_venda"] = sorted(bucket["tipos_venda"])
        bucket["faltas"] = sorted(set(bucket["faltas"]))
        sales.append(bucket)

    positions = []
    for item in holdings.values():
        quantity = max(0.0, _num(item.get("quantidade")))
        if quantity <= 1e-8:
            continue
        total_cost = max(0.0, _num(item.get("custo_total")))
        positions.append({
            "ticker": item["ticker"], "tipo": item.get("tipo") or "outros",
            "nome": item.get("nome") or item["ticker"], "quantidade": round(quantity, 8),
            "custo_total": round(total_cost, 2), "preco_medio": round(total_cost / quantity, 8),
            "custo_de_origem": item.get("custo_de_origem") or "operacoes",
        })
    positions.sort(key=lambda item: (item["tipo"], item["ticker"]))
    return {
        "posicoes": positions, "vendas": sales, "snapshot_date": snapshot_date,
        "cobertura": coverage, "cobertura_nota": coverage_note,
        "faltas_lotes": sorted(set(missing_lots)),
    }


def _month_rows(groups, year, current_month, adjustments, sale_map):
    output = {"comuns": [], "daytrade": [], "fiis": []}
    all_groups = [(key, rate) for key, rate in (("comuns", .15), ("daytrade", .20), ("fiis", .20))]
    for group, rate in all_groups:
        months = set(range(1, current_month + 1))
        for (sale_group, month) in sale_map:
            if sale_group == group:
                try:
                    months.add(int(str(month)[-2:]) if "-" in str(month) else int(month))
                except (TypeError, ValueError):
                    continue
        months.update(int(row["mes"]) for row in adjustments if row["grupo"] == group)
        for month_no in sorted(months):
            month_key = f"{year}-{month_no:02d}"
            sale = sale_map.get(("fiis" if group == "fiis" else "comuns", month_key), {}) if group != "daytrade" else {}
            adjustment = next((row for row in adjustments if int(row["mes"]) == month_no and row["grupo"] == group), {})
            automatic_result = _num(sale.get("resultado")) if sale else None
            result_confirmed = bool(adjustment.get("resultado_confirmado"))
            result_value = _num(adjustment.get("resultado_manual")) if result_confirmed else automatic_result
            loss_confirmed = bool(adjustment.get("prejuizo_confirmado"))
            irrf_confirmed = bool(adjustment.get("irrf_confirmado"))
            paid_confirmed = bool(adjustment.get("imposto_pago_confirmado"))
            previous_loss = _num(adjustment.get("prejuizo_anterior")) if loss_confirmed else None
            irrf = _num(adjustment.get("irrf")) if irrf_confirmed else None
            paid = _num(adjustment.get("imposto_pago")) if paid_confirmed else None
            missing = []
            if group == "daytrade" and not result_confirmed:
                missing.append("Resultado day trade não pode ser separado com segurança apenas pelos lançamentos; informe o resultado mensal da nota/ReVar e confirme, inclusive zero.")
            elif result_value is None:
                missing.append("Resultado mensal não confirmado pela nota de corretagem/ReVar.")
            if not loss_confirmed:
                missing.append("Prejuízo acumulado anterior não confirmado, inclusive quando zero.")
            if not irrf_confirmed:
                missing.append("IRRF efetivamente retido não informado; confira a nota de corretagem.")
            if not paid_confirmed:
                missing.append("DARF pago no mês não confirmado, inclusive quando não houve pagamento.")
            if group == "fiis" and sale.get("daytrade_detectado"):
                missing.extend(sale.get("faltas") or [])
            taxable_base = None
            tax_before_irrf = None
            tax_due = None
            loss_to_carry = None
            if result_value is not None and loss_confirmed and irrf_confirmed:
                net = _num(result_value) - _num(previous_loss)
                taxable_base = max(0.0, net)
                if group == "comuns":
                    # The monthly R$ 20k exemption is not inferred from this
                    # wallet alone. It requires user confirmation that total
                    # eligible cash share sales across all brokers stayed <=
                    # R$20k and excludes day trade/other assets.
                    kinds = sale.get("tipos_venda") or []
                    sales_value = _num(sale.get("vendas"))
                    eligible_exemption = bool(kinds) and all(_is_share_type(kind) for kind in kinds) and sales_value <= 20000 and not sale.get("daytrade_detectado")
                    exemption_confirmed = bool(adjustment.get("isencao_20000_confirmada"))
                    if eligible_exemption and exemption_confirmed:
                        tax_before_irrf = 0.0
                    else:
                        tax_before_irrf = taxable_base * rate
                        if eligible_exemption and not exemption_confirmed:
                            missing.append("Possível isenção de vendas de ações à vista até R$ 20.000: confirme que o total de todas as corretoras no mês ficou no limite legal antes de aplicar a isenção.")
                else:
                    exemption_confirmed = False
                    tax_before_irrf = taxable_base * rate
                tax_due = max(0.0, tax_before_irrf - _num(irrf))
                loss_to_carry = max(0.0, _num(previous_loss) - _num(result_value)) if _num(result_value) < _num(previous_loss) else 0.0
                # If a monthly result is an estimate, the amount is not a final tax figure.
                if not result_confirmed:
                    tax_due = None
                    tax_before_irrf = None
                    missing.append("Resultado automático é estimativa; confirme com nota/ReVar antes de usar o imposto calculado.")
            if group == "daytrade" and not result_confirmed:
                tax_due = None
            output[group].append({
                "mes": month_key, "grupo": group,
                "vendas": round(_num(sale.get("vendas")), 2),
                "receita_liquida": round(_num(sale.get("receita_liquida", sale.get("vendas"))), 2),
                "custo": round(_num(sale.get("custo")), 2),
                "resultado": round(_num(result_value), 2) if result_value is not None else None,
                "resultado_estimado": round(_num(automatic_result), 2) if automatic_result is not None else None,
                "resultado_confirmado": result_confirmed,
                "isencao_20000_confirmada": bool(adjustment.get("isencao_20000_confirmada")),
                "prejuizo_anterior": round(_num(previous_loss), 2) if previous_loss is not None else None,
                "prejuizo_compensar": round(loss_to_carry, 2) if loss_to_carry is not None else None,
                "irrf": round(_num(irrf), 2) if irrf is not None else None,
                "imposto_calculado": round(_num(tax_before_irrf), 2) if tax_before_irrf is not None else None,
                "imposto_devido": round(_num(tax_due), 2) if tax_due is not None else None,
                "imposto_pago": round(_num(paid), 2) if paid is not None else None,
                "operacoes": int(sale.get("operacoes") or 0),
                "daytrade_candidato": round(_num(sale.get("daytrade_candidato")), 2),
                "faltas": sorted(set(missing)),
            })
    return output


def build_irpf_declaration(connection, year, today):
    if not isinstance(today, date):
        today = date.fromisoformat(str(today)[:10])
    # This release embeds the rules verified for calendar year 2026 only.
    # Reusing them for prior/future years could silently apply the wrong tax law.
    if int(year) != 2026:
        raise ValueError("Esta versão foi validada somente para o ano-base 2026 (exercício 2027). Selecione um ano-base com regras oficiais já incorporadas em uma versão atualizada.")
    year_end = date(year, 12, 31)
    current_cutoff = min(today, year_end)
    prior_year_end = date(year - 1, 12, 31)
    year_start = date(year, 1, 1)
    partial = today < year_end

    meta_by_ticker = _load_meta(connection)
    prior = _reconstruct_holdings(connection, prior_year_end.isoformat())
    current = _reconstruct_holdings(connection, current_cutoff.isoformat())
    sales_reconstruction = _reconstruct_holdings(
        connection, current_cutoff.isoformat(), year_start.isoformat(), True,
        snapshot_cutoff=prior_year_end.isoformat(),
    )
    prior_by_ticker = {x["ticker"]: x for x in prior["posicoes"]}
    current_by_ticker = {x["ticker"]: x for x in current["posicoes"]}
    all_tickers = sorted(set(prior_by_ticker) | set(current_by_ticker))
    position_rows = []
    bens_missing = []
    for ticker in all_tickers:
        now = current_by_ticker.get(ticker, {})
        old = prior_by_ticker.get(ticker, {})
        tipo = now.get("tipo") or old.get("tipo") or "outros"
        meta = meta_by_ticker.get(ticker, {})
        cnpj = _cnpj_digits(meta.get("cnpj"))
        faltas = []
        if not cnpj:
            faltas.append("CNPJ do emissor não informado.")
        elif not valid_cnpj(cnpj):
            faltas.append("CNPJ informado não passou na validação dos dígitos verificadores.")
        if not meta.get("grupo"):
            faltas.append("Grupo de Bens e Direitos não confirmado para o exercício 2027.")
        if not meta.get("codigo"):
            faltas.append("Código de Bens e Direitos não confirmado para o exercício 2027.")
        if not meta.get("eventos_conferidos"):
            faltas.append("Confirme os informes/extratos sobre desdobramentos, grupamentos e bonificações.")
        if (now or old).get("custo_de_origem") == "snapshot":
            faltas.append("Confira se o preço médio do saldo-base já incorpora todas as taxas e custos históricos da corretora.")
        if not prior.get("cobertura"):
            faltas.append("Posição de 31/12 do ano anterior sem snapshot histórico completo.")
        if not current.get("cobertura"):
            faltas.append("Posição atual sem snapshot histórico completo.")
        group = str(meta.get("grupo") or "")
        code = str(meta.get("codigo") or "")
        name = str(meta.get("nome") or now.get("nome") or old.get("nome") or ticker)
        qty_now = _num(now.get("quantidade"))
        cost_now = _num(now.get("custo_total"))
        qty_old = _num(old.get("quantidade"))
        cost_old = _num(old.get("custo_total"))
        classification = meta.get("classificacao") or tipo
        discrimination = (
            f"{name} ({ticker}); CNPJ {cnpj or 'não informado'}; quantidade {qty_now:.8f}; "
            f"custo de aquisição total R$ {cost_now:.2f}; classificação {classification}."
        )
        position_rows.append({
            "ticker": ticker, "nome": name, "tipo": tipo, "classificacao": classification,
            "cnpj": cnpj, "quantidade_anterior": round(qty_old, 8),
            "custo_anterior": round(cost_old, 2), "quantidade_atual": round(qty_now, 8),
            "preco_medio": round(cost_now / qty_now, 8) if qty_now > 0 else 0.0,
            "custo_atual": round(cost_now, 2), "grupo": group, "codigo": code,
            "cnpj_origem": str(meta.get("cnpj_origem") or ""),
            "cnpj_consultado_em": str(meta.get("cnpj_consultado_em") or ""),
            "discriminacao": discrimination, "status": "Incompleta" if faltas else ("Parcial" if partial else "Pronta"),
            "faltas": faltas, "eventos_conferidos": bool(meta.get("eventos_conferidos")),
        })
        bens_missing.extend([f"{ticker}: {item}" for item in faltas])
    if not prior.get("cobertura"):
        bens_missing.append(prior.get("cobertura_nota"))
    if not current.get("cobertura"):
        bens_missing.append(current.get("cobertura_nota"))
    bens_missing.extend(prior.get("faltas_lotes") or [])
    bens_missing.extend(current.get("faltas_lotes") or [])

    incomes = []
    income_unknown = []
    paid_api = connection.execute(
        """SELECT ticker,tipo_ativo,tipo_evento,data_pagamento,valor_total,remarks
           FROM proventos_api WHERE lower(trim(coalesce(status,'')))='pago'
             AND date(data_pagamento)>=date(?) AND date(data_pagamento)<=date(?)
           ORDER BY data_pagamento,ticker,event_key""",
        (year_start.isoformat(), current_cutoff.isoformat()),
    ).fetchall()
    dividend_groups = defaultdict(float)
    for row in paid_api:
        ticker = str(row["ticker"] or "").upper()
        meta = meta_by_ticker.get(ticker, {})
        event_type = _normal(row["tipo_evento"])
        asset_type = str(row["tipo_ativo"] or "outros")
        amount = _num(row["valor_total"])
        pay_date = str(row["data_pagamento"] or "")[:10]
        cnpj = _cnpj_digits(meta.get("cnpj"))
        nature = str(row["tipo_evento"] or "Provento")
        group = None
        classification_note = ""
        if "jcp" in event_type or "juros sobre capital" in event_type:
            group = "exclusiva"
        elif "divid" in event_type and _is_share_type(asset_type):
            group = "isento"
            if cnpj and valid_cnpj(cnpj):
                dividend_groups[(cnpj, pay_date[:7])]+=amount
            else:
                classification_note = "CNPJ do emissor ausente ou inválido; não é possível agrupar dividendos por pessoa jurídica para verificar a regra mensal de R$ 50 mil."
        elif "rend" in event_type and _asset_group(asset_type) == "fiis":
            state = str(meta.get("fii_isencao") or "nao_verificada")
            if state == "isenta_confirmada":
                group = "isento"
            elif state == "tributavel_confirmada":
                group = "exclusiva"
            else:
                classification_note = "Confirme no informe do administrador se o rendimento de FII/Fiagro é isento ou tributável; a carteira não presume o enquadramento."
        else:
            classification_note = "Natureza tributária não pode ser inferida com segurança a partir do registro do provento. Confira o informe da fonte pagadora."
        income = {
            "grupo": group or "unknown", "natureza": nature, "fonte_pagadora": str(meta.get("nome") or ticker),
            "cnpj": cnpj, "valor": round(amount, 2), "irrf": None, "data": pay_date,
            "ticker": ticker, "origem": "proventos_api", "faltas": [],
        }
        if not cnpj or (cnpj and not valid_cnpj(cnpj)):
            income["faltas"].append("CNPJ da fonte pagadora não informado/validado.")
        if classification_note:
            income["faltas"].append(classification_note)
        incomes.append(income)
        if income["faltas"]:
            income_unknown.append(f"{ticker} ({pay_date}): " + " ".join(income["faltas"]))

    # Legacy receipts lack a reliable income nature. Include them only when no
    # exact paid API event duplicates the ticker/date/value; classify as unknown.
    legacy_rows = connection.execute(
        "SELECT ticker,valor_total,data FROM proventos WHERE date(data)>=date(?) AND date(data)<=date(?) ORDER BY data,ticker",
        (year_start.isoformat(), current_cutoff.isoformat()),
    ).fetchall()
    for row in legacy_rows:
        ticker = str(row["ticker"] or "").upper()
        amount = _num(row["valor_total"])
        pay_date = str(row["data"] or "")[:10]
        duplicate = any(x["ticker"] == ticker and x["data"] == pay_date and abs(x["valor"] - amount) <= .02 for x in incomes)
        if duplicate:
            continue
        income = {
            "grupo": "unknown", "natureza": "Provento sem categoria", "fonte_pagadora": ticker,
            "cnpj": "", "valor": round(amount, 2), "irrf": None, "data": pay_date,
            "ticker": ticker, "origem": "proventos_legado",
            "faltas": ["Registro legado sem natureza tributária e CNPJ da fonte; confira o informe."],
        }
        incomes.append(income)
        income_unknown.append(f"{ticker} ({pay_date}): registro legado sem classificação e CNPJ.")

    manual_income_rows = connection.execute(
        "SELECT * FROM irpf_lancamentos WHERE date(data)>=date(?) AND date(data)<=date(?) ORDER BY data,id",
        (year_start.isoformat(), current_cutoff.isoformat()),
    ).fetchall()
    for row in manual_income_rows:
        cnpj = _cnpj_digits(row["documento"])
        faltas = []
        if not cnpj:
            faltas.append("CNPJ da fonte pagadora não informado.")
        elif not valid_cnpj(cnpj):
            faltas.append("CNPJ informado não passou na validação do formato e dos dígitos verificadores.")
        manual_irrf = round(_num(row["irrf"]), 2) if "irrf" in row.keys() and row["irrf"] not in (None, "") else None
        if manual_irrf is None:
            faltas.append("IRRF não informado; confira se houve retenção no informe da fonte pagadora.")
        manual_value = round(_num(row["valor"]), 2)
        manual_date = str(row["data"])
        manual_nature = str(row["natureza"])
        incomes.append({
            "id": int(row["id"]), "grupo": str(row["grupo"]), "natureza": manual_nature,
            "fonte_pagadora": str(row["fonte_pagadora"]), "cnpj": cnpj, "valor": manual_value,
            "irrf": manual_irrf, "data": manual_date, "origem": "manual", "faltas": faltas,
        })
        # Manual dividend entries also participate in the monthly same-issuer
        # threshold. Avoid counting an exact same-day/value record twice when
        # the receipt was already synchronized from the wallet API.
        if str(row["grupo"]) == "isento" and "divid" in _normal(manual_nature) and cnpj and valid_cnpj(cnpj):
            duplicated_api_receipt = any(
                item.get("origem") == "proventos_api" and item.get("cnpj") == cnpj
                and item.get("data") == manual_date and "divid" in _normal(item.get("natureza"))
                and abs(_num(item.get("valor")) - manual_value) <= .02
                for item in incomes
            )
            if not duplicated_api_receipt:
                dividend_groups[(cnpj, manual_date[:7])] += manual_value
        if faltas:
            income_unknown.extend([f"{row['fonte_pagadora']}: {item}" for item in faltas])

    dividend_alerts = []
    for (cnpj, month), amount in sorted(dividend_groups.items()):
        if amount > 50000:
            # Do not present this as fully exempt in the annual declaration:
            # the 2026 withholding and high-income minimum tax rules require
            # additional issuer/year-end reconciliation and the 2027 return
            # guidance was still being regulated on the date of this build.
            for income in incomes:
                if income.get("cnpj") == cnpj and str(income.get("data") or "")[:7] == month and income.get("grupo") == "isento":
                    income["grupo"] = "unknown"
                    income["faltas"].append("Dividendos desta mesma PJ superaram R$ 50.000 no mês. Confira a retenção de 10%, a regra de lucros anteriores aprovados até 31/12/2025 e o enquadramento no programa oficial do exercício 2027.")
                    income_unknown.append(f"{income.get('ticker') or income.get('fonte_pagadora')} ({income.get('data')}): dividendos acima do limite mensal exigem conferência específica.")
            dividend_alerts.append({
                "cnpj": cnpj, "mes": month, "total": round(amount, 2),
                "aviso": "O total registrado nesta carteira ultrapassou R$ 50 mil no mês para esta fonte. A Lei prevê retenção de 10% sobre o total pago quando o limite é ultrapassado, mas o valor líquido sincronizado pode não corresponder ao bruto sujeito à retenção. Confira o informe de rendimentos e a exceção de lucros apurados até 2025 aprovados até 31/12/2025; esta carteira não estima o IRRF sem o valor bruto confirmado.",
            })

    adjustment_rows = [dict(row) for row in connection.execute(
        "SELECT * FROM irpf_rv_ajustes WHERE ano=? ORDER BY mes,grupo", (year,)
    ).fetchall()]
    month_sale_map = {}
    for item in sales_reconstruction.get("vendas") or []:
        month_sale_map[(item["grupo"], item["mes"])] = item
    current_month = current_cutoff.month
    operations = _month_rows(("comuns", "daytrade", "fiis"), year, current_month, adjustment_rows, month_sale_map)
    operations_missing = []
    for group, rows in operations.items():
        for row in rows:
            if row["faltas"]:
                operations_missing.extend([f"{group} {row['mes']}: {item}" for item in row["faltas"]])
    for sale in sales_reconstruction.get("vendas") or []:
        if sale.get("daytrade_detectado"):
            operations_missing.extend(sale.get("faltas") or [])

    common_missing = []
    fii_missing = []
    for group in ("comuns", "daytrade"):
        for row in operations.get(group, []):
            common_missing.extend(f"{group} {row['mes']}: {item}" for item in row["faltas"])
    for row in operations.get("fiis", []):
        fii_missing.extend(f"fiis {row['mes']}: {item}" for item in row["faltas"])
    for sale in sales_reconstruction.get("vendas") or []:
        if sale.get("daytrade_detectado"):
            if sale.get("grupo") == "fiis":
                fii_missing.extend(sale.get("faltas") or [])
            else:
                common_missing.extend(sale.get("faltas") or [])

    sections = {
        "bens": {
            "titulo": "1. Bens e Direitos", "faltas": sorted(set(x for x in bens_missing if x)),
        },
        "isentos": {
            "titulo": "2. Rendimentos Isentos e Não Tributáveis",
            "faltas": sorted(set(income_unknown + ["Confira se os informes de rendimentos de todas as fontes pagadoras foram incluídos."])),
        },
        "exclusiva": {
            "titulo": "3. Rendimentos Sujeitos à Tributação Exclusiva/Definitiva",
            "faltas": sorted(set(income_unknown + ["Confira se os informes de rendimentos de todas as fontes pagadoras foram incluídos."])),
        },
        "comuns": {
            "titulo": "4. Operações Comuns / Day Trade",
            "faltas": sorted(set(common_missing + ["IRRF, prejuízos anteriores e DARFs devem ser conferidos com notas de corretagem/ReVar."])),
        },
        "fiis": {
            "titulo": "5. Operações em FII ou Fiagro",
            "faltas": sorted(set(fii_missing + ["IRRF, prejuízos anteriores e DARFs devem ser conferidos com notas de corretagem/ReVar."])),
        },
    }
    for key, section in sections.items():
        section["status"] = "Incompleta" if section["faltas"] else ("Parcial" if partial else "Pronta")
    return {
        "ano_base": year, "exercicio": year + 1, "data_corte": current_cutoff.isoformat(),
        "parcial": partial, "posicoes": position_rows, "rendimentos": incomes,
        "proventos_sincronizados": [x for x in incomes if x.get("origem") == "proventos_api"],
        "proventos_sem_classificacao": [x for x in incomes if x.get("grupo") == "unknown"],
        "operacoes": operations, "secoes": sections, "fontes": OFFICIAL_SOURCES,
        "dividendos_lei_15270": dividend_alerts, "metadados": list(meta_by_ticker.values()),
        "eventos_corporativos": _load_events(connection, current_cutoff.isoformat()),
        "ajustes_mensais": adjustment_rows,
        "avisos": [
            "Os códigos/grupos específicos do Programa IRPF 2027 ainda não foram publicados em 03/12/2026; a ferramenta não preenche esses códigos automaticamente.",
            "A Lei nº 15.270/2025 prevê tributação mínima anual para rendimentos acima de R$ 600.000, com alíquota progressiva até 10% a partir de R$ 1.200.000; este módulo não calcula esse imposto porque não reúne todos os rendimentos, créditos e redutores pessoais, e a minuta de regulamentação do exercício 2027 ainda estava em consulta pública até 09/12/2026.",
            "O alerta de dividendos acima de R$ 50 mil verifica apenas os proventos registrados nesta carteira; some informes de todas as contas/corretoras e confirme a mesma pessoa jurídica pagadora.",
            "Valores de renda variável são estimativas baseadas em lançamentos, não substituem notas de corretagem, ReVar, informes de rendimentos ou DARFs.",
        ],
    }
