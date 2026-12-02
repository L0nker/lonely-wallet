"""Parser leve das páginas de mercado do Investidor10 (sem dependências externas)."""
from html.parser import HTMLParser
from datetime import datetime
from urllib.parse import urljoin, urlparse
import re

BASE = 'https://investidor10.com.br/'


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
            href = urljoin(BASE, attrs.get('href') or '')
            self.card = {'href': href, 'nome': '', 'ticker': '', 'icone': '',
                         'variacoes': [], 'pontos': [], 'paragrafos': []}
            self.variation_values = []
            self.points_values = []
        if not self.card:
            return
        if tag == 'img' and not self.card.get('icone'):
            src = attrs.get('src') or ''
            if 'indices.svg' not in src and src:
                self.card['icone'] = urljoin(BASE, src)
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
            self.card['href'] = urljoin(BASE, attrs.get('href'))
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
    heading = re.search(r'historico\s+de\s+dividendos', normalized)
    if not heading:
        return {'metrics': metrics, 'dividends': []}
    section = normalized[heading.end():]
    end_markers = ('radar de dividendos', 'preco teto do ativo', 'payout de ',
                   'historico de indicadores', 'indicadores fundamentalistas')
    ends = [section.find(marker) for marker in end_markers if section.find(marker) >= 0]
    if ends:
        section = section[:min(ends)]
    label_pattern = r'(?:dividendos?|jscp|jcp|rend\.?\s*trib\.?|rendimentos?|rendimento|amortizacao)'
    row_pattern = re.compile(
        rf'(?:(?P<label>{label_pattern})\s*\|?\s*)?'
        r'(?P<record>\d{2}/\d{2}/\d{4})\s*\|?\s*'
        r'(?P<payment>\d{2}/\d{2}/\d{4})\s*\|?\s*'
        r'(?P<value>\d{1,3}(?:\.\d{3})*(?:,\d+)?|\d+(?:[.,]\d+)?)',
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
