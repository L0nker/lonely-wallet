"""Parser leve das páginas de mercado do Investidor10 (sem dependências externas)."""
from html.parser import HTMLParser
from datetime import datetime
from urllib.parse import urljoin, urlparse
import re
import unicodedata

BASE = 'https://investidor10.com.br/'


def _safe_investidor10_url(value):
    """Resolve only HTTPS links hosted by Investidor10 before rendering them."""
    raw = str(value or '').strip()
    if not raw:
        return ''
    try:
        resolved = urljoin(BASE, raw)
        parsed = urlparse(resolved)
        if parsed.scheme.lower() != 'https' or parsed.netloc.lower() not in (
            'investidor10.com.br', 'www.investidor10.com.br'
        ):
            return ''
        return resolved
    except (TypeError, ValueError):
        return ''

# Todos os ícones de commodities são servidos do próprio pacote, sem depender
# de URLs relativas ou assets temporários do HTML público do Investidor10.
COMMODITY_ICON_BY_SLUG = {
    'aluminio': '683f44243849a.svg',
    'ouro': '684065ed5646b.svg',
    'minerio-de-ferro': '68406602e8a83.svg',
    'milho': '6840666c853fd.svg',
    'cafe': '684066bc40cc5.svg',
    'cobre': '684066e88608b.svg',
    'petroleo-wti': '684067409dd6e.svg',
    'petroleo-brent': '6840675c6428d.svg',
    'prata': '684067907e619.svg',
    'soja': '684067b02c22c.svg',
    'acucar': '68ae0dc76b758.svg',
    'trigo': '68ae0ed02f60a.svg',
    'boi-gordo': '68ae47361d004.svg',
    'aco': '68ae4890c0298.svg',
    'algodao': '68ae499c45f95.svg',
}
DEFAULT_COMMODITY_ICON = 'commodity-default.svg'

def commodity_icon_path(slug):
    normalized = re.sub(r'[^a-z0-9-]+', '-', str(slug or '').lower()).strip('-')
    return '/static/market/commodities/' + COMMODITY_ICON_BY_SLUG.get(normalized, DEFAULT_COMMODITY_ICON)


class _OverviewParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.card = None
        self.capture = None
        self.capture_text = []
        self.paragraph = None
        self.paragraph_text = []
        self.variation_values = []
        self.points_values = []

    @staticmethod
    def _classes(attrs):
        return set(dict(attrs).get('class', '').split())

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set(attrs.get('class', '').split())
        if tag == 'a' and 'index-card' in classes:
            self._finish_card()
            href = _safe_investidor10_url(attrs.get('href'))
            self.card = {'href': href, 'nome': '', 'ticker': '', 'icone': '',
                         'variacoes': [], 'pontos': [], 'paragrafos': []}
            self.variation_values = []
            self.points_values = []
        if not self.card:
            return
        if tag == 'img' and not self.card.get('icone'):
            src = attrs.get('src') or ''
            if 'indices.svg' not in src and src:
                self.card['icone'] = _safe_investidor10_url(src)
            self.card['alt'] = attrs.get('alt') or ''
        if tag == 'h2' and 'name' in classes:
            self.capture = 'nome'; self.capture_text = []
        elif tag == 'p' and 'ticker' in classes:
            self.capture = 'ticker'; self.capture_text = []
        elif tag == 'p':
            self.paragraph = True; self.paragraph_text = []
        elif tag == 'strong' and 'variation' in classes:
            self.capture = 'variation'; self.capture_text = []
        elif tag == 'strong' and 'points' in classes:
            self.capture = 'points'; self.capture_text = []

    def handle_data(self, data):
        if not self.card:
            return
        if self.capture:
            self.capture_text.append(data)
        if self.paragraph:
            self.paragraph_text.append(data)

    def handle_endtag(self, tag):
        if not self.card:
            return
        if tag == 'strong' and self.capture in ('variation', 'points'):
            value = ' '.join(''.join(self.capture_text).split())
            if value:
                if self.capture == 'variation': self.card['variacoes'].append(value)
                else: self.card['pontos'].append(value)
            self.capture = None; self.capture_text = []
        elif tag == 'h2' and self.capture == 'nome':
            self.card['nome'] = ' '.join(''.join(self.capture_text).split())
            self.capture = None; self.capture_text = []
        elif tag == 'p' and self.capture == 'ticker':
            self.card['ticker'] = ' '.join(''.join(self.capture_text).split())
            self.capture = None; self.capture_text = []
        if tag == 'p' and self.paragraph:
            text = ' '.join(''.join(self.paragraph_text).split())
            if text: self.card['paragrafos'].append(text)
            self.paragraph = None; self.paragraph_text = []
        elif tag == 'a' and self.card:
            self._finish_card()

    def close(self):
        super().close()
        self._finish_card()

    def _finish_card(self):
        if not self.card:
            return
        href = self.card.get('href') or ''
        path = urlparse(href).path.strip('/')
        slug = path.split('/')[-1] if path else ''
        self.card['id'] = re.sub(r'[^a-z0-9-]+', '-', slug.lower()).strip('-')
        self.card['nome'] = self.card.get('nome') or self.card['id'].replace('-', ' ').title()
        self.items.append(self.card)
        self.card = None
        self.capture = None
        self.paragraph = None


def parse_overview_cards(html, kind):
    parser = _OverviewParser()
    parser.feed(html or '')
    parser.close()
    result = []
    for card in parser.items:
        if not card.get('id') or not card.get('nome'):
            continue
        paragraphs = card.get('paragrafos') or []
        variations = card.get('variacoes') or []
        points = card.get('pontos') or []
        if kind == 'commodities':
            variation = variations[0] if variations else ''
            quote = next((p.split(':', 1)[1].strip() for p in paragraphs if p.lower().startswith('cotação:')), '')
            card['metrica'] = {'variacao_12m': variation, 'cotacao_texto': quote}
            card['icone'] = commodity_icon_path(card.get('id'))
            card['moeda'] = 'BRL'
        else:
            card['metrica'] = {
                'indicadores_texto': paragraphs,
                'variacoes': variations,
                'pontos_texto': points[0] if points else '',
            }
            card['moeda'] = 'PCT' if card.get('ticker', '').upper() in ('CDI', 'IPCA', 'SELIC') else 'BRL'
        card.pop('paragrafos', None)
        card.pop('variacoes', None)
        card.pop('pontos', None)
        result.append(card)
    return result


class _CurrencyParser(HTMLParser):
    """Read Investidor10 currency cards without importing their page assets."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.card = None
        self.capture = None
        self.capture_text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set((attrs.get('class') or '').split())
        if tag == 'div' and 'template-components-coin-card' in classes:
            self._finish_card()
            self.card = {'href': '', 'nome': '', 'ticker': '', 'simbolo': '',
                         'variacao_12m': '', 'cotacao_texto': '', 'trend': ''}
        if not self.card:
            return
        if tag == 'a' and attrs.get('href'):
            self.card['href'] = _safe_investidor10_url(attrs.get('href'))
        elif tag == 'div' and 'template-components-coin-symbol' in classes:
            self.capture = 'simbolo'; self.capture_text = []
        elif tag == 'h2' and 'name' in classes:
            self.capture = 'nome'; self.capture_text = []
        elif tag == 'p' and 'ticker' in classes:
            self.capture = 'ticker'; self.capture_text = []
        elif tag == 'span' and 'variation' in classes:
            self.capture = 'variacao_12m'; self.capture_text = []
        elif tag == 'strong' and 'points' in classes:
            self.capture = 'cotacao_texto'; self.capture_text = []
        elif tag == 'img' and 'img-direction' in classes:
            source = str(attrs.get('src') or '').lower()
            self.card['trend'] = 'up' if 'seta-up' in source else ('down' if 'seta-down' in source else '')

    def handle_data(self, data):
        if self.card is not None and self.capture:
            self.capture_text.append(data)

    def handle_endtag(self, tag):
        if self.card is None:
            return
        if self.capture:
            expected = {'simbolo': 'div', 'nome': 'h2', 'ticker': 'p',
                        'variacao_12m': 'span', 'cotacao_texto': 'strong'}.get(self.capture)
            if tag == expected:
                value = ' '.join(''.join(self.capture_text).split())
                self.card[self.capture] = value
                self.capture = None
                self.capture_text = []
        if tag == 'a':
            self._finish_card()

    def close(self):
        super().close()
        self._finish_card()

    def _finish_card(self):
        if not self.card:
            return
        href = self.card.get('href') or ''
        path = urlparse(href).path.strip('/')
        slug = path.split('/')[-1] if path else ''
        ticker = str(self.card.get('ticker') or '').upper()
        variation = str(self.card.get('variacao_12m') or '').strip()
        if variation and not variation.startswith(('+', '-')):
            variation = ('+' if self.card.get('trend') == 'up' else '-') + variation if self.card.get('trend') else variation
        is_brl = ticker == 'BRL'
        self.items.append({
            'id': re.sub(r'[^a-z0-9-]+', '-', slug.lower()).strip('-'),
            'nome': self.card.get('nome') or ticker,
            'ticker': ticker,
            'simbolo': self.card.get('simbolo') or ticker,
            'href': href,
            'metrica': {'variacao_12m': variation,
                        'cotacao_texto': self.card.get('cotacao_texto') or ''},
            'moeda': 'USD' if is_brl else 'BRL',
            'par': 'BRL/USD' if is_brl else f'{ticker}/BRL',
        })
        self.card = None
        self.capture = None
        self.capture_text = []


def parse_currency_cards(html):
    """Parse the currency cards from /moedas/ into the shared market-card schema."""
    parser = _CurrencyParser()
    parser.feed(html or '')
    parser.close()
    return [item for item in parser.items if item.get('id') and item.get('ticker')]


class _VisibleTextParser(HTMLParser):
    """Extract visible page text for small, deterministic metric parsers."""
    SKIP_TAGS = {'script', 'style', 'noscript', 'svg', 'template'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP_TAGS:
            self.skip_depth += 1
        elif not self.skip_depth:
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in self.SKIP_TAGS and self.skip_depth:
            self.skip_depth -= 1
        elif not self.skip_depth:
            self.parts.append(' ')

    def handle_data(self, data):
        if not self.skip_depth and data:
            self.parts.append(data)


def _metric_number(raw, suffix=''):
    """Convert Investidor10 pt-BR numeric text into a float, including K/M/B."""
    value = str(raw or '').strip().replace('\xa0', '').replace('\u202f', '')
    value = re.sub(r'\s+', '', value)
    value = re.sub(r'^(?:R\$|US\$|\$)', '', value, flags=re.IGNORECASE)
    suffix_text = str(suffix or '').strip().casefold()
    multiplier = 1.0
    if suffix_text in ('k', 'mil', 'milhao', 'milhoes'):
        multiplier = 1_000.0 if suffix_text in ('k', 'mil') else 1_000_000.0
    elif suffix_text in ('m', 'mm', 'mi', 'milhão', 'milhões'):
        multiplier = 1_000_000.0
    elif suffix_text in ('b', 'bi', 'bilhao', 'bilhoes', 'bilhão', 'bilhões'):
        multiplier = 1_000_000_000.0
    elif suffix_text in ('t', 'tri', 'trilhao', 'trilhoes', 'trilhão', 'trilhões'):
        multiplier = 1_000_000_000_000.0
    if not value:
        return None
    # Investidor10 formats values as 1.234,56. A lone dot with three trailing
    # digits is thousands notation; otherwise it is treated as decimal.
    if ',' in value:
        value = value.replace('.', '').replace(',', '.')
    elif re.search(r'\.\d{3}$', value):
        value = value.replace('.', '')
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not (number == number and abs(number) != float('inf')):
        return None
    return number * multiplier


def _visible_metric(text, label_pattern, allow_suffix=False, require_percent=False):
    number = r'([+-]?\s*(?:\d{1,3}(?:\.\d{3})+|\d+)(?:[,.]\d+)?)'
    suffix = r'\s*(B|BI|M|MM|MI|K|MIL|MILH(?:Ã|A)O(?:ES)?|BILH(?:Ã|A)O(?:ES)?|TRILH(?:Ã|A)O(?:ES)?)?' if allow_suffix else ''
    unit = r'\s*%' if require_percent else r'(?:\s*%)?'
    match = re.search(r'(?:' + label_pattern + r')\s*:?\s*(?:R\$|US\$|\$)?\s*' + number + suffix + unit, text, flags=re.IGNORECASE)
    if not match:
        return None
    return _metric_number(match.group(1), match.group(2) if allow_suffix and match.lastindex and match.lastindex >= 2 else '')



def parse_favorite_asset_quote(html, kind, ticker):
    """Extract the visible headline quote from an Investidor10 asset page.

    Investidor10 does not publish a verifiable last-trade timestamp in this
    page section, so the result intentionally contains no quote timestamp.
    Callers must keep it marked as unverified/stale.
    """
    symbol = str(ticker or "").strip().upper()
    if not symbol or not re.fullmatch(r"[A-Z0-9.-]{1,20}", symbol):
        return {}
    parser = _VisibleTextParser()
    try:
        parser.feed(html or "")
        parser.close()
    except (ValueError, TypeError):
        return {}
    text = " ".join("".join(parser.parts).replace("\xa0", " ").split())
    if not text or not re.search(r"(?<![A-Z0-9])" + re.escape(symbol) + r"(?![A-Z0-9])", text.upper()):
        return {}

    normalized = unicodedata.normalize("NFKD", text)
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    normalized = re.sub(r"\s+", " ", normalized).casefold()
    quote_pattern = re.compile(
        r"cotacao\s+(?:(?P<currency>us\$|r\$|\$)\s*)?"
        r"(?P<price>\d[\d.]*,\d+|\d+(?:\.\d+)?)"
        r"(?:\s+(?P<change>[+-]?\d[\d.,]*)\s*%)?",
        re.IGNORECASE,
    )
    match = quote_pattern.search(normalized)
    if not match:
        return {}
    price = _metric_number(match.group("price"))
    if price is None or price <= 0:
        return {}
    currency_token = (match.group("currency") or "").lower()
    if currency_token == "us$" or (currency_token == "$" and str(kind or "").lower() in ("stocks", "reit")):
        currency = "USD"
    else:
        currency = "BRL"
    result = {"price": price, "currency": currency, "source": "Investidor10"}
    change = _metric_number(match.group("change")) if match.group("change") else None
    if change is not None:
        result["change_percent"] = change
    return result



def parse_favorite_asset_metrics(html, kind):
    """Parse public Investidor10 detail-page metrics for a favorite asset.

    Values are returned only when present in the page. No missing metric is
    inferred from price, sector averages or another asset.
    """
    parser = _VisibleTextParser()
    try:
        parser.feed(html or '')
        parser.close()
    except (ValueError, TypeError):
        return {}
    text = ' '.join(''.join(parser.parts).replace('\xa0', ' ').split())
    if not text:
        return {}
    # Strip accents only for matching labels; numeric spans remain unchanged.
    import unicodedata
    normalized = unicodedata.normalize('NFKD', text)
    normalized = ''.join(ch for ch in normalized if not unicodedata.combining(ch))
    normalized = re.sub(r'\s+', ' ', normalized).casefold()
    kind = str(kind or '').strip().lower()
    result = {}

    variation_12m = _visible_metric(normalized, r'variacao\s*\(?\s*12\s*m\s*\)?', require_percent=True)
    if variation_12m is not None:
        result['variacao_12m'] = variation_12m

    if kind in ('acao', 'bdr', 'stocks', 'reit'):
        pl = _visible_metric(normalized, r'p\s*/\s*l')
        pvp = _visible_metric(normalized, r'p\s*/\s*v\s*p')
        dy = _visible_metric(normalized, r'(?:dy(?:\s*\(?\s*12\s*m\s*\)?)?|dividend\s+yield)', require_percent=True)
        if pl is not None: result['pl'] = pl
        if pvp is not None: result['pvp'] = pvp
        if dy is not None: result['dy'] = dy
    elif kind == 'fii':
        pvp = _visible_metric(normalized, r'p\s*/\s*v\s*p')
        dy = _visible_metric(normalized, r'(?:dy(?:\s*\(?\s*12\s*m\s*\)?)?|dividend\s+yield)', require_percent=True)
        liquidity = _visible_metric(normalized, r'liquidez\s+diaria', allow_suffix=True)
        if pvp is not None: result['pvp'] = pvp
        if dy is not None: result['dy'] = dy
        if liquidity is not None: result['liquidez_diaria'] = liquidity
    elif kind in ('etf', 'internacional'):
        variation_60m = _visible_metric(normalized, r'variacao\s*\(?\s*60\s*m\s*\)?', require_percent=True)
        capitalization = _visible_metric(normalized, r'capitalizacao', allow_suffix=True)
        dy = _visible_metric(normalized, r'(?:dy(?:\s*\(?\s*12\s*m\s*\)?)?|dividend\s+yield)', require_percent=True)
        if variation_60m is not None: result['variacao_60m'] = variation_60m
        if capitalization is not None: result['capitalizacao'] = capitalization
        if dy is not None: result['dy'] = dy

    # Inputs used by the built-in valuation calculators can also be obtained
    # from the asset page when I10 publishes them.
    lpa = _visible_metric(normalized, r'\blpa\b')
    vpa = _visible_metric(normalized, r'\bvpa\b')
    if lpa is not None: result['lpa'] = lpa
    if vpa is not None: result['vpa'] = vpa
    if result:
        result['indicadores_fonte'] = 'Investidor10'
    return result



def parse_favorite_asset_calculator_data(html, kind):
    """Extract calculator inputs and historical cash distributions from an Investidor10 page.

    The page's visible dividend-history table is parsed conservatively. Values are
    returned only when a payment row contains both dates and a per-share amount.
    """
    metrics = parse_favorite_asset_metrics(html, kind)
    parser = _VisibleTextParser()
    try:
        parser.feed(html or '')
        parser.close()
    except (ValueError, TypeError):
        return {'metrics': metrics, 'dividends': []}
    text = ' '.join(''.join(parser.parts).replace('\xa0', ' ').split())
    import unicodedata
    normalized = unicodedata.normalize('NFKD', text)
    normalized = ''.join(ch for ch in normalized if not unicodedata.combining(ch))
    normalized = re.sub(r'\s+', ' ', normalized).casefold()
    heading = re.search(
        r'historico\s+de\s+(?:dividendos?|proventos?|rendimentos?)'
        r'|\b(?=[a-z0-9.-]{4,12}\s+dividendos?\b)(?=[a-z0-9.-]*\d)'
        r'[a-z0-9.-]{4,12}\s+dividendos?\b',
        normalized,
        flags=re.IGNORECASE,
    )
    if not heading:
        return {'metrics': metrics, 'dividends': []}
    section = normalized[heading.end():]
    end_markers = ('radar de dividendos', 'radar de proventos',
                   'preco teto do ativo', 'payout de ',
                   'historico de indicadores', 'indicadores fundamentalistas')
    ends = [section.find(marker) for marker in end_markers if section.find(marker) >= 0]
    if ends:
        section = section[:min(ends)]
    label_pattern = r'(?:dividendos?|proventos?|jscp|jcp|juros\s+sobre\s+capital(?:\s+proprio)?|rend\.?\s*trib\.?|rendimentos?|rendimento|amortizacao|amortizacoes)'
    row_pattern = re.compile(
        rf'(?:(?P<label>{label_pattern})\s*\|?\s*)?'
        r'(?P<record>\d{2}/\d{2}/\d{4})\s*\|?\s*'
        r'(?P<payment>\d{2}/\d{2}/\d{4})\s*\|?\s*'
        r'(?P<value>(?:R\$|US\$|\$)?\s*\d{1,3}(?:\.\d{3})*(?:,\d+)?|(?:R\$|US\$|\$)?\s*\d+(?:[.,]\d+)?)',
        flags=re.IGNORECASE,
    )
    dividends = []
    seen = set()
    for match in row_pattern.finditer(section):
        try:
            record_date = datetime.strptime(match.group('record'), '%d/%m/%Y').date().isoformat()
            payment_date = datetime.strptime(match.group('payment'), '%d/%m/%Y').date().isoformat()
        except (TypeError, ValueError):
            continue
        amount = _metric_number(match.group('value'))
        if amount is None or amount <= 0:
            continue
        label = (match.group('label') or '').strip()
        if not label:
            label = 'Não identificado'
        identity = (label, record_date, payment_date, round(amount, 10))
        if identity in seen:
            continue
        seen.add(identity)
        dividends.append({
            'type': label,
            'record_date': record_date,
            'date': payment_date,
            'paymentDate': payment_date,
            'value': amount,
            'currency': 'USD' if str(kind or '').lower() in ('stocks', 'reit') else 'BRL',
            'source': 'Investidor10',
        })
    return {'metrics': metrics, 'dividends': dividends}

class _AssetRankingParser(HTMLParser):
    """Read the public 'Rankings de Ativos' cards from the Investidor10 homepage."""
    ROUTES = {
        'acoes': 'acao',
        'fiis': 'fii',
        'stocks': 'stocks',
        'criptomoedas': 'cripto',
    }
    VOID_TAGS = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
                 'link', 'meta', 'param', 'source', 'track', 'wbr'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.card_depth = None
        self.card = None
        self.row_depth = None
        self.row = None
        self.title_capture = False
        self.span_capture = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set(str(attrs.get('class') or '').split())

        if tag == 'div' and self.card is None and 'min-w-[323px]' in classes:
            self.card_depth = self.depth + 1
            self.card = {'titulo': '', 'tipo': '', 'itens': [], 'href': ''}

        if self.card is not None:
            if tag == 'h3' and not self.card.get('titulo'):
                self.title_capture = True
            elif tag == 'a' and attrs.get('href'):
                href = urljoin(BASE, str(attrs.get('href') or ''))
                parsed = urlparse(href)
                path = [part for part in parsed.path.split('/') if part]
                if parsed.netloc.lower() in ('investidor10.com.br', 'www.investidor10.com.br'):
                    if len(path) >= 2 and path[1] == 'rankings' and not self.card.get('href'):
                        self.card['href'] = href
                    elif len(path) >= 2 and path[0] in self.ROUTES and path[1] != 'rankings' and self.row is None:
                        self.row_depth = self.depth + 1
                        self.row = {
                            'tipo': self.ROUTES[path[0]], 'href': href, 'posicao': '',
                            'ticker': '', 'nome': '', 'valor': '', 'logo': '',
                            'label_values': [], 'crypto_icon': '', 'logo_alt': '',
                        }
                        if not self.card.get('tipo'):
                            self.card['tipo'] = self.ROUTES[path[0]]
            if self.row is not None:
                if tag == 'img':
                    alt = ' '.join(str(attrs.get('alt') or '').split())
                    if alt and not self.row.get('logo_alt'):
                        self.row['logo_alt'] = alt
                    if not self.row.get('logo'):
                        src = str(attrs.get('src') or attrs.get('data-src') or '').strip()
                        # Chrome's locally saved HTML rewrites remote images to ./<page>_files/...;
                        # that path is not a URL on Investidor10 and must not break the logo fallback.
                        if src and not src.startswith('./') and '_files/' not in src and 'Investidor10 -' not in src:
                            candidate = urljoin(BASE, src)
                            parsed_logo = urlparse(candidate)
                            if parsed_logo.scheme == 'https' and parsed_logo.netloc.lower() in ('investidor10.com.br', 'www.investidor10.com.br'):
                                self.row['logo'] = candidate
                if tag == 'span':
                    if 'crypto-icon' in classes:
                        self.row['crypto_icon'] = ' '.join(sorted(classes))
                    if any(value.startswith('ranking-item-') for value in classes):
                        self.span_capture = 'rank'
                        self._span_text = []
                    elif 'text-label-default' in classes:
                        self.span_capture = 'nome'
                        self._span_text = []
                    elif 'text-label-lg' in classes:
                        self.span_capture = 'label'
                        self._span_text = []

        if tag not in self.VOID_TAGS:
            self.depth += 1

    def handle_data(self, data):
        if not data:
            return
        if self.title_capture and self.card is not None:
            self.card['titulo'] += data
        if self.span_capture and self.row is not None:
            self._span_text.append(data)

    def handle_endtag(self, tag):
        if tag == 'span' and self.span_capture and self.row is not None:
            value = ' '.join(''.join(self._span_text).split())
            if value:
                if self.span_capture == 'rank':
                    self.row['posicao'] = value.lstrip('#').strip()
                elif self.span_capture == 'nome':
                    self.row['nome'] = value
                else:
                    self.row['label_values'].append(value)
            self.span_capture = None
            self._span_text = []

        if tag == 'h3' and self.title_capture and self.card is not None:
            self.title_capture = False

        if tag == 'a' and self.row is not None and self.depth == self.row_depth:
            self._finish_row()

        if tag == 'div' and self.card is not None and self.depth == self.card_depth:
            self._finish_card()

        if tag not in self.VOID_TAGS:
            self.depth = max(0, self.depth - 1)

    def close(self):
        super().close()
        if self.row is not None:
            self._finish_row()
        if self.card is not None:
            self._finish_card()

    def _finish_row(self):
        row = self.row
        if not row:
            return
        labels = [str(value or '').strip() for value in (row.get('label_values') or []) if str(value or '').strip()]
        value_pattern = re.compile(r'^(?:R\$|US\$|\$)?\s*\d[\d.,]*\s*(?:%|[KMBT]|mil|milhões|bilhões|trilhões)?$', re.I)
        if len(labels) == 1 and value_pattern.fullmatch(labels[0]):
            row['ticker'] = ''
            row['valor'] = labels[0]
        else:
            row['ticker'] = labels[0] if labels else ''
            row['valor'] = labels[-1] if len(labels) > 1 else ''
        logo_alt = str(row.get('logo_alt') or '').strip()
        if not row['ticker'] and logo_alt and re.fullmatch(r'[A-Za-z0-9.\-]{2,16}', logo_alt):
            row['ticker'] = logo_alt
        if not row['ticker'] and row.get('href'):
            path = [part for part in urlparse(row['href']).path.split('/') if part]
            slug = path[-1] if path else ''
            # Ações, FIIs e Stocks usam o ticker no slug público do ativo.
            if row.get('tipo') in ('acao', 'fii', 'stocks') and re.fullmatch(r'[A-Za-z0-9.\-]{2,16}', slug):
                row['ticker'] = slug
            elif row.get('tipo') == 'cripto':
                # O ícone oficial usa a classe crypto-icon color <ticker>.
                icon_tokens = str(row.get('crypto_icon') or '').split()
                if icon_tokens:
                    candidate = icon_tokens[-1].strip().upper()
                    if re.fullmatch(r'[A-Z0-9]{2,12}', candidate):
                        row['ticker'] = candidate
        row['ticker'] = str(row.get('ticker') or '').strip().upper()
        if not row.get('nome') and logo_alt and logo_alt.upper() != row['ticker']:
            row['nome'] = logo_alt
        row['nome'] = str(row.get('nome') or '').strip() or row['ticker']
        row.pop('label_values', None)
        row.pop('crypto_icon', None)
        row.pop('logo_alt', None)
        row['posicao'] = row.get('posicao') or str(len(self.card.get('itens') or []) + 1)
        self.row = None
        self.row_depth = None
        if row.get('ticker') and row.get('href'):
            self.card['itens'].append(row)

    def _finish_card(self):
        card = self.card
        if not card:
            return
        card['titulo'] = ' '.join(str(card.get('titulo') or '').split())
        card['itens'] = (card.get('itens') or [])[:5]
        if card.get('tipo') and card.get('titulo') and card['itens']:
            self.items.append(card)
        self.card = None
        self.card_depth = None
        self.title_capture = False
        self.row = None
        self.row_depth = None
        self.span_capture = None

    @property
    def items(self):
        if not hasattr(self, '_items'):
            self._items = []
        return self._items


def parse_investidor10_asset_rankings(html, tipo):
    """Extract the three public homepage ranking cards for one asset category.

    Only values actually present in each visible row are returned. Missing
    values remain empty instead of being inferred from another ranking.
    """
    kind = str(tipo or '').strip().lower()
    if kind not in set(_AssetRankingParser.ROUTES.values()):
        return []
    parser = _AssetRankingParser()
    parser.feed(html or '')
    parser.close()
    result = []
    for card in parser.items:
        if card.get('tipo') != kind:
            continue
        parsed = urlparse(str(card.get('href') or ''))
        if parsed.scheme != 'https' or parsed.netloc.lower() not in ('investidor10.com.br', 'www.investidor10.com.br'):
            card['href'] = ''
        rows = []
        for item in card.get('itens') or []:
            asset_url = urlparse(str(item.get('href') or ''))
            if asset_url.scheme != 'https' or asset_url.netloc.lower() not in ('investidor10.com.br', 'www.investidor10.com.br'):
                continue
            ticker = str(item.get('ticker') or '').strip().upper()
            rows.append({
                'posicao': int(re.sub(r'\D', '', str(item.get('posicao') or '')) or len(rows) + 1),
                'ticker': ticker,
                'nome': str(item.get('nome') or '').strip() or ticker,
                'valor': str(item.get('valor') or '').strip(),
                'href': item.get('href'),
                'logo': str(item.get('logo') or ''),
            })
        if rows:
            result.append({'titulo': card.get('titulo'), 'tipo': kind,
                           'href': card.get('href') or '', 'itens': rows})
        if len(result) >= 3:
            break
    return result


def _normalize_investidor10_classification_label(value, field=''):
    """Normalize public category labels without title-casing every word."""
    label = ' '.join(str(value or '').replace('\xa0', ' ').split()).strip()
    if not label:
        return ''
    normalized = re.sub(r'\s+', ' ', label).casefold()
    normalized = re.sub(r'[^a-z0-9 ]+', '', normalized)
    if 'seguradoras clientes segurados da bb seguros' in normalized:
        return 'Seguradoras'
    return label[:1].upper() + label[1:]


def parse_investidor10_patrimony_classification(html, kind, ticker=''):
    """Read public Investidor10 sector/segment labels for a stock or FII page."""
    kind = str(kind or '').strip().lower()
    if kind not in ('acao', 'fii'):
        return {}

    parser = _VisibleTextParser()
    try:
        parser.feed(html or '')
        parser.close()
    except (ValueError, TypeError):
        return {}

    text = ' '.join(''.join(parser.parts).replace('\xa0', ' ').split())
    if not text:
        return {}

    import unicodedata
    normalized = unicodedata.normalize('NFKD', text)
    normalized = ''.join(ch for ch in normalized if not unicodedata.combining(ch))
    normalized = re.sub(r'\s+', ' ', normalized).casefold()

    if kind == 'acao':
        start = normalized.find('informacoes sobre a empresa')
        if start < 0:
            return {}
        section = normalized[start:]
        match = re.search(
            r'\bsetor\b\s*:?\s*(?P<setor>.+?)\s+\bsegmento\b\s*:?\s*(?P<segmento>.+)',
            section,
            flags=re.IGNORECASE,
        )
        if not match:
            return {}
        sector = match.group('setor')
        segment = match.group('segmento')
        stop_markers = (
            ' regioes onde ', ' negocios que geram receita', ' producao media diaria',
            ' posicao acionaria', ' comunicados da empresa', ' historico de dividendos',
            ' indicadores fundamentalistas', ' sobre a empresa',
        )
        for marker in stop_markers:
            position = segment.find(marker)
            if position >= 0:
                segment = segment[:position]
        sector = re.sub(r'^[\s?:|]+|[\s?:|]+$', '', sector).strip()
        segment = re.sub(r'^[\s?:|]+|[\s?:|]+$', '', segment).strip()
        if len(segment) > 120:
            segment = segment[:120].rsplit(' ', 1)[0].strip()
        result = {}
        sector = _normalize_investidor10_classification_label(sector, 'setor')
        segment = _normalize_investidor10_classification_label(segment, 'segmento')
        if sector and len(sector) <= 120:
            result['setor'] = sector
        if segment and len(segment) <= 120:
            result['segmento'] = segment

    else:
        symbol = re.sub(r'[^a-z0-9.-]', '', str(ticker or '').casefold())
        start = normalized.find('informacoes sobre ' + symbol) if symbol else -1
        if start < 0:
            generic = re.search(r'informacoes sobre\s+[a-z0-9.-]+', normalized)
            start = generic.start() if generic else -1
        if start < 0:
            return {}
        section = normalized[start:]
        match = re.search(
            r'\bsegmento\b\s*:?\s*(?P<segmento>.+?)\s+'
            r'\btipo de fundo\b\s*:?\s*(?P<tipo>.+?)\s+'
            r'\bprazo de duracao\b',
            section,
            flags=re.IGNORECASE,
        )
        if not match:
            return {}
        segment = re.sub(r'^[\s?:|]+|[\s?:|]+$', '', match.group('segmento')).strip()
        fund_type = re.sub(r'^[\s?:|]+|[\s?:|]+$', '', match.group('tipo')).strip()
        result = {}
        segment = _normalize_investidor10_classification_label(segment, 'segmento')
        fund_type = _normalize_investidor10_classification_label(fund_type, 'tipo_fundo')
        if segment and len(segment) <= 120:
            result['segmento'] = segment
        if fund_type and len(fund_type) <= 80:
            result['tipo_fundo'] = fund_type

    if result:
        result['fonte'] = 'Investidor10'
    return result


def parse_investidor10_company(html, ticker):
    """Retorna (empresa, CNPJ como aparece) da página pública de um ativo.

    O CNPJ só é aceito quando vem rotulado e a página é a do próprio código;
    os dígitos verificadores são conferidos por quem chama.
    """
    import html as html_lib
    import re

    source = re.sub(r'(?is)<(script|style)\b.*?</\1>', ' ', str(html or ''))
    title_match = re.search(r'(?is)<title[^>]*>(.*?)</title>', source)
    title = html_lib.unescape(title_match.group(1)).strip() if title_match else ''
    symbol = str(ticker or '').strip().upper()
    if not symbol or not re.search(rf'(?<![A-Z0-9]){re.escape(symbol)}(?![A-Z0-9])', title.upper()):
        return '', ''
    text = re.sub(r'\s+', ' ', html_lib.unescape(re.sub(r'<[^>]+>', ' ', source)))
    found = re.search(r'\bCNPJ\b\s*:?\s*(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})', text)
    if not found:
        return '', ''
    # Título das ações: "ITSA4 - Itaúsa - Resultados, ... - Investidor10".
    parts = [part.strip() for part in title.split(' - ')]
    name = parts[1] if len(parts) >= 4 and parts[0].upper() == symbol else ''
    return name, found.group(1)
