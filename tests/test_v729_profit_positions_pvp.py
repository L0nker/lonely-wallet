from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')


def test_profit_positions_modal_has_pvp_before_value_and_equal_columns():
    modal = HTML[HTML.index('id="profitPositionsBack"'):HTML.index('id="fixedIncomeSaleBack"')]
    header = modal[modal.index('<thead>'):modal.index('</thead>')]
    assert header.index('<th>P/VP</th>') < header.index('<th>Valor</th>')
    assert header.count('<th>') == 5
    css_start = HTML.index('<style id="v7-0-29-profit-positions-pvp-column">')
    css_end = HTML.index('</style>', css_start)
    css = HTML[css_start:css_end]
    assert '.profit-positions-modal .profit-positions-table th,' in css
    assert 'td{width:20%!important;text-align:center!important;' in css
    assert '.profit-positions-modal .profit-positions-table td:first-child{text-align:left!important}' in css
    assert 'table-layout:fixed!important' in css


def test_profit_positions_reuses_persistent_investidor10_pvp_cache_for_each_page():
    render_start = HTML.index('function renderProfitPositionsModal()')
    render_end = HTML.index('\nasync function loadProfitPositionsPvpForCurrentPage()', render_start)
    render = HTML[render_start:render_end]
    assert '${opportunityPvpMarkup(item)}' in render
    loader_start = HTML.index('async function loadProfitPositionsPvpForCurrentPage()')
    loader_end = HTML.index('\nfunction openProfitPositionsModal', loader_start)
    loader = HTML[loader_start:loader_end]
    assert "'/api/oportunidades/pvp?cache_only=1&'" in loader
    assert "'/api/oportunidades/pvp?refresh=1&'" in loader
    assert 'mergeOpportunityPvpCache(cached)' in loader
    assert 'mergeOpportunityPvpCache(refreshed)' in loader
    assert 'loadProfitPositionsPvpForCurrentPage()' in loader


def test_profit_position_asset_names_keep_investidor10_link_without_tooltip():
    start = HTML.index('function renderProfitPositionsModal()')
    end = HTML.index('\nasync function loadProfitPositionsPvpForCurrentPage()', start)
    render = HTML[start:end]
    assert 'investidor10AssetUrl(item.ticker,item.tipo)' in render
    assert 'target="_blank"' in render
    assert 'rel="noopener noreferrer"' in render
    name_start = render.index('const investidorUrl=investidor10AssetUrl(item.ticker,item.tipo)')
    name_end = render.index(';\n  const logo=', name_start) + 1
    name_markup = render[name_start:name_end]
    assert 'data-hint=' not in name_markup
    assert 'data-tip=' not in name_markup
    assert 'title=' not in name_markup
    assert 'showVariationMoneyTooltip(event,this)' not in name_markup
    assert 'moveVariationMoneyTooltip(event,this)' not in name_markup


def test_summary_insight_card_is_named_posicoes_da_carteira():
    assert '<div class="insight-title">Posições da carteira<span class="info-tip"' in HTML
    assert 'class="insight-title">Posições no lucro<span class="info-tip"' not in HTML


def test_profit_position_summary_buttons_use_neutral_action_style_and_colored_arrows():
    style_start = HTML.index('<style id="v7-0-37-profit-position-action-buttons">')
    style_end = HTML.index('</style>', style_start)
    style = HTML[style_start:style_end]
    assert 'background:transparent!important;' in style
    assert 'color:var(--text)!important;' in style
    assert 'border:1px solid var(--line)!important;' in style
    assert 'border-radius:5px!important;' in style
    assert 'padding:5px 9px!important;' in style
    assert 'min-height:30px!important;' in style
    assert 'line-height:1.2!important;' in style
    assert '.profit-position-arrow.positive{color:var(--green)!important}' in style
    assert '.profit-position-arrow.negative{color:var(--red)!important}' in style
    assert 'box-shadow:none!important;' in style
    assert '<span class="profit-position-arrow positive" aria-hidden="true">▲</span>' in HTML
    assert '<span class="profit-position-arrow negative" aria-hidden="true">▼</span>' in HTML


def test_profit_position_asset_names_have_no_native_or_custom_tooltip():
    start = HTML.index('function renderProfitPositionsModal()')
    end = HTML.index('\nasync function loadProfitPositionsPvpForCurrentPage()', start)
    render = HTML[start:end]
    name_start = render.index('const investidorUrl=investidor10AssetUrl(item.ticker,item.tipo)')
    name_end = render.index(';\n  const logo=', name_start) + 1
    name_markup = render[name_start:name_end]
    assert 'title=' not in name_markup
    assert 'data-tip=' not in name_markup
    assert 'data-hint=' not in name_markup
    assert 'onmouseenter=' not in name_markup


def test_profit_positions_buttons_match_opportunity_card_action_background():
    # Os botões de Posições repetem o contorno retangular neutro do Ver ativos.
    base_action = '.insight-card .insight-action{\n  border-radius:5px;\n  min-height:30px;\n  padding:5px 9px;'
    assert base_action in HTML
    style_start = HTML.index('<style id="v7-0-37-profit-position-action-buttons">')
    style_end = HTML.index('</style>', style_start)
    style = HTML[style_start:style_end]
    assert 'background:transparent!important;' in style
    assert 'border:1px solid var(--line)!important;' in style
    assert 'profit-position-arrow.positive{color:var(--green)!important}' in style
    assert 'profit-position-arrow.negative{color:var(--red)!important}' in style
