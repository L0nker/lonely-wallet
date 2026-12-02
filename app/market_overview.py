"""Parser leve das páginas de mercado do Investidor10 (sem dependências externas)."""
from html.parser import HTMLParser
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
