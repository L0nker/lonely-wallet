import os, sqlite3, time, json, threading, hashlib, io, re, unicodedata, uuid, shutil, secrets, hmac, math, tempfile, zipfile, contextvars, calendar
from pathlib import Path
from collections import Counter
from datetime import date, datetime, time as clock_time, timedelta, timezone
from decimal import Decimal, localcontext, ROUND_DOWN, ROUND_HALF_UP
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo
import requests
from cryptography.fernet import Fernet, InvalidToken
from openpyxl import load_workbook, Workbook
from flask import Flask, g, has_app_context, jsonify, render_template, request, send_file, session
from werkzeug.exceptions import RequestEntityTooLarge
from app.stock_performance import calculate_asset_performance
from app.market_overview import parse_overview_cards, parse_currency_cards, parse_favorite_asset_metrics, parse_favorite_asset_calculator_data, parse_favorite_asset_quote, parse_investidor10_asset_rankings, parse_investidor10_patrimony_classification
from app.stock_data import (
    normalize_stock_payload, normalize_fii_indicators, normalize_fii_properties,
    normalize_fii_reports, normalize_fii_dividends, normalize_fii_portfolio,
    normalize_fii_history, normalize_fii_list, normalize_fii_records, normalize_stock_dividends,
    normalize_yahoo_chart, normalize_crypto_payload, calculate_bazin, finite_number, normalize_stock_date,
)
from app.quote_engine import (
    b3_session_window, coingecko_batch_candidates, ensure_quotes_schema, positive_price,
    iso_market_datetime, load_quote, mark_quotes_stale, parse_market_datetime,
    upsert_quote, yfinance_batch_candidates,
)
from app.quote_worker import QuoteWorker

app = Flask(__name__)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=os.environ.get('SESSION_COOKIE_SECURE', '0').lower() in ('1', 'true', 'yes'), PERMANENT_SESSION_LIFETIME=timedelta(minutes=30), MAX_CONTENT_LENGTH=(16 * 1024 * 1024) + (256 * 1024), MAX_FORM_MEMORY_SIZE=500_000, MAX_FORM_PARTS=100)
# Dados da carteira ficam em um banco próprio; segredos de APIs ficam em tokens.db.
DB_PATH = os.environ.get('ASSETS_DB_PATH', '/data/ativos.db')
LEGACY_DB_PATH = os.environ.get('DB_PATH', '/data/carteira.db')
TOKEN_DB_PATH = os.environ.get('TOKEN_DB_PATH', '/data/tokens.db')
USER_DB_PATH = os.environ.get('USER_DB_PATH', str(Path(DB_PATH).parent / 'users.db'))
DATA_ROOT = Path(os.environ.get('DATA_DIR') or Path(DB_PATH).parent).expanduser().resolve()
ACTIVE_WALLET_CONTEXT = contextvars.ContextVar('lonely_wallet_active_context', default=None)


class WalletDeletionInProgress(RuntimeError):
    """Raised when a background task reaches storage being removed."""


class ProviderCooldownError(RuntimeError):
    """Raised when a provider is temporarily paused by its persisted cooldown."""

    def __init__(self, provider, retry_after, status_code=0):
        self.provider = str(provider or 'provider')
        try:
            self.retry_after = max(1, int(retry_after))
        except (TypeError, ValueError, OverflowError):
            self.retry_after = 30
        try:
            self.status_code = int(status_code or 0)
        except (TypeError, ValueError, OverflowError):
            self.status_code = 0
        self.http_status = 429 if self.status_code == 429 else 503
        super().__init__(
            f'Consultas ao provedor {self.provider} pausadas por limite temporário. '
            f'Tente novamente após {self.retry_after}s.'
        )


def _active_wallet_context():
    value = ACTIVE_WALLET_CONTEXT.get()
    return value if isinstance(value, dict) else None


def active_db_path():
    context = _active_wallet_context()
    if context:
        _assert_wallet_context_not_deleting(context)
    return str(context['assets_db_path']) if context and context.get('assets_db_path') else DB_PATH


def active_token_db_path():
    context = _active_wallet_context()
    if context:
        _assert_wallet_context_not_deleting(context)
    return str(context['token_db_path']) if context and context.get('token_db_path') else TOKEN_DB_PATH


def active_dashboard_cache_path():
    context = _active_wallet_context()
    if context:
        _assert_wallet_context_not_deleting(context)
    return str(context['dashboard_cache_path']) if context and context.get('dashboard_cache_path') else DASHBOARD_CACHE_PATH


def _marker_matches_current_process(path):
    boot_id = globals().get('BOOT_ID')
    if not boot_id:
        return False
    try:
        return Path(path).is_file() and Path(path).read_text(encoding='ascii').strip() == str(boot_id)
    except OSError:
        return False


def _assert_wallet_context_not_deleting(context):
    """Stop in-flight workers from recreating files after an account or wallet is erased."""
    if _marker_matches_current_process(DATA_ROOT / '.deleting-installation'):
        raise WalletDeletionInProgress('A instalação está sendo excluída; a gravação de dados foi bloqueada.')
    user_id = str(context.get('user_id') or '')
    wallet_id = str(context.get('wallet_id') or '')
    if user_id and _marker_matches_current_process(DATA_ROOT / '.deleting-users' / (user_id + '.deleting')):
        raise WalletDeletionInProgress('Esta conta está sendo excluída; a gravação de dados foi bloqueada.')
    if user_id and wallet_id:
        marker = DATA_ROOT / '.deleting-wallets' / (user_id + '_' + wallet_id + '.deleting')
        if _marker_matches_current_process(marker):
            raise WalletDeletionInProgress('Esta carteira está sendo excluída; a gravação de dados foi bloqueada.')


def _create_wallet_deletion_marker(user_id, wallet_id):
    safe_user = str(user_id or '')
    safe_wallet = str(wallet_id or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', safe_user) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', safe_wallet):
        raise ValueError('Identificador inválido para exclusão de carteira.')
    marker = DATA_ROOT / '.deleting-wallets' / (safe_user + '_' + safe_wallet + '.deleting')
    marker.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(str(marker), flags, 0o600)
    with os.fdopen(fd, 'w', encoding='ascii') as handle:
        handle.write(str(globals().get('BOOT_ID') or 'unknown'))
        handle.flush()
        os.fsync(handle.fileno())
    return marker


def _create_account_deletion_marker(user_id=None, reset_installation=False):
    marker = DATA_ROOT / '.deleting-installation' if reset_installation else DATA_ROOT / '.deleting-users' / (str(user_id) + '.deleting')
    marker.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(str(marker), flags, 0o600)
    with os.fdopen(fd, 'w', encoding='ascii') as handle:
        handle.write(str(globals().get('BOOT_ID') or 'unknown'))
        handle.flush()
        os.fsync(handle.fileno())
    return marker


def _remove_account_deletion_marker(marker):
    if marker:
        Path(marker).unlink(missing_ok=True)


def active_scope_key():
    context = _active_wallet_context()
    if not context:
        return 'legacy-default'
    return f"{context.get('user_id','')}:{context.get('wallet_id','')}"


def _active_database_paths():
    return active_db_path(), active_token_db_path()
VERSION_FILE = Path(__file__).resolve().parents[1] / 'VERSION'
try:
    APP_VERSION = VERSION_FILE.read_text(encoding='utf-8').strip() or 'desconhecida'
except OSError:
    APP_VERSION = 'desconhecida'
USER_AGENT = f'Mozilla/5.0 LonelyWallet/{APP_VERSION}'


def sqlite_readonly_uri(path):
    """Build a correctly escaped SQLite file URI for paths containing ?, #, %, or spaces."""
    return Path(path).expanduser().resolve().as_uri() + '?mode=ro'


def _chart_assets_status():
    """Describe chart assets actually available to the browser.

    Chart.js is only advertised when its bundled file matches its generated
    SHA-256 sidecar. The lightweight fallback is always loaded after it.
    """
    vendor_dir = Path(app.static_folder or 'static') / 'vendor'
    bundle = vendor_dir / 'chart.umd.min.js'
    checksum = vendor_dir / 'chart.umd.min.js.sha256'
    fallback = vendor_dir / 'chart-fallback.js'
    chartjs_available = False
    try:
        expected = checksum.read_text(encoding='ascii').strip().split()[0].lower()
        payload = bundle.read_bytes()
        actual = hashlib.sha256(payload).hexdigest()
        chartjs_available = len(payload) >= 100_000 and len(expected) == 64 and hmac.compare_digest(actual, expected)
    except (OSError, ValueError, IndexError):
        chartjs_available = False
    try:
        fallback_available = fallback.is_file() and fallback.stat().st_size > 1_000
    except OSError:
        fallback_available = False
    if chartjs_available:
        engine, status, warning = 'chartjs', 'ready', None
    elif fallback_available:
        engine, status = 'fallback', 'degraded'
        warning = 'Chart.js local ausente ou sem integridade válida; renderer offline simplificado em uso.'
    else:
        engine, status = 'unavailable', 'unhealthy'
        warning = 'Chart.js e renderer de fallback não estão disponíveis.'
    return {
        'engine': engine,
        'status': status,
        'chartjs_version': '4.6.1',
        'chartjs_available': bool(chartjs_available),
        'chartjs_integrity_verified': bool(chartjs_available),
        'fallback_available': bool(fallback_available),
        'warning': warning,
    }


@app.context_processor
def inject_app_version():
    values = {'app_version': APP_VERSION, 'chart_assets': _chart_assets_status(),
              'wallet_menu': [], 'active_wallet_id': '', 'active_wallet_name': 'Padrão', 'current_username': '', 'current_user_role': 'user'}
    try:
        if session.get('authenticated') and session.get('user_id'):
            user, active, wallets = _current_identity()
            if user and active:
                values['current_username'] = str(user['username'])
                values['current_user_role'] = str(user['role'] or 'user')
                values['active_wallet_id'] = str(active['id'])
                values['active_wallet_name'] = str(active['name'])
                values['wallet_menu'] = [
                    {'id': str(row['id']), 'name': str(row['name']), 'is_default': bool(row['is_default'])}
                    for row in wallets
                ]
    except Exception:
        # A transient identity DB issue must not prevent public/static rendering.
        app.logger.exception('Não foi possível carregar o seletor de carteiras para o cabeçalho.')
    return values
TOKEN = os.environ.get('BRAPI_TOKEN') or os.environ.get('BRAPI_API_KEY', '')
API_KEY_FILE = os.environ.get('API_KEYS_KEY_FILE', '/data/.api-credentials.key')
TZ = ZoneInfo('America/Sao_Paulo')
MARKET_OPEN = clock_time(10, 0)
MARKET_CLOSE = clock_time(17, 55)
CACHE, CACHE_TTL = {}, 300
QUOTE_FRESHNESS_MAX_AGE_SECONDS = 10 * 60
FAVORITES_QUOTE_CACHE = {}
FAVORITES_QUOTE_CACHE_LOCK = threading.RLock()
FAVORITES_QUOTE_CACHE_TTL = 300
# Snapshots created from a search result contain a price but no fundamentals.
# Retry incomplete indicators sooner while continuing to serve the last price.
FAVORITES_INCOMPLETE_CACHE_TTL = 120


def _favorite_memory_cache_key(tipo, ticker):
    # In-memory quotes must follow the same user/wallet boundary as SQLite.
    return (active_scope_key(), str(tipo or '').lower(), str(ticker or '').upper())
QUOTE_HISTORY_PATH = os.environ.get('QUOTE_HISTORY_PATH', '/data/quotes_last_valid.json')
QUOTE_HISTORY_LOCK = threading.RLock()
DASHBOARD_CACHE_PATH = os.environ.get('DASHBOARD_CACHE_PATH', '/data/dashboard_cache.json')
DASHBOARD_CACHE_LOCK = threading.RLock()
DASHBOARD_CACHE_FORMAT = 29
PORTFOLIO_HISTORY_CACHE, PORTFOLIO_HISTORY_TTL = {}, 1800
PORTFOLIO_HISTORY_EMPTY_TTL = 120
def _dashboard_cache_signature():
    """Assinatura estável dos arquivos persistentes que alteram o dashboard.

    Arquivos WAL vazios são ignorados: o SQLite pode removê-los ao encerrar a
    conexão após um checkpoint sem que o conteúdo lógico do banco tenha mudado.
    WALs não vazios são incluídos para invalidar o cache após gravações recentes.
    """
    records = []
    for path in _active_database_paths():
        try:
            stat = os.stat(path)
            records.append((path, int(stat.st_mtime_ns), int(stat.st_size)))
        except OSError:
            records.append((path, 0, 0))
        wal_path = path + '-wal'
        try:
            wal_stat = os.stat(wal_path)
            if wal_stat.st_size > 0:
                records.append((wal_path, int(wal_stat.st_mtime_ns), int(wal_stat.st_size)))
        except OSError:
            pass
    try:
        quote_stat = os.stat(QUOTE_HISTORY_PATH)
        records.append((QUOTE_HISTORY_PATH, int(quote_stat.st_mtime_ns), int(quote_stat.st_size)))
    except OSError:
        records.append((QUOTE_HISTORY_PATH, 0, 0))
    # A pending payment is excluded after its scheduled date. Include the local
    # calendar date so the dashboard snapshot drops expired forecasts at midnight
    # without forcing extra provider requests intraday.
    records.append(('local_date', datetime.now(TZ).date().isoformat()))
    raw = json.dumps(records, separators=(',', ':'), ensure_ascii=True)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _checkpoint_dashboard_cache_sources():
    """Consolida WALs, sem disputar o banco com workers de sincronização."""
    try:
        proventos_running = _proventos_sync_state().get('status') == 'running'
    except NameError:
        proventos_running = False
    for path in _active_database_paths():
        if path == active_db_path() and proventos_running:
            # O dashboard pode ser salvo durante uma consulta externa longa. O
            # WAL não vazio participa da assinatura e invalida o snapshot após
            # a conclusão do worker, portanto o checkpoint pode esperar.
            continue
        if not os.path.exists(path):
            continue
        connection = None
        try:
            connection = sqlite3.connect(path, timeout=15)
            connection.execute('PRAGMA busy_timeout=15000')
            connection.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
        except sqlite3.Error as exc:
            app.logger.warning('Não foi possível consolidar o banco %s antes do cache: %s', path, exc)
        finally:
            if connection is not None:
                connection.close()


def _migrate_legacy_pluggy_market_valuations(payload):
    """Replace legacy Pluggy-as-market-price values in persisted dashboard snapshots."""
    if not isinstance(payload, dict) or not isinstance(payload.get('itens'), list):
        return payload
    migrated = dict(payload)
    items = []
    changed = False
    for original in payload.get('itens') or []:
        if not isinstance(original, dict):
            continue
        item = dict(original)
        kind = str(item.get('tipo') or '').strip().lower()
        source = str(item.get('valor_atual_origem') or item.get('cotacao_origem') or '')
        is_legacy_balance = source.startswith((
            'Pluggy · saldo institucional',
            'Pluggy · último saldo institucional',
        ))
        if kind == 'renda_fixa' or not is_legacy_balance:
            items.append(item)
            continue
        ticker = str(item.get('ticker') or '').strip().upper()
        try:
            quantity = max(0.0, float(item.get('quantidade') or 0))
            average = max(0.0, float(item.get('preco_medio') or 0))
            invested = max(0.0, float(item.get('investido') or quantity * average))
            dividends = max(0.0, float(item.get('proventos') or 0))
        except (TypeError, ValueError, OverflowError):
            quantity = average = invested = dividends = 0.0
        cached = _wallet_snapshot_get('quote:' + ticker) if ticker else None
        quote = cached.get('payload') if cached and isinstance(cached.get('payload'), dict) else {}
        market_price = _first_positive_price(
            quote.get('regularMarketPrice'), quote.get('close'), quote.get('price')
        )
        if market_price > 0:
            variation_value = (market_price - average) * quantity
            variation_pct = round((market_price / average - 1) * 100, 2) if average > 0 else None
            result_value = round(quantity * market_price, 2)
            item.update({
                'preco_atual': round(market_price, 8),
                'valor_atual': result_value,
                'cotacao_disponivel': False,
                'cotacao_desatualizada': True,
                'cotacao_referencia_disponivel': True,
                'valor_atual_origem': quote.get('quoteProvider') or 'Última cotação válida (cache persistente)',
                'cotacao_origem': quote.get('quoteProvider') or 'Última cotação válida (cache persistente)',
                'cotacao_ultima_atualizacao': quote.get('quoteLastUpdated'),
                'cotacao_ultima_consulta': quote.get('quoteFetchedAt'),
                'cotacao_api_consultada': quote.get('quoteFetchedProvider') or quote.get('quoteProvider') or 'API',
                'cotacao_horario_nao_informado': 'sim' if quote.get('quoteTimestampUnavailable') else 'nao',
                'variacao_valor': round(variation_value, 2),
                'variacao_pct': variation_pct,
                'lucro': round(variation_value + dividends, 2),
                'lucro_pct': round((variation_value + dividends) / invested * 100, 2) if invested > 0 else None,
                'rentabilidade_parcial': False,
            })
        else:
            fallback_value = round(quantity * average, 2)
            item.update({
                'preco_atual': None,
                'valor_atual': fallback_value,
                'cotacao_disponivel': False,
                'cotacao_desatualizada': False,
                'cotacao_referencia_disponivel': False,
                'valor_atual_origem': 'Custo médio · aguardando cotação atual',
                'cotacao_origem': 'Custo médio · aguardando cotação atual',
                'cotacao_ultima_atualizacao': None,
                'cotacao_ultima_consulta': None,
                'variacao_valor': None,
                'variacao_pct': None,
                'lucro': None,
                'lucro_pct': None,
                'rentabilidade_parcial': True,
            })
        items.append(item)
        changed = True
    if not changed:
        return payload
    migrated['itens'] = items
    return _reconcile_market_position_values(migrated)


def _read_dashboard_snapshot():
    """Load the last complete wallet snapshot from SQLite, even when stale.

    The browser can render this immediately and request a background refresh.
    Database changes no longer make the only available snapshot disappear.
    """
    cached = _wallet_snapshot_get('dashboard')
    if cached:
        payload = cached.get('payload') or {}
        if isinstance(payload, dict) and isinstance(payload.get('itens'), list):
            original_payload = payload
            payload = _migrate_legacy_pluggy_market_valuations(payload)
            payload = _reconcile_market_position_values(payload)
            if payload is not original_payload:
                _wallet_snapshot_store('dashboard', payload, source='Migração de valuation para cotação de mercado')
            updated_at = float(cached.get('updated_at') or 0)
            return {
                'payload': payload,
                'saved_at': datetime.fromtimestamp(updated_at, TZ).isoformat(timespec='seconds') if updated_at else '',
                'age_seconds': max(0, int(time.time() - updated_at)) if updated_at else 0,
                'needs_refresh': True,
                'source': cached.get('source') or 'SQLite'
            }
    # One-time migration fallback for installations that still have the legacy
    # JSON cache but have not yet generated the new SQLite snapshot.
    try:
        cache_path = active_dashboard_cache_path()
        with DASHBOARD_CACHE_LOCK:
            with open(cache_path, 'r', encoding='utf-8') as handle:
                record = json.load(handle)
        if not isinstance(record, dict):
            return None
        payload = record.get('payload')
        if not isinstance(payload, dict) or not isinstance(payload.get('itens'), list):
            return None
        payload = _migrate_legacy_pluggy_market_valuations(payload)
        payload = _reconcile_market_position_values(payload)
        saved_epoch = float(record.get('saved_at_epoch') or time.time())
        _wallet_snapshot_store('dashboard', payload, source='Migração do cache JSON')
        return {
            'payload': payload,
            'saved_at': str(record.get('saved_at') or ''),
            'age_seconds': max(0, int(time.time() - saved_epoch)),
            'needs_refresh': True,
            'source': 'Cache legado'
        }
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def _write_dashboard_snapshot(payload):
    """Persist the last complete dashboard payload in the active wallet SQLite DB."""
    if not isinstance(payload, dict) or not isinstance(payload.get('itens'), list):
        return ''
    saved_at = datetime.now(TZ).isoformat(timespec='seconds')
    # Dashboard snapshots contain derived totals, operations, current positions,
    # paid/forecast dividends and current market values. They are wallet-scoped
    # because active_db_path() resolves to the selected user's wallet database.
    if not _wallet_snapshot_store('dashboard', payload, source='Dashboard'):
        raise sqlite3.OperationalError('Não foi possível salvar o snapshot da carteira no SQLite.')
    durable = _wallet_snapshot_get('dashboard')
    saved_payload = durable.get('payload') if durable and isinstance(durable.get('payload'), dict) else payload
    # Separate keys let each page render its own last-known values immediately;
    # the complete dashboard remains the canonical, wallet-scoped snapshot.
    sidecars = {
        'positions': {key: saved_payload.get(key) for key in ('itens', 'resumo', 'alocacao') if key in saved_payload},
        'calculated-totals': {key: saved_payload.get(key) for key in ('resumo', 'proventos_dashboard', 'aportes_mensais', 'proventos_mensais') if key in saved_payload},
        'proventos-dashboard': saved_payload.get('proventos_dashboard') or {},
        'operations-history': {key: saved_payload.get(key) for key in ('operacoes', 'agendadas', 'proventos', 'saldos_importados', 'data_base_snapshot') if key in saved_payload},
        'historical-data': {key: saved_payload.get(key) for key in ('rentabilidade_historica', 'rentabilidade_por_tipo', 'performance_history_signature') if key in saved_payload}
    }
    for key, value in sidecars.items():
        if isinstance(value, dict) and value:
            _wallet_snapshot_store(key, value, source='Dashboard SQLite')
    return saved_at


SUMMARY_REBALANCE_CACHE_KEY = 'summary-rebalance-insights:v1'


def _rebalance_category_key(value):
    """Normalize the distribution label to the portfolio's canonical asset type."""
    raw = unicodedata.normalize('NFKD', str(value or '').strip().lower())
    name = ''.join(char for char in raw if not unicodedata.combining(char))
    name = re.sub(r'[_-]+', ' ', name)
    name = re.sub(r'\s+', ' ', name).strip()
    if name in ('acoes', 'acao') or name.startswith(('acao ', 'acoes ')):
        return 'acao'
    if name in ('fiis', 'fii') or name.startswith('fii '):
        return 'fii'
    if 'renda fixa' in name or 'fixed income' in name:
        return 'renda_fixa'
    if 'tesouro direto' in name or 'treasury direct' in name or name == 'government bond':
        return 'tesouro'
    if name in ('fundos', 'fundo', 'fundos de investimento', 'fundos de investimentos', 'fund', 'mutual fund', 'investment fund'):
        return 'fundo'
    if 'etfs internacionais' in name or name in ('etf internacional', 'etfs internacional', 'internacional') or 'international etf' in name:
        return 'internacional'
    if name in ('etfs', 'etf') or name.startswith('etf '):
        return 'etf'
    if name in ('stocks', 'stock', 'equities', 'us stock') or name.startswith('us stocks'):
        return 'stocks'
    if name in ('reits', 'reit') or 'real estate investment trust' in name:
        return 'reit'
    if name in ('bdrs', 'bdr') or name.startswith('bdr '):
        return 'bdr'
    if 'cripto' in name or 'crypto' in name:
        return 'cripto'
    if name in ('outros', 'outro', 'other'):
        return 'outros'
    return None


def _summary_rebalance_signature(items, targets):
    """Fingerprint only wallet structure and target weights, not volatile quotes.

    A market-price refresh must not invalidate the allocation decision on every F5.
    Position membership, category, quantity/cost basis and saved target weights do
    invalidate it because those are user-controlled portfolio inputs.
    """
    normalized_targets = sorted(
        (str(key), round(float(percent), 6))
        for key, percent in targets.items()
    )
    holdings = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        ticker = str(item.get('ticker') or '').strip().upper()
        raw_type = str(item.get('tipo') or item.get('classe') or 'outros').strip().lower()
        asset_type = _rebalance_category_key(raw_type) or raw_type
        if not ticker:
            continue
        try:
            quantity = float(item.get('quantidade') or 0)
            invested = float(item.get('investido') or 0)
            average = float(item.get('preco_medio') or 0)
        except (TypeError, ValueError, OverflowError):
            quantity = invested = average = 0.0
        holdings.append((ticker, asset_type, round(quantity, 8), round(invested, 2), round(average, 8)))
    holdings.sort()
    raw = json.dumps(
        {
            'schema': 1,
            'local_day': datetime.now(TZ).date().isoformat(),
            'targets': normalized_targets,
            'holdings': holdings
        },
        ensure_ascii=True, separators=(',', ':'), allow_nan=False
    )
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _build_summary_rebalance_snapshot(items, targets, generated_at=None):
    """Calculate per-asset ideal weight and buy decision once for the active wallet."""
    rows = [item for item in (items or []) if isinstance(item, dict)]
    grouped = {}
    for item in rows:
        raw_type = str(item.get('tipo') or item.get('classe') or 'outros').strip().lower()
        key = _rebalance_category_key(raw_type) or raw_type
        grouped.setdefault(key, []).append(item)

    ideal_by_asset = {}
    for asset_type, assets in grouped.items():
        target = targets.get(asset_type)
        if target is None:
            continue
        category_target = float(target)
        scores = []
        for item in assets:
            evaluation = item.get('avaliacao') if isinstance(item.get('avaliacao'), dict) else {}
            try:
                score = float(evaluation.get('score'))
                if not math.isfinite(score) or score <= 0:
                    score = 0.0
            except (TypeError, ValueError, OverflowError):
                score = 0.0
            scores.append(min(10.0, max(0.0, score)))
        total_score = sum(scores)
        for item, score in zip(assets, scores):
            ticker = str(item.get('ticker') or '').strip().upper()
            cache_id = f'{asset_type}:{ticker}'
            ideal_by_asset[cache_id] = (
                category_target * score / total_score if total_score > 0
                else category_target / len(assets) if assets else category_target
            )

    def verified_value(item):
        verified = bool(item.get('cotacao_referencia_disponivel') or item.get('cotacao_disponivel') or item.get('pluggy_snapshot'))
        if not verified:
            return None
        try:
            value = float(item.get('valor_atual'))
        except (TypeError, ValueError, OverflowError):
            return None
        return value if math.isfinite(value) and value >= 0 else None

    total_portfolio = sum(value or 0.0 for value in (verified_value(item) for item in rows))
    cached_items = {}
    for item in rows:
        ticker = str(item.get('ticker') or '').strip().upper()
        raw_type = str(item.get('tipo') or item.get('classe') or 'outros').strip().lower()
        asset_type = _rebalance_category_key(raw_type) or raw_type
        cache_id = f'{asset_type}:{ticker}'
        ideal = ideal_by_asset.get(cache_id)
        current = verified_value(item)
        decision = None
        if ideal is not None and current is not None and total_portfolio > 0:
            share = current / total_portfolio * 100
            decision = bool(share < ideal - 0.005)
        cached_items[cache_id] = {
            'ideal_pct': round(ideal, 6) if ideal is not None else None,
            'buy': decision
        }
    return {
        'schema_version': 1,
        'generated_at': generated_at or datetime.now(TZ).isoformat(timespec='seconds'),
        'items': cached_items
    }


def _apply_summary_rebalance_cache(portfolio):
    """Attach wallet-persisted allocation decisions to dashboard items.

    The snapshot is kept in the active wallet's SQLite cache and deliberately
    survives quote/fundamental refreshes and browser reloads. Saving a different
    distribution or changing the holdings/cost basis produces a new signature.
    """
    if not isinstance(portfolio, dict) or not isinstance(portfolio.get('itens'), list):
        return portfolio
    items = [dict(item) for item in portfolio.get('itens') or [] if isinstance(item, dict)]
    targets = {}
    distribution_targets = []
    try:
        rows = db().execute('SELECT nome,percentual FROM distribuicao_alvo ORDER BY ordem,id').fetchall()
        for row in rows:
            name = str(row['nome'] or '').strip()
            percent = float(row['percentual'] or 0)
            distribution_targets.append({'nome': name, 'percentual': percent})
            key = _rebalance_category_key(name)
            if key is not None:
                targets[key] = percent
    except (sqlite3.Error, TypeError, ValueError, RuntimeError) as exc:
        app.logger.warning('Não foi possível ler as metas de distribuição para o cache de rebalanceamento: %s', exc)
        return portfolio

    signature = _summary_rebalance_signature(items, targets)
    cached = _wallet_snapshot_get(SUMMARY_REBALANCE_CACHE_KEY)
    cache_payload = cached.get('payload') if cached and isinstance(cached.get('payload'), dict) else None
    if (cache_payload and cache_payload.get('schema_version') == 1
            and cache_payload.get('signature') == signature
            and isinstance(cache_payload.get('items'), dict)):
        snapshot = cache_payload
    else:
        snapshot = _build_summary_rebalance_snapshot(items, targets)
        snapshot['signature'] = signature
        try:
            # Explicit null values are meaningful here. Clear the previous
            # version before writing because generic snapshots preserve nulls.
            connection = _api_cache_connection()
            try:
                connection.execute('DELETE FROM wallet_snapshot_cache WHERE cache_key=?', (SUMMARY_REBALANCE_CACHE_KEY,))
                connection.commit()
            finally:
                connection.close()
            _wallet_snapshot_store(SUMMARY_REBALANCE_CACHE_KEY, snapshot, source='Resumo · % Ideal e Comprar')
        except (sqlite3.Error, OSError, TypeError, ValueError, RuntimeError) as exc:
            app.logger.warning('Não foi possível persistir o cache de rebalanceamento do Resumo: %s', exc)

    decisions = snapshot.get('items') or {}
    for item in items:
        ticker = str(item.get('ticker') or '').strip().upper()
        raw_type = str(item.get('tipo') or item.get('classe') or 'outros').strip().lower()
        asset_type = _rebalance_category_key(raw_type) or raw_type
        cached_item = decisions.get(f'{asset_type}:{ticker}')
        if cached_item is None:
            item['summary_ideal_pct_cache'] = None
            item['summary_buy_decision_cache'] = None
        else:
            item['summary_ideal_pct_cache'] = cached_item.get('ideal_pct')
            item['summary_buy_decision_cache'] = cached_item.get('buy')
        item['summary_rebalance_cache_at'] = snapshot.get('generated_at') or ''
    result = dict(portfolio)
    result['itens'] = items
    # Metas da página Distribuição seguem no mesmo payload/snapshot do dashboard.
    # Assim o Resumo já conhece os percentuais antes de renderizar Meus ativos,
    # sem uma segunda chamada assíncrona a /api/distribuicao no F5.
    result['summary_distribution_targets'] = distribution_targets
    result['summary_rebalance_cache'] = {
        'persisted': bool(cached and cache_payload and cache_payload.get('signature') == signature),
        'generated_at': snapshot.get('generated_at') or '',
        'signature': signature
    }
    return result


PROVENTOS_SYNC_CACHE = {'time': 0, 'result': None, 'signature': None}
PROVENTOS_SYNC_TTL = 3600
PROVENTOS_SYNC_LOCK = threading.RLock()
PROVENTOS_SYNC_STATE = {
    'status': 'idle', 'signature': '', 'pending_signature': '',
    'result': None, 'error': '', 'updated_at': '', 'inputs': None
}
PROVENTOS_SYNC_PENDING_INPUTS = None
SGS_CACHE = {}
SGS_CACHE_TTL = 12 * 3600
SGS_CACHE_PATH = os.environ.get('SGS_CACHE_PATH', str(DATA_ROOT / 'sgs_cache.json'))
SGS_CACHE_LOCK = threading.RLock()
SGS_CACHE_LOADED = False
BENCHMARK_CACHE = {'time': 0, 'data': {}}
BENCHMARK_CACHE_TTL = 6 * 3600

# A reconstrução do histórico patrimonial pode exigir dezenas de chamadas à
# brapi no plano gratuito (1 ticker por requisição). Ela roda fora da resposta
# HTTP do dashboard para não bloquear a interface.
PERFORMANCE_HISTORY_LOCK = threading.RLock()
PERFORMANCE_HISTORY_STATE = {
    'status': 'idle', 'signature': '', 'pending_signature': '',
    'result': None, 'error': '', 'updated_at': ''
}
PERFORMANCE_HISTORY_PENDING_INPUTS = None

# Per-user/per-portfolio worker state. The legacy globals remain as the
# unscoped fallback used by isolated unit tests and startup diagnostics.
_SCOPED_WALLET_STATE = {}
_SCOPED_WALLET_STATE_LOCK = threading.RLock()
# Pluggy bearer cache follows the shared per-user API credential vault.
_SCOPED_USER_STATE = {}
_SCOPED_USER_STATE_LOCK = threading.RLock()


def _scoped_wallet_state():
    key = active_scope_key()
    if key == 'legacy-default':
        return None
    with _SCOPED_WALLET_STATE_LOCK:
        return _SCOPED_WALLET_STATE.setdefault(key, {
            'proventos_cache': {'time': 0, 'result': None, 'signature': None},
            'proventos_state': {
                'status': 'idle', 'signature': '', 'pending_signature': '',
                'result': None, 'error': '', 'updated_at': '', 'inputs': None
            },
            'proventos_pending': None,
            'performance_state': {
                'status': 'idle', 'signature': '', 'pending_signature': '',
                'result': None, 'error': '', 'updated_at': ''
            },
            'performance_pending': None,
            'portfolio_history_cache': {},
        })


def _portfolio_history_cache():
    scoped = _scoped_wallet_state()
    return scoped['portfolio_history_cache'] if scoped is not None else PORTFOLIO_HISTORY_CACHE


def _proventos_sync_cache():
    scoped = _scoped_wallet_state()
    return scoped['proventos_cache'] if scoped is not None else PROVENTOS_SYNC_CACHE


def _proventos_sync_state():
    scoped = _scoped_wallet_state()
    return scoped['proventos_state'] if scoped is not None else PROVENTOS_SYNC_STATE


def _proventos_sync_pending():
    scoped = _scoped_wallet_state()
    return scoped['proventos_pending'] if scoped is not None else PROVENTOS_SYNC_PENDING_INPUTS


def _set_proventos_sync_pending(value):
    global PROVENTOS_SYNC_PENDING_INPUTS
    scoped = _scoped_wallet_state()
    if scoped is not None:
        scoped['proventos_pending'] = value
    else:
        PROVENTOS_SYNC_PENDING_INPUTS = value


def _performance_history_state():
    scoped = _scoped_wallet_state()
    return scoped['performance_state'] if scoped is not None else PERFORMANCE_HISTORY_STATE


def _performance_history_pending():
    scoped = _scoped_wallet_state()
    return scoped['performance_pending'] if scoped is not None else PERFORMANCE_HISTORY_PENDING_INPUTS


def _set_performance_history_pending(value):
    global PERFORMANCE_HISTORY_PENDING_INPUTS
    scoped = _scoped_wallet_state()
    if scoped is not None:
        scoped['performance_pending'] = value
    else:
        PERFORMANCE_HISTORY_PENDING_INPUTS = value


def active_user_scope_key():
    context = _active_wallet_context()
    return str(context.get('user_id') or '') if context else ''


def _scoped_user_state():
    key = active_user_scope_key()
    if not key:
        return None
    with _SCOPED_USER_STATE_LOCK:
        return _SCOPED_USER_STATE.setdefault(key, {
            'pluggy_auth': {'api_key': '', 'expires_at': 0},
        })


def _pluggy_auth_cache():
    # Client ID/Secret are shared by the user's wallets. Cache the bearer token
    # at the same scope so credential rotation in one wallet invalidates every
    # wallet belonging to that user without affecting other users.
    scoped = _scoped_user_state()
    return scoped['pluggy_auth'] if scoped is not None else PLUGGY_AUTH_CACHE

# O controle local registra consumo e aplica somente backoff após respostas reais
# dos provedores. Não cria cotas artificiais por dia ou mês.
try:
    BRAPI_MAX_TICKERS_PER_REQUEST = min(20, max(1, int(os.environ.get('BRAPI_MAX_TICKERS_PER_REQUEST', '1'))))
except (TypeError, ValueError):
    BRAPI_MAX_TICKERS_PER_REQUEST = 1
try:
    BRAPI_REQUEST_GAP_SECONDS = min(5.0, max(0.0, float(os.environ.get('BRAPI_REQUEST_GAP_SECONDS', '0.35'))))
except (TypeError, ValueError):
    BRAPI_REQUEST_GAP_SECONDS = 0.35
try:
    # Fontes sem intervalo próprio configurado usam um intervalo conservador
    # entre chamadas. Provedores com limite específico mantêm sua configuração.
    EXTERNAL_PROVIDER_REQUEST_GAP_SECONDS = min(
        10.0, max(0.0, float(os.environ.get('EXTERNAL_PROVIDER_REQUEST_GAP_SECONDS', '1.0')))
    )
except (TypeError, ValueError):
    EXTERNAL_PROVIDER_REQUEST_GAP_SECONDS = 1.0
try:
    BRAPI_SANDBOX_REQUEST_GAP_SECONDS = min(
        60.0, max(0.0, float(os.environ.get('BRAPI_SANDBOX_REQUEST_GAP_SECONDS', '4.0')))
    )
except (TypeError, ValueError):
    BRAPI_SANDBOX_REQUEST_GAP_SECONDS = 4.0
try:
    COINGECKO_PUBLIC_REQUEST_GAP_SECONDS = min(
        60.0, max(0.0, float(os.environ.get('COINGECKO_PUBLIC_REQUEST_GAP_SECONDS', '12.0')))
    )
except (TypeError, ValueError):
    COINGECKO_PUBLIC_REQUEST_GAP_SECONDS = 12.0
BRAPI_REQUEST_LOCK = threading.RLock()
# Todas as chamadas HTTP externas compartilham este lock: workers de cotações,
# Pluggy, indicadores e páginas de mercado nunca fazem requisições simultâneas.
EXTERNAL_HTTP_REQUEST_LOCK = threading.RLock()
DASHBOARD_FULL_REFRESH_LOCK = threading.Lock()
_PROVIDER_REQUEST_LOCKS = {name: threading.RLock() for name in ('brapi', 'hgbrasil', 'dadosb3', 'bolsai', 'yahoo', 'bcb', 'ibge', 'fred', 'coingecko')}
_API_CACHE_CLEANUP_LOCK = threading.Lock()
_API_CACHE_LAST_CLEANUP = 0.0
_API_CACHE_MAX_BODY = 8 * 1024 * 1024


def _api_cache_connection():
    connection = sqlite3.connect(active_db_path(), timeout=15)
    connection.execute('PRAGMA busy_timeout=15000')
    return connection


def _api_request_fingerprint(params=None, headers=None):
    """Identifica a credencial sem armazenar token ou chave em cache/log."""
    secret_parts = []
    for key, value in (headers or {}).items():
        if str(key).lower() in ('authorization', 'x-api-key', 'x-cg-demo-api-key') and value:
            secret_parts.append(str(value))
    for key, value in (params or {}).items():
        if str(key).lower() in ('token', 'key', 'api_key', 'apikey') and value:
            secret_parts.append(str(value))
    material = '|'.join(sorted(secret_parts))
    return hashlib.sha256(material.encode('utf-8')).hexdigest()[:24] if material else 'public'


def _api_response_cache_key(provider, url, params=None, headers=None):
    safe_params = {
        str(key): value for key, value in (params or {}).items()
        if str(key).lower() not in ('token', 'key', 'api_key', 'apikey')
    }
    canonical = json.dumps({
        'provider': provider,
        'url': str(url),
        'params': safe_params,
        'credential': _api_request_fingerprint(params, headers),
    }, ensure_ascii=True, sort_keys=True, separators=(',', ':'), default=str)
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def _cache_payload_bytes(value):
    if value is None:
        return b''
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    if isinstance(value, str):
        return value.encode('utf-8')
    return str(value).encode('utf-8')


def _cache_epoch(value):
    """Normalize numeric or ISO-8601 cache timestamps from legacy schemas."""
    if value in (None, ''):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        try:
            parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=TZ)
            return parsed.timestamp()
        except (TypeError, ValueError, OverflowError):
            return 0.0


def _api_cache_row(cache_key):
    connection = None
    try:
        connection = _api_cache_connection()
        cursor = connection.execute('SELECT * FROM api_response_cache WHERE cache_key=?', (cache_key,))
        row = cursor.fetchone()
        if not row:
            return None
        values = dict(zip((item[0] for item in cursor.description), row))
        # Older production databases use payload_json TEXT NOT NULL. Newer builds
        # use payload BLOB. Read either column, preferring the binary canonical one.
        payload = _cache_payload_bytes(values.get('payload'))
        if not payload:
            for legacy_name in ('payload_json', 'response_json', 'response_body', 'body'):
                payload = _cache_payload_bytes(values.get(legacy_name))
                if payload:
                    break
        if not payload:
            return None
        return {
            'payload': payload,
            'status_code': int(values.get('status_code') or 200),
            'fetched_at': _cache_epoch(values.get('fetched_at') or values.get('cached_at')),
            'expires_at': _cache_epoch(values.get('expires_at')),
            'stale_until': _cache_epoch(values.get('stale_until')),
        }
    except (sqlite3.Error, TypeError, ValueError, OSError):
        return None
    finally:
        if connection is not None:
            connection.close()


def _api_cache_record_hit(provider, stale=False):
    connection = None
    try:
        connection = _api_cache_connection()
        connection.execute(
            "INSERT INTO api_cache_stats(provider,fresh_hits,stale_hits) VALUES(?,?,?) ON CONFLICT(provider) DO UPDATE SET fresh_hits=fresh_hits+excluded.fresh_hits, stale_hits=stale_hits+excluded.stale_hits",
            (provider, 0 if stale else 1, 1 if stale else 0)
        )
        connection.commit()
    except sqlite3.Error:
        pass
    finally:
        if connection is not None:
            connection.close()


def _provider_wait_for_gap(provider):
    # Persiste o intervalo entre chamadas para evitar rajadas após reinícios.
    if provider == 'brapi':
        # O sandbox sem token tem limite de 20 chamadas/min por IP.
        # Com token, a concorrência continua serializada e respeita a cota do plano.
        try:
            has_brapi_token = bool(_brapi_token())
        except Exception:
            has_brapi_token = False
        gap = BRAPI_REQUEST_GAP_SECONDS if has_brapi_token else max(BRAPI_SANDBOX_REQUEST_GAP_SECONDS, BRAPI_REQUEST_GAP_SECONDS)
    elif provider == 'pluggy':
        gap = PLUGGY_REQUEST_GAP_SECONDS
    elif provider == 'coingecko':
        # API pública: 5–15 chamadas/min. Demo autenticada: até 100/min.
        try:
            has_demo_key = bool(_get_api_token('coingecko'))
        except Exception:
            has_demo_key = False
        gap = 1.0 if has_demo_key else COINGECKO_PUBLIC_REQUEST_GAP_SECONDS
    else:
        # Inclui o Investidor10 e fontes sem limite público estável conhecido.
        gap = EXTERNAL_PROVIDER_REQUEST_GAP_SECONDS
    if gap <= 0 and provider not in ('brapi', 'pluggy'):
        return
    connection = None
    last_request = None
    try:
        connection = _api_cache_connection()
        row = connection.execute(
            'SELECT MAX(requested_at) FROM api_request_log WHERE provider=?', (provider,)
        ).fetchone()
        last_request = float(row[0]) if row and row[0] else None
        state = connection.execute(
            'SELECT cooldown_until,last_status_code FROM api_provider_state WHERE provider=?', (provider,)
        ).fetchone()
        cooldown_until = float(state[0] or 0) if state else 0
        last_status_code = int(state[1] or 0) if state else 0
        now = time.time()
        if cooldown_until > now:
            raise ProviderCooldownError(provider, math.ceil(cooldown_until - now), last_status_code)
    except sqlite3.Error:
        # Sem estado local, APIs públicas podem continuar. Pluggy permanece
        # fail-closed porque exige registro de segurança antes da chamada.
        if provider == 'pluggy':
            raise
    finally:
        if connection is not None:
            connection.close()
    if gap > 0 and last_request is not None:
        remaining = gap - (time.time() - last_request)
        if remaining > 0:
            time.sleep(remaining)


def _api_cache_store(cache_key, provider, endpoint, payload, status_code, ttl, stale_ttl):
    if not isinstance(payload, (bytes, bytearray)) or not payload or len(payload) > _API_CACHE_MAX_BODY:
        return
    now = time.time()
    connection = None
    try:
        connection = _api_cache_connection()
        columns = connection.execute('PRAGMA table_info(api_response_cache)').fetchall()
        present = {row[1] for row in columns}
        payload_bytes = bytes(payload)
        payload_text = payload_bytes.decode('utf-8', errors='replace')
        values = {
            'cache_key': cache_key, 'provider': provider, 'endpoint': endpoint,
            'payload': sqlite3.Binary(payload_bytes), 'payload_json': payload_text,
            'response_json': payload_text, 'response_body': sqlite3.Binary(payload_bytes),
            'body': sqlite3.Binary(payload_bytes), 'status_code': int(status_code),
            'fetched_at': now, 'cached_at': now, 'expires_at': now + ttl,
            'stale_until': now + max(ttl, stale_ttl), 'created_at': now, 'updated_at': now,
            'method': 'GET', 'content_type': 'application/json',
        }
        insert_columns = [row[1] for row in columns if row[1] in values]
        # Do not silently lose a cache write if a legacy table has another
        # mandatory column unknown to this version. Keep the request working,
        # but make the incompatible schema visible in the log.
        missing_required = [row[1] for row in columns
                            if row[3] and row[4] is None and not row[5] and row[1] not in values]
        if missing_required:
            raise sqlite3.OperationalError(
                'schema api_response_cache possui colunas obrigatórias não reconhecidas: '
                + ', '.join(missing_required)
            )
        placeholders = ','.join('?' for _ in insert_columns)
        updates = [name for name in insert_columns if name != 'cache_key']
        update_sql = ','.join(f'{name}=excluded.{name}' for name in updates)
        sql = (f"INSERT INTO api_response_cache({','.join(insert_columns)}) "
               f"VALUES({placeholders}) ON CONFLICT(cache_key) DO UPDATE SET {update_sql}")
        connection.execute(sql, [values[name] for name in insert_columns])
        connection.commit()
    except sqlite3.Error as exc:
        app.logger.warning('Não foi possível persistir o cache da API %s: %s', provider, exc)
    finally:
        if connection is not None:
            connection.close()



def _snapshot_merge_valid(old, new):
    """Merge a successful snapshot without erasing last-known valid fields.

    Empty/null payload pieces are treated as missing data. A source must provide
    a non-empty, successful payload before it can replace a persisted value.
    Explicit numeric zero remains valid and is preserved.
    """
    if isinstance(old, dict) and isinstance(new, dict):
        merged = dict(old)
        for key, value in new.items():
            if key in ('summary_ideal_pct_cache', 'summary_buy_decision_cache'):
                # Null is meaningful for an unconfigured target or missing
                # valuation. Do not resurrect a decision from an older snapshot.
                merged[key] = value
            elif value is None or value == '' or value == [] or value == {}:
                continue
            elif key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
                merged[key] = _snapshot_merge_valid(merged[key], value)
            else:
                merged[key] = value
        return merged
    if new is None or new == '' or new == [] or new == {}:
        return old
    return new


def _reconcile_market_position_values(payload):
    """Keep every visible market balance tied to its displayed quote and quantity.

    Persistent dashboard snapshots can outlive a quote refresh. Reconcile each
    variable-income position before rendering or persisting it so an old
    institutional balance cannot disagree with the currently displayed quote.
    Fixed-income balances remain governed by their indexer/institutional logic.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get('itens'), list):
        return payload

    result = dict(payload)
    items = []
    for source in payload.get('itens') or []:
        if not isinstance(source, dict):
            continue
        item = dict(source)
        kind = str(item.get('tipo') or '').strip().lower()
        if kind != 'renda_fixa':
            try:
                quantity_raw = item.get('quantidade')
                quantity = (float(quantity_raw) if quantity_raw not in (None, '')
                            else float('nan'))
                price = float(item.get('preco_atual') or 0)
            except (TypeError, ValueError):
                quantity = price = float('nan')
            has_displayed_quote = bool(
                item.get('cotacao_referencia_disponivel')
                or item.get('cotacao_disponivel')
                or item.get('cotacao_desatualizada')
            )
            if (has_displayed_quote and math.isfinite(quantity) and quantity >= 0
                    and math.isfinite(price) and price > 0):
                item['valor_atual'] = round(quantity * price, 2)
        items.append(item)

    result['itens'] = items

    def nonnegative_amount(value):
        try:
            number = float(value or 0)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, number) if math.isfinite(number) else 0.0

    if isinstance(payload.get('resumo'), dict):
        invested_total = round(sum(
            nonnegative_amount(item.get('investido')) for item in items
        ), 2)
        current_total = round(sum(
            nonnegative_amount(item.get('valor_atual')) for item in items
        ), 2)
        summary = dict(payload.get('resumo') or {})
        summary.update({
            'investido': invested_total,
            'atual': current_total,
            'lucro': round(current_total - invested_total, 2),
            'lucro_pct': round((current_total / invested_total - 1) * 100, 2)
                          if invested_total else 0.0,
            'ativos': len(items),
        })
        result['resumo'] = summary
    if isinstance(payload.get('alocacao'), dict):
        allocation = {}
        for item in items:
            key = str(item.get('tipo') or 'outros')
            value = nonnegative_amount(item.get('valor_atual'))
            allocation[key] = round(allocation.get(key, 0.0) + value, 2)
        result['alocacao'] = allocation
    return result


def _wallet_snapshot_get(cache_key):
    """Read a durable last-valid snapshot from this user's active wallet DB."""
    connection = None
    try:
        connection = _api_cache_connection()
        row = connection.execute(
            'SELECT payload_json,updated_at,source FROM wallet_snapshot_cache WHERE cache_key=?',
            (str(cache_key),)
        ).fetchone()
        if not row:
            return None
        payload = json.loads(row[0] or '{}')
        if not isinstance(payload, dict):
            return None
        return {
            'payload': payload,
            'updated_at': float(row[1] or 0),
            'source': str(row[2] or '')
        }
    except (sqlite3.Error, ValueError, TypeError, OSError):
        return None
    finally:
        if connection is not None:
            connection.close()


def _wallet_snapshot_store(cache_key, payload, source=''):
    """Persist only successful snapshots; preserve every previously valid field."""
    if not isinstance(payload, dict) or payload.get('ok') is False or payload.get('erro'):
        return False
    if not payload:
        return False
    connection = None
    try:
        connection = _api_cache_connection()
        row = connection.execute(
            'SELECT payload_json FROM wallet_snapshot_cache WHERE cache_key=?',
            (str(cache_key),)
        ).fetchone()
        old = {}
        if row and row[0]:
            try:
                parsed = json.loads(row[0])
                if isinstance(parsed, dict):
                    old = parsed
            except (ValueError, TypeError):
                old = {}
        if str(cache_key) == 'dashboard':
            merged = dict(payload)
            # Reconcile per-asset values so a provider timeout cannot erase a
            # previously valid price, indicator or institutional balance.
            old_items = {str(item.get('ticker') or '').strip().upper(): item
                         for item in (old.get('itens') or []) if isinstance(item, dict) and item.get('ticker')}
            current_items = []
            for item in (payload.get('itens') or []):
                if not isinstance(item, dict):
                    continue
                ticker = str(item.get('ticker') or '').strip().upper()
                previous = old_items.get(ticker, {})
                current = _snapshot_merge_valid(previous, item) if previous else dict(item)
                previous_source = str(previous.get('valor_atual_origem') or previous.get('cotacao_origem') or '')
                previous_is_legacy_pluggy_balance = previous_source.startswith((
                    'Pluggy · saldo institucional',
                    'Pluggy · último saldo institucional',
                ))
                if previous_is_legacy_pluggy_balance:
                    # Clear every derived market field from the former incorrect
                    # Pluggy valuation, including explicit nulls from a no-quote
                    # refresh. The Pluggy balance is not a market quotation.
                    for field in (
                        'preco_atual', 'valor_atual', 'lucro', 'lucro_pct',
                        'variacao_valor', 'variacao_pct', 'cotacao_ultima_atualizacao',
                        'cotacao_ultima_consulta', 'cotacao_api_consultada', 'cotacao_referencia_disponivel',
                        'cotacao_disponivel', 'cotacao_desatualizada',
                        'rentabilidade_parcial', 'valor_atual_origem', 'cotacao_origem',
                    ):
                        if field in item:
                            current[field] = item[field]
                # Distinguish a retained quote from a fresh quote. Preserve old
                # valuations only when they were actual market-price snapshots.
                if previous and not previous_is_legacy_pluggy_balance and item.get('preco_atual') in (None, '') and previous.get('preco_atual') not in (None, ''):
                    # Keep the complete last valid market valuation, not the
                    # temporary cost-average fallback produced by a failed quote.
                    for field in ('preco_atual', 'valor_atual', 'lucro', 'lucro_pct',
                                  'variacao_valor', 'variacao_pct', 'pluggy_retorno_pct',
                                  'pluggy_retorno_valor', 'cotacao_ultima_atualizacao'):
                        if previous.get(field) not in (None, ''):
                            current[field] = previous[field]
                    current['cotacao_referencia_disponivel'] = bool(previous.get('cotacao_referencia_disponivel') or previous.get('cotacao_disponivel') or previous.get('cotacao_desatualizada'))
                    current['cotacao_disponivel'] = False
                    current['cotacao_desatualizada'] = True
                    current['rentabilidade_parcial'] = bool(previous.get('rentabilidade_parcial', False))
                    current['valor_atual_origem'] = 'Última cotação válida (cache persistente)'
                    current['cotacao_origem'] = 'Última cotação válida (cache persistente)'
                current_items.append(current)
            if isinstance(payload.get('itens'), list):
                merged['itens'] = current_items
                # Recompute totals from the reconciled asset values so the
                # dashboard total never falls to the cost-average fallback.
                invested_total = round(sum(float(item.get('investido') or 0) for item in current_items), 2)
                current_total = round(sum(float(item.get('valor_atual') or 0) for item in current_items), 2)
                summary = dict(merged.get('resumo') or {})
                summary.update({'investido': invested_total, 'atual': current_total,
                                'lucro': round(current_total - invested_total, 2),
                                'lucro_pct': round((current_total / invested_total - 1) * 100, 2) if invested_total else 0.0,
                                'ativos': len(current_items)})
                merged['resumo'] = summary
                allocation = {}
                for item in current_items:
                    key = str(item.get('tipo') or 'outros')
                    allocation[key] = round(allocation.get(key, 0.0) + float(item.get('valor_atual') or 0), 2)
                merged['alocacao'] = allocation
            # A newly computed summary remains authoritative when it is complete.
            # Empty history objects during asynchronous reconstruction are not.
            if payload.get('performance_history_pending'):
                for field in ('rentabilidade_historica', 'rentabilidade_por_tipo'):
                    if not payload.get(field) and old.get(field):
                        merged[field] = old[field]
            # Sidecars keep the variable datasets addressable by domain as well.
        else:
            merged = _snapshot_merge_valid(old, payload)
        if str(cache_key) == 'dashboard':
            merged = _reconcile_market_position_values(merged)
        encoded = json.dumps(merged, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        now = time.time()
        connection.execute(
            "INSERT INTO wallet_snapshot_cache(cache_key,payload_json,updated_at,source) VALUES(?,?,?,?) ON CONFLICT(cache_key) DO UPDATE SET payload_json=excluded.payload_json,updated_at=excluded.updated_at,source=excluded.source",
            (str(cache_key), encoded, now, str(source or ''))
        )
        connection.commit()
        return True
    except (sqlite3.Error, TypeError, ValueError, OSError) as exc:
        app.logger.warning('Não foi possível persistir o snapshot %s: %s', cache_key, exc)
        return False
    finally:
        if connection is not None:
            connection.close()

def _api_cache_delete(cache_key):
    """Remove a malformed cached response so it cannot hide a later valid reply."""
    connection = None
    try:
        connection = _api_cache_connection()
        connection.execute('DELETE FROM api_response_cache WHERE cache_key=?', (str(cache_key),))
        connection.commit()
    except sqlite3.Error as exc:
        app.logger.warning('Não foi possível invalidar uma resposta de cache inválida: %s', exc)
    finally:
        if connection is not None:
            connection.close()


def _provider_json_get(provider, url, params=None, headers=None, timeout=18,
                       cache_ttl=0, stale_ttl=None, expected_type=None, invalid_retries=2):
    """Fetch JSON through the common provider gate, cache, and Retry-After handling.

    HTTP 429/503/408/425 responses are not retried here: `_provider_get` persists
    the provider cooldown using the upstream Retry-After header. Only malformed
    successful JSON responses receive short local retries, after their bad cache
    entry is invalidated.
    """
    params = dict(params or {})
    headers = dict(headers or {})
    cache_key = _api_response_cache_key(provider, url, params, headers)
    try:
        retries = min(3, max(1, int(invalid_retries) + 1))
    except (TypeError, ValueError):
        retries = 3
    delays = (0.0, 0.35, 0.85)
    last_error = None
    for attempt in range(retries):
        if delays[attempt]:
            time.sleep(delays[attempt])
        response = _provider_get(
            provider, url, params=params, headers=headers, timeout=timeout,
            cache_ttl=cache_ttl, stale_ttl=stale_ttl
        )
        # Rate limits and upstream outages are surfaced immediately after
        # _provider_get persists the Retry-After cooldown or serves stale data.
        response.raise_for_status()
        try:
            payload = response.json()
        except (ValueError, TypeError) as exc:
            last_error = exc
            _api_cache_delete(cache_key)
            continue
        if expected_type is not None and not isinstance(payload, expected_type):
            last_error = ValueError(f'{provider} retornou JSON em formato inesperado')
            _api_cache_delete(cache_key)
            continue
        return payload, response
    raise ValueError(f'{provider} retornou JSON inválido após {retries} tentativa(s)') from last_error


_API_REQUEST_LOG_LOCK = threading.RLock()

def _commit_pending_pluggy_writes_before_request_log(provider):
    """Release the portfolio DB write lock before logging a Pluggy HTTP call.

    Pluggy synchronization imports data into the same SQLite file used by the
    request log. Without this commit, a sync could write an investment row and
    then wait for a separate connection to insert its API log entry, while its
    own uncommitted transaction held SQLite's single-writer lock.
    """
    if str(provider or '').lower() != 'pluggy' or not has_app_context():
        return False
    try:
        connection = g.get('db')
        if connection is not None and connection.in_transaction:
            connection.commit()
            return True
    except (sqlite3.Error, RuntimeError) as exc:
        app.logger.warning('Não foi possível concluir a gravação local antes da chamada Pluggy: %s', exc)
        raise
    return False


def _api_record_request(provider, endpoint, status_code=0):
    """Registra o consumo com retries curtos para contornar locks SQLite transitórios.


    Nunca libera a chamada externa quando o registro de segurança falha.
    """
    request_id = None
    last_error = None
    # A sincronização Pluggy precisa encerrar suas gravações pendentes antes
    # de usar outra conexão para registrar a chamada na mesma base SQLite.
    _commit_pending_pluggy_writes_before_request_log(provider)
    # Serializa writes locais e tenta novamente quando outro worker está gravando.
    with _API_REQUEST_LOG_LOCK:
        for attempt in range(4):
            connection = None
            try:
                connection = _api_cache_connection()
                connection.execute('PRAGMA busy_timeout=15000')
                cursor = connection.execute(
                    'INSERT INTO api_request_log(provider,endpoint,requested_at,status_code) VALUES(?,?,?,?)',
                    (provider, endpoint, time.time(), int(status_code or 0))
                )
                connection.commit()
                request_id = int(cursor.lastrowid)
                last_error = None
                break
            except sqlite3.OperationalError as exc:
                last_error = exc
                # Retry only transient locking/busy errors; other errors fail closed.
                message = str(exc).lower()
                if not any(term in message for term in ('locked', 'busy')) or attempt >= 3:
                    break
                time.sleep(0.08 * (attempt + 1))
            except sqlite3.Error as exc:
                last_error = exc
                break
            finally:
                if connection is not None:
                    connection.close()
    if last_error is not None:
        app.logger.warning('Não foi possível registrar consumo da API %s (endpoint %s): %s',
                         provider, str(endpoint)[:80], last_error)
    return request_id


def _api_update_request_status(request_id, status_code):
    if not request_id:
        return
    connection = None
    try:
        connection = _api_cache_connection()
        connection.execute('UPDATE api_request_log SET status_code=? WHERE id=?', (int(status_code or 0), request_id))
        connection.commit()
    except sqlite3.Error:
        pass
    finally:
        if connection is not None:
            connection.close()


def _cached_http_response(payload, url, status_code=200, stale=False, fetched_at=None):
    response = requests.Response()
    response.status_code = int(status_code)
    response._content = bytes(payload)
    response._content_consumed = True
    response.url = str(url)
    response.reason = 'OK' if status_code == 200 else 'Cached response'
    response.headers['Content-Type'] = 'application/json; charset=utf-8'
    response.headers['X-LonelyWallet-Cache'] = 'stale' if stale else 'hit'
    if fetched_at:
        try:
            response.headers['X-LonelyWallet-Fetched-At'] = datetime.fromtimestamp(
                float(fetched_at), TZ
            ).isoformat(timespec='seconds')
        except (TypeError, ValueError, OverflowError, OSError):
            pass
    return response


def _retry_after_seconds(value, default=60, minimum=60, maximum=2_147_483_647, now=None):
    """Parse Retry-After as delay-seconds or an HTTP-date (RFC 7231).

    Invalid/missing headers use a conservative default. Returned values are
    whole seconds; a high safety ceiling prevents overflow without shortening
    realistic provider-mandated retry windows.
    """
    try:
        fallback = max(1, int(default))
    except (TypeError, ValueError, OverflowError):
        fallback = 60
    try:
        lower = max(1, int(minimum))
    except (TypeError, ValueError, OverflowError):
        lower = 1
    try:
        upper = max(lower, int(maximum))
    except (TypeError, ValueError, OverflowError):
        upper = max(lower, 21600)

    if value is None:
        return min(upper, max(lower, fallback))
    raw = str(value).strip()
    if not raw:
        return min(upper, max(lower, fallback))

    seconds = None
    try:
        numeric = float(raw)
        if math.isfinite(numeric):
            seconds = math.ceil(numeric)
    except (TypeError, ValueError, OverflowError):
        seconds = None

    if seconds is None:
        try:
            retry_at = parsedate_to_datetime(raw)
            if retry_at is None:
                raise ValueError('data HTTP inválida')
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            current = now or datetime.now(timezone.utc)
            if current.tzinfo is None:
                current = current.replace(tzinfo=timezone.utc)
            seconds = math.ceil((retry_at.astimezone(timezone.utc) - current.astimezone(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError, IndexError):
            seconds = fallback

    return min(upper, max(lower, int(seconds)))


def _synthetic_api_response(status_code, message, url, retry_after=None):
    response = requests.Response()
    response.status_code = int(status_code)
    response._content = json.dumps({'error': message}, ensure_ascii=False).encode('utf-8')
    response._content_consumed = True
    response.url = str(url)
    response.reason = 'Rate limit protection'
    response.headers['Content-Type'] = 'application/json; charset=utf-8'
    if retry_after:
        response.headers['Retry-After'] = str(retry_after)
    return response


def _provider_set_cooldown(provider, seconds, status_code, reason):
    """Pausa temporariamente chamadas após falhas transitórias, sem armazenar dados sensíveis."""
    connection = None
    try:
        now = time.time()
        connection = _api_cache_connection()
        connection.execute(
            """INSERT INTO api_provider_state(provider,cooldown_until,last_status_code,last_error)
               VALUES(?,?,?,?) ON CONFLICT(provider) DO UPDATE SET
               cooldown_until=MAX(api_provider_state.cooldown_until,excluded.cooldown_until),
               last_status_code=excluded.last_status_code,last_error=excluded.last_error""",
            (provider, now + max(1, int(seconds)), int(status_code or 0), str(reason or 'temporarily_unavailable')[:120])
        )
        connection.commit()
    except sqlite3.Error:
        pass
    finally:
        if connection is not None:
            connection.close()


def _provider_get(provider, url, params=None, headers=None, timeout=12, cache_ttl=0, stale_ttl=None,
                  budgeted=False):
    """GET cacheado em SQLite; `budgeted` é ignorado por compatibilidade antiga."""
    params = dict(params or {})
    headers = dict(headers or {})
    endpoint = str(url).split('?', 1)[0]
    cache_key = _api_response_cache_key(provider, url, params, headers)
    now = time.time()
    cached = _api_cache_row(cache_key)
    if cached and cached['expires_at'] > now:
        _api_cache_record_hit(provider, stale=False)
        return _cached_http_response(cached['payload'], url, cached['status_code'], stale=False, fetched_at=cached.get('fetched_at'))

    lock = BRAPI_REQUEST_LOCK if provider == 'brapi' else _PROVIDER_REQUEST_LOCKS.setdefault(provider, threading.RLock())
    with lock:
        now = time.time()
        cached = _api_cache_row(cache_key)
        if cached and cached['expires_at'] > now:
            _api_cache_record_hit(provider, stale=False)
            return _cached_http_response(cached['payload'], url, cached['status_code'], stale=False, fetched_at=cached.get('fetched_at'))

        stale_ttl = float(stale_ttl if stale_ttl is not None else max(cache_ttl * 4, 24 * 3600))
        # `budgeted` é mantido apenas por compatibilidade com chamadas antigas;
        # nenhuma cota local pode bloquear a chamada ao provedor.

        connection = None
        try:
            connection = _api_cache_connection()
            state = connection.execute(
                'SELECT cooldown_until FROM api_provider_state WHERE provider=?', (provider,)
            ).fetchone()
            cooldown_until = float(state[0] or 0) if state else 0
        except sqlite3.Error:
            cooldown_until = 0
        finally:
            if connection is not None:
                connection.close()
        if cooldown_until > now:
            if cached and cached['stale_until'] > now:
                _api_cache_record_hit(provider, stale=True)
                return _cached_http_response(cached['payload'], url, cached['status_code'], stale=True, fetched_at=cached.get('fetched_at'))
            return _synthetic_api_response(429, f'Consultas ao provedor {provider} pausadas temporariamente após limite de requisições.', url, retry_after=max(1, int(cooldown_until - now)))

        try:
            _provider_wait_for_gap(provider)
        except ValueError as exc:
            return _synthetic_api_response(429, str(exc), url, retry_after=60)
        except sqlite3.Error:
            if provider == 'pluggy':
                return _synthetic_api_response(503, 'Não foi possível validar o intervalo seguro de consultas; a chamada Pluggy foi bloqueada.', url, retry_after=60)
            # For quote/dividend providers, a temporary local logging problem
            # must not create an artificial outage. Their real HTTP limits remain
            # enforced through provider responses (429/Retry-After).
        request_id = _api_record_request(provider, endpoint, 0)
        if provider == 'pluggy' and not request_id:
            if cached and cached['stale_until'] > now:
                _api_cache_record_hit(provider, stale=True)
                return _cached_http_response(cached['payload'], url, cached['status_code'], stale=True, fetched_at=cached.get('fetched_at'))
            return _synthetic_api_response(503, 'Não foi possível registrar o consumo da API com segurança; a chamada externa foi bloqueada.', url, retry_after=300)
        try:
            with EXTERNAL_HTTP_REQUEST_LOCK:
                response = requests.get(url, params=params, headers=headers, timeout=timeout)
        except requests.RequestException:
            _api_update_request_status(request_id, 0)
            _provider_set_cooldown(provider, 30, 0, 'network_error')
            if cached and cached['stale_until'] > now:
                _api_cache_record_hit(provider, stale=True)
                return _cached_http_response(cached['payload'], url, cached['status_code'], stale=True, fetched_at=cached.get('fetched_at'))
            raise

        _api_update_request_status(request_id, response.status_code)
        if response.status_code == 429:
            retry_after = response.headers.get('Retry-After')
            cooldown_seconds = _retry_after_seconds(retry_after, default=60, minimum=60, maximum=2_147_483_647)
            try:
                detail = response.json()
                message = json.dumps(detail, ensure_ascii=False).lower()
            except (ValueError, TypeError):
                message = (response.text or '').lower()
            if provider == 'brapi' and any(word in message for word in ('quota', 'monthly', 'plano', 'plan limit')):
                cooldown_seconds = max(cooldown_seconds, 6 * 3600)
            connection = None
            try:
                connection = _api_cache_connection()
                connection.execute(
                    '''INSERT INTO api_provider_state(provider,cooldown_until,last_status_code,last_error)
                       VALUES(?,?,?,?) ON CONFLICT(provider) DO UPDATE SET cooldown_until=excluded.cooldown_until,
                       last_status_code=excluded.last_status_code,last_error=excluded.last_error''',
                    (provider, time.time() + cooldown_seconds, 429, message[:300])
                )
                connection.commit()
            except sqlite3.Error:
                pass
            finally:
                if connection is not None:
                    connection.close()
            if cached and cached['stale_until'] > now:
                _api_cache_record_hit(provider, stale=True)
                return _cached_http_response(cached['payload'], url, cached['status_code'], stale=True, fetched_at=cached.get('fetched_at'))
        elif response.status_code in (408, 425) or response.status_code >= 500:
            retry_header = response.headers.get('Retry-After')
            cooldown_seconds = _retry_after_seconds(retry_header, default=30, minimum=1, maximum=2_147_483_647) if retry_header else 30
            reason = 'upstream_timeout' if response.status_code in (408, 425) else 'upstream_5xx'
            _provider_set_cooldown(provider, cooldown_seconds, response.status_code, reason)
            if cached and cached['stale_until'] > now:
                _api_cache_record_hit(provider, stale=True)
                return _cached_http_response(cached['payload'], url, cached['status_code'], stale=True, fetched_at=cached.get('fetched_at'))
        elif 200 <= response.status_code < 300:
            fetched_at = time.time()
            _api_cache_store(cache_key, provider, endpoint, response.content, response.status_code, cache_ttl, stale_ttl)
            response.headers['X-LonelyWallet-Fetched-At'] = datetime.fromtimestamp(
                fetched_at, TZ
            ).isoformat(timespec='seconds')
        return response


BRAPI_ACCOUNT_USAGE_CACHE_KEY = 'brapi-account-usage:v1'
BRAPI_ACCOUNT_USAGE_CACHE_TTL_SECONDS = 6 * 60 * 60
BRAPI_QUOTE_BUDGET_SHARE = 0.70
BRAPI_PLAN_MARKET_DELAYS = {
    'free': 30 * 60,
    'startup': 15 * 60,
    'pro': 5 * 60,
    'business': 5 * 60,
}


def _brapi_account_usage_snapshot():
    """Read the authenticated BRAPI plan and remaining quota, cached durably for six hours."""
    token = _brapi_token()
    if not token:
        return {
            'usage': {'planName': 'free', 'planLimit': 1000, 'currentUsage': 0,
                      'remainingUsage': None, 'usageWindow': {}},
            'token_configured': False,
            'assumed': True,
        }

    fingerprint = hashlib.sha256(token.encode('utf-8')).hexdigest()[:20]
    cached = _wallet_snapshot_get(BRAPI_ACCOUNT_USAGE_CACHE_KEY)
    cached_payload = cached.get('payload') if cached and isinstance(cached.get('payload'), dict) else {}
    matching_cache = cached_payload.get('token_fingerprint') == fingerprint
    if (matching_cache and
            time.time() - float(cached.get('updated_at') or 0) < BRAPI_ACCOUNT_USAGE_CACHE_TTL_SECONDS):
        payload = dict(cached_payload)
        payload['usage'] = _brapi_usage_adjust_local_requests(
            payload.get('usage') or {}, float(cached.get('updated_at') or 0)
        )
        return payload

    try:
        response = _brapi_get(
            'https://brapi.dev/api/v2/user/usage',
            headers={'Authorization': f'Bearer {token}'},
            timeout=10,
            cache_ttl=BRAPI_ACCOUNT_USAGE_CACHE_TTL_SECONDS,
            stale_ttl=24 * 60 * 60,
        )
        response.raise_for_status()
        usage = response.json().get('usage')
        if not isinstance(usage, dict):
            raise ValueError('A BRAPI não retornou o objeto de uso da conta.')
        payload = {
            'usage': usage,
            'token_fingerprint': fingerprint,
            'token_configured': True,
            'assumed': False,
        }
        _wallet_snapshot_store(
            BRAPI_ACCOUNT_USAGE_CACHE_KEY, payload,
            source='brapi · plano e consumo da conta'
        )
        cached_after_write = _wallet_snapshot_get(BRAPI_ACCOUNT_USAGE_CACHE_KEY) or {}
        saved = cached_after_write.get('payload') if isinstance(cached_after_write, dict) else payload
        saved = dict(saved or payload)
        saved['usage'] = _brapi_usage_adjust_local_requests(
            saved.get('usage') or usage,
            float(cached_after_write.get('updated_at') or time.time())
        )
        return saved
    except Exception as exc:
        # Keep the last verified plan when the usage endpoint is temporarily
        # unavailable. A failed usage check must not trigger aggressive polling.
        if matching_cache:
            # First account for every local request made since the last verified
            # usage read. Then refresh the six-hour retry timestamp. This avoids
            # losing already-consumed quota when the usage endpoint is down.
            prior_updated_at = float(cached.get('updated_at') or time.time())
            payload = dict(cached_payload)
            payload['usage'] = _brapi_usage_adjust_local_requests(
                payload.get('usage') or {}, prior_updated_at
            )
            _wallet_snapshot_store(
                BRAPI_ACCOUNT_USAGE_CACHE_KEY, payload,
                source='brapi · último plano válido'
            )
            refreshed = _wallet_snapshot_get(BRAPI_ACCOUNT_USAGE_CACHE_KEY) or {}
            result = dict(refreshed.get('payload') or payload)
            result['usage'] = _brapi_usage_adjust_local_requests(
                result.get('usage') or {},
                float(refreshed.get('updated_at') or time.time())
            )
            app.logger.debug('Uso da conta brapi indisponível; mantendo o último plano válido: %s', safe_error_text(exc, 120))
            return result

        now = datetime.now(TZ)
        fallback = {
            'usage': {
                'planName': 'free', 'planLimit': 1000, 'currentUsage': 0,
                'remainingUsage': 1000,
                'usageWindow': {
                    'type': 'rolling-30d',
                    'start': now.isoformat(timespec='seconds'),
                    'end': (now + timedelta(days=30)).isoformat(timespec='seconds'),
                    'availableAt': None,
                },
                'subscriptionPeriod': {'start': None, 'end': None},
            },
            'token_fingerprint': fingerprint,
            'token_configured': True,
            'assumed': True,
        }
        _wallet_snapshot_store(
            BRAPI_ACCOUNT_USAGE_CACHE_KEY, fallback,
            source='brapi · política conservadora de plano gratuito'
        )
        return fallback


def _brapi_usage_adjust_local_requests(usage, snapshot_updated_at):
    """Subtract BRAPI calls made by this wallet after its last usage snapshot."""
    result = dict(usage or {})
    remaining = result.get('remainingUsage')
    if remaining is None:
        return result
    try:
        remaining = max(0, int(remaining))
    except (TypeError, ValueError):
        return result
    connection = None
    try:
        connection = _api_cache_connection()
        row = connection.execute(
            'SELECT COUNT(*) FROM api_request_log WHERE provider=? AND requested_at>?',
            ('brapi', float(snapshot_updated_at or 0))
        ).fetchone()
        local_calls = int(row[0] or 0) if row else 0
        result['remainingUsage'] = max(0, remaining - local_calls)
    except sqlite3.Error:
        # Do not guess away quota. The 30% reserve below covers calls that
        # cannot be observed in this wallet's local request log.
        result['remainingUsage'] = max(0, int(remaining * (1 - BRAPI_QUOTE_BUDGET_SHARE)))
        result['_local_usage_unavailable'] = True
    finally:
        if connection is not None:
            connection.close()
    return result


def _brapi_usage_datetime(value, fallback=None):
    try:
        parsed = datetime.fromisoformat(str(value or '').strip().replace('Z', '+00:00'))
        return parsed.replace(tzinfo=TZ) if parsed.tzinfo is None else parsed.astimezone(TZ)
    except (TypeError, ValueError, OverflowError):
        return fallback


def _brapi_quote_cache_ttl_for_usage(usage, asset_count=1, now=None, token_configured=True):
    """Choose the shortest refresh cache that respects plan delay and remaining monthly quota."""
    usage = usage if isinstance(usage, dict) else {}
    plan = str(usage.get('planName') or 'free').strip().lower()
    minimum_delay = BRAPI_PLAN_MARKET_DELAYS.get(plan, BRAPI_PLAN_MARKET_DELAYS['free'])
    if not token_configured:
        return minimum_delay

    try:
        remaining = usage.get('remainingUsage')
        if remaining is None:
            limit = int(usage.get('planLimit') or 0)
            consumed = int(usage.get('currentUsage') or 0)
            remaining = max(0, limit - consumed) if limit > 0 else None
        else:
            remaining = max(0, int(remaining))
    except (TypeError, ValueError):
        remaining = None
    if remaining is None:
        return minimum_delay

    current = now or datetime.now(TZ)
    if current.tzinfo is None:
        current = current.replace(tzinfo=TZ)
    window = usage.get('usageWindow') if isinstance(usage.get('usageWindow'), dict) else {}
    end = _brapi_usage_datetime(
        window.get('end'),
        _brapi_usage_datetime(
            (usage.get('subscriptionPeriod') or {}).get('end')
            if isinstance(usage.get('subscriptionPeriod'), dict) else None,
            current + timedelta(days=30)
        )
    )
    remaining_window = max(0.0, (end - current).total_seconds())
    if remaining <= 0:
        available_at = _brapi_usage_datetime(window.get('availableAt'), end)
        wait = max(0.0, (available_at - current).total_seconds())
        return max(minimum_delay, int(math.ceil(wait or 24 * 60 * 60)))

    # Estimate B3 trading time left in the quota window, not 24-hour wall time.
    # 6.5 hours/day and five sessions/week are conservative for the cash market.
    trading_seconds = remaining_window * (5 / 7) * (6.5 / 24)
    budgeted_quote_calls = max(1, int(math.floor(remaining * BRAPI_QUOTE_BUDGET_SHARE)))
    positions = max(1, int(asset_count or 1))
    quota_interval = int(math.ceil(trading_seconds * positions / budgeted_quote_calls))
    return max(minimum_delay, quota_interval)


def _brapi_market_asset_count():
    """Count active market positions without making any external request."""
    fixed_types = ('renda_fixa', 'tesouro', 'tesouro_direto', 'fundos', 'fundos_de_investimento')
    try:
        rows = db().execute(
            "SELECT ticker FROM operacoes WHERE status='executada' AND LOWER(tipo) NOT IN (?,?,?,?,?) "
            "UNION SELECT s.ticker FROM pluggy_position_snapshots s "
            "JOIN pluggy_items i ON i.item_id=s.item_id WHERE i.active=1 "
            "AND LOWER(s.asset_type) NOT IN (?,?,?,?,?) "
            "UNION SELECT ticker FROM saldos_importados WHERE data_base=(SELECT MAX(data_base) FROM saldos_importados)",
            (*fixed_types, *fixed_types)
        ).fetchall()
        return max(1, len({str(row[0] or '').strip().upper() for row in rows if str(row[0] or '').strip()}))
    except (sqlite3.Error, RuntimeError):
        return 1


def _brapi_portfolio_quote_cache_ttl(ticker=None):
    usage_snapshot = _brapi_account_usage_snapshot()
    usage = usage_snapshot.get('usage') if isinstance(usage_snapshot, dict) else {}
    return _brapi_quote_cache_ttl_for_usage(
        usage,
        asset_count=_brapi_market_asset_count(),
        token_configured=bool(usage_snapshot.get('token_configured')),
    )


def _brapi_market_cache_ttl():
    """Return the quote delay allowed by the authenticated BRAPI plan; history caches stay separate."""
    now = datetime.now(TZ)
    if now.weekday() < 5 and MARKET_OPEN <= now.time() <= MARKET_CLOSE:
        usage_snapshot = _brapi_account_usage_snapshot()
        usage = usage_snapshot.get('usage') if isinstance(usage_snapshot, dict) else {}
        plan = str((usage or {}).get('planName') or 'free').strip().lower()
        return BRAPI_PLAN_MARKET_DELAYS.get(plan, BRAPI_PLAN_MARKET_DELAYS['free'])
    return 12 * 60 * 60


def _brapi_get(url, params=None, headers=None, timeout=12, cache_ttl=None, stale_ttl=None):
    if cache_ttl is None:
        lowered = str(url).lower()
        if '/dividends' in lowered:
            cache_ttl = 12 * 3600
        elif '/historical' in lowered:
            cache_ttl = 24 * 3600
        elif '/quote/list' in lowered:
            cache_ttl = 6 * 3600
        elif '/user/usage' in lowered:
            cache_ttl = 15 * 60
        else:
            cache_ttl = _brapi_market_cache_ttl()
    if stale_ttl is None:
        stale_ttl = 7 * 86400 if cache_ttl <= 12 * 3600 else 30 * 86400
    return _provider_get('brapi', url, params=params, headers=headers, timeout=timeout,
                         cache_ttl=float(cache_ttl), stale_ttl=float(stale_ttl), budgeted=True)


def _api_cache_cleanup():
    global _API_CACHE_LAST_CLEANUP
    now = time.time()
    if now - _API_CACHE_LAST_CLEANUP < 3600:
        return
    if not _API_CACHE_CLEANUP_LOCK.acquire(blocking=False):
        return
    connection = None
    try:
        connection = _api_cache_connection()
        connection.execute('DELETE FROM api_response_cache WHERE stale_until<?', (now,))
        connection.execute('DELETE FROM api_request_log WHERE requested_at<?', (now - 40 * 86400,))
        connection.commit()
        _API_CACHE_LAST_CLEANUP = now
    except sqlite3.Error as exc:
        app.logger.debug('Limpeza do cache de APIs adiada: %s', exc)
    finally:
        if connection is not None:
            connection.close()
        _API_CACHE_CLEANUP_LOCK.release()


def _api_usage_snapshot():
    """Return observed request/cache statistics without imposing local quotas."""
    connection = None
    cache_entries = 0
    fresh_hits = stale_hits = 0
    last_request = None
    providers = {}
    requests_brapi = 0
    try:
        connection = _api_cache_connection()
        cache_entries = int(connection.execute(
            'SELECT COUNT(*) FROM api_response_cache WHERE provider=?', ('brapi',)
        ).fetchone()[0])
        row = connection.execute(
            'SELECT COUNT(*),MAX(requested_at) FROM api_request_log WHERE provider=? AND requested_at>=?',
            ('brapi', time.time() - 30 * 86400)
        ).fetchone()
        requests_brapi = int(row[0] or 0)
        last_request = float(row[1]) if row[1] else None
        stats = connection.execute(
            'SELECT fresh_hits,stale_hits FROM api_cache_stats WHERE provider=?', ('brapi',)
        ).fetchone()
        if stats:
            fresh_hits, stale_hits = int(stats[0] or 0), int(stats[1] or 0)
        rows = connection.execute(
            'SELECT provider,COUNT(*),MAX(requested_at) FROM api_request_log WHERE requested_at>=? GROUP BY provider',
            (time.time() - 30 * 86400,)
        ).fetchall()
        providers = {
            str(row[0]): {'requests_last_30_days': int(row[1] or 0),
                          'last_request_epoch': float(row[2]) if row[2] else None}
            for row in rows
        }
    except sqlite3.Error:
        pass
    finally:
        if connection is not None:
            connection.close()
    return {
        'provider': 'brapi', 'window_days': 30,
        'requests_last_30_days': requests_brapi,
        'local_budget': None, 'remaining_local_budget': None,
        'budget_enabled': False, 'provider_budgets': {},
        'cache_entries': cache_entries, 'cache_hits': fresh_hits,
        'stale_cache_hits': stale_hits, 'last_request_epoch': last_request,
        'providers': providers,
        'note': 'Somente estatísticas desta instalação. Não existem cotas artificiais locais; limites e pausas seguem as respostas e regras reais de cada provedor.'
    }



@app.after_request
def security_headers(response):
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
    response.headers.setdefault('Content-Security-Policy', "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'self'; form-action 'self'; img-src 'self' data: blob: https://icons.brapi.dev; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; font-src 'self' data:")
    return response


def db():
    context = _active_wallet_context()
    if context:
        _assert_wallet_context_not_deleting(context)
    if 'db' not in g:
        database_path = active_db_path()
        os.makedirs(os.path.dirname(database_path) or '.', exist_ok=True)
        g.db = sqlite3.connect(database_path, timeout=15)
        try:
            os.chmod(database_path, 0o600)
        except OSError:
            app.logger.warning('Não foi possível restringir as permissões do banco financeiro ativo.')
        g.db.execute('PRAGMA busy_timeout=15000')
        g.db.execute('PRAGMA synchronous=NORMAL')
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys=ON')
    return g.db


def token_db():
    context = _active_wallet_context()
    if context:
        _assert_wallet_context_not_deleting(context)
    if 'token_db' not in g:
        os.makedirs(os.path.dirname(active_token_db_path()) or '.', exist_ok=True)
        token_path = active_token_db_path()
        g.token_db = sqlite3.connect(token_path, timeout=15)
        try:
            os.chmod(token_path, 0o600)
        except OSError:
            app.logger.warning('Não foi possível restringir as permissões do banco de credenciais ativo.')
        g.token_db.execute('PRAGMA busy_timeout=15000')
        g.token_db.row_factory = sqlite3.Row
    return g.token_db


@app.teardown_appcontext
def close_db(_):
    con = g.pop('db', None)
    if con:
        con.close()
    secrets = g.pop('token_db', None)
    if secrets:
        secrets.close()
    context_token = g.pop('_wallet_context_token', None)
    if context_token is not None:
        try:
            ACTIVE_WALLET_CONTEXT.reset(context_token)
        except (ValueError, RuntimeError):
            pass


def migrate_legacy_database(source_path, destination_path):
    """Copy a legacy SQLite database consistently, validate it, then publish atomically."""
    source = Path(source_path)
    destination = Path(destination_path)
    if source.resolve() == destination.resolve() or destination.exists() or not source.exists():
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f'.{destination.name}.migration-', suffix='.tmp', dir=str(destination.parent))
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        # Use SQLite's online backup API so committed WAL pages are included.
        src = sqlite3.connect(sqlite_readonly_uri(source), uri=True, timeout=30)
        dst = sqlite3.connect(str(temporary), timeout=30)
        try:
            src.backup(dst, pages=256, sleep=0.05)
            check = dst.execute('PRAGMA integrity_check').fetchone()
            if not check or str(check[0]).lower() != 'ok':
                raise RuntimeError(f'Banco legado inválido: {check[0] if check else "sem resultado"}')
            dst.commit()
        finally:
            dst.close()
            src.close()
        # Reopen and explicitly close the published snapshot before replacement.
        verify = sqlite3.connect(sqlite_readonly_uri(temporary), uri=True, timeout=30)
        try:
            check = verify.execute('PRAGMA integrity_check').fetchone()
            if not check or str(check[0]).lower() != 'ok':
                raise RuntimeError(f'Banco temporário inválido: {check[0] if check else "sem resultado"}')
        finally:
            verify.close()
        os.replace(temporary, destination)
        return True
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def prepare_database_files():
    os.makedirs(os.path.dirname(active_db_path()) or '.', exist_ok=True)
    wallet_context = _active_wallet_context()
    # The legacy carteira.db is a one-time migration source for the original
    # default wallet only. Never seed a new wallet or another user's database
    # from that legacy portfolio when init_db() prepares its schema.
    may_migrate_legacy = not wallet_context or wallet_context.get('storage_key') == 'legacy'
    if may_migrate_legacy and os.path.abspath(active_db_path()) != os.path.abspath(LEGACY_DB_PATH):
        migrate_legacy_database(LEGACY_DB_PATH, active_db_path())
    os.makedirs(os.path.dirname(active_token_db_path()) or '.', exist_ok=True)
    con = sqlite3.connect(active_token_db_path(), timeout=15)
    try:
        os.chmod(active_token_db_path(), 0o600)
    except OSError:
        app.logger.warning('Não foi possível restringir as permissões do banco de credenciais.')
    con.execute('PRAGMA busy_timeout=15000')
    con.execute('''CREATE TABLE IF NOT EXISTS app_auth (
        id INTEGER PRIMARY KEY CHECK(id=1), pin_salt TEXT NOT NULL, pin_hash TEXT NOT NULL,
        failed_attempts INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0, updated_at TEXT NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 1
    )''')
    auth_cols = {row[1] for row in con.execute('PRAGMA table_info(app_auth)').fetchall()}
    if 'enabled' not in auth_cols: con.execute('ALTER TABLE app_auth ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1')
    con.execute('''CREATE TABLE IF NOT EXISTS auth_attempts (
        client_ip TEXT PRIMARY KEY, failed_attempts INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
    )''')
    con.execute('''CREATE TABLE IF NOT EXISTS api_credentials (
        provider TEXT PRIMARY KEY, token_encrypted TEXT NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL
    )''')
    con.commit()
    con.close()


def migrate_api_credentials():
    if not os.path.exists(active_db_path()):
        return
    assets = sqlite3.connect(active_db_path())
    assets.row_factory = sqlite3.Row
    try:
        exists = assets.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='api_credentials'").fetchone()
        if not exists:
            return
        rows = assets.execute('SELECT provider,token_encrypted,enabled,updated_at FROM api_credentials').fetchall()
        if rows:
            secrets = sqlite3.connect(active_token_db_path())
            secrets.executemany(
                "INSERT INTO api_credentials(provider,token_encrypted,enabled,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(provider) DO UPDATE SET token_encrypted=excluded.token_encrypted, "
                "enabled=excluded.enabled,updated_at=excluded.updated_at "
                "WHERE COALESCE(excluded.updated_at,'') > COALESCE(api_credentials.updated_at,'')",
                [(r['provider'],r['token_encrypted'],r['enabled'],r['updated_at']) for r in rows]
            )
            secrets.commit()
            secrets.close()
        assets.execute('DELETE FROM api_credentials')
        assets.commit()
    finally:
        assets.close()


def _migrate_api_response_cache_schema(connection):
    """Migrate both current and legacy cache layouts without dropping rows.

    Some deployed databases have ``payload_json TEXT NOT NULL`` while newer
    code writes ``payload BLOB``. Keep both representations synchronized so
    legacy NOT NULL constraints are satisfied and either layout remains readable.
    """
    columns = {row[1] for row in connection.execute('PRAGMA table_info(api_response_cache)').fetchall()}
    additions = {
        'endpoint': "TEXT NOT NULL DEFAULT ''",
        'payload': "BLOB NOT NULL DEFAULT X''",
        'payload_json': "TEXT NOT NULL DEFAULT ''",
        'status_code': 'INTEGER NOT NULL DEFAULT 200',
        'fetched_at': 'REAL NOT NULL DEFAULT 0',
        'cached_at': 'REAL NOT NULL DEFAULT 0',
        'expires_at': 'REAL NOT NULL DEFAULT 0',
        'stale_until': 'REAL NOT NULL DEFAULT 0',
    }
    for name, definition in additions.items():
        if name not in columns:
            connection.execute(f'ALTER TABLE api_response_cache ADD COLUMN {name} {definition}')
            columns.add(name)
    # Backfill the newly-added representation both ways. Existing rows remain
    # valid cache candidates when they contain a legacy JSON response body.
    connection.execute("""UPDATE api_response_cache
        SET payload=CAST(payload_json AS BLOB)
        WHERE (payload IS NULL OR length(payload)=0)
          AND payload_json IS NOT NULL AND payload_json<>''""")
    connection.execute("""UPDATE api_response_cache
        SET payload_json=CAST(payload AS TEXT)
        WHERE (payload_json IS NULL OR payload_json='')
          AND payload IS NOT NULL AND length(payload)>0""")
    # Keep both timestamp conventions synchronized across legacy layouts.
    if 'cached_at' in columns and 'fetched_at' in columns:
        connection.execute("UPDATE api_response_cache SET fetched_at=cached_at WHERE COALESCE(fetched_at,0)=0 AND COALESCE(cached_at,0)>0")
        connection.execute("UPDATE api_response_cache SET cached_at=fetched_at WHERE COALESCE(cached_at,0)=0 AND COALESCE(fetched_at,0)>0")
    return columns



def _migrate_unconfirmed_proventos_api_status(connection):
    """Reset legacy API-paid forecasts unless a real Pluggy receipt backs them.

    A row in ``pluggy_imported_events`` is not sufficient by itself: it must
    reference an existing income target and a persisted investment transaction
    with the same external ID, ticker and compatible date. Gross, amount and net
    values from the original Pluggy payload are considered because JCP
    withholding and provider field variants can make them differ.
    The forecast is retained; only its stale status is reset.
    """
    forecasts = connection.execute(
        """SELECT event_key,ticker,tipo_evento,data_pagamento,valor_total,data_com
           FROM proventos_api WHERE lower(trim(COALESCE(status,'')))='pago'"""
    ).fetchall()
    reset_count = 0
    for forecast in forecasts:
        event_key, ticker, event_type, payment_date, expected_amount, forecast_record_date = tuple(forecast)
        symbol = str(ticker or '').strip().upper()
        try:
            expected_amount = abs(float(expected_amount or 0))
        except (TypeError, ValueError):
            expected_amount = 0.0
        if not symbol or not payment_date or not math.isfinite(expected_amount) or expected_amount <= 0:
            candidates = []
        else:
            candidates = connection.execute(
                """SELECT pe.external_id,pe.event_date,pe.amount AS event_amount,tx.ticker,
                          tx.transaction_date,tx.amount AS transaction_amount,tx.movement_type,tx.description,tx.raw_json
                   FROM pluggy_imported_events pe
                   JOIN pluggy_investment_transactions tx ON tx.transaction_id=pe.external_id
                   JOIN proventos p ON p.id=pe.target_id
                   WHERE pe.event_type='provento'
                     AND pe.target_id IS NOT NULL
                     AND NULLIF(TRIM(COALESCE(pe.external_id,'')),'') IS NOT NULL
                     AND COALESCE(pe.import_state,'') IN ('imported','matched_existing')
                     AND COALESCE(tx.import_state,'') IN ('imported_provento','matched_existing')
                     AND UPPER(pe.ticker)=?
                     AND UPPER(tx.ticker)=UPPER(pe.ticker)
                     AND UPPER(p.ticker)=UPPER(pe.ticker)
                     AND date(pe.event_date) BETWEEN date(?,'-1 day') AND date(?,'+1 day')
                     AND date(tx.transaction_date)=date(pe.event_date)""",
                (symbol, payment_date, payment_date)
            ).fetchall()

        matched = False
        for candidate in candidates:
            row = dict(candidate) if hasattr(candidate, 'keys') else dict(zip(
                ('external_id','event_date','event_amount','ticker','transaction_date',
                 'transaction_amount','movement_type','description','raw_json'), candidate
            ))
            values = [row.get('event_amount'), row.get('transaction_amount')]
            try:
                raw_movement = json.loads(row.get('raw_json') or '{}') if isinstance(row.get('raw_json'), str) else {}
            except (TypeError, ValueError):
                raw_movement = {}
            if isinstance(raw_movement, dict):
                values.extend(raw_movement.get(key) for key in ('grossAmount','amount','netAmount'))
                pluggy_record_date = ''
                for record_key in ('recordDate', 'lastDatePrior', 'referenceDate', 'exDate'):
                    raw_date = str(raw_movement.get(record_key) or '').strip()
                    if len(raw_date) >= 10 and raw_date[4:5] == '-' and raw_date[7:8] == '-':
                        pluggy_record_date = raw_date[:10]
                        break
            else:
                pluggy_record_date = ''
            forecast_record_date = str(forecast_record_date or '').strip()[:10]
            if forecast_record_date and pluggy_record_date and forecast_record_date != pluggy_record_date:
                continue
            amount_matches = False
            for raw_value in values:
                try:
                    candidate_amount = abs(float(raw_value))
                except (TypeError, ValueError):
                    continue
                if math.isfinite(candidate_amount) and candidate_amount > 0 and abs(candidate_amount - expected_amount) <= 0.02:
                    amount_matches = True
                    break
            if not amount_matches:
                continue

            movement_type = str(row.get('movement_type') or '').upper()
            description = str(row.get('description') or '').upper()
            raw_movement_type = str(raw_movement.get('movementType') or '') if isinstance(raw_movement, dict) else ''
            api_type = str(event_type or '').upper()
            normalized_transaction = unicodedata.normalize(
                'NFKD', movement_type + ' ' + description + ' ' + raw_movement_type
            )
            normalized_transaction = ''.join(
                char for char in normalized_transaction if not unicodedata.combining(char)
            ).upper()
            if 'AMORTIZ' in normalized_transaction:
                continue
            explicit_categories = set()
            if any(marker in normalized_transaction for marker in ('JCP', 'JUROS SOBRE CAPITAL', 'INTEREST_ON_EQUITY')):
                explicit_categories.add('JCP')
            if 'DIVIDEND' in normalized_transaction or 'DIVIDENDO' in normalized_transaction:
                explicit_categories.add('DIVIDENDO')
            if any(marker in normalized_transaction for marker in ('RENDIMENTO', 'RENTAL', 'ALUGUEL')):
                explicit_categories.add('RENDIMENTO')
            if 'JCP' in api_type:
                expected_category = 'JCP'
                fallback_match = movement_type == 'INTEREST'
            elif 'DIVID' in api_type:
                expected_category = 'DIVIDENDO'
                fallback_match = movement_type == 'INTEREST'
            elif 'REND' in api_type:
                expected_category = 'RENDIMENTO'
                fallback_match = movement_type in ('INTEREST','DISTRIBUTION','INCOME')
            else:
                expected_category = ''
                fallback_match = False
            if explicit_categories:
                category_matches = explicit_categories == {expected_category}
            else:
                category_matches = fallback_match
                if category_matches and expected_category:
                    for raw_amount in values:
                        try:
                            comparable_amount = abs(float(raw_amount))
                        except (TypeError, ValueError):
                            continue
                        if not math.isfinite(comparable_amount) or comparable_amount <= 0:
                            continue
                        other_forecasts = connection.execute(
                            """SELECT tipo_evento,data_com FROM proventos_api
                               WHERE event_key<>? AND UPPER(ticker)=?
                                 AND date(data_pagamento) BETWEEN date(?,'-1 day') AND date(?,'+1 day')
                                 AND ABS(COALESCE(valor_total,0)-?)<=0.02""",
                            (event_key, symbol, row.get('event_date'), row.get('event_date'), comparable_amount)
                        ).fetchall()
                        conflicting = False
                        for other_forecast in other_forecasts:
                            other_record_date = str(other_forecast[1] or '').strip()[:10]
                            if forecast_record_date and other_record_date and forecast_record_date != other_record_date:
                                continue
                            other_type = str(other_forecast[0] or '').upper()
                            other_category = ('JCP' if 'JCP' in other_type else
                                               'DIVIDENDO' if 'DIVID' in other_type else
                                               'RENDIMENTO' if 'REND' in other_type else '')
                            if other_category and other_category != expected_category:
                                conflicting = True
                                break
                        if conflicting:
                            category_matches = False
                            break
            if category_matches:
                matched = True
                break

        if not matched:
            cursor = connection.execute(
                "UPDATE proventos_api SET status='A receber' WHERE event_key=? AND lower(trim(COALESCE(status,'')))='pago'",
                (event_key,)
            )
            reset_count += int(cursor.rowcount or 0)
    return reset_count


def _drop_retired_feature_tables(con):
    """Remove dados persistidos de recursos aposentados sem tocar no histórico financeiro."""
    retired_tables = {
        'metas', 'favoritos', 'favorites', 'favoritos_ativos',
        'ativos_favoritos', 'favorite_assets',
    }
    legacy_tables = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()
    for (table_name,) in legacy_tables:
        normalized = str(table_name or '').strip().lower()
        if normalized not in retired_tables:
            continue
        quoted_name = '"' + str(table_name).replace('"', '""') + '"'
        try:
            old_rows = int(con.execute(f'SELECT COUNT(*) FROM {quoted_name}').fetchone()[0])
        except sqlite3.DatabaseError:
            old_rows = 0
        con.execute(f'DROP TABLE {quoted_name}')
        app.logger.info(
            'Tabela de recurso descontinuado removida: %s (%s registro(s)).',
            table_name, old_rows,
        )


def _backup_quote_table_migration_if_needed(connection, database_path):
    """Create and verify an online SQLite backup before adding the canonical quotes table."""
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quotes'"
    ).fetchone()
    if exists:
        return None
    existing_tables = connection.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchone()
    if not existing_tables or int(existing_tables[0] or 0) == 0:
        return None

    scope = re.sub(r'[^A-Za-z0-9_.-]+', '_', str(active_scope_key() or 'legacy-default'))[:100]
    backup_dir = DATA_ROOT / 'backups' / 'quotes-schema-migration' / scope
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(backup_dir, 0o700)
    except OSError:
        app.logger.warning('Não foi possível restringir as permissões do diretório de backup das cotações.')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup_path = backup_dir / f'{Path(database_path).stem}-before-quotes-{stamp}-{os.getpid()}.db'
    temporary_path = backup_path.with_suffix('.db.tmp')
    destination = None
    try:
        destination = sqlite3.connect(str(temporary_path), timeout=30)
        connection.backup(destination, pages=256, sleep=0.05)
        check = destination.execute('PRAGMA integrity_check').fetchone()
        if not check or str(check[0]).lower() != 'ok':
            raise RuntimeError('O backup pré-migração das cotações falhou no integrity_check.')
        destination.commit()
        destination.close()
        destination = None
        os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, backup_path)
        app.logger.info('Backup SQLite pré-migração das cotações criado e validado: %s', backup_path)
        return str(backup_path)
    except Exception:
        if destination is not None:
            destination.close()
        temporary_path.unlink(missing_ok=True)
        raise


def _seed_quotes_from_legacy_snapshots(connection):
    """Seed canonical prices from the existing wallet snapshots without deleting them."""
    count = int(connection.execute('SELECT COUNT(*) FROM quotes').fetchone()[0] or 0)
    if count:
        return 0
    try:
        rows = connection.execute(
            """SELECT cache_key,payload_json FROM wallet_snapshot_cache
               WHERE cache_key LIKE 'quote:%'
                  OR cache_key LIKE 'market-quote-candidate:%'"""
        ).fetchall()
    except sqlite3.Error:
        return 0
    inserted = 0
    for row in rows:
        cache_key = str(row[0] or '')
        try:
            payload = json.loads(row[1] or '{}')
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        provider = ''
        if cache_key.startswith('market-quote-candidate:'):
            parts = cache_key.split(':', 2)
            if len(parts) != 3:
                continue
            provider, ticker = parts[1], parts[2]
        elif cache_key.startswith('quote:'):
            ticker = cache_key.split(':', 1)[1]
        else:
            continue
        price = positive_price(
            payload.get('regularMarketPrice') or payload.get('close') or payload.get('price')
        ) or 0.0
        quoted_at = iso_market_datetime(
            payload.get('quoteLastUpdated') or payload.get('regularMarketTime')
            or payload.get('updatedAt') or payload.get('updated_at') or payload.get('date')
        )
        if price <= 0 or not quoted_at or payload.get('quoteTimestampUnavailable'):
            continue
        fetched_at = iso_market_datetime(payload.get('quoteFetchedAt')) or datetime.now(TZ).isoformat(timespec='seconds')
        status = 'closing' if payload.get('quoteDailyClose') else ('stale' if payload.get('quoteIsStale') else 'fresh')
        candidate = {
            'ticker': ticker,
            'price': price,
            'currency': payload.get('currency') or 'BRL',
            'source': payload.get('quoteProvider') or provider or 'Última cotação salva',
            'quoted_at': quoted_at,
            'fetched_at': fetched_at,
            'status': status,
            'change_percent': payload.get('regularMarketChangePercent'),
            'payload': payload,
        }
        try:
            inserted += int(bool(upsert_quote(connection, candidate)))
        except (sqlite3.Error, TypeError, ValueError) as exc:
            app.logger.warning('Snapshot legado de cotação não pôde ser migrado (%s): %s', ticker, str(exc)[:140])
    return inserted


def init_db():
    database_path = active_db_path()
    os.makedirs(os.path.dirname(database_path) or '.', exist_ok=True)
    con = sqlite3.connect(database_path, timeout=15)
    try:
        os.chmod(database_path, 0o600)
    except OSError:
        app.logger.warning('Não foi possível restringir as permissões do banco financeiro.')
    con.execute('PRAGMA busy_timeout=15000')
    con.execute('PRAGMA journal_mode=WAL')
    con.execute('PRAGMA synchronous=NORMAL')
    _backup_quote_table_migration_if_needed(con, database_path)
    ensure_quotes_schema(con)
    con.executescript('''
    CREATE TABLE IF NOT EXISTS operacoes (
      id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT NOT NULL,
      tipo TEXT NOT NULL, lado TEXT NOT NULL, quantidade REAL NOT NULL,
      preco REAL NOT NULL, data TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS proventos (
      id INTEGER PRIMARY KEY AUTOINCREMENT, ticker TEXT NOT NULL,
      valor_total REAL NOT NULL, data TEXT NOT NULL
    );
    -- Lista de acompanhamento de renda variável, isolada no banco da carteira ativa.
    -- Não representa posição, operação ou provento e nunca participa dos cálculos financeiros.
    CREATE TABLE IF NOT EXISTS watchlist_assets (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      ticker TEXT NOT NULL,
      tipo TEXT NOT NULL,
      nome TEXT NOT NULL,
      logo TEXT NOT NULL DEFAULT '',
      provider TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      UNIQUE(ticker, tipo)
    );
    CREATE INDEX IF NOT EXISTS idx_watchlist_assets_type_ticker ON watchlist_assets(tipo, ticker);
    CREATE TABLE IF NOT EXISTS favorite_market_cache (
      ticker TEXT NOT NULL, tipo TEXT NOT NULL, payload_json TEXT NOT NULL, updated_at REAL NOT NULL,
      PRIMARY KEY(tipo,ticker)
    );
    CREATE INDEX IF NOT EXISTS idx_favorite_market_cache_updated ON favorite_market_cache(updated_at);
    CREATE TABLE IF NOT EXISTS patrimony_classification_cache (
      ticker TEXT NOT NULL,
      tipo TEXT NOT NULL,
      payload_json TEXT NOT NULL DEFAULT '{}',
      status TEXT NOT NULL DEFAULT 'unclassified',
      checked_at REAL NOT NULL,
      PRIMARY KEY(tipo,ticker)
    );
    CREATE INDEX IF NOT EXISTS idx_patrimony_classification_cache_checked
      ON patrimony_classification_cache(checked_at);
    CREATE TABLE IF NOT EXISTS wallet_snapshot_cache (
      cache_key TEXT PRIMARY KEY,
      payload_json TEXT NOT NULL,
      updated_at REAL NOT NULL,
      source TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_wallet_snapshot_cache_updated ON wallet_snapshot_cache(updated_at);
    -- Standalone goals are retired; legacy goal/favorites tables are removed by the cleanup migration below.
    CREATE TABLE IF NOT EXISTS distribuicao_alvo (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      nome TEXT NOT NULL,
      percentual REAL NOT NULL DEFAULT 0,
      ordem INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS irpf_lancamentos (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      grupo TEXT NOT NULL CHECK(grupo IN ('isento','exclusiva')),
      natureza TEXT NOT NULL,
      fonte_pagadora TEXT NOT NULL,
      documento TEXT DEFAULT '',
      valor REAL NOT NULL CHECK(valor >= 0),
      data TEXT NOT NULL,
      observacoes TEXT DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS darfs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      competencia TEXT NOT NULL,
      codigo TEXT NOT NULL,
      valor REAL NOT NULL CHECK(valor >= 0),
      vencimento TEXT NOT NULL,
      pago_em TEXT DEFAULT '',
      status TEXT NOT NULL DEFAULT 'pendente' CHECK(status IN ('pendente','pago')),
      observacoes TEXT DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS saldos_importados (
      ticker TEXT NOT NULL,
      tipo TEXT NOT NULL,
      quantidade REAL NOT NULL DEFAULT 0,
      preco_medio REAL NOT NULL DEFAULT 0,
      preco_base REAL NOT NULL DEFAULT 0,
      data_base TEXT NOT NULL,
      nome TEXT NOT NULL DEFAULT '',
      origem TEXT NOT NULL DEFAULT '',
      PRIMARY KEY (ticker, data_base)
    );
    CREATE INDEX IF NOT EXISTS idx_saldos_importados_data ON saldos_importados(data_base);
    CREATE TABLE IF NOT EXISTS proventos_api (
      event_key TEXT PRIMARY KEY,
      ticker TEXT NOT NULL,
      tipo_ativo TEXT NOT NULL DEFAULT 'outros',
      tipo_evento TEXT NOT NULL DEFAULT 'Provento',
      data_aprovacao TEXT DEFAULT '',
      data_com TEXT NOT NULL,
      data_ex TEXT DEFAULT '',
      data_pagamento TEXT NOT NULL,
      valor_por_ativo REAL NOT NULL DEFAULT 0,
      quantidade REAL NOT NULL DEFAULT 0,
      valor_total REAL NOT NULL DEFAULT 0,
      status TEXT NOT NULL DEFAULT 'A receber',
      remarks TEXT DEFAULT '',
      sincronizado_em TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_proventos_api_ticker_pagamento ON proventos_api(ticker,data_pagamento);
    CREATE TABLE IF NOT EXISTS integracao_estado (
      chave TEXT PRIMARY KEY,
      valor TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS api_response_cache (
      cache_key TEXT PRIMARY KEY, provider TEXT NOT NULL, endpoint TEXT NOT NULL,
      payload BLOB NOT NULL DEFAULT X'', payload_json TEXT NOT NULL DEFAULT '',
      status_code INTEGER NOT NULL DEFAULT 200,
      fetched_at REAL NOT NULL DEFAULT 0, expires_at REAL NOT NULL DEFAULT 0,
      stale_until REAL NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_api_response_cache_expiry ON api_response_cache(provider, expires_at, stale_until);
    CREATE TABLE IF NOT EXISTS api_request_log (
      id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT NOT NULL, endpoint TEXT NOT NULL,
      requested_at REAL NOT NULL, status_code INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_api_request_log_provider_time ON api_request_log(provider, requested_at);
    CREATE TABLE IF NOT EXISTS api_cache_stats (
      provider TEXT PRIMARY KEY, fresh_hits INTEGER NOT NULL DEFAULT 0, stale_hits INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS api_provider_state (
      provider TEXT PRIMARY KEY, cooldown_until REAL NOT NULL DEFAULT 0,
      last_status_code INTEGER NOT NULL DEFAULT 0, last_error TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS b3_importados (
      fingerprint TEXT PRIMARY KEY,
      categoria TEXT NOT NULL,
      importado_em TEXT NOT NULL, lote_id TEXT, registro_id INTEGER
    );
    CREATE TABLE IF NOT EXISTS b3_import_lotes (
      id TEXT PRIMARY KEY, arquivo TEXT NOT NULL DEFAULT '', importado_em TEXT NOT NULL,
      operacoes INTEGER NOT NULL DEFAULT 0, proventos INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '');
    CREATE TABLE IF NOT EXISTS proventos_sync_queue_state (
      id INTEGER PRIMARY KEY CHECK(id=1),
      status TEXT NOT NULL DEFAULT 'idle',
      signature TEXT NOT NULL DEFAULT '',
      inputs_json TEXT NOT NULL DEFAULT '{}',
      pending_signature TEXT NOT NULL DEFAULT '',
      pending_inputs_json TEXT NOT NULL DEFAULT '{}',
      result_json TEXT NOT NULL DEFAULT '{}',
      error TEXT NOT NULL DEFAULT '',
      updated_at TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS pluggy_items (
      item_id TEXT PRIMARY KEY,
      label TEXT NOT NULL DEFAULT '',
      connector_name TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT '',
      consent_expires_at TEXT DEFAULT '',
      active INTEGER NOT NULL DEFAULT 1,
      last_synced_at TEXT DEFAULT '',
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      removed_at TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS pluggy_import_status (
      item_id TEXT PRIMARY KEY,
      last_imported_at TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS pluggy_accounts (
      account_id TEXT PRIMARY KEY,
      item_id TEXT NOT NULL,
      name TEXT NOT NULL DEFAULT '',
      account_type TEXT NOT NULL DEFAULT '',
      subtype TEXT NOT NULL DEFAULT '',
      number TEXT NOT NULL DEFAULT '',
      balance REAL NOT NULL DEFAULT 0,
      currency_code TEXT NOT NULL DEFAULT 'BRL',
      raw_json TEXT NOT NULL DEFAULT '{}',
      updated_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_pluggy_accounts_item ON pluggy_accounts(item_id);
    CREATE TABLE IF NOT EXISTS pluggy_investments (
      investment_id TEXT PRIMARY KEY,
      item_id TEXT NOT NULL,
      code TEXT NOT NULL DEFAULT '',
      name TEXT NOT NULL DEFAULT '',
      investment_type TEXT NOT NULL DEFAULT '',
      subtype TEXT NOT NULL DEFAULT '',
      quantity REAL NOT NULL DEFAULT 0,
      amount_original REAL NOT NULL DEFAULT 0,
      balance REAL NOT NULL DEFAULT 0,
      unit_value REAL NOT NULL DEFAULT 0,
      status TEXT NOT NULL DEFAULT '',
      raw_json TEXT NOT NULL DEFAULT '{}',
      updated_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_pluggy_investments_item ON pluggy_investments(item_id);
    CREATE TABLE IF NOT EXISTS pluggy_position_snapshots (
      item_id TEXT NOT NULL,
      investment_id TEXT NOT NULL,
      ticker TEXT NOT NULL,
      asset_type TEXT NOT NULL DEFAULT 'outros',
      quantity REAL NOT NULL DEFAULT 0,
      amount_original REAL NOT NULL DEFAULT 0,
      balance REAL NOT NULL DEFAULT 0,
      snapshot_at TEXT NOT NULL,
      baseline_at TEXT NOT NULL DEFAULT '',
      PRIMARY KEY(item_id,investment_id)
    );
    CREATE INDEX IF NOT EXISTS idx_pluggy_position_snapshots_ticker ON pluggy_position_snapshots(ticker);
    CREATE TABLE IF NOT EXISTS pluggy_sync_runs (
      run_id TEXT PRIMARY KEY,
      item_id TEXT NOT NULL,
      started_at TEXT NOT NULL,
      finished_at TEXT DEFAULT '',
      status TEXT NOT NULL DEFAULT 'running',
      last_investment_id TEXT DEFAULT '',
      error TEXT DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_pluggy_sync_runs_item_started ON pluggy_sync_runs(item_id,started_at);
    CREATE TABLE IF NOT EXISTS pluggy_transactions (
      transaction_id TEXT PRIMARY KEY,
      item_id TEXT NOT NULL,
      account_id TEXT NOT NULL,
      transaction_date TEXT NOT NULL DEFAULT '',
      description TEXT NOT NULL DEFAULT '',
      amount REAL NOT NULL DEFAULT 0,
      direction TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL DEFAULT '',
      raw_json TEXT NOT NULL DEFAULT '{}',
      updated_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_pluggy_transactions_item ON pluggy_transactions(item_id);
    CREATE TABLE IF NOT EXISTS pluggy_investment_transactions (
      transaction_id TEXT PRIMARY KEY,
      item_id TEXT NOT NULL,
      investment_id TEXT NOT NULL,
      ticker TEXT NOT NULL DEFAULT '',
      transaction_date TEXT NOT NULL DEFAULT '',
      description TEXT NOT NULL DEFAULT '',
      movement_type TEXT NOT NULL DEFAULT '',
      quantity REAL NOT NULL DEFAULT 0,
      unit_value REAL NOT NULL DEFAULT 0,
      amount REAL NOT NULL DEFAULT 0,
      import_state TEXT NOT NULL DEFAULT 'imported_only',
      imported_operation_id INTEGER,
      raw_json TEXT NOT NULL DEFAULT '{}',
      updated_at TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_pluggy_invtx_item ON pluggy_investment_transactions(item_id);
    CREATE TABLE IF NOT EXISTS pluggy_imported_events (
      external_id TEXT PRIMARY KEY,
      event_type TEXT NOT NULL,
      ticker TEXT NOT NULL DEFAULT '',
      event_date TEXT NOT NULL DEFAULT '',
      amount REAL NOT NULL DEFAULT 0,
      target_id INTEGER,
      import_state TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL
    );
    ''')
    # Remove tabelas pertencentes somente a recursos aposentados. A tabela
    # distribuicao_alvo continua ativa e o histórico financeiro de proventos e
    # operações é preservado.
    _drop_retired_feature_tables(con)

    # A removed connection is hidden from the active connection manager while
    # its imported history remains available for explicit cleanup.
    pluggy_item_columns = {row[1] for row in con.execute('PRAGMA table_info(pluggy_items)').fetchall()}
    if 'removed_at' not in pluggy_item_columns:
        con.execute("ALTER TABLE pluggy_items ADD COLUMN removed_at TEXT NOT NULL DEFAULT ''")

    # Keep the original Pluggy position checkpoint separately from the last sync
    # time. Manual operations entered after that checkpoint remain local overlays
    # until a later provider snapshot or transaction confirms them.
    snapshot_columns = {row[1] for row in con.execute('PRAGMA table_info(pluggy_position_snapshots)').fetchall()}
    if 'baseline_at' not in snapshot_columns:
        con.execute("ALTER TABLE pluggy_position_snapshots ADD COLUMN baseline_at TEXT NOT NULL DEFAULT ''")
    con.execute("UPDATE pluggy_position_snapshots SET baseline_at=snapshot_at WHERE baseline_at='' OR baseline_at IS NULL")

    # Preserve all Pluggy history and account cache across restarts and upgrades.
    columns = [row[1] for row in con.execute('PRAGMA table_info(operacoes)').fetchall()]
    if 'custos' not in columns:
        con.execute('ALTER TABLE operacoes ADD COLUMN custos REAL NOT NULL DEFAULT 0')
    for name, definition in [('status', "TEXT NOT NULL DEFAULT 'executada'"), ('data_registro', 'TEXT'), ('data_execucao', 'TEXT'), ('detalhes', "TEXT NOT NULL DEFAULT '{}'")]:
        if name not in columns:
            con.execute(f'ALTER TABLE operacoes ADD COLUMN {name} {definition}')
    con.execute("UPDATE operacoes SET data_registro=COALESCE(data_registro,data), data_execucao=COALESCE(data_execucao,data||'T10:00:00-03:00') WHERE data_registro IS NULL OR data_execucao IS NULL")
    count = con.execute('SELECT COUNT(*) FROM distribuicao_alvo').fetchone()[0]
    wallet_context = _active_wallet_context()
    # Allocation targets are seeded only for the original installation. A new
    # user or portfolio must remain genuinely empty, including its target plan.
    seed_legacy_targets = not wallet_context or wallet_context.get('storage_key') == 'legacy'
    if count == 0 and seed_legacy_targets:
        defaults = [
            ('Renda Fixa', 40, 1), ('Ações', 20, 2), ('FIIs', 20, 3),
            ('ETFs', 10, 4), ('ETFs Internacionais', 10, 5)
        ]
        con.executemany('INSERT INTO distribuicao_alvo(nome,percentual,ordem) VALUES(?,?,?)', defaults)

    # Preserve lifecycle handling for legacy user-imported snapshots already
    # stored in the database. No personal holdings or financial values are
    # embedded in application source code or seeded into new installations.
    snapshot_origin = 'Posição final informada pelo usuário (captura de 31/10/2026)'
    snapshot_date = '2026-10-31'
    snapshot_state_key = 'snapshot_20261031_lifecycle_v45'
    lifecycle = con.execute(
        'SELECT valor FROM integracao_estado WHERE chave=?', (snapshot_state_key,)
    ).fetchone()
    operations_count = int(con.execute('SELECT COUNT(*) FROM operacoes').fetchone()[0])
    existing_snapshot_count = int(con.execute(
        'SELECT COUNT(*) FROM saldos_importados WHERE data_base=? AND origem=?',
        (snapshot_date, snapshot_origin)
    ).fetchone()[0])

    # Migração de carteiras v44: se todos os lançamentos já foram apagados,
    # o saldo-base fixo antigo não pode continuar aparecendo como patrimônio.
    if lifecycle is None:
        if existing_snapshot_count and operations_count == 0:
            con.execute(
                'DELETE FROM saldos_importados WHERE data_base=? AND origem=?',
                (snapshot_date, snapshot_origin)
            )
            lifecycle_value = 'reset_empty'
        elif existing_snapshot_count:
            lifecycle_value = 'active'
        elif operations_count > 0:
            # Não recriar posições históricas fixas em uma carteira nova/limpa.
            lifecycle_value = 'empty'
        else:
            # Instalação vazia: não plantar posições pré-cadastradas.
            lifecycle_value = 'empty'
        con.execute(
            'INSERT INTO integracao_estado(chave,valor) VALUES(?,?)',
            (snapshot_state_key, lifecycle_value)
        )
    elif operations_count == 0 and lifecycle[0] == 'active':
        con.execute(
            'DELETE FROM saldos_importados WHERE data_base=? AND origem=?',
            (snapshot_date, snapshot_origin)
        )
        con.execute(
            'UPDATE integracao_estado SET valor=? WHERE chave=?',
            ('reset_empty', snapshot_state_key)
        )

    # Instalação limpa: não importar capturas nem inserir operações/proventos de demonstração.
    # Os registros já existentes em um banco persistente são preservados.

    b3cols = {row[1] for row in con.execute('PRAGMA table_info(b3_importados)').fetchall()}
    if 'lote_id' not in b3cols: con.execute('ALTER TABLE b3_importados ADD COLUMN lote_id TEXT')
    if 'registro_id' not in b3cols: con.execute('ALTER TABLE b3_importados ADD COLUMN registro_id INTEGER')

    # Upgrade older persistent installations without discarding their API cache.
    _migrate_api_response_cache_schema(con)
    _migrate_unconfirmed_proventos_api_status(con)
    request_columns = {row[1] for row in con.execute('PRAGMA table_info(api_request_log)').fetchall()}
    if 'endpoint' not in request_columns:
        con.execute("ALTER TABLE api_request_log ADD COLUMN endpoint TEXT NOT NULL DEFAULT ''")
    _seed_quotes_from_legacy_snapshots(con)
    con.commit(); con.close()


prepare_database_files()
init_db()
migrate_api_credentials()


def remove_retired_api_credentials():
    """Remove credenciais de provedores descontinuados, sem tocar nas demais APIs."""
    con = sqlite3.connect(active_token_db_path(), timeout=15)
    try:
        con.execute('PRAGMA busy_timeout=15000')
        con.execute("DELETE FROM api_credentials WHERE provider IN ('twelvedata','alphavantage')")
        con.commit()
    finally:
        con.close()


remove_retired_api_credentials()

# Persist the Flask signing key in the mounted data directory so container recreation
# does not invalidate the PIN setup or expose a predictable development secret.
def load_session_secret():
    path = os.environ.get('SESSION_SECRET_FILE', '/data/.lonely-wallet-session.key')
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    if not os.path.exists(path):
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='ascii') as f:
            f.write(secrets.token_urlsafe(48))
        os.chmod(tmp, 0o600)
        try:
            os.replace(tmp, path)
        except FileNotFoundError:
            pass
    try:
        os.chmod(path, 0o600)
    except OSError:
        app.logger.warning('Não foi possível restringir as permissões da chave de sessão.')
    with open(path, 'r', encoding='ascii') as f:
        return f.read().strip()

app.secret_key = load_session_secret()

# A new boot identifier is generated on every application process start.
# Sessions created by a previous process are rejected after a Docker restart.
BOOT_ID = os.environ.get('LONELY_WALLET_BOOT_ID') or secrets.token_urlsafe(24)
IDLE_TIMEOUT_SECONDS = 30 * 60


def identity_connection():
    os.makedirs(os.path.dirname(USER_DB_PATH) or '.', exist_ok=True)
    con = sqlite3.connect(USER_DB_PATH, timeout=15)
    try:
        os.chmod(USER_DB_PATH, 0o600)
    except OSError:
        app.logger.warning('Não foi possível restringir as permissões do registro de usuários.')
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA busy_timeout=15000')
    con.execute('PRAGMA foreign_keys=ON')
    return con


def _deletion_stage_root():
    """Private same-volume staging directory used for recoverable account deletion."""
    root = DATA_ROOT / '.deletion-staging'
    if root.is_symlink():
        raise RuntimeError('O diretório de exclusão segura não pode ser um link simbólico.')
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(root, 0o700)
    return root


def _stage_account_storage(user_id, reset_installation=False, include_legacy_data=False):
    """Atomically move the data to be erased into a private quarantine.

    The identity database is deliberately preserved (empty after a Master reset)
    so the next first-run setup can create a new Master account. A manifest lets
    startup restore data if the process crashes before the identity transaction
    commits, or finish erasure if it crashes after commit.
    """
    data_root = DATA_ROOT.resolve()
    identity_db = Path(os.path.abspath(str(Path(USER_DB_PATH).expanduser())))
    identity_sidecars = {Path(str(identity_db) + suffix) for suffix in ('-wal', '-shm', '-journal')}
    identity_real = identity_db.resolve(strict=False)
    identity_sidecars_real = {path.resolve(strict=False) for path in identity_sidecars}
    if reset_installation:
        sources = []
        for child in DATA_ROOT.iterdir():
            resolved = Path(os.path.abspath(str(child)))
            real_child = child.resolve(strict=False)
            if (resolved == identity_db or real_child == identity_real or child in identity_sidecars
                    or real_child in identity_sidecars_real
                    or child.name in ('.deletion-staging', '.deleting-installation', '.deleting-users')):
                continue
            sources.append(child)
    else:
        safe_user_id = str(user_id)
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', safe_user_id):
            raise ValueError('Identificador de usuário inválido para exclusão de dados.')
        sources = [DATA_ROOT / 'users' / safe_user_id, DATA_ROOT / 'cache' / safe_user_id]
        if include_legacy_data:
            # The original Master can own the legacy root databases rather than
            # a per-user directory. When Master transfers ownership, stage only
            # those legacy files and their SQLite sidecars; keep global crypto and
            # session keys because the remaining users still need them.
            for raw_path in (DB_PATH, LEGACY_DB_PATH, TOKEN_DB_PATH, DASHBOARD_CACHE_PATH):
                legacy_path = Path(os.path.abspath(str(Path(raw_path).expanduser())))
                legacy_real = legacy_path.resolve(strict=False)
                if (legacy_path == identity_db or legacy_real == identity_real
                        or legacy_path in identity_sidecars or legacy_real in identity_sidecars_real):
                    continue
                try:
                    legacy_path.relative_to(data_root)
                except ValueError as exc:
                    if legacy_path.exists() or legacy_path.is_symlink():
                        raise RuntimeError('Os bancos legados do Master estão fora do volume /data; não é possível transferir a administração com exclusão segura.') from exc
                    continue
                sources.append(legacy_path)
                sources.extend(Path(str(legacy_path) + suffix) for suffix in ('-wal', '-shm', '-journal'))

    # Remove duplicate source paths while retaining order (legacy DB aliases can
    # point to the same file in customized Compose configurations).
    unique_sources = []
    seen_sources = set()
    for source in sources:
        marker = os.path.abspath(str(source))
        if marker not in seen_sources:
            seen_sources.add(marker)
            unique_sources.append(source)
    sources = unique_sources

    existing = []
    for source in sources:
        if not (source.exists() or source.is_symlink()):
            continue
        # Only paths lexically inside DATA_ROOT may be moved into this quarantine.
        source_abs = Path(os.path.abspath(str(source)))
        try:
            relative = source_abs.relative_to(data_root)
        except ValueError as exc:
            raise RuntimeError('A exclusão tentou alcançar dados fora do volume do Lonely Wallet.') from exc
        if not relative.parts or relative.parts[0] == '.deletion-staging':
            raise RuntimeError('Caminho de dados protegido; exclusão cancelada.')
        # A parent directory must not redirect the move outside the mounted data
        # volume. A source that is itself a symlink is staged as a link, never followed.
        if not source.is_symlink():
            try:
                source.resolve(strict=False).relative_to(data_root)
            except ValueError as exc:
                raise RuntimeError('O caminho de dados contém um link simbólico externo; exclusão cancelada.') from exc
        existing.append((source, relative))

    stage_root = _deletion_stage_root() / uuid.uuid4().hex
    payload_root = stage_root / 'payload'
    payload_root.mkdir(parents=True, mode=0o700)
    manifest = {
        'scope_type': 'account',
        'user_id': str(user_id or ''),
        'reset_installation': bool(reset_installation),
        'items': [relative.as_posix() for _source, relative in existing],
        'created_at': datetime.now(TZ).isoformat(timespec='seconds'),
    }
    manifest_path = stage_root / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
    os.chmod(manifest_path, 0o600)
    moved = []
    try:
        for source, relative in existing:
            destination = payload_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.replace(source, destination)
            moved.append((source, destination))
        return stage_root
    except Exception:
        for source, destination in reversed(moved):
            try:
                source.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                if destination.exists() or destination.is_symlink():
                    os.replace(destination, source)
            except OSError:
                app.logger.exception('Falha ao restaurar dados durante o cancelamento da exclusão.')
        shutil.rmtree(stage_root, ignore_errors=True)
        raise


def _stage_wallet_storage(context):
    """Move only one non-default wallet's private DB/cache into recoverable quarantine."""
    if not isinstance(context, dict) or str(context.get('storage_key') or '') == 'legacy':
        raise ValueError('A carteira Padrão não pode ser excluída.')
    data_root = DATA_ROOT.resolve()
    wallet_id = str(context.get('wallet_id') or '')
    user_id = str(context.get('user_id') or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', user_id) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', wallet_id):
        raise ValueError('Identificador inválido para exclusão de carteira.')
    sources = [Path(context['wallet_dir']), Path(context['dashboard_cache_path']).parent]
    existing = []
    seen = set()
    for source in sources:
        source_abs = Path(os.path.abspath(str(source)))
        marker = str(source_abs)
        if marker in seen:
            continue
        seen.add(marker)
        try:
            relative = source_abs.relative_to(data_root)
        except ValueError as exc:
            raise RuntimeError('A exclusão tentou alcançar dados fora do volume do Lonely Wallet.') from exc
        if not relative.parts or relative.parts[0] == '.deletion-staging':
            raise RuntimeError('Caminho protegido; exclusão de carteira cancelada.')
        if not (source.exists() or source.is_symlink()):
            continue
        if not source.is_symlink():
            try:
                source.resolve(strict=False).relative_to(data_root)
            except ValueError as exc:
                raise RuntimeError('O caminho da carteira contém um link simbólico externo; exclusão cancelada.') from exc
        existing.append((source, relative))

    stage_root = _deletion_stage_root() / uuid.uuid4().hex
    payload_root = stage_root / 'payload'
    payload_root.mkdir(parents=True, mode=0o700)
    manifest = {
        'scope_type': 'wallet', 'user_id': user_id, 'wallet_id': wallet_id,
        'reset_installation': False,
        'items': [relative.as_posix() for _source, relative in existing],
        'created_at': datetime.now(TZ).isoformat(timespec='seconds'),
    }
    manifest_path = stage_root / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
    os.chmod(manifest_path, 0o600)
    moved = []
    try:
        for source, relative in existing:
            destination = payload_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.replace(source, destination)
            moved.append((source, destination))
        return stage_root
    except Exception:
        for source, destination in reversed(moved):
            try:
                source.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                if destination.exists() or destination.is_symlink():
                    os.replace(destination, source)
            except OSError:
                app.logger.exception('Falha ao restaurar dados durante o cancelamento da exclusão da carteira.')
        shutil.rmtree(stage_root, ignore_errors=True)
        raise


def _restore_staged_account_storage(stage_root):
    """Restore quarantined data after a failed identity transaction."""
    stage_root = Path(stage_root)
    manifest_path = stage_root / 'manifest.json'
    if not manifest_path.is_file():
        raise RuntimeError('Manifesto da exclusão segura não encontrado.')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    data_root = DATA_ROOT.resolve()
    for relative_text in manifest.get('items', []):
        relative = Path(str(relative_text))
        if relative.is_absolute() or '..' in relative.parts or not relative.parts:
            raise RuntimeError('Manifesto de exclusão contém caminho inválido.')
        source = stage_root / 'payload' / relative
        destination = DATA_ROOT / relative
        if source.exists() or source.is_symlink():
            destination_abs = Path(os.path.abspath(str(destination)))
            destination_abs.relative_to(data_root)
            try:
                if not destination.parent.is_symlink():
                    destination.parent.resolve(strict=False).relative_to(data_root)
                else:
                    raise ValueError('parent is symlink')
            except ValueError as exc:
                raise RuntimeError(f'Não foi possível restaurar {relative_text}: diretório pai inseguro.') from exc
            if destination.exists() or destination.is_symlink():
                raise RuntimeError(f'Não foi possível restaurar {relative_text}: o destino já existe.')
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.replace(source, destination)
    shutil.rmtree(stage_root, ignore_errors=True)


def _finalize_staged_account_storage(stage_root):
    """Permanently erase the quarantined data after the identity commit."""
    if stage_root:
        shutil.rmtree(stage_root, ignore_errors=False)
        parent = Path(stage_root).parent
        try:
            parent.rmdir()
        except OSError:
            pass


def recover_pending_account_deletions():
    """Recover interrupted erasures: restore if the identity remains, erase if not."""
    root = DATA_ROOT / '.deletion-staging'
    for stage_root in (root.iterdir() if root.is_dir() and not root.is_symlink() else []):
        if not stage_root.is_dir() or stage_root.is_symlink():
            continue
        manifest_path = stage_root / 'manifest.json'
        try:
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            con = identity_connection()
            try:
                if manifest.get('scope_type') == 'wallet':
                    should_restore = bool(con.execute(
                        'SELECT 1 FROM wallets WHERE id=? AND user_id=?',
                        (str(manifest.get('wallet_id') or ''), str(manifest.get('user_id') or ''))
                    ).fetchone())
                elif manifest.get('reset_installation'):
                    should_restore = int(con.execute('SELECT COUNT(*) FROM users').fetchone()[0]) > 0
                else:
                    should_restore = bool(con.execute('SELECT 1 FROM users WHERE id=?', (str(manifest.get('user_id') or ''),)).fetchone())
            finally:
                con.close()
            if should_restore:
                _restore_staged_account_storage(stage_root)
            else:
                _finalize_staged_account_storage(stage_root)
        except Exception:
            app.logger.exception('Não foi possível recuperar a exclusão de conta pendente em %s.', stage_root)
            raise
    wallet_markers = DATA_ROOT / '.deleting-wallets'
    if wallet_markers.is_dir() and not wallet_markers.is_symlink():
        for marker in wallet_markers.glob('*.deleting'):
            if not _marker_matches_current_process(marker):
                marker.unlink(missing_ok=True)
        try:
            wallet_markers.rmdir()
        except OSError:
            pass
    # A marker from an older process can be cleared safely now: all worker
    # threads from that process have terminated, and the stage recovery above
    # restored or completed any interrupted filesystem operation.
    for marker in [DATA_ROOT / '.deleting-installation']:
        if marker.is_file() and not _marker_matches_current_process(marker):
            marker.unlink(missing_ok=True)
    user_markers = DATA_ROOT / '.deleting-users'
    if user_markers.is_dir() and not user_markers.is_symlink():
        for marker in user_markers.glob('*.deleting'):
            if not _marker_matches_current_process(marker):
                marker.unlink(missing_ok=True)
        try:
            user_markers.rmdir()
        except OSError:
            pass


def _remove_external_install_files():
    """Remove configured application files outside DATA_ROOT, never the identity DB."""
    identity_db = Path(USER_DB_PATH).expanduser().resolve()
    candidates = [
        DB_PATH, LEGACY_DB_PATH, TOKEN_DB_PATH, API_KEY_FILE,
        os.environ.get('SESSION_SECRET_FILE', '/data/.lonely-wallet-session.key'),
        DASHBOARD_CACHE_PATH, QUOTE_HISTORY_PATH, SGS_CACHE_PATH,
    ]
    root = DATA_ROOT.resolve()
    errors = []
    for raw_path in candidates:
        path = Path(os.path.abspath(str(Path(raw_path).expanduser())))
        if path == identity_db:
            continue
        try:
            path.relative_to(root)
            continue  # DATA_ROOT children were already moved to the deletion stage.
        except ValueError:
            pass
        for candidate in (path, Path(str(path) + '-wal'), Path(str(path) + '-shm'), Path(str(path) + '-journal')):
            try:
                if candidate.is_symlink():
                    candidate.unlink(missing_ok=True)
                elif candidate.is_file():
                    candidate.unlink(missing_ok=True)
            except OSError as exc:
                errors.append(f'{candidate}: {exc}')
    return errors


def _ensure_single_master(con):
    """Keep the first-created account as the single immutable Master."""
    con.execute('SAVEPOINT ensure_single_master')
    try:
        existing_masters = con.execute(
            "SELECT id,created_at FROM users WHERE role='master' ORDER BY created_at,id"
        ).fetchall()
        first_user = con.execute(
            'SELECT id,created_at FROM users ORDER BY created_at,id LIMIT 1'
        ).fetchone()

        master_id = ''
        if first_user:
            master_id = str(first_user['id'])
            if existing_masters:
                current_master = existing_masters[0]
                # A legitimate installation already has the first-created Master.
                # If an older account predates that Master (for example, after an
                # early migration or manual role repair), restore the invariant that
                # the oldest account is the installation Master. Equal second-level
                # timestamps retain the existing Master because it is the known
                # first account created by the setup flow.
                first_created = str(first_user['created_at'] or '')
                current_created = str(current_master['created_at'] or '')
                if first_created >= current_created:
                    master_id = str(current_master['id'])

        # Normalize inside a savepoint, so role guards are never left removed if
        # a migration or index/trigger recreation fails midway through startup.
        con.execute('DROP TRIGGER IF EXISTS protect_master_delete')
        con.execute('DROP TRIGGER IF EXISTS protect_master_role')
        con.execute('DROP INDEX IF EXISTS idx_users_single_master')
        if master_id:
            con.execute("UPDATE users SET role='user' WHERE id<>? AND role NOT IN ('master','admin','user')", (master_id,))
            con.execute("UPDATE users SET role='admin' WHERE role='master' AND id<>?", (master_id,))
            con.execute("UPDATE users SET role='master' WHERE id=? AND role<>'master'", (master_id,))
        else:
            con.execute("UPDATE users SET role='user' WHERE role NOT IN ('master','admin','user')")

        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_single_master ON users(role) WHERE role='master'")
        con.execute("""CREATE TRIGGER IF NOT EXISTS validate_user_role_insert
            BEFORE INSERT ON users WHEN NEW.role NOT IN ('master','admin','user')
            BEGIN SELECT RAISE(ABORT, 'Papel de usuário inválido.'); END""")
        con.execute("""CREATE TRIGGER IF NOT EXISTS validate_user_role_update
            BEFORE UPDATE OF role ON users WHEN NEW.role NOT IN ('master','admin','user')
            BEGIN SELECT RAISE(ABORT, 'Papel de usuário inválido.'); END""")
        con.execute("""CREATE TRIGGER IF NOT EXISTS protect_master_delete
            BEFORE DELETE ON users WHEN OLD.role='master'
            BEGIN SELECT RAISE(ABORT, 'A conta Master não pode ser excluída por outra conta.'); END""")
        con.execute("""CREATE TRIGGER IF NOT EXISTS protect_master_role
            BEFORE UPDATE OF role ON users WHEN OLD.role='master' AND NEW.role<>'master'
            BEGIN SELECT RAISE(ABORT, 'A conta Master não pode ser rebaixada.'); END""")
        con.execute('RELEASE SAVEPOINT ensure_single_master')
        return master_id
    except Exception:
        con.execute('ROLLBACK TO SAVEPOINT ensure_single_master')
        con.execute('RELEASE SAVEPOINT ensure_single_master')
        raise


def _delete_master_and_promote_successor(con, master_id, now=None):
    """Delete the current Master and atomically promote the oldest account left.

    The caller must hold a write transaction. The successor's auth version is
    bumped to invalidate any session established before the role transfer.
    Returns a plain dictionary for response messaging, or None when no account
    remains (the caller should use the full-installation reset path instead).
    """
    master = con.execute(
        "SELECT id,username_norm,role FROM users WHERE id=? AND role='master'", (str(master_id),)
    ).fetchone()
    if not master:
        raise RuntimeError('A conta Master atual não foi encontrada para transferência.')
    successor = con.execute(
        'SELECT id,username,username_norm,auth_version FROM users WHERE id<>? ORDER BY created_at,id LIMIT 1',
        (str(master_id),)
    ).fetchone()
    if not successor:
        return None

    # SQLite DDL is transactional. If any step fails, the caller's rollback
    # restores both the deleted account and the protection triggers.
    con.execute('DROP TRIGGER IF EXISTS protect_master_delete')
    con.execute('DROP TRIGGER IF EXISTS protect_master_role')
    deleted = con.execute("DELETE FROM users WHERE id=? AND role='master'", (str(master_id),))
    if deleted.rowcount != 1:
        raise RuntimeError('Não foi possível remover a conta Master atual.')

    next_auth_version = int(successor['auth_version'] or 1) + 1
    updated_at = str(now or datetime.now(TZ).isoformat(timespec='seconds'))
    promoted = con.execute(
        "UPDATE users SET role='master',auth_version=?,updated_at=? WHERE id=? AND role IN ('admin','user')",
        (next_auth_version, updated_at, str(successor['id']))
    )
    if promoted.rowcount != 1:
        raise RuntimeError('Não foi possível promover a conta mais antiga restante a Master.')

    con.execute("""CREATE TRIGGER protect_master_delete
        BEFORE DELETE ON users WHEN OLD.role='master'
        BEGIN SELECT RAISE(ABORT, 'A conta Master não pode ser excluída por outra conta.'); END""")
    con.execute("""CREATE TRIGGER protect_master_role
        BEFORE UPDATE OF role ON users WHEN OLD.role='master' AND NEW.role<>'master'
        BEGIN SELECT RAISE(ABORT, 'A conta Master não pode ser rebaixada.'); END""")
    con.execute('DELETE FROM auth_attempts WHERE username_norm IN (?,?)',
                (str(master['username_norm'] or ''), str(successor['username_norm'] or '')))

    master_count = int(con.execute("SELECT COUNT(*) FROM users WHERE role='master'").fetchone()[0])
    if master_count != 1:
        raise RuntimeError('A transferência não preservou exatamente uma conta Master.')
    return {
        'id': str(successor['id']),
        'username': str(successor['username']),
        'username_norm': str(successor['username_norm']),
        'auth_version': next_auth_version,
    }


def _user_management_permission(actor_role, target_role, action):
    """Return granular account-management permissions for a different user.

    Master can manage every non-Master account. Admin can view, reset the PIN
    of, and delete only common users. Common users cannot manage other accounts.
    Self-service is handled by the dedicated account endpoints.
    """
    actor = str(actor_role or 'user').strip().lower()
    target = str(target_role or 'user').strip().lower()
    action = str(action or '').strip().lower()
    allowed_actions = {'view', 'reset_pin', 'rename', 'change_role', 'delete'}
    if action not in allowed_actions or target not in {'master', 'admin', 'user'}:
        return False
    if actor == 'master':
        return target in {'admin', 'user'}
    if actor == 'admin':
        return target == 'user' and action in {'view', 'reset_pin', 'delete'}
    return False


def init_user_registry():
    con = identity_connection()
    try:
        con.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                username_norm TEXT NOT NULL UNIQUE,
                pin_salt TEXT NOT NULL,
                pin_hash TEXT NOT NULL,
                auth_version INTEGER NOT NULL DEFAULT 1,
                role TEXT NOT NULL DEFAULT 'user',
                last_wallet_id TEXT NOT NULL DEFAULT '',
                token_storage_key TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS wallets (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                name_norm TEXT NOT NULL,
                storage_key TEXT NOT NULL,
                is_default INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, name_norm),
                UNIQUE(user_id, storage_key)
            );
            CREATE INDEX IF NOT EXISTS idx_wallets_user_default ON wallets(user_id,is_default,created_at);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_norm ON users(username_norm);
            CREATE TABLE IF NOT EXISTS auth_attempts (
                client_ip TEXT NOT NULL,
                username_norm TEXT NOT NULL,
                failed_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until REAL NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(client_ip,username_norm)
            );
            CREATE TABLE IF NOT EXISTS registration_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_ip TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_registration_attempts_ip_time ON registration_attempts(client_ip,created_at);
            PRAGMA user_version=1;
        ''')
        user_columns = {row[1] for row in con.execute('PRAGMA table_info(users)').fetchall()}
        if 'last_wallet_id' not in user_columns:
            con.execute("ALTER TABLE users ADD COLUMN last_wallet_id TEXT NOT NULL DEFAULT ''")
        if 'role' not in user_columns:
            con.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
        # The oldest account is the immutable Master. Existing first admins from
        # early multiuser builds are upgraded without changing their financial data.
        _ensure_single_master(con)
        if 'token_storage_key' not in user_columns:
            con.execute("ALTER TABLE users ADD COLUMN token_storage_key TEXT NOT NULL DEFAULT ''")
        # Existing v6.0 wallets used one tokens.db per wallet. Assign a stable
        # token scope per user; legacy owner keeps /data/tokens.db so saved API
        # credentials remain available after upgrade.
        user_rows = con.execute('SELECT id,token_storage_key FROM users').fetchall()
        for user_row in user_rows:
            if str(user_row['token_storage_key'] or '').strip():
                continue
            legacy_wallet = con.execute("SELECT 1 FROM wallets WHERE user_id=? AND storage_key='legacy' LIMIT 1", (str(user_row['id']),)).fetchone()
            token_key = 'legacy' if legacy_wallet else str(user_row['id'])
            con.execute('UPDATE users SET token_storage_key=? WHERE id=?', (token_key, str(user_row['id'])))
        con.commit()
    finally:
        con.close()


def _legacy_auth_record():
    path = TOKEN_DB_PATH
    if not os.path.exists(path):
        return None
    con = sqlite3.connect(path, timeout=15)
    con.row_factory = sqlite3.Row
    try:
        exists = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='app_auth'").fetchone()
        if not exists:
            return None
        return con.execute('SELECT * FROM app_auth WHERE id=1').fetchone()
    finally:
        con.close()


def _username_normalized(value):
    return unicodedata.normalize('NFKC', str(value or '')).strip().casefold()


def _validate_username(value):
    username = unicodedata.normalize('NFKC', str(value or '')).strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{2,23}', username):
        return None, 'O nome de usuário deve ter de 3 a 24 caracteres: letras sem acento, números, ponto, hífen ou sublinhado.'
    return username, ''


def _validate_pin_pair(pin, confirm):
    pin = str(pin or '')
    confirm = str(confirm or '')
    if not re.fullmatch(r'[0-9]{6,12}', pin) or pin != confirm:
        return False, 'Use um PIN de 6 a 12 números e confirme corretamente.'
    return True, ''


def _identity_client_ip():
    return str(request.remote_addr or 'unknown')[:64]


def _identity_lock_response(con, username_norm, now=None):
    now = time.time() if now is None else now
    rows = con.execute(
        "SELECT username_norm,locked_until FROM auth_attempts WHERE client_ip=? AND username_norm IN (?, '__ip_global__')",
        (_identity_client_ip(), username_norm)
    ).fetchall()
    locked_until = max((float(row['locked_until'] or 0) for row in rows), default=0)
    if locked_until > now:
        wait = max(1, int(locked_until - now))
        return jsonify(ok=False, error=f'Muitas tentativas. Aguarde {wait} segundos.'), 429
    return None


def _identity_auth_failure(con, username_norm, now=None):
    """Persist per-account and per-IP throttles so changing usernames cannot bypass lockout."""
    now = time.time() if now is None else now
    ip = _identity_client_ip()
    # Bound the identity database while retaining all active and recent lockouts.
    auth_history_cutoff = (datetime.now(TZ) - timedelta(days=1)).isoformat(timespec='seconds')
    con.execute('DELETE FROM auth_attempts WHERE updated_at < ?', (auth_history_cutoff,))

    def bump(bucket, limit):
        row = con.execute(
            'SELECT failed_attempts,updated_at FROM auth_attempts WHERE client_ip=? AND username_norm=?',
            (ip, bucket)
        ).fetchone()
        attempts = 0
        if row:
            try:
                updated = datetime.fromisoformat(str(row['updated_at']))
                if updated.tzinfo is None:
                    updated = updated.replace(tzinfo=TZ)
                age = now - updated.timestamp()
            except Exception:
                age = 10**9
            attempts = int(row['failed_attempts'] or 0) if age <= 900 else 0
        attempts += 1
        locked_until = now + 300 if attempts >= limit else 0
        con.execute("""INSERT INTO auth_attempts(client_ip,username_norm,failed_attempts,locked_until,updated_at)
            VALUES(?,?,?,?,?) ON CONFLICT(client_ip,username_norm) DO UPDATE SET
            failed_attempts=excluded.failed_attempts,locked_until=excluded.locked_until,updated_at=excluded.updated_at""",
            (ip, bucket, 0 if locked_until else attempts, locked_until, datetime.now(TZ).isoformat()))
        return locked_until

    user_lock = bump(username_norm, 5)
    global_lock = bump('__ip_global__', 20)
    con.commit()
    return max(user_lock, global_lock)


def _identity_auth_reset(con, username_norm):
    con.execute(
        "DELETE FROM auth_attempts WHERE client_ip=? AND username_norm IN (?, '__ip_global__')",
        (_identity_client_ip(), username_norm)
    )


def _confirm_identity_pin(con, username_norm, salt, expected_hash, supplied_pin, error_message):
    # Sensitive actions use the same persistent throttle as the login endpoint.
    lock_response = _identity_lock_response(con, username_norm)
    if lock_response:
        return lock_response
    candidate = pin_digest(str(supplied_pin or ''), salt) if re.fullmatch(r'[0-9]{6,12}', str(supplied_pin or '')) else ''
    if not hmac.compare_digest(candidate, str(expected_hash or '')):
        locked_until = _identity_auth_failure(con, username_norm)
        if locked_until:
            return jsonify(ok=False, error='Muitas tentativas. Proteção temporariamente bloqueada por 5 minutos.'), 429
        return jsonify(ok=False, error=error_message), 401
    _identity_auth_reset(con, username_norm)
    return None


def _wallet_rows_for_user(con, user_id):
    return con.execute(
        'SELECT w.id,w.user_id,w.name,w.name_norm,w.storage_key,w.is_default,w.created_at,w.updated_at,u.token_storage_key '
        'FROM wallets w JOIN users u ON u.id=w.user_id WHERE w.user_id=? ORDER BY w.is_default DESC,w.created_at,w.id',
        (user_id,)
    ).fetchall()


def _wallet_context_from_row(wallet_row):
    storage_key = str(wallet_row['storage_key'] or '')
    user_id = str(wallet_row['user_id'])
    wallet_id = str(wallet_row['id'])
    try:
        token_storage_key = str(wallet_row['token_storage_key'] or '')
    except (KeyError, IndexError):
        token_storage_key = ''
    if not token_storage_key:
        token_storage_key = 'legacy' if storage_key == 'legacy' else user_id
    if storage_key == 'legacy':
        assets_path = DB_PATH
        wallet_dir = str(DATA_ROOT)
    else:
        wallet_dir = str(DATA_ROOT / 'users' / user_id / 'wallets' / wallet_id)
        assets_path = str(Path(wallet_dir) / 'ativos.db')
    # Provider API credentials are shared by all wallets belonging to the same
    # user. Pluggy bank connections (pluggy_items/accounts/investments) remain
    # in each wallet's own ativos.db and are therefore never shared.
    if token_storage_key == 'legacy':
        secrets_path = TOKEN_DB_PATH
    else:
        secrets_path = str(DATA_ROOT / 'users' / user_id / 'tokens.db')
    return {
        'user_id': user_id,
        'wallet_id': wallet_id,
        'wallet_name': str(wallet_row['name']),
        'assets_db_path': assets_path,
        'token_db_path': secrets_path,
        'wallet_dir': wallet_dir,
        'dashboard_cache_path': str(DATA_ROOT / 'cache' / user_id / wallet_id / 'dashboard_cache.json'),
        'storage_key': storage_key,
        'token_storage_key': token_storage_key,
    }


def _wallet_context_for_ids(user_id, wallet_id):
    con = identity_connection()
    try:
        row = con.execute(
            'SELECT w.id,w.user_id,w.name,w.name_norm,w.storage_key,w.is_default,w.created_at,w.updated_at,u.token_storage_key '
            'FROM wallets w JOIN users u ON u.id=w.user_id WHERE w.id=? AND w.user_id=?',
            (str(wallet_id), str(user_id))
        ).fetchone()
        if not row:
            return None
        return _wallet_context_from_row(row)
    finally:
        con.close()


def _all_wallet_contexts():
    """Return isolated storage contexts for all registered wallets.

    Before the first account is created, the legacy installation still needs its
    original database context for startup maintenance.
    """
    con = identity_connection()
    try:
        rows = con.execute(
            'SELECT w.id,w.user_id,w.name,w.name_norm,w.storage_key,w.is_default,w.created_at,w.updated_at,u.token_storage_key '
            'FROM wallets w JOIN users u ON u.id=w.user_id ORDER BY w.created_at,w.id'
        ).fetchall()
        if not rows:
            return [None]
        return [_wallet_context_from_row(row) for row in rows]
    finally:
        con.close()


def _create_wallet_record(con, user_id, name, storage_key=None, is_default=False):
    wallet_id = str(uuid.uuid4())
    now_text = datetime.now(TZ).isoformat(timespec='seconds')
    safe_storage_key = str(storage_key or wallet_id)
    con.execute(
        'INSERT INTO wallets(id,user_id,name,name_norm,storage_key,is_default,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',
        (wallet_id, user_id, name, _username_normalized(name), safe_storage_key, 1 if is_default else 0, now_text, now_text)
    )
    return wallet_id


def _ensure_private_data_directory(path):
    """Create a wallet/cache directory tree with owner-only permissions."""
    target = Path(path).expanduser().resolve()
    try:
        relative = target.relative_to(DATA_ROOT)
    except ValueError:
        target.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(target, 0o700)
        return target
    current = DATA_ROOT
    for part in relative.parts:
        current = current / part
        current.mkdir(exist_ok=True, mode=0o700)
        os.chmod(current, 0o700)
    return target


def _initialize_wallet_storage(context):
    """Create an empty portfolio DB; provider tokens are shared only within its user."""
    if not context or context.get('storage_key') == 'legacy':
        return
    wallet_dir = _ensure_private_data_directory(context['wallet_dir'])
    old = ACTIVE_WALLET_CONTEXT.set(context)
    try:
        secrets_path = active_token_db_path()
        token_con = sqlite3.connect(secrets_path, timeout=15)
        try:
            token_con.execute('PRAGMA busy_timeout=15000')
            token_con.execute('''CREATE TABLE IF NOT EXISTS api_credentials (
                provider TEXT PRIMARY KEY, token_encrypted TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL
            )''')
            token_con.commit()
        finally:
            token_con.close()
        init_db()
        try:
            os.chmod(active_db_path(), 0o600)
            os.chmod(secrets_path, 0o600)
        except OSError:
            app.logger.warning('Não foi possível restringir as permissões dos bancos da nova carteira.')
        # A newly created portfolio starts empty: no target allocations, holdings,
        # operations, dividends, or Pluggy items. API credentials live in a shared
        # per-user vault so this user's other portfolios can reuse provider tokens.
        assets_con = sqlite3.connect(active_db_path(), timeout=15)
        try:
            assets_con.execute('DELETE FROM distribuicao_alvo')
            assets_con.commit()
        finally:
            assets_con.close()
        _ensure_private_data_directory(Path(context['dashboard_cache_path']).parent)
    finally:
        ACTIVE_WALLET_CONTEXT.reset(old)


def _create_user_account(username, pin, legacy=False):
    user_id = str(uuid.uuid4())
    salt = secrets.token_bytes(16).hex()
    digest = pin_digest(pin, salt)
    now_text = datetime.now(TZ).isoformat(timespec='seconds')
    con = identity_connection()
    try:
        con.execute('BEGIN IMMEDIATE')
        if con.execute('SELECT 1 FROM users LIMIT 1').fetchone():
            raise ValueError('A configuração inicial já foi concluída.')
        con.execute(
            "INSERT INTO users(id,username,username_norm,pin_salt,pin_hash,auth_version,role,token_storage_key,created_at,updated_at) VALUES(?,?,?,?,?,1,'master',?,?,?)",
            (user_id, username, _username_normalized(username), salt, digest, 'legacy' if legacy else user_id, now_text, now_text)
        )
        wallet_id = _create_wallet_record(con, user_id, 'Padrão', storage_key='legacy' if legacy else None, is_default=True)
        con.execute('UPDATE users SET last_wallet_id=? WHERE id=?', (wallet_id, user_id))
        con.commit()
        return user_id, wallet_id
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


class UserCreationRateLimited(PermissionError):
    """Raised when the per-IP user-creation window is exhausted."""


def _create_additional_user(username, pin, role='user', creator_id=None, creator_auth_version=None):
    """Create an account only for a still-authenticated Master/Admin actor."""
    if not str(creator_id or '').strip() or creator_auth_version is None:
        raise PermissionError('A criação exige uma sessão autenticada de Master ou Admin.')
    normalized_role = str(role or 'user').strip().lower()
    if normalized_role not in ('user', 'admin'):
        raise ValueError('O papel de uma nova conta deve ser Usuário ou Admin.')
    user_id = str(uuid.uuid4())
    salt = secrets.token_bytes(16).hex()
    digest = pin_digest(pin, salt)
    now_text = datetime.now(TZ).isoformat(timespec='seconds')
    con = identity_connection()
    try:
        con.execute('BEGIN IMMEDIATE')
        creator = con.execute('SELECT role,auth_version FROM users WHERE id=?', (str(creator_id),)).fetchone()
        if not creator:
            raise PermissionError('A conta responsável pela criação não existe mais. Entre novamente.')
        creator_role = str(creator['role'] or 'user')
        if creator_role not in ('master', 'admin'):
            raise PermissionError('Somente Master ou Admin pode criar usuários.')
        if creator_role == 'admin' and str(role or 'user').strip().lower() != 'user':
            raise PermissionError('Admins só podem criar usuários comuns. Somente o Master pode criar contas Admin.')
        try:
            supplied_auth_version = int(creator_auth_version)
        except (TypeError, ValueError):
            raise PermissionError('A sessão de criação é inválida. Entre novamente e tente outra vez.')
        if int(creator['auth_version'] or 0) != supplied_auth_version:
            raise PermissionError('Sua sessão mudou durante a criação. Entre novamente e tente outra vez.')
        now_epoch = time.time()
        # Keep a short audit window without allowing an unbounded attempts table.
        con.execute('DELETE FROM registration_attempts WHERE created_at < ?', (now_epoch - 86400,))
        count = int(con.execute("SELECT COUNT(*) FROM registration_attempts WHERE client_ip=? AND created_at>=?", (_identity_client_ip(), now_epoch-3600)).fetchone()[0])
        if count >= 5:
            con.commit()  # Persist the old-history cleanup even when this request is rate-limited.
            raise UserCreationRateLimited('Limite de criação de usuários atingido neste endereço. Tente novamente mais tarde.')
        con.execute('INSERT INTO registration_attempts(client_ip,created_at) VALUES(?,?)', (_identity_client_ip(), now_epoch))
        con.execute(
            'INSERT INTO users(id,username,username_norm,pin_salt,pin_hash,auth_version,role,token_storage_key,created_at,updated_at) VALUES(?,?,?,?,?,1,?,?,?,?)',
            (user_id, username, _username_normalized(username), salt, digest, normalized_role, user_id, now_text, now_text)
        )
        wallet_id = _create_wallet_record(con, user_id, 'Padrão', is_default=True)
        con.execute('UPDATE users SET last_wallet_id=? WHERE id=?', (wallet_id, user_id))
        con.commit()
        return user_id, wallet_id
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _start_authenticated_session(user_id, wallet_id, auth_version=1):
    session.clear()
    session['authenticated'] = True
    session['user_id'] = str(user_id)
    session['wallet_id'] = str(wallet_id)
    session['auth_version'] = int(auth_version)
    session['boot_id'] = BOOT_ID
    session['last_activity'] = time.time()
    session.permanent = True


def _current_identity():
    user_id = str(session.get('user_id') or '')
    if not user_id:
        return None, None, []
    con = identity_connection()
    try:
        user = con.execute('SELECT id,username,username_norm,auth_version,last_wallet_id,role FROM users WHERE id=?', (user_id,)).fetchone()
        if not user:
            return None, None, []
        wallets = _wallet_rows_for_user(con, user_id)
        active_id = str(session.get('wallet_id') or '')
        active = next((row for row in wallets if str(row['id']) == active_id), None)
        if not active:
            saved_id = str(user['last_wallet_id'] or '')
            active = next((row for row in wallets if str(row['id']) == saved_id), None)
        if not active:
            active = next((row for row in wallets if row['is_default']), wallets[0] if wallets else None)
        return user, active, wallets
    finally:
        con.close()


def pin_digest(pin, salt):
    return hashlib.pbkdf2_hmac('sha256', pin.encode('utf-8'), bytes.fromhex(salt), 310000).hex()


# Stable dummy values keep unknown-user login attempts on the same PBKDF2 path
# as known users without storing or exposing any account credential.
_DUMMY_AUTH_SALT = hashlib.sha256(b'LonelyWallet login timing equalizer v1').hexdigest()[:32]
_DUMMY_AUTH_HASH = pin_digest('000000', _DUMMY_AUTH_SALT)


def _origin_is_same_host():
    origin = request.headers.get('Origin')
    if not origin:
        return True
    from urllib.parse import urlparse
    try:
        return urlparse(origin).netloc.lower() == request.host.lower()
    except Exception:
        return False


def _legacy_pin_is_valid(pin):
    row = _legacy_auth_record()
    if not row or not row['enabled'] or not row['pin_hash']:
        return True
    candidate = pin_digest(str(pin or ''), row['pin_salt']) if re.fullmatch(r'[0-9]{6,12}', str(pin or '')) else ''
    return bool(hmac.compare_digest(candidate, str(row['pin_hash'])))


init_user_registry()
recover_pending_account_deletions()


def _merge_legacy_wallet_tokens(source_path, shared_path):
    """Merge v6.0 per-wallet provider tokens into the new per-user vault.

    Newer credential rows win. Existing shared credentials are never replaced
    by older wallet-local copies. Pluggy connection records are not in this DB;
    they remain isolated in each wallet's financial database.
    """
    source = Path(source_path)
    target = Path(shared_path)
    if not source.is_file() or source.resolve() == target.resolve():
        return 0
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    src = sqlite3.connect(str(source), timeout=15)
    src.row_factory = sqlite3.Row
    try:
        has_table = src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='api_credentials'").fetchone()
        if not has_table:
            return 0
        rows = src.execute('SELECT provider,token_encrypted,enabled,updated_at FROM api_credentials').fetchall()
    finally:
        src.close()
    if not rows:
        # An empty legacy token file can be removed after the shared vault exists.
        return 0
    dst = sqlite3.connect(str(target), timeout=15)
    try:
        dst.execute('PRAGMA busy_timeout=15000')
        dst.execute('''CREATE TABLE IF NOT EXISTS api_credentials (
            provider TEXT PRIMARY KEY, token_encrypted TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL
        )''')
        before = dst.total_changes
        dst.executemany(
            "INSERT INTO api_credentials(provider,token_encrypted,enabled,updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(provider) DO UPDATE SET token_encrypted=excluded.token_encrypted, "
            "enabled=excluded.enabled,updated_at=excluded.updated_at "
            "WHERE COALESCE(excluded.updated_at,'') > COALESCE(api_credentials.updated_at,'')",
            [(r['provider'],r['token_encrypted'],r['enabled'],r['updated_at']) for r in rows]
        )
        dst.commit()
        return dst.total_changes - before
    finally:
        dst.close()


def prepare_registered_wallet_databases():
    """Apply schema/credential migrations to every isolated wallet at startup.

    The original installation is already prepared by the legacy startup path.
    This pass also recovers a wallet whose directory creation was interrupted by
    a process/container restart after its registry row was committed.
    """
    for context in _all_wallet_contexts():
        if not context or context.get('storage_key') == 'legacy':
            continue
        context_token = ACTIVE_WALLET_CONTEXT.set(context)
        try:
            assets_path = Path(active_db_path())
            token_path = Path(active_token_db_path())
            assets_existed = assets_path.is_file()
            _ensure_private_data_directory(Path(context['wallet_dir']))
            token_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            legacy_wallet_token_path = Path(context['wallet_dir']) / 'tokens.db'
            if legacy_wallet_token_path.exists() and legacy_wallet_token_path.resolve() != token_path.resolve():
                _merge_legacy_wallet_tokens(legacy_wallet_token_path, token_path)
            token_con = sqlite3.connect(str(token_path), timeout=15)
            try:
                token_con.execute('PRAGMA busy_timeout=15000')
                token_con.execute("""CREATE TABLE IF NOT EXISTS api_credentials (
                    provider TEXT PRIMARY KEY, token_encrypted TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL
                )""")
                token_con.commit()
            finally:
                token_con.close()
            # init_db is idempotent and contains all additive schema migrations.
            # Non-legacy contexts do not receive default target allocations.
            init_db()
            migrate_api_credentials()
            secrets_con = sqlite3.connect(str(token_path), timeout=15)
            try:
                secrets_con.execute("DELETE FROM api_credentials WHERE provider IN ('twelvedata','alphavantage')")
                secrets_con.commit()
                integrity = secrets_con.execute('PRAGMA integrity_check').fetchone()
                if not integrity or str(integrity[0]).lower() != 'ok':
                    raise RuntimeError('Banco de credenciais inválido na carteira isolada.')
            finally:
                secrets_con.close()
            assets_con = sqlite3.connect(str(assets_path), timeout=15)
            try:
                integrity = assets_con.execute('PRAGMA integrity_check').fetchone()
                if not integrity or str(integrity[0]).lower() != 'ok':
                    raise RuntimeError('Banco financeiro inválido na carteira isolada.')
            finally:
                assets_con.close()
            try:
                os.chmod(assets_path, 0o600)
                os.chmod(token_path, 0o600)
            except OSError:
                app.logger.warning('Não foi possível restringir permissões dos bancos da carteira %s.', context.get('wallet_id'))
            _ensure_private_data_directory(Path(context['dashboard_cache_path']).parent)
            if not assets_existed:
                app.logger.warning('O banco da carteira %s não existia; foi inicializado vazio para recuperar o registro.', context.get('wallet_id'))
        except Exception:
            app.logger.exception('Falha ao preparar bancos da carteira %s durante a inicialização.', context.get('wallet_id'))
            raise
        finally:
            ACTIVE_WALLET_CONTEXT.reset(context_token)


prepare_registered_wallet_databases()


@app.before_request
def require_user_authentication():
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and not _origin_is_same_host():
        return jsonify(ok=False, error='Origem da requisição não autorizada.'), 403
    public_endpoints = {'auth_status', 'auth_setup', 'auth_login', 'health', 'static'}
    if request.endpoint in public_endpoints or request.path.startswith('/static/'):
        # Authentication/setup and health remain readable during normal operation.
        # A full Master deletion blocks setup until the process restarts, ensuring
        # no worker from the old installation can repopulate erased databases.
        if request.endpoint == 'health' or request.path.startswith('/static/'):
            return None
        if _marker_matches_current_process(DATA_ROOT / '.deleting-installation'):
            return jsonify(ok=False, error='A instalação foi apagada. Reinicie o container para iniciar uma nova configuração.', installation_reset=True), 503
        return None
    if _marker_matches_current_process(DATA_ROOT / '.deleting-installation'):
        return jsonify(ok=False, error='A instalação foi apagada. Reinicie o container para iniciar uma nova configuração.', installation_reset=True), 503
    current_user_id = str(session.get('user_id') or '')
    if current_user_id and _marker_matches_current_process(DATA_ROOT / '.deleting-users' / (current_user_id + '.deleting')):
        session.clear()
        return jsonify(ok=False, error='Esta conta foi excluída ou está sendo excluída. Entre com outra conta.', account_deleted=True), 401
    now = time.time()
    user_id = str(session.get('user_id') or '')
    authenticated = bool(session.get('authenticated') and user_id)
    same_process = session.get('boot_id') == BOOT_ID
    last_activity = float(session.get('last_activity') or 0)
    within_idle_limit = last_activity > 0 and (now - last_activity) <= IDLE_TIMEOUT_SECONDS
    if authenticated and (not same_process or not within_idle_limit):
        session.clear()
        authenticated = False
    if authenticated:
        user, wallet, _wallets = _current_identity()
        if not user or not wallet or int(user['auth_version']) != int(session.get('auth_version') or 0):
            session.clear()
            authenticated = False
        else:
            context = _wallet_context_from_row(wallet)
            g._wallet_context_token = ACTIVE_WALLET_CONTEXT.set(context)
            session['wallet_id'] = str(wallet['id'])
            session['last_activity'] = now
            session['boot_id'] = BOOT_ID
            session.permanent = True
            return None
    if request.path == '/' or not request.path.startswith('/api/'):
        return render_template('auth.html')
    return jsonify(ok=False, error='Autenticação necessária.', auth_required=True), 401


@app.route('/api/auth/status')
def auth_status():
    con = identity_connection()
    try:
        count = int(con.execute('SELECT COUNT(*) FROM users').fetchone()[0])
        user = con.execute('SELECT id,username,auth_version,role FROM users WHERE id=?', (str(session.get('user_id') or ''),)).fetchone() if session.get('authenticated') else None
        wallets = _wallet_rows_for_user(con, str(user['id'])) if user else []
        active_id = str(session.get('wallet_id') or '')
        active_wallet = next((row for row in wallets if str(row['id']) == active_id), None)
        legacy = _legacy_auth_record() if count == 0 else None
        last_activity = float(session.get('last_activity') or 0)
        within_idle_limit = last_activity > 0 and (time.time() - last_activity) <= IDLE_TIMEOUT_SECONDS
        authenticated = bool(user and active_wallet and int(user['auth_version']) == int(session.get('auth_version') or 0) and session.get('boot_id') == BOOT_ID and within_idle_limit)
        if session.get('authenticated') and not authenticated:
            session.clear()
        return jsonify(
            configured=count > 0, enabled=count > 0, authenticated=authenticated,
            setup_required=count == 0,
            legacy_pin_required=bool(legacy and legacy['enabled'] and legacy['pin_hash']),
            username=str(user['username']) if authenticated else '',
            role=str(user['role'] or 'user') if authenticated else '',
            can_manage_users=bool(authenticated and str(user['role'] or 'user') in ('master','admin')),
            can_change_username=bool(authenticated and str(user['role'] or 'user') in ('master','admin')),
            role_label=('Master' if authenticated and str(user['role'] or 'user') == 'master' else 'Administrador' if authenticated and str(user['role'] or 'user') == 'admin' else 'Usuário comum' if authenticated else ''),
            is_master=bool(authenticated and str(user['role'] or 'user') == 'master'),
            can_delete_own_account=bool(authenticated),
            other_user_count=max(0, count - 1) if authenticated and str(user['role'] or 'user') == 'master' else 0,
            wallets=[{'id':str(row['id']),'name':str(row['name']),'is_default':bool(row['is_default'])} for row in wallets] if authenticated else [],
            active_wallet_id=str(active_wallet['id']) if active_wallet and authenticated else '',
            max_wallets=3, idle_timeout_minutes=30
        )
    finally:
        con.close()


@app.route('/api/auth/setup', methods=['POST'])
def auth_setup():
    payload = request.get_json(silent=True) or {}
    username, username_error = _validate_username(payload.get('username'))
    valid_pin, pin_error = _validate_pin_pair(payload.get('pin'), payload.get('confirm'))
    if username_error:
        return jsonify(ok=False, error=username_error), 400
    if not valid_pin:
        return jsonify(ok=False, error=pin_error), 400
    # Protect the one-time legacy PIN migration from unlimited guesses.
    gate = identity_connection()
    try:
        gate.execute('BEGIN IMMEDIATE')
        if gate.execute('SELECT 1 FROM users LIMIT 1').fetchone():
            return jsonify(ok=False, error='A configuração inicial já foi concluída.'), 409
        # Use a fixed setup bucket so changing the proposed username cannot reset the legacy PIN throttle.
        username_norm = '__legacy_setup__'
        lock_response = _identity_lock_response(gate, username_norm)
        if lock_response:
            return lock_response
        if not _legacy_pin_is_valid(payload.get('legacy_pin')):
            locked_until = _identity_auth_failure(gate, username_norm)
            if locked_until:
                return jsonify(ok=False, error='Muitas tentativas. Proteção temporariamente bloqueada por 5 minutos.'), 429
            return jsonify(ok=False, error='O PIN anterior da instalação não confere. Os dados existentes foram preservados.'), 401
        _identity_auth_reset(gate, username_norm)
        gate.commit()
    finally:
        gate.close()
    try:
        user_id, wallet_id = _create_user_account(username, str(payload['pin']), legacy=True)
    except sqlite3.IntegrityError:
        return jsonify(ok=False, error='Esse nome de usuário já está em uso.'), 409
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 409
    _start_authenticated_session(user_id, wallet_id, 1)
    return jsonify(ok=True, username=username, wallet_id=wallet_id)


@app.route('/api/auth/register', methods=['POST'])
def auth_register():
    """Create an isolated account only from an authenticated session."""
    payload = request.get_json(silent=True) or {}
    username, username_error = _validate_username(payload.get('username'))
    valid_pin, pin_error = _validate_pin_pair(payload.get('pin'), payload.get('confirm'))
    if username_error:
        return jsonify(ok=False, error=username_error), 400
    if not valid_pin:
        return jsonify(ok=False, error=pin_error), 400
    current_pin = str(payload.get('current_pin') or '')
    requested_role = str(payload.get('role') or 'user').strip().lower()
    if requested_role not in ('user', 'admin'):
        return jsonify(ok=False, error='Selecione um papel válido: Usuário ou Admin.'), 400
    creator_id = str(session.get('user_id') or '')
    con = identity_connection()
    try:
        con.execute('BEGIN IMMEDIATE')
        creator = con.execute('SELECT pin_salt,pin_hash,username_norm,role FROM users WHERE id=?', (creator_id,)).fetchone()
        creator_role = str(creator['role'] or 'user') if creator else 'user'
        if creator_role not in ('master', 'admin'):
            return jsonify(ok=False, error='Somente Master ou Admin pode criar usuários.'), 403
        if creator_role == 'admin' and requested_role != 'user':
            return jsonify(ok=False, error='Admins só podem criar usuários comuns. Somente o Master pode criar contas Admin.'), 403
        pin_response = _confirm_identity_pin(
            con, str(creator['username_norm']), creator['pin_salt'], creator['pin_hash'], current_pin,
            'Confirme a criação de usuário com seu PIN atual.'
        )
        if pin_response:
            return pin_response
        duplicate = con.execute('SELECT 1 FROM users WHERE username_norm=?', (_username_normalized(username),)).fetchone()
        if duplicate:
            return jsonify(ok=False, error='Esse nome de usuário já está em uso. Escolha outro nome.'), 409
        con.commit()
    finally:
        con.close()
    user_id = None
    wallet_id = None
    context = None
    try:
        user_id, wallet_id = _create_additional_user(username, str(payload['pin']), role=requested_role, creator_id=creator_id, creator_auth_version=int(session.get('auth_version') or 0))
    except sqlite3.IntegrityError:
        return jsonify(ok=False, error='Esse nome de usuário já está em uso.'), 409
    except UserCreationRateLimited as exc:
        return jsonify(ok=False, error=str(exc)), 429
    except PermissionError as exc:
        return jsonify(ok=False, error=str(exc)), 403
    try:
        context = _wallet_context_for_ids(user_id, wallet_id)
        if not context:
            raise RuntimeError('A carteira inicial do novo usuário não foi encontrada no registro.')
        _initialize_wallet_storage(context)
    except Exception:
        app.logger.exception('Falha ao criar a carteira inicial do novo usuário.')
        cleanup = identity_connection()
        try:
            cleanup.execute('DELETE FROM users WHERE id=?', (user_id,))
            cleanup.commit()
        finally:
            cleanup.close()
        if context:
            # A new user's token vault is shared at /data/users/<user_id>/tokens.db,
            # outside the wallet directory. Remove the entire user data tree on
            # failed first-wallet initialization; no existing user's data is touched.
            shutil.rmtree(DATA_ROOT / 'users' / user_id, ignore_errors=True)
            shutil.rmtree(DATA_ROOT / 'cache' / user_id, ignore_errors=True)
        return jsonify(ok=False, error='Não foi possível preparar os dados do novo usuário.'), 500
    return jsonify(ok=True, username=username, role=requested_role, wallet_id=wallet_id,
                   message='Usuário criado com uma carteira Padrão vazia. Tokens de APIs são próprios do usuário; conexões bancárias Pluggy não são compartilhadas.')


@app.route('/api/users', methods=['GET'])
def users_management_list():
    '''List accounts for Master/Admin only; never expose hashes, salts or tokens.'''
    actor_id = str(session.get('user_id') or '')
    con = identity_connection()
    try:
        actor = con.execute('SELECT id,role FROM users WHERE id=?', (actor_id,)).fetchone()
        actor_role = str(actor['role'] or 'user') if actor else 'user'
        if actor_role not in ('master', 'admin'):
            return jsonify(ok=False, error='Somente Master ou Admin pode gerenciar usuários.'), 403
        # Admins see only themselves and common users; other Admins and the
        # Master are not disclosed to them. Master sees every non-master account.
        if actor_role == 'master':
            rows = con.execute('''
                SELECT u.id,u.username,u.role,u.created_at,
                       COUNT(w.id) AS wallet_count,
                       COALESCE(SUM(CASE WHEN w.is_default=1 THEN 1 ELSE 0 END),0) AS default_wallet_count
                FROM users u LEFT JOIN wallets w ON w.user_id=u.id
                GROUP BY u.id ORDER BY CASE u.role WHEN 'master' THEN 0 WHEN 'admin' THEN 1 ELSE 2 END,u.created_at,u.username_norm
            ''').fetchall()
        else:
            rows = con.execute('''
                SELECT u.id,u.username,u.role,u.created_at,
                       COUNT(w.id) AS wallet_count,
                       COALESCE(SUM(CASE WHEN w.is_default=1 THEN 1 ELSE 0 END),0) AS default_wallet_count
                FROM users u LEFT JOIN wallets w ON w.user_id=u.id
                WHERE u.role='user' OR u.id=?
                GROUP BY u.id ORDER BY CASE u.role WHEN 'admin' THEN 0 ELSE 1 END,u.created_at,u.username_norm
            ''', (actor_id,)).fetchall()
        users = []
        for row in rows:
            target_role = str(row['role'] or 'user')
            is_self = str(row['id']) == actor_id
            can_reset_pin = (not is_self) and _user_management_permission(actor_role, target_role, 'reset_pin')
            can_rename = (not is_self) and _user_management_permission(actor_role, target_role, 'rename')
            can_delete = (not is_self) and _user_management_permission(actor_role, target_role, 'delete')
            can_change_role = (not is_self) and _user_management_permission(actor_role, target_role, 'change_role')
            can_manage = can_reset_pin or can_rename or can_change_role
            users.append({
                'id':str(row['id']), 'username':str(row['username']), 'role':target_role,
                'created_at':str(row['created_at']), 'wallet_count':int(row['wallet_count'] or 0),
                'is_self':is_self, 'can_manage':can_manage, 'can_reset_pin':can_reset_pin,
                'can_rename':can_rename, 'can_delete':can_delete,
                'can_change_role':can_change_role,
            })
        return jsonify(ok=True, users=users, actor_role=actor_role, is_master=actor_role == 'master')
    finally:
        con.close()


@app.route('/api/users/<target_user_id>', methods=['PATCH'])
def users_management_update(target_user_id):
    '''Master/Admin updates username, role or PIN of another account.'''
    payload = request.get_json(silent=True) or {}
    actor_id = str(session.get('user_id') or '')
    current_pin = str(payload.get('current_pin') or '')
    new_username = None
    if 'username' in payload:
        new_username, username_error = _validate_username(payload.get('username'))
        if username_error:
            return jsonify(ok=False, error=username_error), 400
    new_role = None
    if 'role' in payload:
        new_role = str(payload.get('role') or '').strip().lower()
        if new_role not in ('user', 'admin'):
            return jsonify(ok=False, error='O papel permitido é Usuário ou Admin. A conta Master é única.'), 400
    new_pin = str(payload.get('new_pin') or '')
    confirm_pin = str(payload.get('confirm_pin') or '')
    if new_pin or confirm_pin:
        valid_pin, pin_error = _validate_pin_pair(new_pin, confirm_pin)
        if not valid_pin:
            return jsonify(ok=False, error=pin_error), 400
    if new_username is None and new_role is None and not new_pin:
        return jsonify(ok=False, error='Informe pelo menos uma alteração.'), 400
    if target_user_id == actor_id:
        return jsonify(ok=False, error='Use as opções da própria conta para alterar seu usuário ou PIN.'), 409

    con = identity_connection()
    try:
        con.execute('BEGIN IMMEDIATE')
        actor = con.execute('SELECT id,username_norm,pin_salt,pin_hash,role FROM users WHERE id=?', (actor_id,)).fetchone()
        target = con.execute('SELECT id,username,username_norm,role,auth_version FROM users WHERE id=?', (str(target_user_id),)).fetchone()
        if not actor or str(actor['role'] or 'user') not in ('master', 'admin'):
            return jsonify(ok=False, error='Somente Master ou Admin pode gerenciar usuários.'), 403
        if not target:
            return jsonify(ok=False, error='Usuário não encontrado.'), 404
        actor_role = str(actor['role'] or 'user')
        target_role = str(target['role'] or 'user')
        if target_role == 'master':
            return jsonify(ok=False, error='A conta Master não pode ser gerenciada por outra conta. O Master altera seus próprios dados em Segurança.'), 403
        if new_username is not None and not _user_management_permission(actor_role, target_role, 'rename'):
            return jsonify(ok=False, error='Somente o Master pode renomear outras contas.'), 403
        if new_pin and not _user_management_permission(actor_role, target_role, 'reset_pin'):
            return jsonify(ok=False, error='Você não tem permissão para redefinir o PIN desta conta.'), 403
        if new_role is not None and not _user_management_permission(actor_role, target_role, 'change_role'):
            return jsonify(ok=False, error='Somente o Master pode promover ou rebaixar contas existentes.'), 403
        if actor_role == 'admin' and (new_username is not None or new_role is not None):
            return jsonify(ok=False, error='Admins só podem redefinir o PIN e excluir usuários comuns. Alterar nomes ou papéis é exclusivo do Master.'), 403
        pin_response = _confirm_identity_pin(con, str(actor['username_norm']), actor['pin_salt'], actor['pin_hash'], current_pin,
                                             'Confirme a alteração com seu PIN atual.')
        if pin_response:
            return pin_response
        next_username = str(target['username']) if new_username is None else new_username
        next_role = target_role if new_role is None else new_role
        next_salt = None
        next_hash = None
        if new_pin:
            next_salt = secrets.token_bytes(16).hex()
            next_hash = pin_digest(new_pin, next_salt)
        new_auth_version = int(target['auth_version'] or 1) + 1
        if new_username is not None or new_pin:
            con.execute('DELETE FROM auth_attempts WHERE username_norm=?', (str(target['username_norm']),))
        if next_salt:
            con.execute('UPDATE users SET username=?,username_norm=?,role=?,pin_salt=?,pin_hash=?,auth_version=?,updated_at=? WHERE id=?',
                        (next_username,_username_normalized(next_username),next_role,next_salt,next_hash,new_auth_version,datetime.now(TZ).isoformat(timespec='seconds'),str(target_user_id)))
        else:
            con.execute('UPDATE users SET username=?,username_norm=?,role=?,auth_version=?,updated_at=? WHERE id=?',
                        (next_username,_username_normalized(next_username),next_role,new_auth_version,datetime.now(TZ).isoformat(timespec='seconds'),str(target_user_id)))
        con.commit()
        return jsonify(ok=True, user={'id':str(target_user_id),'username':next_username,'role':next_role},
                       message='Conta atualizada. O usuário deverá entrar novamente para aplicar as alterações.')
    except sqlite3.IntegrityError:
        return jsonify(ok=False, error='Esse nome de usuário já está em uso.'), 409
    finally:
        con.close()


@app.route('/api/users/<target_user_id>', methods=['DELETE'])
def users_management_delete(target_user_id):
    """Master/Admin deletes another account and atomically removes its private DB tree."""
    actor_id = str(session.get('user_id') or '')
    payload = request.get_json(silent=True) or {}
    current_pin = str(payload.get('current_pin') or '')
    if target_user_id == actor_id:
        return jsonify(ok=False, error='Para excluir sua própria conta, use Configurações → Excluir minha conta e confirme com seu PIN atual.'), 409

    con = identity_connection()
    stage_root = None
    deletion_marker = None
    committed = False
    try:
        con.execute('BEGIN IMMEDIATE')
        actor = con.execute('SELECT id,username_norm,pin_salt,pin_hash,role FROM users WHERE id=?', (actor_id,)).fetchone()
        target = con.execute('SELECT id,username,username_norm,role FROM users WHERE id=?', (str(target_user_id),)).fetchone()
        if not actor or str(actor['role'] or 'user') not in ('master', 'admin'):
            return jsonify(ok=False, error='Somente Master ou Admin pode excluir outros usuários.'), 403
        if not target:
            return jsonify(ok=False, error='Usuário não encontrado.'), 404
        actor_role = str(actor['role'] or 'user')
        target_role = str(target['role'] or 'user')
        if target_role == 'master':
            return jsonify(ok=False, error='A conta Master só pode ser excluída pelo próprio Master, por meio da exclusão total da instalação.'), 403
        if not _user_management_permission(actor_role, target_role, 'delete'):
            return jsonify(ok=False, error='Admins não podem excluir outras contas Admin. Somente o Master pode fazê-lo.'), 403
        pin_response = _confirm_identity_pin(con, str(actor['username_norm']), actor['pin_salt'], actor['pin_hash'], current_pin,
                                             'Confirme a exclusão com seu PIN atual.')
        if pin_response:
            return pin_response
        deletion_marker = _create_account_deletion_marker(str(target_user_id), reset_installation=False)
        stage_root = _stage_account_storage(str(target_user_id), reset_installation=False)
        con.execute('DELETE FROM auth_attempts WHERE username_norm=?', (str(target['username_norm'] or ''),))
        con.execute('DELETE FROM users WHERE id=?', (str(target_user_id),))
        con.commit()
        committed = True
    except sqlite3.IntegrityError as exc:
        con.rollback()
        if stage_root:
            _restore_staged_account_storage(stage_root)
            stage_root = None
        _remove_account_deletion_marker(deletion_marker)
        return jsonify(ok=False, error=str(exc) or 'Não foi possível excluir esta conta.'), 409
    except Exception:
        con.rollback()
        if stage_root:
            try:
                _restore_staged_account_storage(stage_root)
                stage_root = None
            except Exception:
                app.logger.exception('Falha crítica ao restaurar os dados da conta após exclusão cancelada.')
        _remove_account_deletion_marker(deletion_marker)
        app.logger.exception('Falha ao excluir a conta %s.', target_user_id)
        return jsonify(ok=False, error='Não foi possível concluir a exclusão. Os dados foram preservados quando possível.'), 500
    finally:
        con.close()
    cleanup_pending = False
    if committed:
        _clear_runtime_state_for_deleted_account(user_id=str(target_user_id))
    if committed and stage_root:
        try:
            _finalize_staged_account_storage(stage_root)
        except Exception:
            cleanup_pending = True
            app.logger.exception('A conta foi removida, mas o descarte definitivo da quarentena ficou pendente.')
    return jsonify(ok=True, deleted_user_id=str(target_user_id), cleanup_pending=cleanup_pending,
                   message='Usuário, suas carteiras e seus bancos de dados foram excluídos. Backups anteriores que contenham cópias desses dados permanecem preservados.' if not cleanup_pending else
                           'A conta foi removida. A limpeza física final será concluída automaticamente na próxima inicialização; backups anteriores permanecem preservados.')


@app.route('/api/account/self', methods=['DELETE'])
def auth_delete_own_account():
    """Delete the authenticated account and only its owned data.

    When the Master leaves while other accounts remain, the oldest remaining
    account is promoted to Master in the same identity transaction. Its auth
    version is incremented so the new Master must authenticate again. If the
    Master is the last account, the installation is reset to first-run state.
    """
    actor_id = str(session.get('user_id') or '')
    payload = request.get_json(silent=True) or {}
    current_pin = str(payload.get('current_pin') or '')
    confirmation = str(payload.get('confirmation') or '')
    con = identity_connection()
    stage_root = None
    deletion_marker = None
    committed = False
    is_master = False
    transfer_master = False
    successor = None
    include_legacy_data = False
    reset_installation = False
    try:
        con.execute('BEGIN IMMEDIATE')
        actor = con.execute('SELECT id,username,username_norm,pin_salt,pin_hash,role FROM users WHERE id=?', (actor_id,)).fetchone()
        if not actor:
            return jsonify(ok=False, error='Conta não encontrada ou já excluída.'), 404
        actor_role = str(actor['role'] or 'user')
        if actor_role not in ('master', 'admin', 'user'):
            return jsonify(ok=False, error='Papel de conta inválido. Exclusão cancelada.'), 403
        is_master = actor_role == 'master'
        if is_master:
            successor = con.execute(
                'SELECT id,username,username_norm,auth_version FROM users WHERE id<>? ORDER BY created_at,id LIMIT 1',
                (actor_id,)
            ).fetchone()
            transfer_master = successor is not None
            reset_installation = not transfer_master
            if transfer_master:
                required_phrase = 'TRANSFERIR MASTER E EXCLUIR MINHA CONTA'
                # Root-level databases are the legacy storage scope of the
                # original Master. Stage any that still exist even if an old
                # or partially migrated registry no longer has its legacy row.
                include_legacy_data = True
            else:
                required_phrase = 'APAGAR TODA A INSTALAÇÃO'
        else:
            required_phrase = 'EXCLUIR MINHA CONTA'

        if confirmation != required_phrase:
            return jsonify(ok=False, error=f'Digite exatamente: {required_phrase}.'), 400
        pin_response = _confirm_identity_pin(con, str(actor['username_norm']), actor['pin_salt'], actor['pin_hash'], current_pin,
                                             'Confirme a exclusão com seu PIN atual.')
        if pin_response:
            return pin_response

        deletion_marker = _create_account_deletion_marker(actor_id, reset_installation=reset_installation)
        stage_root = _stage_account_storage(
            actor_id,
            reset_installation=reset_installation,
            include_legacy_data=include_legacy_data,
        )

        if is_master and transfer_master:
            promoted = _delete_master_and_promote_successor(
                con, actor_id, now=datetime.now(TZ).isoformat(timespec='seconds')
            )
            if not promoted:
                raise RuntimeError('Não foi possível transferir a administração para a próxima conta.')
            successor = promoted
        elif is_master:
            # The Master is the final account: reset local installation data,
            # but preserve the identity schema for the next first-run setup.
            con.execute('DROP TRIGGER IF EXISTS protect_master_delete')
            con.execute('DELETE FROM users')  # FK cascade removes every wallet registry row.
            con.execute('DELETE FROM auth_attempts')
            con.execute('DELETE FROM registration_attempts')
            con.execute("""CREATE TRIGGER protect_master_delete
                BEFORE DELETE ON users WHEN OLD.role='master'
                BEGIN SELECT RAISE(ABORT, 'A conta Master só pode ser excluída pelo fluxo de exclusão pessoal ou reset.'); END""")
        else:
            con.execute('DELETE FROM users WHERE id=?', (actor_id,))
            con.execute('DELETE FROM auth_attempts WHERE username_norm=?', (str(actor['username_norm']),))
        con.commit()
        committed = True
    except sqlite3.IntegrityError as exc:
        con.rollback()
        if stage_root:
            _restore_staged_account_storage(stage_root)
            stage_root = None
        _remove_account_deletion_marker(deletion_marker)
        return jsonify(ok=False, error=str(exc) or 'Não foi possível excluir a conta.'), 409
    except Exception:
        con.rollback()
        if stage_root:
            try:
                _restore_staged_account_storage(stage_root)
                stage_root = None
            except Exception:
                app.logger.exception('Falha crítica ao restaurar dados após exclusão de conta cancelada.')
        _remove_account_deletion_marker(deletion_marker)
        app.logger.exception('Falha ao excluir a própria conta %s.', actor_id)
        return jsonify(ok=False, error='Não foi possível concluir a exclusão. Os dados foram preservados quando possível.'), 500
    finally:
        con.close()

    cleanup_pending = False
    external_cleanup_errors = []
    if committed:
        _clear_runtime_state_for_deleted_account(user_id=actor_id, all_users=reset_installation)
    if committed and stage_root:
        try:
            _finalize_staged_account_storage(stage_root)
            stage_root = None
        except Exception:
            cleanup_pending = True
            app.logger.exception('A conta foi removida, mas a quarentena ainda precisa ser apagada.')
    if reset_installation:
        # This branch runs only when the Master was the last account.
        shutil.rmtree(DATA_ROOT / '.deleting-users', ignore_errors=True)
        external_cleanup_errors = _remove_external_install_files()
        if external_cleanup_errors:
            cleanup_pending = True
            app.logger.error('Alguns arquivos externos à pasta de dados não puderam ser removidos: %s', external_cleanup_errors)
    # Keep the per-account marker for the rest of this process lifetime. Any
    # in-flight worker still carrying the deleted user's context must remain
    # blocked from recreating files until startup recovery clears old markers.

    session.clear()
    if reset_installation:
        external_backup = Path(os.environ.get('BACKUP_DIR', str(DATA_ROOT / 'backups'))).expanduser().resolve()
        try:
            external_backup.relative_to(DATA_ROOT.resolve())
            external_backups_preserved = False
        except ValueError:
            external_backups_preserved = external_backup.exists()
        message = ('Conta Master excluída. Como era a única conta restante, todos os dados da instalação dentro do volume local foram apagados e a instalação voltou ao primeiro acesso. '
                   'Backups guardados fora desse volume não são apagados automaticamente.')
        if external_backups_preserved:
            message += ' Backups configurados fora do volume de dados permanecem preservados e precisam ser removidos separadamente.'
        if external_cleanup_errors:
            message += ' Alguns arquivos configurados fora do volume não puderam ser removidos; consulte os logs do servidor.'
        if cleanup_pending:
            message += ' A limpeza física final será concluída automaticamente na próxima inicialização.'
        return jsonify(ok=True, deleted=True, deleted_installation=True, cleanup_pending=cleanup_pending,
                       external_backups_preserved=external_backups_preserved, message=message)

    if transfer_master:
        new_master_username = str(successor.get('username') or '') if isinstance(successor, dict) else str(successor['username'])
        message = (f'Sua conta Master e todos os dados vinculados a ela foram excluídos. '
                   f'A conta mais antiga restante ({new_master_username}) foi promovida automaticamente a Master e precisará entrar novamente. '
                   'As demais contas, carteiras, conexões Pluggy e credenciais próprias foram preservadas. '
                   'Backups anteriores que contenham cópias da conta excluída permanecem preservados e devem ser removidos separadamente se necessário.')
    else:
        message = ('Sua conta, todas as suas carteiras, bancos financeiros, conexões bancárias Pluggy, tokens de API compartilhados entre suas carteiras e caches foram excluídos. '
                   'As demais contas não foram alteradas. Backups anteriores que contenham cópias desses dados permanecem preservados e precisam ser removidos separadamente se a intenção for eliminar também essas cópias.')
    if cleanup_pending:
        message += ' A limpeza física final será concluída automaticamente na próxima inicialização.'
    return jsonify(ok=True, deleted=True, deleted_installation=False, master_transferred=transfer_master,
                   new_master_username=(new_master_username if transfer_master else None),
                   cleanup_pending=cleanup_pending, message=message)


@app.route('/api/auth/login', methods=['POST'])
def auth_login():
    payload = request.get_json(silent=True) or {}
    username, username_error = _validate_username(payload.get('username'))
    if username_error:
        return jsonify(ok=False, error='Informe um nome de usuário válido.'), 400
    username_norm = _username_normalized(username)
    pin = str(payload.get('pin') or '')
    pin_shape_valid = bool(re.fullmatch(r'[0-9]{6,12}', pin))
    # Compute one PBKDF2 hash even for unknown usernames to reduce timing-based
    # account enumeration. The dummy salt/hash are process-local and never stored.
    con = identity_connection()
    try:
        con.execute('BEGIN IMMEDIATE')
        if not con.execute('SELECT 1 FROM users LIMIT 1').fetchone():
            return jsonify(ok=False, setup_required=True, error='Configure o primeiro usuário da instalação.'), 409
        lock_response = _identity_lock_response(con, username_norm)
        if lock_response:
            return lock_response
        row = con.execute('SELECT id,username,pin_salt,pin_hash,auth_version,last_wallet_id FROM users WHERE username_norm=?', (username_norm,)).fetchone()
        candidate = pin_digest(pin if pin_shape_valid else '000000', row['pin_salt'] if row else _DUMMY_AUTH_SALT)
        expected_hash = str(row['pin_hash']) if row else _DUMMY_AUTH_HASH
        valid_login = bool(row and pin_shape_valid and hmac.compare_digest(candidate, expected_hash))
        if not valid_login:
            locked_until = _identity_auth_failure(con, username_norm)
            if locked_until:
                return jsonify(ok=False, error='Muitas tentativas. Proteção temporariamente bloqueada por 5 minutos.'), 429
            return jsonify(ok=False, error='Usuário ou PIN incorretos.'), 401
        _identity_auth_reset(con, username_norm)
        wallets = _wallet_rows_for_user(con, str(row['id']))
        if not wallets:
            return jsonify(ok=False, error='A conta não possui uma carteira inicial. Contate o administrador.'), 409
        selected_wallet = next((wallet for wallet in wallets if str(wallet['id']) == str(row['last_wallet_id'] or '')), None)
        if selected_wallet is None:
            selected_wallet = next((wallet for wallet in wallets if wallet['is_default']), wallets[0])
        con.commit()
        user_id, wallet_id, auth_version = str(row['id']), str(selected_wallet['id']), int(row['auth_version'])
    finally:
        con.close()
    _start_authenticated_session(user_id, wallet_id, auth_version)
    return jsonify(ok=True, username=str(row['username']))


@app.route('/api/auth/logout', methods=['POST'])
def auth_logout():
    session.clear()
    return jsonify(ok=True)


@app.route('/api/auth/disable', methods=['POST'])
def auth_disable():
    return jsonify(ok=False, error='A autenticação por usuário e PIN é obrigatória e não pode ser desativada.'), 410


@app.route('/api/auth/change-pin', methods=['POST'])
def auth_change_pin():
    payload = request.get_json(silent=True) or {}
    current, new_pin = str(payload.get('current') or ''), str(payload.get('new') or '')
    confirm_pin = str(payload.get('confirm') or '')
    if new_pin != confirm_pin:
        return jsonify(ok=False, error='A confirmação não corresponde ao novo PIN.'), 400
    user_id = str(session.get('user_id') or '')
    con = identity_connection()
    try:
        con.execute('BEGIN IMMEDIATE')
        row = con.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
        if not row:
            return jsonify(ok=False, error='Usuário não encontrado.'), 404
        pin_response = _confirm_identity_pin(
            con, str(row['username_norm']), row['pin_salt'], row['pin_hash'], current,
            'PIN atual incorreto.'
        )
        if pin_response:
            return pin_response
        if not re.fullmatch(r'[0-9]{6,12}', new_pin):
            return jsonify(ok=False, error='O novo PIN deve ter de 6 a 12 números.'), 400
        salt = secrets.token_bytes(16).hex()
        new_version = int(row['auth_version']) + 1
        con.execute('UPDATE users SET pin_salt=?,pin_hash=?,auth_version=?,updated_at=? WHERE id=?',
                    (salt, pin_digest(new_pin, salt), new_version, datetime.now(TZ).isoformat(timespec='seconds'), user_id))
        con.commit()
    finally:
        con.close()
    session['auth_version'] = new_version
    session['boot_id'] = BOOT_ID
    session['last_activity'] = time.time()
    return jsonify(ok=True)


@app.route('/api/auth/change-username', methods=['POST'])
def auth_change_username():
    payload = request.get_json(silent=True) or {}
    username, error = _validate_username(payload.get('username'))
    if error:
        return jsonify(ok=False, error=error), 400
    current_pin = str(payload.get('current_pin') or '')
    user_id = str(session.get('user_id') or '')
    con = identity_connection()
    try:
        con.execute('BEGIN IMMEDIATE')
        row = con.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
        if not row:
            return jsonify(ok=False, error='Usuário não encontrado.'), 404
        if str(row['role'] or 'user') == 'user':
            return jsonify(ok=False, error='Usuários comuns podem redefinir o próprio PIN, mas não alterar o nome de usuário. Solicite ao Master se precisar de outro nome.'), 403
        pin_response = _confirm_identity_pin(
            con, str(row['username_norm']), row['pin_salt'], row['pin_hash'], current_pin,
            'PIN atual incorreto.'
        )
        if pin_response:
            return pin_response
        duplicate = con.execute('SELECT 1 FROM users WHERE username_norm=? AND id<>?', (_username_normalized(username), user_id)).fetchone()
        if duplicate:
            return jsonify(ok=False, error='Esse nome de usuário já está em uso. Escolha outro nome.'), 409
        new_version = int(row['auth_version']) + 1
        con.execute('UPDATE users SET username=?,username_norm=?,auth_version=?,updated_at=? WHERE id=?',
                    (username, _username_normalized(username), new_version, datetime.now(TZ).isoformat(timespec='seconds'), user_id))
        con.commit()
    except sqlite3.IntegrityError:
        return jsonify(ok=False, error='Esse nome de usuário já está em uso.'), 409
    finally:
        con.close()
    session['auth_version'] = new_version
    session['boot_id'] = BOOT_ID
    session['last_activity'] = time.time()
    return jsonify(ok=True, username=username)


@app.route('/api/wallets', methods=['GET', 'POST'])
def wallets_collection():
    user_id = str(session.get('user_id') or '')
    if request.method == 'GET':
        con = identity_connection()
        try:
            wallets = _wallet_rows_for_user(con, user_id)
            return jsonify(wallets=[{'id':str(row['id']),'name':str(row['name']),'is_default':bool(row['is_default'])} for row in wallets],
                           active_wallet_id=str(session.get('wallet_id') or ''), max_wallets=3)
        finally:
            con.close()
    payload = request.get_json(silent=True) or {}
    name = unicodedata.normalize('NFKC', str(payload.get('name') or '')).strip()
    if not name or len(name) > 32 or any(ord(ch) < 32 for ch in name):
        return jsonify(ok=False, error='Informe um nome de carteira com até 32 caracteres.'), 400
    wallet_id = str(uuid.uuid4())
    con = identity_connection()
    try:
        con.execute('BEGIN IMMEDIATE')
        count = int(con.execute('SELECT COUNT(*) FROM wallets WHERE user_id=?', (user_id,)).fetchone()[0])
        if count >= 3:
            return jsonify(ok=False, error='Cada usuário pode ter no máximo 3 carteiras.'), 409
        owner_row = con.execute('SELECT last_wallet_id FROM users WHERE id=?', (user_id,)).fetchone()
        previous_last_wallet_id = str(owner_row['last_wallet_id'] or '') if owner_row else str(session.get('wallet_id') or '')
        now_text = datetime.now(TZ).isoformat(timespec='seconds')
        con.execute(
            'INSERT INTO wallets(id,user_id,name,name_norm,storage_key,is_default,created_at,updated_at) VALUES(?,?,?,?,?,0,?,?)',
            (wallet_id, user_id, name, _username_normalized(name), wallet_id, now_text, now_text)
        )
        con.execute('UPDATE users SET last_wallet_id=? WHERE id=?', (wallet_id, user_id))
        con.commit()
    except sqlite3.IntegrityError:
        return jsonify(ok=False, error='Você já possui uma carteira com esse nome.'), 409
    finally:
        con.close()
    context = _wallet_context_for_ids(user_id, wallet_id)
    try:
        if not context:
            raise RuntimeError('A carteira criada não foi encontrada no registro.')
        _initialize_wallet_storage(context)
    except Exception:
        app.logger.exception('Falha ao inicializar a nova carteira %s.', wallet_id)
        con = identity_connection()
        try:
            con.execute('BEGIN IMMEDIATE')
            con.execute('DELETE FROM wallets WHERE id=? AND user_id=?', (wallet_id,user_id))
            con.execute('UPDATE users SET last_wallet_id=? WHERE id=? AND last_wallet_id=?',
                        (previous_last_wallet_id, user_id, wallet_id))
            con.commit()
        finally:
            con.close()
        if context:
            shutil.rmtree(context['wallet_dir'], ignore_errors=True)
        return jsonify(ok=False, error='Não foi possível inicializar a carteira. Nenhum dado foi alterado na carteira atual.'), 500
    session['wallet_id'] = wallet_id
    return jsonify(ok=True, wallet={'id':wallet_id,'name':name}, active_wallet_id=wallet_id)


@app.route('/api/wallets/<wallet_id>/rename', methods=['PUT'])
def wallet_rename(wallet_id):
    payload = request.get_json(silent=True) or {}
    name = unicodedata.normalize('NFKC', str(payload.get('name') or '')).strip()
    if not name or len(name) > 32 or any(ord(ch) < 32 for ch in name):
        return jsonify(ok=False, error='Informe um nome de carteira com até 32 caracteres.'), 400
    con = identity_connection()
    try:
        con.execute('BEGIN IMMEDIATE')
        wallet = con.execute('SELECT id FROM wallets WHERE id=? AND user_id=?', (wallet_id, str(session.get('user_id') or ''))).fetchone()
        if not wallet:
            return jsonify(ok=False, error='Carteira não encontrada.'), 404
        con.execute('UPDATE wallets SET name=?,name_norm=?,updated_at=? WHERE id=? AND user_id=?',
                    (name, _username_normalized(name), datetime.now(TZ).isoformat(timespec='seconds'), wallet_id, str(session.get('user_id') or '')))
        con.commit()
    except sqlite3.IntegrityError:
        return jsonify(ok=False, error='Você já possui uma carteira com esse nome.'), 409
    finally:
        con.close()
    return jsonify(ok=True, wallet={'id':str(wallet_id),'name':name}, name=name, wallet_id=str(wallet_id), active_wallet_id=str(session.get('wallet_id') or ''), message='Nome da carteira atualizado.')


@app.route('/api/wallets/<wallet_id>', methods=['DELETE'])
def wallet_delete(wallet_id):
    """Delete one additional wallet belonging to the authenticated user."""
    user_id = str(session.get('user_id') or '')
    if not user_id:
        return jsonify(ok=False, error='Sua sessão expirou. Entre novamente.'), 401
    payload = request.get_json(silent=True) or {}
    current_pin = str(payload.get('current_pin') or '')
    con = identity_connection()
    stage_root = None
    marker = None
    committed = False
    fallback_wallet_id = ''
    wallet_name = ''
    try:
        con.execute('BEGIN IMMEDIATE')
        actor = con.execute('SELECT username_norm,pin_salt,pin_hash,last_wallet_id FROM users WHERE id=?', (user_id,)).fetchone()
        if not actor:
            return jsonify(ok=False, error='Usuário não encontrado.'), 404
        wallet = con.execute(
            'SELECT id,user_id,name,storage_key,is_default FROM wallets WHERE id=? AND user_id=?',
            (str(wallet_id), user_id)
        ).fetchone()
        if not wallet:
            return jsonify(ok=False, error='Carteira não encontrada ou não pertence a este usuário.'), 404
        if bool(wallet['is_default']) or str(wallet['storage_key'] or '') == 'legacy':
            return jsonify(ok=False, error='A carteira Padrão não pode ser excluída.'), 409
        count = int(con.execute('SELECT COUNT(*) FROM wallets WHERE user_id=?', (user_id,)).fetchone()[0])
        if count <= 1:
            return jsonify(ok=False, error='A conta precisa manter pelo menos uma carteira.'), 409
        fallback = con.execute(
            'SELECT id FROM wallets WHERE user_id=? AND id<>? ORDER BY is_default DESC,created_at,id LIMIT 1',
            (user_id, str(wallet_id))
        ).fetchone()
        if not fallback:
            return jsonify(ok=False, error='Não foi possível selecionar uma carteira de destino.'), 409
        fallback_wallet_id = str(fallback['id'])
        selected_after_delete = fallback_wallet_id if str(actor['last_wallet_id'] or '') == str(wallet_id) else str(actor['last_wallet_id'] or session.get('wallet_id') or fallback_wallet_id)
        wallet_name = str(wallet['name'])
        pin_response = _confirm_identity_pin(
            con, str(actor['username_norm']), actor['pin_salt'], actor['pin_hash'], current_pin,
            'PIN atual incorreto. A exclusão da carteira foi cancelada.'
        )
        if pin_response:
            return pin_response
        context = _wallet_context_for_ids(user_id, str(wallet_id))
        if not context:
            return jsonify(ok=False, error='Não foi possível localizar o armazenamento desta carteira.'), 404
        marker = _create_wallet_deletion_marker(user_id, str(wallet_id))
        stage_root = _stage_wallet_storage(context)
        con.execute('DELETE FROM wallets WHERE id=? AND user_id=?', (str(wallet_id), user_id))
        con.execute('UPDATE users SET last_wallet_id=?,updated_at=? WHERE id=?',
                    (selected_after_delete, datetime.now(TZ).isoformat(timespec='seconds'), user_id))
        con.commit()
        committed = True
    except sqlite3.IntegrityError as exc:
        con.rollback()
        if stage_root:
            _restore_staged_account_storage(stage_root)
            stage_root = None
        _remove_account_deletion_marker(marker)
        return jsonify(ok=False, error=str(exc) or 'Não foi possível excluir a carteira.'), 409
    except Exception:
        con.rollback()
        if stage_root:
            try:
                _restore_staged_account_storage(stage_root)
                stage_root = None
            except Exception:
                app.logger.exception('Falha crítica ao restaurar dados após exclusão de carteira cancelada.')
        _remove_account_deletion_marker(marker)
        app.logger.exception('Falha ao excluir a carteira %s do usuário %s.', wallet_id, user_id)
        return jsonify(ok=False, error='Não foi possível concluir a exclusão da carteira. Os dados foram preservados quando possível.'), 500
    finally:
        con.close()

    cleanup_pending = False
    if committed:
        _clear_runtime_state_for_deleted_wallet(user_id, str(wallet_id))
        if str(session.get('wallet_id') or '') == str(wallet_id):
            session['wallet_id'] = fallback_wallet_id
    if committed and stage_root:
        try:
            _finalize_staged_account_storage(stage_root)
        except Exception:
            cleanup_pending = True
            app.logger.exception('A carteira foi removida do registro, mas a limpeza física ficou pendente.')
    return jsonify(ok=True, deleted_wallet_id=str(wallet_id), deleted_wallet_name=wallet_name,
                   active_wallet_id=str(session.get('wallet_id') or fallback_wallet_id), cleanup_pending=cleanup_pending,
                   message=('Carteira excluída. Os dados financeiros e o cache exclusivos dela foram removidos; as credenciais de APIs compartilhadas e as demais carteiras foram preservadas.'
                            if not cleanup_pending else
                            'Carteira removida do registro. A limpeza física será concluída na próxima inicialização; as demais carteiras e credenciais compartilhadas foram preservadas.'))


@app.route('/api/wallets/<wallet_id>/select', methods=['POST'])
def wallet_select(wallet_id):
    con = identity_connection()
    try:
        user_id = str(session.get('user_id') or '')
        wallet = con.execute('SELECT id FROM wallets WHERE id=? AND user_id=?', (wallet_id, user_id)).fetchone()
        if not wallet:
            return jsonify(ok=False, error='Carteira não encontrada ou não pertence a este usuário.'), 404
        con.execute('UPDATE users SET last_wallet_id=?,updated_at=? WHERE id=?', (wallet_id, datetime.now(TZ).isoformat(timespec='seconds'), user_id))
        con.commit()
    finally:
        con.close()
    session['wallet_id'] = wallet_id
    return jsonify(ok=True, active_wallet_id=wallet_id)


API_PROVIDERS = {
    'pluggy': {'name':'Pluggy', 'category':'Open Finance · contas e investimentos', 'description':'Integração principal para conectar bancos e corretoras via Open Finance. Contas, posições e transações dependem dos produtos e dados disponibilizados por cada instituição.', 'auth':True, 'credential_type':'client_id_secret', 'url':'https://dashboard.pluggy.ai/', 'docs':'https://docs.pluggy.ai/'},
    'brapi': {'name':'brapi', 'category':'Brasil · cotações e histórico', 'description':'Ações, FIIs, BDRs, ETFs, índices cobertos, dividendos, fundos, Tesouro Direto e séries macroeconômicas. A cobertura e os limites dependem do plano.', 'auth':True, 'url':'https://brapi.dev/dashboard', 'docs':'https://brapi.dev/docs'},
    'hgbrasil': {'name':'HG Brasil', 'category':'Brasil · mercado e indicadores', 'description':'Cotações B3, índices, moedas, juros e dados históricos. Recursos históricos e cotações por ativo dependem do plano contratado.', 'auth':True, 'url':'https://console.hgbrasil.com/', 'docs':'https://console.hgbrasil.com/documentation/finance'},
    'fred': {'name':'FRED', 'category':'Macroeconomia internacional', 'description':'Séries macroeconômicas e indicadores econômicos internacionais. Não substitui dados de preços de ativos da B3.', 'auth':True, 'url':'https://fred.stlouisfed.org/docs/api/api_key.html', 'docs':'https://fred.stlouisfed.org/docs/api/fred/'},
    'bcb': {'name':'Banco Central · SGS', 'category':'Brasil · fonte oficial', 'description':'Séries oficiais como CDI, Selic, IPCA e outros indicadores. API pública sem token.', 'auth':False, 'url':'https://www.bcb.gov.br/estabilidadefinanceira/seriestemporais', 'docs':'https://www.bcb.gov.br/gestao_site/webservices.asp'},
    'ibge': {'name':'IBGE · SIDRA', 'category':'Brasil · estatísticas e inflação', 'description':'Séries estatísticas oficiais, indicadores de preços e atividade econômica. API pública sem token; não fornece cotação de ativos.', 'auth':False, 'url':'https://servicodados.ibge.gov.br/api/docs/agregados?versao=3', 'docs':'https://apisidra.ibge.gov.br/'},
    'tesouro': {'name':'Tesouro Transparente', 'category':'Brasil · títulos públicos', 'description':'Dados abertos de taxas e preços diários de títulos do Tesouro Direto, além de relatórios e séries da dívida pública. Sem token.', 'auth':False, 'url':'https://www.tesourotransparente.gov.br/temas/divida-publica-federal/tesouro-direto', 'docs':'https://www.tesourotransparente.gov.br/ckan/dataset'},
    'cvm': {'name':'CVM Dados Abertos', 'category':'Brasil · fundos e demonstrações', 'description':'Dados públicos de fundos, informes e demonstrações financeiras. Não é uma API de cotação em tempo real; acesso aos conjuntos públicos não exige token.', 'auth':False, 'url':'https://dados.cvm.gov.br/', 'docs':'https://dados.cvm.gov.br/'},
    'b3': {'name':'B3 · APIs oficiais', 'category':'Brasil · dados oficiais de mercado e investidor', 'description':'Posições, movimentações, eventos provisionados e negociação. Exige contratação/licença e autorização do investidor; a B3 informa que as APIs do catálogo são voltadas a clientes B2B.', 'auth':False, 'url':'https://www.b3.com.br/pt_br/market-data-e-indices/servicos-de-dados/b3-for-developers/', 'docs':'https://developers.b3.com.br/apis'},
    'yahoo': {'name':'Yahoo Finance', 'category':'Global · fonte complementar', 'description':'Histórico e cotações usados como fonte complementar por endpoints não oficiais. Não há API pública oficial com garantia de disponibilidade ou licença para uso comercial.', 'auth':False, 'url':'https://finance.yahoo.com/', 'docs':'https://finance.yahoo.com/'},
    'coingecko': {'name':'CoinGecko', 'category':'Global · dados de criptomoedas', 'description':'Fonte complementar para preço, capitalização de mercado, volume, oferta circulante, classificação, imagens e histórico de criptomoedas. Requer chave gratuita Demo; limites e profundidade histórica dependem do plano.', 'auth':True, 'url':'https://www.coingecko.com/en/api', 'docs':'https://docs.coingecko.com/reference/introduction'},
    'dadosb3': {'name':'Dados B3', 'category':'Brasil · fechamentos diários e fundamentos', 'description':'Fechamento diário de ações, FIIs e ETFs, índices históricos e dados fundamentalistas. Fonte complementar de preço de fim de dia, não intradiária. Chave grátis: 200 consultas/dia.', 'auth':True, 'url':'https://dadosb3.com/chave-gratis?de=api', 'docs':'https://dadosb3.com/api'},
    'bolsai': {'name':'Bolsai', 'category':'Brasil · cotações e dados financeiros', 'description':'Último preço publicado de ações, FIIs, ETFs e BDRs, além de fundamentos e histórico. A cotação disponível no plano gratuito é de fechamento diário, não intradiária. Chave grátis: 200 consultas/dia.', 'auth':True, 'url':'https://usebolsai.com/', 'docs':'https://api.usebolsai.com/docs'},
}


def _api_fernet():
    key_path = API_KEY_FILE
    os.makedirs(os.path.dirname(key_path) or '.', exist_ok=True)
    if not os.path.exists(key_path):
        key = Fernet.generate_key()
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as handle:
            handle.write(key)
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        app.logger.warning('Não foi possível restringir as permissões da chave de criptografia das APIs.')
    with open(key_path, 'rb') as handle:
        return Fernet(handle.read().strip())


def _get_api_token(provider):
    try:
        row = token_db().execute('SELECT token_encrypted,enabled FROM api_credentials WHERE provider=?', (provider,)).fetchone()
        if row and row['enabled']:
            return _api_fernet().decrypt(row['token_encrypted'].encode()).decode()
    except (InvalidToken, OSError, ValueError):
        return ''
    if provider == 'brapi':
        return TOKEN
    return ''


def _brapi_token():
    # Um token cadastrado e desativado deve prevalecer sobre o fallback do ambiente.
    try:
        row = token_db().execute('SELECT enabled FROM api_credentials WHERE provider=?', ('brapi',)).fetchone()
        if row is not None and not row['enabled']:
            return ''
    except Exception:
        pass
    return _get_api_token('brapi') or TOKEN


def _get_pluggy_credentials():
    raw = _get_api_token('pluggy')
    if not raw:
        return {}
    try:
        value = json.loads(raw)
        return {
            'client_id':str(value.get('client_id') or ''),
            'client_secret':str(value.get('client_secret') or ''),
        }
    except (ValueError, TypeError):
        return {}


def _pluggy_is_configured():
    """Return whether Pluggy can currently serve investment receipts.

    Operational configuration requires enabled credentials and at least one
    active MeuPluggy item. A stale item without credentials, or credentials
    without a connected item, is not enough to suppress the alternative-API
    fallback. If an enabled encrypted credential cannot be decrypted, stay in
    strict mode rather than silently estimating receipts during a key failure.
    """
    try:
        row = token_db().execute(
            'SELECT token_encrypted,enabled FROM api_credentials WHERE provider=?', ('pluggy',)
        ).fetchone()
    except sqlite3.Error as exc:
        app.logger.warning('Não foi possível verificar as credenciais Pluggy; mantendo confirmação estrita: %s', exc)
        return True
    if not row or not bool(row['enabled']) or not str(row['token_encrypted'] or '').strip():
        return False
    raw = _get_api_token('pluggy')
    if not raw:
        # Existing enabled encrypted credentials that cannot be decrypted are
        # a credential/key problem, not evidence that Pluggy was never set up.
        return True
    try:
        value = json.loads(raw)
    except (ValueError, TypeError):
        return False
    if not isinstance(value, dict):
        return False
    if not (str(value.get('client_id') or '').strip() and str(value.get('client_secret') or '').strip()):
        return False
    try:
        active_item = db().execute('SELECT 1 FROM pluggy_items WHERE active=1 LIMIT 1').fetchone()
    except sqlite3.Error as exc:
        app.logger.warning('Não foi possível verificar conexões Pluggy; mantendo confirmação estrita: %s', exc)
        return True
    return active_item is not None



# Pluggy personal-use integration (Meu Pluggy).
# The personal/free flow does not expose GET /v2/items. Keep itemIds locally:
# the user copies each itemId from the Pluggy Dashboard Demo page.
PLUGGY_AUTH_CACHE = {'api_key': '', 'expires_at': 0}


def _clear_runtime_state_for_deleted_account(user_id=None, all_users=False):
    """Erase in-memory caches and decrypted Pluggy credentials for deleted data scopes."""
    user_states = globals().get('_SCOPED_USER_STATE', {})
    user_lock = globals().get('_SCOPED_USER_STATE_LOCK')
    if isinstance(user_states, dict):
        if user_lock is not None:
            user_lock.acquire()
        try:
            if all_users:
                removed_user_states = list(user_states.values())
                user_states.clear()
            else:
                removed_user_state = user_states.pop(str(user_id or ''), None)
                removed_user_states = [removed_user_state] if removed_user_state else []
        finally:
            if user_lock is not None:
                user_lock.release()
        for state in removed_user_states:
            if isinstance(state, dict):
                for value in state.values():
                    if isinstance(value, dict):
                        value.clear()
                state.clear()

    scoped_states = globals().get('_SCOPED_WALLET_STATE', {})
    scoped_lock = globals().get('_SCOPED_WALLET_STATE_LOCK')
    if isinstance(scoped_states, dict):
        if scoped_lock is not None:
            scoped_lock.acquire()
        try:
            if all_users:
                removed_states = list(scoped_states.values())
                scoped_states.clear()
            else:
                prefix = str(user_id or '') + ':'
                removed_states = [scoped_states.pop(key) for key in list(scoped_states) if str(key).startswith(prefix)]
        finally:
            if scoped_lock is not None:
                scoped_lock.release()
        # Explicitly clear references to decrypted credentials and per-wallet
        # financial snapshots in case a worker still holds the state dictionary.
        for state in removed_states:
            if not isinstance(state, dict):
                continue
            for key in ('proventos_cache', 'proventos_state', 'portfolio_history_cache', 'performance_state'):
                value = state.get(key)
                if isinstance(value, dict):
                    value.clear()
            state.clear()

    if all_users:
        for name in ('CACHE', 'PORTFOLIO_HISTORY_CACHE', 'SGS_CACHE', 'BENCHMARK_CACHE',
                     'PROVENTOS_SYNC_CACHE', 'PROVENTOS_SYNC_STATE', 'PERFORMANCE_HISTORY_STATE',
                     'PLUGGY_AUTH_CACHE', '_ASSET_CLASS_CACHE'):
            value = globals().get(name)
            if isinstance(value, dict):
                value.clear()
        globals().get('BENCHMARK_CACHE', {}).update({'time': 0, 'data': {}})
        globals().get('PROVENTOS_SYNC_CACHE', {}).update({'time': 0, 'result': None, 'signature': None})
        globals().get('PROVENTOS_SYNC_STATE', {}).update({
            'status': 'idle', 'signature': '', 'pending_signature': '',
            'result': None, 'error': '', 'updated_at': '', 'inputs': None
        })
        globals().get('PERFORMANCE_HISTORY_STATE', {}).update({
            'status': 'idle', 'signature': '', 'pending_signature': '',
            'result': None, 'error': '', 'updated_at': ''
        })
        globals()['PROVENTOS_SYNC_PENDING_INPUTS'] = None
        globals()['PERFORMANCE_HISTORY_PENDING_INPUTS'] = None

def _clear_runtime_state_for_deleted_wallet(user_id, wallet_id):
    """Forget in-memory snapshots belonging only to one deleted wallet."""
    states = globals().get('_SCOPED_WALLET_STATE', {})
    lock = globals().get('_SCOPED_WALLET_STATE_LOCK')
    key = str(user_id or '') + ':' + str(wallet_id or '')
    if not isinstance(states, dict):
        return
    if lock is not None:
        lock.acquire()
    try:
        state = states.pop(key, None)
    finally:
        if lock is not None:
            lock.release()
    if isinstance(state, dict):
        for name in ('proventos_cache', 'proventos_state', 'portfolio_history_cache', 'performance_state'):
            value = state.get(name)
            if isinstance(value, dict):
                value.clear()
        state.clear()


PLUGGY_AUTH_LOCK = threading.Lock()
PLUGGY_REQUEST_LOCK = threading.RLock()
try:
    PLUGGY_REQUEST_GAP_SECONDS = min(5.0, max(0.0, float(os.environ.get('PLUGGY_REQUEST_GAP_SECONDS', '1.0'))))
except (TypeError, ValueError):
    PLUGGY_REQUEST_GAP_SECONDS = 1.0


def _pluggy_apply_retry_cooldown(response):
    """Persist Pluggy retry windows for rate limits and transient HTTP failures.

    Pluggy authentication and API requests use direct requests calls rather than
    _provider_get, so both paths must explicitly apply the shared Retry-After
    parser and provider cooldown. Returns the cooldown in seconds, or zero.
    """
    status_code = int(getattr(response, 'status_code', 0) or 0)
    headers = getattr(response, 'headers', {}) or {}
    retry_after = headers.get('Retry-After')

    if status_code == 429:
        pause = _retry_after_seconds(
            retry_after, default=60, minimum=60, maximum=2_147_483_647
        )
        _provider_set_cooldown('pluggy', pause, status_code, 'rate_limited')
        return pause

    if status_code in (408, 425) or status_code >= 500:
        pause = _retry_after_seconds(
            retry_after, default=30, minimum=1, maximum=2_147_483_647
        ) if retry_after else 30
        reason = 'upstream_timeout' if status_code in (408, 425) else 'upstream_5xx'
        _provider_set_cooldown('pluggy', pause, status_code, reason)
        return pause

    return 0


def _pluggy_api_key(force=False):
    with PLUGGY_AUTH_LOCK:
        now = time.time()
        if not force and _pluggy_auth_cache().get('api_key') and _pluggy_auth_cache().get('expires_at', 0) > now + 60:
            return _pluggy_auth_cache()['api_key']
        credentials = _get_pluggy_credentials()
        if not credentials.get('client_id') or not credentials.get('client_secret'):
            raise ValueError('Cadastre Client ID e Client Secret da Pluggy.')
        _provider_wait_for_gap('pluggy')
        request_id = _api_record_request('pluggy', 'AUTH', 0)
        if not request_id:
            raise RuntimeError('Não foi possível registrar a chamada Pluggy com segurança.')
        try:
            with EXTERNAL_HTTP_REQUEST_LOCK:
                response = requests.post(
                    'https://api.pluggy.ai/auth',
                    json={'clientId': credentials['client_id'], 'clientSecret': credentials['client_secret']},
                    timeout=25
                )
        except requests.RequestException:
            _api_update_request_status(request_id, 0)
            _provider_set_cooldown('pluggy', 30, 0, 'network_error')
            raise
        _api_update_request_status(request_id, response.status_code)
        _pluggy_apply_retry_cooldown(response)
        response.raise_for_status()
        api_key = str((response.json() or {}).get('apiKey') or '')
        if not api_key:
            raise ValueError('A Pluggy não retornou uma API Key.')
        _pluggy_auth_cache().update(api_key=api_key, expires_at=now + 6900)
        return api_key


def _pluggy_request(method, path, params=None, force_auth=False):
    url = 'https://api.pluggy.ai' + path
    key = _pluggy_api_key(force=force_auth)

    def perform(current_key):
        with PLUGGY_REQUEST_LOCK:
            _provider_wait_for_gap('pluggy')
            endpoint_group = str(path).strip('/').split('/', 1)[0] or 'root'
            request_id = _api_record_request('pluggy', f'{str(method).upper()}:{endpoint_group}', 0)
            if not request_id:
                raise RuntimeError('Não foi possível registrar a chamada Pluggy com segurança.')
            try:
                with EXTERNAL_HTTP_REQUEST_LOCK:
                    result = requests.request(method, url, headers={'X-API-KEY': current_key, 'Accept': 'application/json'}, params=params, timeout=35)
            except requests.RequestException:
                _api_update_request_status(request_id, 0)
                _provider_set_cooldown('pluggy', 30, 0, 'network_error')
                raise
            _api_update_request_status(request_id, result.status_code)
            _pluggy_apply_retry_cooldown(result)
            return result

    response = perform(key)
    if response.status_code == 401 and not force_auth:
        key = _pluggy_api_key(force=True)
        response = perform(key)
    response.raise_for_status()
    return response.json() if response.content else {}


def _pluggy_results(path, params=None):
    params = dict(params or {})
    params.setdefault('pageSize', 500)
    page = 1
    output = []
    while page <= 100:
        current = dict(params)
        current['page'] = page
        data = _pluggy_request('GET', path, params=current)
        rows = data.get('results') or []
        output.extend(rows)
        total_pages = int(data.get('totalPages') or 1)
        if page >= total_pages or not rows:
            break
        page += 1
    return output


def _pluggy_date(value):
    raw = str(value or '').strip()
    if not raw:
        return ''
    try:
        return datetime.fromisoformat(raw.replace('Z', '+00:00')).astimezone(TZ).date().isoformat()
    except Exception:
        try:
            return date.fromisoformat(raw[:10]).isoformat()
        except Exception:
            return ''


def _pluggy_asset_type(investment):
    """Classifica pelo tipo oficial da Pluggy, preservando fundos de renda fixa."""
    kind = str(investment.get('type') or '').strip().upper().replace('-', '_').replace(' ', '_')
    subtype = str(investment.get('subtype') or '').strip().upper().replace('-', '_').replace(' ', '_')
    name = str(investment.get('name') or '').upper()
    code = str(investment.get('code') or '').upper()

    # O campo type é a classificação principal. MUTUAL_FUND + FIXED_INCOME_FUND
    # continua sendo fundo, não um título individual de renda fixa.
    if kind == 'FIXED_INCOME':
        return 'renda_fixa'
    if kind in ('MUTUAL_FUND', 'FUND', 'INVESTMENT_FUND', 'FUND_QUOTA'):
        return 'fundo'
    if kind in ('ETF', 'EXCHANGE_TRADED_FUND'):
        return 'etf'
    if kind in ('REAL_ESTATE_FUND', 'REIT', 'FII'):
        return 'fii'
    if kind in ('BDR', 'BRAZILIAN_DEPOSITARY_RECEIPT'):
        return 'bdr'

    if kind in ('EQUITY', 'STOCK', 'SHARE', 'SHARES'):
        if subtype in ('REAL_ESTATE_FUND', 'REIT', 'FII'):
            return 'fii'
        if subtype in ('ETF', 'EXCHANGE_TRADED_FUND'):
            return 'etf'
        if subtype in ('BDR', 'BRAZILIAN_DEPOSITARY_RECEIPT'):
            return 'bdr'
        if subtype in ('STOCK', 'SHARE', 'SHARES'):
            return 'acao'
        return 'outros'

    if kind == 'COE' or subtype == 'STRUCTURED_NOTE':
        return 'outros'
    if kind == 'SECURITY' or subtype == 'RETIREMENT':
        return 'outros'

    # Compatibilidade com payloads antigos e campos sem enum oficial.
    fixed_subtypes = {
        'TREASURY', 'CDB', 'RDB', 'LCI', 'LCA', 'LC', 'LF', 'CRI', 'CRA',
        'DEBENTURES', 'DEBENTURE', 'CORPORATE_DEBT', 'FIXED_INCOME'
    }
    if subtype in fixed_subtypes or kind in fixed_subtypes:
        return 'renda_fixa'
    if any(marker in name or marker in code for marker in (
        'CDB', 'RDB', 'LCI', 'LCA', 'TESOURO', 'DEBENTURE', 'DEBÊNTURE'
    )):
        return 'renda_fixa'
    if subtype in ('STOCK', 'SHARE', 'SHARES') or kind in ('EQUITY', 'STOCK', 'SHARE', 'SHARES'):
        return 'acao'
    if subtype in ('MUTUAL_FUND', 'FUND', 'INVESTMENT_FUND', 'FUND_QUOTA',
                   'MULTIMARKET_FUND', 'FIXED_INCOME_FUND', 'STOCK_FUND',
                   'ETF_FUND', 'OFFSHORE_FUND', 'FIP_FUND', 'EXCHANGE_FUND',
                   'FI_INFRA', 'FI_AGRO'):
        return 'fundo'
    if subtype in ('ETF', 'EXCHANGE_TRADED_FUND'):
        return 'etf'
    if subtype in ('REAL_ESTATE_FUND', 'REIT', 'FII'):
        return 'fii'
    if subtype in ('BDR', 'BRAZILIAN_DEPOSITARY_RECEIPT'):
        return 'bdr'
    return 'outros'


def _pluggy_ticker(investment):
    kind = str(investment.get('type') or '').strip().upper().replace('-', '_').replace(' ', '_')
    subtype = str(investment.get('subtype') or '').strip().upper().replace('-', '_').replace(' ', '_')
    candidates = [investment.get('code'), investment.get('ticker'), investment.get('symbol')]
    for candidate in candidates:
        value = str(candidate or '').strip().upper()
        # Standard Brazilian tickers, including most options and BDRs.
        if re.fullmatch(r'[A-Z]{4,6}[0-9]{1,3}', value):
            return value

    is_fund = kind in ('MUTUAL_FUND', 'FUND', 'INVESTMENT_FUND', 'FUND_QUOTA') or subtype in (
        'MUTUAL_FUND', 'FUND', 'INVESTMENT_FUND', 'FUND_QUOTA',
        'MULTIMARKET_FUND', 'FIXED_INCOME_FUND', 'STOCK_FUND',
        'ETF_FUND', 'OFFSHORE_FUND', 'FIP_FUND', 'EXCHANGE_FUND',
        'FI_INFRA', 'FI_AGRO'
    )
    if is_fund:
        cnpj = re.sub(r'[^0-9]', '', str(investment.get('code') or '').strip())
        if len(cnpj) == 14:
            return 'FND' + cnpj
        investment_id = re.sub(r'[^A-Z0-9]', '', str(investment.get('id') or '').upper())
        if investment_id:
            return 'FND' + investment_id[:18]

    # Equity/ETF subtypes such as OPTIONS and DERIVATIVES may have non-standard
    # exchange symbols. Preserve the provider code or a stable internal ID rather
    # than silently dropping an otherwise valid variable-income position.
    if kind in ('EQUITY', 'ETF'):
        for candidate in candidates:
            value = re.sub(r'[^A-Z0-9._-]', '', str(candidate or '').strip().upper())
            if 2 <= len(value) <= 32 and re.search(r'[A-Z]', value) and not re.fullmatch(r'\d{14}', value):
                return value
        isin = re.sub(r'[^A-Z0-9]', '', str(investment.get('isin') or '').strip().upper())
        if len(isin) == 12:
            return 'ISIN' + isin
        investment_id = re.sub(r'[^A-Z0-9]', '', str(investment.get('id') or '').upper())
        if investment_id:
            return 'PLG' + investment_id[:18]
    return ''

_ASSET_CLASS_CACHE = {}
_ASSET_CLASS_CACHE_TTL = 24 * 60 * 60


def _refine_pluggy_asset_type(investment):
    """Classifica pelo subtipo Pluggy e valida com o cadastro de ativos da brapi."""
    kind = _pluggy_asset_type(investment)
    ticker = _pluggy_ticker(investment)
    # Fundos usam o saldo/cota institucional, não a consulta de ações da Brapi.
    if kind == 'fundo' or ticker.startswith(('FND', 'ISIN', 'PLG')):
        return kind
    if not ticker:
        return kind
    now = time.time()
    cache_id = (active_scope_key(), ticker)
    cached = _ASSET_CLASS_CACHE.get(cache_id)
    if cached and now - cached[0] < _ASSET_CLASS_CACHE_TTL:
        return cached[1]
    cache_key = 'pluggy_asset_class:' + ticker
    saved = db().execute('SELECT valor FROM integracao_estado WHERE chave=?', (cache_key,)).fetchone()
    if saved and saved['valor']:
        _ASSET_CLASS_CACHE[cache_id] = (now, saved['valor'])
        return saved['valor']
    token = _brapi_token()
    headers = {'Authorization': f'Bearer {token}'} if token else {}
    resolved = kind
    try:
        response = _brapi_get('https://brapi.dev/api/quote/list',
            params={'search': ticker, 'limit': 50}, headers=headers, timeout=10, cache_ttl=7 * 86400, stale_ttl=30 * 86400)
        response.raise_for_status()
        stocks = response.json().get('stocks') or []
        match = next((row for row in stocks if str(row.get('stock') or row.get('symbol') or '').upper() == ticker), None)
        if match:
            subtype = str(match.get('subType') or '').strip().lower().replace('_', '-')
            market_type = str(match.get('type') or '').strip().lower()
            mapping = {'fii':'fii','etf':'etf','bdr':'bdr','stock':'acao','unit':'acao',
                       'fi-infra':'fundo','fi-agro':'fundo','fidc':'fundo','fip':'fundo'}
            if subtype in mapping: resolved = mapping[subtype]
            elif market_type == 'bdr': resolved = 'bdr'
            elif market_type == 'fund': resolved = 'fundo'
            elif market_type == 'stock': resolved = 'acao'
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        pass
    _ASSET_CLASS_CACHE[cache_id] = (now, resolved)
    db().execute('INSERT INTO integracao_estado(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor',
                 (cache_key, resolved))
    return resolved


def _pluggy_expenses_total(movement):
    expenses = movement.get('expenses')
    if not isinstance(expenses, dict): return 0.0
    total = 0.0
    for value in expenses.values():
        try: total += abs(float(value or 0))
        except (TypeError, ValueError): pass
    return round(total, 2)


def _pluggy_average_purchase_price(ticker):
    """Calcula preço médio ponderado com compras/vendas efetivamente importadas."""
    rows = db().execute(
        "SELECT movement_type,quantity,unit_value,amount,raw_json FROM pluggy_investment_transactions "
        "WHERE UPPER(ticker)=? ORDER BY transaction_date,transaction_id", (str(ticker).upper(),)
    ).fetchall()
    quantity = cost = 0.0
    found_buy = False
    for row in rows:
        movement = str(row['movement_type'] or '').upper()
        qty = abs(float(row['quantity'] or 0))
        if qty <= 0: continue
        price = abs(float(row['unit_value'] or 0))
        if price <= 0: price = abs(float(row['amount'] or 0)) / qty
        if movement == 'BUY':
            try: raw = json.loads(row['raw_json'] or '{}')
            except (TypeError, ValueError): raw = {}
            # Preço médio ponderado: soma dos valores de compra dividida
            # pela quantidade de cotas, sem incorporar proventos ou taxas.
            quantity += qty
            cost += qty * price
            found_buy = True
        elif movement == 'SELL' and quantity > 0:
            sold = min(qty, quantity)
            average = cost / quantity
            quantity -= sold
            cost = max(0.0, cost - sold * average)
    return (cost / quantity) if found_buy and quantity > 1e-8 else None


def _pluggy_fixed_income_snapshot_rows(item_id, investments, snapshot_date, now_text):
    """Atualiza snapshots de renda variável e fundos negociáveis.

    Títulos individuais classificados como renda_fixa são excluídos mesmo
    quando a Pluggy informa saldo, indexador e taxa completos.
    """
    if not snapshot_date:
        return 0, 0, 0
    fixed_count = market_count = skipped_fixed = 0
    origin_tag = 'PluggySnapshot:' + item_id
    # Recria somente os lançamentos-snapshot desta conexão, sem tocar nos manuais.
    previous_snapshots = [dict(row) for row in db().execute(
        'SELECT * FROM pluggy_position_snapshots WHERE item_id=?', (item_id,)
    ).fetchall()]
    current_investment_ids = {str(row.get('id') or '') for row in investments}
    previous_by_investment = {str(row.get('investment_id') or ''): row for row in previous_snapshots}
    current_market_quantities = {}
    db().execute("DELETE FROM operacoes WHERE detalhes LIKE ?", ('%' + origin_tag + '%',))
    db().execute('DELETE FROM pluggy_position_snapshots WHERE item_id=?', (item_id,))
    for investment in investments:
        asset_type = _refine_pluggy_asset_type(investment)
        investment_id = str(investment.get('id') or '').strip()
        if not investment_id:
            continue
        balance = float(investment.get('balance') or investment.get('amount') or investment.get('value') or 0)
        principal = float(investment.get('amountOriginal') or investment.get('amountInvested') or balance)
        details = investment.get('details') if isinstance(investment.get('details'), dict) else {}
        if asset_type == 'renda_fixa':
            # Títulos individuais de renda fixa não são importados para a carteira.
            # O snapshot anterior desta conexão já foi removido acima.
            continue
        elif (
            asset_type in ('acao', 'fii', 'etf', 'bdr', 'fundo', 'stocks', 'internacional', 'cripto', 'reit')
            or (asset_type == 'outros' and str(investment.get('type') or '').strip().upper() in ('EQUITY', 'ETF'))
        ):
            # Snapshot autoritativo inclusive para subtipos de renda variável
            # ainda não classificados pelo painel, como DERIVATIVES e OPTION.
            symbol = _pluggy_ticker(investment)
            quantity = max(0.0, float(investment.get('quantity') or 0))
            status = str(investment.get('status') or '').upper()
            if status in ('RETIRADA_TOTAL', 'TOTAL_WITHDRAWAL', 'CLOSED', 'INACTIVE'):
                quantity = 0.0
            if symbol:
                current_market_quantities[symbol] = current_market_quantities.get(symbol, 0.0) + quantity
                previous = previous_by_investment.get(investment_id) or {}
                baseline_at = str(previous.get('baseline_at') or previous.get('snapshot_at') or now_text)
                db().execute(
                    "INSERT OR REPLACE INTO pluggy_position_snapshots "
                    "(item_id,investment_id,ticker,asset_type,quantity,amount_original,balance,snapshot_at,baseline_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    (item_id, investment_id, symbol, asset_type, quantity, principal, balance, now_text, baseline_at)
                )
                market_count += 1
            continue
        else:
            status = str(investment.get('status') or '').upper()
            symbol = _pluggy_ticker(investment)
            if status in ('RETIRADA_TOTAL', 'TOTAL_WITHDRAWAL', 'CLOSED', 'INACTIVE') and symbol:
                previous = previous_by_investment.get(investment_id) or {}
                baseline_at = str(previous.get('baseline_at') or previous.get('snapshot_at') or now_text)
                db().execute(
                    "INSERT OR REPLACE INTO pluggy_position_snapshots "
                    "(item_id,investment_id,ticker,asset_type,quantity,amount_original,balance,snapshot_at,baseline_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    (item_id, investment_id, symbol, asset_type, 0.0, 0.0, 0.0, now_text, baseline_at)
                )
                current_market_quantities[symbol] = current_market_quantities.get(symbol, 0.0)
                market_count += 1
            continue
        db().execute(
            """INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,
               data_registro,data_execucao,detalhes) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (symbol, asset_type, 'compra', quantity, price, snapshot_date, 0.0, 'executada',
             snapshot_date, snapshot_date + 'T10:00:00-03:00', json.dumps(contract, ensure_ascii=False))
        )
    # Se uma posição deixou de constar na lista atual da corretora, ela não pode
    # reaparecer por compras antigas: grava uma posição encerrada para aquele id.
    for old in previous_snapshots:
        if old['investment_id'] not in current_investment_ids:
            baseline_at = str(old.get('baseline_at') or old.get('snapshot_at') or now_text)
            db().execute(
                "INSERT OR REPLACE INTO pluggy_position_snapshots "
                "(item_id,investment_id,ticker,asset_type,quantity,amount_original,balance,snapshot_at,baseline_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (item_id, old['investment_id'], old['ticker'], old['asset_type'], 0.0, 0.0, 0.0, now_text, baseline_at)
            )
            current_market_quantities[str(old['ticker']).upper()] = current_market_quantities.get(str(old['ticker']).upper(), 0.0)
    _pluggy_mark_snapshot_reflected_operations(previous_snapshots, current_market_quantities, now_text)
    return fixed_count, market_count, skipped_fixed


def _reconcile_existing_pluggy_b3_duplicates():
    """Remove apenas operações criadas pela Pluggy que duplicam uma linha B3 inequívoca."""
    pluggy_rows = db().execute(
        "SELECT * FROM operacoes WHERE detalhes LIKE '%Pluggy%' ORDER BY id"
    ).fetchall()
    removed = 0
    for pluggy_op in pluggy_rows:
        details = str(pluggy_op['detalhes'] or '')
        if 'Importação B3' in details or 'Importacao B3' in details:
            continue
        ticker = str(pluggy_op['ticker'] or '').upper()
        side = str(pluggy_op['lado'] or '').lower()
        trade_date = str(pluggy_op['data'] or '')[:10]
        qty = float(pluggy_op['quantidade'] or 0)
        amount = qty * float(pluggy_op['preco'] or 0)
        if not ticker or not trade_date or qty <= 0 or amount <= 0:
            continue
        candidates = db().execute(
            """SELECT * FROM operacoes
               WHERE id<>? AND UPPER(ticker)=? AND lower(lado)=?
                 AND detalhes LIKE '%Importação B3%'
                 AND date(data) BETWEEN date(?,'-3 day') AND date(?,'+3 day')
                 AND ABS(quantidade-?)<=?
                 AND ABS((quantidade*preco)-?)<=MAX(1.00,?*0.01)""",
            (pluggy_op['id'], ticker, side, trade_date, trade_date, qty,
             max(0.00001, qty * 0.001), amount, amount)
        ).fetchall()
        if len(candidates) != 1:
            continue
        b3_op = candidates[0]
        db().execute(
            """UPDATE pluggy_investment_transactions
               SET import_state='matched_existing', imported_operation_id=?, updated_at=?
               WHERE imported_operation_id=?""",
            (int(b3_op['id']), datetime.now(TZ).isoformat(timespec='seconds'), int(pluggy_op['id']))
        )
        db().execute('DELETE FROM operacoes WHERE id=?', (int(pluggy_op['id']),))
        removed += 1
    if removed:
        db().commit()
    return removed



_PLUGGY_VARIABLE_ASSET_TYPES = frozenset({'acao', 'fii', 'etf', 'bdr', 'stocks', 'internacional', 'reit', 'cripto', 'fundo'})


def _pluggy_reconcile_variable_manual_operation(item_id, external_id, ticker, asset_type,
                                                side, trade_date, quantity, price, costs,
                                                amount, movement, description, now_text):
    """Replace only confirmed same-day manual variable-income quantities with Pluggy data.

    The manual rows remain untouched until a real BUY/SELL movement arrives from
    Pluggy. Equal quantities are converted to the broker's confirmed operation;
    a larger broker quantity is split into the confirmed manual portion plus
    only the missing Pluggy quantity. Any manual excess remains manual.
    """
    kind = str(asset_type or '').strip().lower()
    symbol = str(ticker or '').strip().upper()
    op_side = str(side or '').strip().lower()
    day = str(trade_date or '')[:10]
    quantity = abs(float(quantity or 0))
    price = abs(float(price or 0))
    costs = max(0.0, float(costs or 0))
    if (kind not in _PLUGGY_VARIABLE_ASSET_TYPES or not symbol or not day
            or op_side not in ('compra', 'venda') or quantity <= 0 or price <= 0):
        return None

    candidates = db().execute(
        """SELECT * FROM operacoes
           WHERE UPPER(ticker)=? AND lower(tipo)=? AND lower(lado)=?
             AND date(data)=? AND lower(COALESCE(status,''))='executada'
           ORDER BY id""",
        (symbol, kind, op_side, day)
    ).fetchall()
    manual_rows = []
    for row in candidates:
        raw_details = str(row['detalhes'] or '')
        try:
            details = json.loads(raw_details or '{}')
        except (TypeError, ValueError):
            details = {}
        if not isinstance(details, dict):
            details = {}
        origin = str(details.get('origem') or '').strip().lower()
        # Never consume another integration's records or an already confirmed
        # Pluggy row. B3 has its own reconciliation rules and remains separate.
        if origin and origin not in ('manual', 'lançamento manual', 'lancamento manual'):
            continue
        if details.get('pluggy_transaction_id') or 'pluggy' in raw_details.lower():
            continue
        normalized_details = unicodedata.normalize('NFKD', raw_details).encode('ascii', 'ignore').decode('ascii').lower()
        if 'importacao b3' in normalized_details or 'b3_import' in normalized_details:
            continue
        row_data = dict(row)
        row_data['_details_obj'] = details
        manual_rows.append(row_data)

    if not manual_rows:
        return None

    manual_quantity = sum(max(0.0, float(row.get('quantidade') or 0)) for row in manual_rows)
    tolerance = max(0.000001, quantity * 0.000001)
    if manual_quantity <= tolerance:
        return None

    now_iso = str(now_text or datetime.now(TZ).isoformat(timespec='seconds'))
    execution_text = day + 'T10:00:00-03:00'
    base_details = {
        'origem': 'Pluggy',
        'pluggy_transaction_id': str(external_id),
        'item_id': str(item_id),
        'descricao': str(description or movement.get('type') or ''),
        'valor_bruto': float(amount or (quantity * price)),
        'valor_liquido': float(movement.get('netAmount') or amount or (quantity * price)),
        'corretagem_despesas': costs,
        'numero_nota': movement.get('brokerageNumber'),
        'confirmacao_lancamento_manual': True,
        'data_confirmacao': now_iso,
    }

    canonical = manual_rows[0]
    canonical_id = int(canonical['id'])
    matched_ratio = min(1.0, manual_quantity / quantity)
    matched_costs = round(costs * matched_ratio, 2)

    if manual_quantity + tolerance < quantity:
        # The broker confirms more shares than the user entered. Convert the
        # manual portion to Pluggy data and import only the missing quantity.
        matched_details = dict(base_details)
        matched_details['valor_bruto'] = round(float(base_details['valor_bruto']) * matched_ratio, 2)
        matched_details['valor_liquido'] = round(float(base_details['valor_liquido']) * matched_ratio, 2)
        matched_details['corretagem_despesas'] = matched_costs
        db().execute(
            """UPDATE operacoes SET ticker=?,tipo=?,lado=?,quantidade=?,preco=?,data=?,custos=?,
               status='executada',data_execucao=?,detalhes=? WHERE id=?""",
            (symbol, kind, op_side, manual_quantity, price, day, matched_costs,
             execution_text, json.dumps(matched_details, ensure_ascii=False), canonical_id)
        )
        for row in manual_rows[1:]:
            db().execute('DELETE FROM operacoes WHERE id=?', (int(row['id']),))
        missing_quantity = max(0.0, quantity - manual_quantity)
        missing_costs = max(0.0, round(costs - matched_costs, 2))
        if missing_quantity > tolerance:
            missing_details = dict(base_details)
            missing_details['valor_bruto'] = round(float(base_details['valor_bruto']) - float(matched_details['valor_bruto']), 2)
            missing_details['valor_liquido'] = round(float(base_details['valor_liquido']) - float(matched_details['valor_liquido']), 2)
            missing_details['corretagem_despesas'] = missing_costs
            missing_details['pluggy_transaction_part'] = 'quantidade_faltante'
            db().execute(
                """INSERT INTO operacoes
                   (ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (symbol, kind, op_side, missing_quantity, price, day, missing_costs,
                 'executada', day, execution_text,
                 json.dumps(missing_details, ensure_ascii=False))
            )
    else:
        # The manual quantity is equal to or larger than the broker's confirmed
        # movement. Convert the matched portion and preserve any excess as manual.
        remaining_to_confirm = quantity
        manual_remainders = []
        for row in manual_rows:
            row_quantity = max(0.0, float(row.get('quantidade') or 0))
            row_costs = max(0.0, float(row.get('custos') or 0))
            consumed = min(row_quantity, remaining_to_confirm)
            leftover = max(0.0, row_quantity - consumed)
            remaining_to_confirm = max(0.0, remaining_to_confirm - consumed)
            if leftover > tolerance:
                fraction = leftover / row_quantity if row_quantity else 0.0
                manual_remainders.append({
                    'ticker': row['ticker'], 'tipo': row['tipo'], 'lado': row['lado'],
                    'quantidade': leftover, 'preco': row['preco'], 'data': row['data'],
                    'custos': round(row_costs * fraction, 2), 'status': row['status'],
                    'data_registro': row['data_registro'], 'data_execucao': row['data_execucao'],
                    'detalhes': json.dumps(row['_details_obj'], ensure_ascii=False),
                })

        db().execute(
            """UPDATE operacoes SET ticker=?,tipo=?,lado=?,quantidade=?,preco=?,data=?,custos=?,
               status='executada',data_execucao=?,detalhes=? WHERE id=?""",
            (symbol, kind, op_side, quantity, price, day, costs, execution_text,
             json.dumps(base_details, ensure_ascii=False), canonical_id)
        )
        for row in manual_rows[1:]:
            db().execute('DELETE FROM operacoes WHERE id=?', (int(row['id']),))
        for remainder in manual_remainders:
            db().execute(
                """INSERT INTO operacoes
                   (ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (remainder['ticker'], remainder['tipo'], remainder['lado'], remainder['quantidade'],
                 remainder['preco'], remainder['data'], remainder['custos'], remainder['status'],
                 remainder['data_registro'], remainder['data_execucao'], remainder['detalhes'])
            )

    return canonical_id

def _pluggy_import_investment_transaction(item_id, investment, movement, now_text):
    external_id = str(movement.get('id') or '').strip()
    if not external_id:
        return 'sem_id'
    asset_type = _refine_pluggy_asset_type(investment)
    ticker = _pluggy_ticker(investment)
    trade_date = _pluggy_date(movement.get('tradeDate') or movement.get('date'))
    movement_type = str(movement.get('type') or '').upper()
    qty = abs(float(movement.get('quantity') or 0))
    unit_value = abs(float(movement.get('value') or 0))
    amount = abs(float(movement.get('amount') or movement.get('netAmount') or (qty * unit_value)))
    description = str(movement.get('description') or movement_type)
    if asset_type == 'renda_fixa':
        prior=db().execute(
            'SELECT import_state FROM pluggy_investment_transactions WHERE transaction_id=?',
            (external_id,)
        ).fetchone()
        if not prior:
            db().execute(
                """INSERT INTO pluggy_investment_transactions
                   (transaction_id,item_id,investment_id,ticker,transaction_date,description,movement_type,
                    quantity,unit_value,amount,import_state,imported_operation_id,raw_json,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?, 'fixed_income_ignored',NULL,?,?)
                   ON CONFLICT(transaction_id) DO NOTHING""",
                (external_id,item_id,str(investment.get('id') or ''),ticker,trade_date,description,
                 movement_type,qty,unit_value,amount,json.dumps(movement,ensure_ascii=False),now_text)
            )
        return 'fixed_income_ignored'

    state = 'imported_only'
    imported_operation_id = None

    if movement_type in ('BUY', 'SELL') and ticker and trade_date and qty > 0:
        side = 'compra' if movement_type == 'BUY' else 'venda'
        price = unit_value if unit_value > 0 else (amount / qty if qty else 0)
        asset_type = _refine_pluggy_asset_type(investment)
        costs = _pluggy_expenses_total(movement)
        amount_for_match = amount if amount > 0 else qty * price
        manual_match_id = _pluggy_reconcile_variable_manual_operation(
            item_id, external_id, ticker, asset_type, side, trade_date, qty, price,
            costs, amount_for_match, movement, description, now_text
        )
        existing = None
        if manual_match_id is None:
            # The new manual reconciliation is exact-day and variable-income
            # only. Preserve the legacy tolerance for B3 imports and other asset
            # classes, but never auto-match a variable-income manual row from a
            # different day.
            legacy_sql = """SELECT id FROM operacoes
               WHERE UPPER(ticker)=? AND lower(lado)=?
                 AND date(data) BETWEEN date(?,'-3 day') AND date(?,'+3 day')
                 AND ABS(quantidade-?)<=?
                 AND (ABS(preco-?)<=0.03 OR ABS((quantidade*preco)-?)<=MAX(1.00,?*0.01))"""
            legacy_params = [ticker, side, trade_date, trade_date, qty, max(0.00001, qty * 0.001),
                             price, amount_for_match, amount_for_match]
            if asset_type in _PLUGGY_VARIABLE_ASSET_TYPES:
                legacy_sql += " AND detalhes LIKE '%Importação B3%'"
            legacy_sql += ' ORDER BY ABS(julianday(data)-julianday(?)), id LIMIT 1'
            legacy_params.append(trade_date)
            existing = db().execute(legacy_sql, legacy_params).fetchone()
        if manual_match_id is not None:
            imported_operation_id = int(manual_match_id)
            state = 'matched_existing'
        elif existing:
            imported_operation_id = int(existing['id'])
            state = 'matched_existing'
        else:
            # Importa o histórico completo, inclusive anterior ao saldo-base.
            # A posição atual permanece autoritativa no snapshot da Pluggy.
            cursor = db().execute(
                """INSERT INTO operacoes
                   (ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (ticker, asset_type, side, qty, price, trade_date, costs, 'executada',
                 trade_date, trade_date + 'T10:00:00-03:00',
                 json.dumps({'origem':'Pluggy','pluggy_transaction_id':external_id,'item_id':item_id,
                             'descricao':description,'valor_bruto':amount,
                             'valor_liquido':float(movement.get('netAmount') or amount),
                             'corretagem_despesas':costs,'numero_nota':movement.get('brokerageNumber')}, ensure_ascii=False))
            )
            imported_operation_id = int(cursor.lastrowid)
            state = 'imported_operation'

    # Income is only imported as a provento when the investment transaction
    # explicitly identifies a dividend/JCP/rendimento event.
    # Pluggy can use the generic INTEREST type for income, but explicit
    # amortization wording must never create a receipt ledger entry.
    is_income_movement = _is_pluggy_income_movement(
        movement_type, description, movement
    )
    is_income_description = (
        _normalize_provento_category(movement_type, ticker, description, movement)
        in ('JCP', 'DIVIDENDO', 'RENDIMENTO')
        and movement_type not in ('BUY', 'SELL', 'TAX', 'TRANSFER', 'AMORTIZATION')
    )
    income_amount_candidates = _pluggy_amount_candidates(movement, fallback=amount)
    income_receipt_amount = _pluggy_income_receipt_amount(movement, fallback=amount)
    income_gross_amount = income_amount_candidates[0] if income_amount_candidates else amount
    if (is_income_movement or is_income_description) and ticker and trade_date and income_receipt_amount > 0:
        already_imported = db().execute(
            'SELECT external_id,target_id,import_state FROM pluggy_imported_events WHERE external_id=?',
            (external_id,)
        ).fetchone()
        target_id = int(already_imported['target_id']) if already_imported and already_imported['target_id'] else None

        if target_id is None:
            # Reconcile one pre-existing manual/B3 row, but never reuse a row
            # already assigned to another Pluggy transaction ID. Distinct Pluggy
            # IDs remain distinct receipts even when ticker/date/amount match.
            matched = db().execute(
                """SELECT p.id FROM proventos p
                   WHERE UPPER(p.ticker)=?
                     AND date(p.data) BETWEEN date(?,'-1 day') AND date(?,'+1 day')
                     AND (ABS(p.valor_total-?)<=0.02 OR ABS(p.valor_total-?)<=0.02)
                     AND NOT EXISTS (
                       SELECT 1 FROM pluggy_imported_events pe
                       WHERE pe.event_type='provento' AND pe.target_id=p.id
                     )
                   ORDER BY MIN(ABS(p.valor_total-?),ABS(p.valor_total-?)),
                            ABS(julianday(p.data)-julianday(?)), p.id
                   LIMIT 1""",
                (ticker, trade_date, trade_date, income_gross_amount, income_receipt_amount,
                 income_gross_amount, income_receipt_amount, trade_date)
            ).fetchone()
            if matched:
                target_id = int(matched['id'])
                state = 'matched_existing'
            else:
                cursor = db().execute(
                    'INSERT INTO proventos(ticker,valor_total,data) VALUES(?,?,?)',
                    (ticker, income_receipt_amount, trade_date)
                )
                target_id = int(cursor.lastrowid)
                state = 'imported_provento'

            if already_imported:
                db().execute(
                    """UPDATE pluggy_imported_events
                       SET ticker=?,event_date=?,amount=?,target_id=?,import_state='imported'
                       WHERE external_id=?""",
                    (ticker, trade_date, income_receipt_amount, target_id, external_id)
                )
            else:
                db().execute(
                    """INSERT INTO pluggy_imported_events
                       (external_id,event_type,ticker,event_date,amount,target_id,import_state,created_at)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (external_id, 'provento', ticker, trade_date, income_receipt_amount, target_id, 'imported', now_text)
                )
        else:
            state = 'imported_provento'
            db().execute(
                """UPDATE pluggy_imported_events
                   SET ticker=?,event_date=?,amount=?,import_state='imported'
                   WHERE external_id=? AND event_type='provento'""",
                (ticker, trade_date, income_receipt_amount, external_id)
            )

    db().execute(
        """INSERT INTO pluggy_investment_transactions
           (transaction_id,item_id,investment_id,ticker,transaction_date,description,movement_type,
            quantity,unit_value,amount,import_state,imported_operation_id,raw_json,updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(transaction_id) DO UPDATE SET
             item_id=excluded.item_id, investment_id=excluded.investment_id, ticker=excluded.ticker,
             transaction_date=excluded.transaction_date, description=excluded.description,
             movement_type=excluded.movement_type, quantity=excluded.quantity, unit_value=excluded.unit_value,
             amount=excluded.amount, import_state=CASE
               WHEN pluggy_investment_transactions.import_state IN ('imported_operation','imported_provento','matched_existing')
               THEN pluggy_investment_transactions.import_state ELSE excluded.import_state END,
             imported_operation_id=COALESCE(pluggy_investment_transactions.imported_operation_id,excluded.imported_operation_id),
             raw_json=excluded.raw_json, updated_at=excluded.updated_at""",
        (external_id, item_id, str(investment.get('id') or ''), ticker, trade_date, description,
         movement_type, qty, unit_value, amount, state, imported_operation_id,
         json.dumps(movement, ensure_ascii=False), now_text)
    )
    # Only mark a forecast after the transaction row has actually been upserted.
    if (is_income_movement or is_income_description) and ticker and trade_date and income_receipt_amount > 0:
        _mark_matching_api_forecast_paid(
            external_id, ticker, trade_date, income_gross_amount, movement_type=movement_type,
            description=description, raw_movement=movement,
            alternate_amounts=income_amount_candidates
        )
    return state





def _pluggy_clear_fixed_income_imports(item_id, investments, now_text):
    """Remove imports antigos de renda fixa criados pela Pluggy, preservando manuais/B3."""
    fixed_ids=set()
    for investment in investments or []:
        investment_id=str(investment.get('id') or '').strip()
        if investment_id and _refine_pluggy_asset_type(investment)=='renda_fixa':
            fixed_ids.add(investment_id)
    for row in db().execute(
        'SELECT investment_id,raw_json FROM pluggy_investments WHERE item_id=?',(str(item_id),)
    ).fetchall():
        investment_id=str(row['investment_id'] or '').strip()
        try: investment=json.loads(row['raw_json'] or '{}')
        except (TypeError,ValueError): investment={}
        if investment_id and isinstance(investment,dict) and _refine_pluggy_asset_type(investment)=='renda_fixa':
            fixed_ids.add(investment_id)
    if not fixed_ids:
        return {'operations':0,'dividends':0,'transactions':0}
    marks=','.join('?' for _ in fixed_ids)
    rows=db().execute(
        'SELECT transaction_id,imported_operation_id,import_state FROM pluggy_investment_transactions '
        'WHERE item_id=? AND investment_id IN ('+marks+')',
        [str(item_id),*sorted(fixed_ids)]
    ).fetchall()
    removed_operations=removed_dividends=0
    for row in rows:
        external_id=str(row['transaction_id'] or '')
        operation_id=row['imported_operation_id']
        if operation_id:
            operation=db().execute('SELECT id,detalhes FROM operacoes WHERE id=?',(int(operation_id),)).fetchone()
            if operation:
                try: details=json.loads(operation['detalhes'] or '{}')
                except (TypeError,ValueError): details={}
                if (isinstance(details,dict) and details.get('origem')=='Pluggy'
                        and str(details.get('item_id') or '')==str(item_id)
                        and str(details.get('pluggy_transaction_id') or '')==external_id):
                    removed_operations+=db().execute('DELETE FROM operacoes WHERE id=?',(int(operation_id),)).rowcount
        event=db().execute(
            "SELECT target_id FROM pluggy_imported_events WHERE external_id=? AND event_type='provento'",
            (external_id,)
        ).fetchone()
        if event:
            target_id=event['target_id']
            if row['import_state']=='imported_provento' and target_id is not None:
                other_links=db().execute(
                    "SELECT COUNT(*) FROM pluggy_imported_events WHERE event_type='provento' AND target_id=? AND external_id<>?",
                    (int(target_id),external_id)
                ).fetchone()[0]
                if int(other_links or 0)==0:
                    removed_dividends+=db().execute('DELETE FROM proventos WHERE id=?',(int(target_id),)).rowcount
            # Conciliação com provento manual/B3 perde só o vínculo Pluggy.
            db().execute("DELETE FROM pluggy_imported_events WHERE external_id=? AND event_type='provento'",(external_id,))
        db().execute(
            "UPDATE pluggy_investment_transactions SET import_state='fixed_income_ignored',"
            "imported_operation_id=NULL,updated_at=? WHERE transaction_id=?",
            (str(now_text or datetime.now(TZ).isoformat(timespec='seconds')),external_id)
        )
    return {'operations':removed_operations,'dividends':removed_dividends,'transactions':len(rows)}


@app.route('/api/pluggy/state', methods=['GET'])
def pluggy_state():
    items = db().execute(
        """SELECT i.*,
           (SELECT COUNT(*) FROM pluggy_investments v WHERE v.item_id=i.item_id) AS investments_count,
           (SELECT COUNT(*) FROM pluggy_investment_transactions vtx WHERE vtx.item_id=i.item_id) AS investment_transactions_count,
           (
             SELECT COUNT(*) FROM (
               SELECT UPPER(ps.ticker) AS ticker
               FROM pluggy_position_snapshots ps
               WHERE ps.item_id=i.item_id AND ps.quantity>0
               UNION
               SELECT UPPER(op.ticker) AS ticker
               FROM operacoes op
               WHERE op.status='executada' AND op.lado='compra'
                 AND op.detalhes LIKE '%' || ('PluggySnapshot:' || i.item_id) || '%'
             ) AS registered_positions
           ) AS portfolio_positions_count,
           (
             (SELECT COUNT(*) FROM pluggy_investments v WHERE v.item_id=i.item_id) +
             (SELECT COUNT(*) FROM pluggy_investment_transactions vtx WHERE vtx.item_id=i.item_id) +
             (SELECT COUNT(*) FROM pluggy_position_snapshots ps WHERE ps.item_id=i.item_id) +
             (SELECT COUNT(*) FROM pluggy_transactions tx WHERE tx.item_id=i.item_id) +
             (SELECT COUNT(*) FROM pluggy_accounts a WHERE a.item_id=i.item_id)
           ) AS imported_data_count,
           (SELECT MAX(r.started_at) FROM pluggy_sync_runs r WHERE r.item_id=i.item_id) AS last_attempt_at,
           (SELECT p.last_imported_at FROM pluggy_import_status p WHERE p.item_id=i.item_id) AS last_imported_at,
           (SELECT r.status FROM pluggy_sync_runs r WHERE r.item_id=i.item_id ORDER BY r.started_at DESC LIMIT 1) AS last_sync_status,
           (SELECT r.error FROM pluggy_sync_runs r WHERE r.item_id=i.item_id ORDER BY r.started_at DESC LIMIT 1) AS last_sync_error
           FROM pluggy_items i ORDER BY i.active DESC,i.created_at"""
    ).fetchall()
    investments = db().execute(
        """SELECT investment_id,item_id,code,name,investment_type,subtype,quantity,
                  amount_original,balance,unit_value,status,updated_at
           FROM pluggy_investments ORDER BY name LIMIT 250"""
    ).fetchall()
    return jsonify(items=[dict(row) for row in items], investments=[dict(row) for row in investments])


def _start_pluggy_item_sync_after_add(item_id):
    """Queue an immediate, isolated background sync for a newly added Pluggy Item."""
    wallet_context = _active_wallet_context()
    queued_at = datetime.now(TZ).isoformat(timespec='seconds')

    def run_sync():
        context_token = ACTIVE_WALLET_CONTEXT.set(wallet_context)
        try:
            _pluggy_set_connection_progress(item_id,12,'Na fila para sincronização')
            with app.app_context():
                # Serialize with the local scheduler and other Pluggy sync requests.
                # Waiting here queues this Item without starting concurrent API work.
                PLUGGY_SYNC_LOCK.acquire()
                try:
                    current = db().execute(
                        """SELECT i.active,
                                  (SELECT MAX(r.started_at) FROM pluggy_sync_runs r
                                   WHERE r.item_id=i.item_id) AS last_attempt_at
                           FROM pluggy_items i WHERE i.item_id=?""",
                        (str(item_id),)
                    ).fetchone()
                    if not current or int(current['active'] or 0) != 1:
                        _pluggy_set_connection_progress(item_id,12,'Conexão não está ativa',status='failed',error='A conexão foi removida antes da sincronização.')
                        app.logger.info(
                            'Sincronização imediata Pluggy ignorada: Item removido antes do início.'
                        )
                        return
                    # If the local scheduler already started this Item after it was
                    # added, do not perform the same synchronization a second time.
                    last_attempt = str(current['last_attempt_at'] or '')
                    if last_attempt and last_attempt[:19] >= queued_at[:19]:
                        _pluggy_set_connection_progress(item_id,100,'A sincronização já havia sido iniciada',status='completed')
                        app.logger.info(
                            'Sincronização imediata Pluggy dispensada: o Item já teve uma tentativa recente.'
                        )
                        return
                    _pluggy_set_connection_progress(item_id,15,'Consultando a instituição')
                    with app.test_request_context(
                        '/api/pluggy/sync', method='POST',
                        json={'item_id': str(item_id), 'source': 'connection_added'}
                    ):
                        result = _pluggy_sync_impl()
                    response = result[0] if isinstance(result, tuple) and result else result
                    status_code = result[1] if isinstance(result, tuple) and len(result) > 1 else getattr(response, 'status_code', 200)
                    response_data = response.get_json(silent=True) if hasattr(response, 'get_json') else {}
                    if status_code >= 400 or (isinstance(response_data, dict) and response_data.get('ok') is False):
                        message = (response_data or {}).get('erro') or (response_data or {}).get('error') or f'HTTP {status_code}'
                        current=_pluggy_get_connection_progress(item_id)
                        _pluggy_set_connection_progress(item_id,current.get('progress',15),'Falha na sincronização',status='failed',error=safe_error_text(message,180))
                        app.logger.warning(
                            'Sincronização imediata Pluggy não concluída para o Item recém-adicionado: %s',
                            safe_error_text(message, 160)
                        )
                    else:
                        _pluggy_set_connection_progress(item_id,100,'Conexão sincronizada',status='completed')
                        summary = (response_data or {}).get('summary') or {}
                        app.logger.info(
                            'Sincronização imediata Pluggy concluída para o Item recém-adicionado: %s investimento(s), %s movimentação(ões).',
                            int(summary.get('investments') or 0),
                            int(summary.get('investment_transactions') or 0)
                        )
                finally:
                    PLUGGY_SYNC_LOCK.release()
        except Exception as exc:
            current=_pluggy_get_connection_progress(item_id)
            _pluggy_set_connection_progress(item_id,current.get('progress',15),'Falha na sincronização',status='failed',error=safe_error_text(exc,180))
            app.logger.exception('Falha inesperada ao iniciar a sincronização imediata do Item Pluggy recém-adicionado.')
        finally:
            ACTIVE_WALLET_CONTEXT.reset(context_token)

    worker = threading.Thread(
        target=run_sync,
        daemon=True,
        name='pluggy-add-sync-' + re.sub(r'[^a-zA-Z0-9_-]', '', str(item_id))[:24]
    )
    worker.start()
    return True


def _pluggy_item_imported_data_count(item_id, connection=None):
    """Count durable import records that must be cleared before an Item can be re-added."""
    con = connection or db()
    symbol = str(item_id or '').strip()
    if not symbol:
        return 0

    count = 0
    for table in (
        'pluggy_investments',
        'pluggy_investment_transactions',
        'pluggy_position_snapshots',
        'pluggy_transactions',
        'pluggy_accounts',
    ):
        count += int(con.execute(
            f'SELECT COUNT(*) FROM {table} WHERE item_id=?', (symbol,)
        ).fetchone()[0] or 0)

    investment_ids = [
        str(row[0]) for row in con.execute(
            'SELECT investment_id FROM pluggy_investments WHERE item_id=?',
            (symbol,)
        ).fetchall() if row[0]
    ]
    external_ids = [
        str(row[0]) for row in con.execute(
            'SELECT transaction_id FROM pluggy_investment_transactions WHERE item_id=?',
            (symbol,)
        ).fetchall() if row[0]
    ]
    for offset in range(0, len(external_ids), 400):
        chunk = external_ids[offset:offset + 400]
        marks = ','.join('?' for _ in chunk)
        count += int(con.execute(
            f'SELECT COUNT(*) FROM pluggy_imported_events WHERE external_id IN ({marks})',
            chunk
        ).fetchone()[0] or 0)

    # Pluggy-generated operations and position baselines are also imported data.
    # Keep manual/B3 operations that were merely reconciled with Pluggy untouched.
    operation_rows = con.execute(
        'SELECT detalhes FROM operacoes WHERE detalhes LIKE ? OR detalhes LIKE ?',
        ('%' + symbol + '%', '%PluggySnapshot:' + symbol + '%')
    ).fetchall()
    for row in operation_rows:
        try:
            details = json.loads(row['detalhes'] or '{}')
        except (TypeError, ValueError, KeyError):
            details = {}
        if not isinstance(details, dict):
            continue
        if (
            (details.get('origem') == 'Pluggy' and str(details.get('item_id') or '') == symbol)
            or details.get('pluggy_snapshot') == 'PluggySnapshot:' + symbol
        ):
            count += 1

    cache_keys = [
        'pluggy:item:' + symbol,
        'pluggy:investments:' + symbol,
    ]
    cache_keys.extend(
        'pluggy:investment-transactions:' + investment_id
        for investment_id in investment_ids
    )
    if cache_keys:
        marks = ','.join('?' for _ in cache_keys)
        count += int(con.execute(
            f'SELECT COUNT(*) FROM wallet_snapshot_cache WHERE cache_key IN ({marks})',
            cache_keys
        ).fetchone()[0] or 0)
    return count


def _pluggy_item_registration_error(item_id, connection=None):
    """Return a conflict message when an Item is active or still owns imported data."""
    con = connection or db()
    existing = con.execute(
        'SELECT active FROM pluggy_items WHERE item_id=?', (str(item_id),)
    ).fetchone()
    if not existing:
        return ''
    if int(existing['active'] or 0) == 1:
        return 'Este itemId já está cadastrado nesta carteira. Não é necessário adicioná-lo novamente.'
    if _pluggy_item_imported_data_count(item_id, con) > 0:
        return (
            'Este itemId já foi cadastrado e ainda possui dados de importações salvos. '
            'Desative ou remova a conexão, exclua os dados importados e só então cadastre novamente.'
        )
    return ''


@app.route('/api/pluggy/items', methods=['POST'])
def pluggy_add_item():
    payload = request.get_json(silent=True) or {}
    item_id = str(payload.get('item_id') or '').strip()
    label = str(payload.get('label') or '').strip()[:100]
    if not re.fullmatch(r'[0-9a-fA-F-]{20,50}', item_id):
        return json_error('Informe um itemId válido copiado do Dashboard da Pluggy.')
    registration_error = _pluggy_item_registration_error(item_id)
    if registration_error:
        return json_error(registration_error, 409)
    _pluggy_set_connection_progress(item_id,3,'Validando itemId',reset=True)
    try:
        item = _pluggy_request('GET', '/items/' + item_id)
        _pluggy_set_connection_progress(item_id,8,'Conexão validada')
        connector = item.get('connector') or {}
        connector_name = str(connector.get('name') or item.get('connectorName') or 'MeuPluggy')
        status = str(item.get('status') or 'UNKNOWN')
        consent_expires = str(item.get('consentExpiresAt') or '')
        now_text = datetime.now(TZ).isoformat(timespec='seconds')
        con = db()
        con.execute('BEGIN IMMEDIATE')
        try:
            # Re-check under a write lock: two simultaneous requests must not
            # reactivate or register the same Item while imported data exists.
            registration_error = _pluggy_item_registration_error(item_id, con)
            if registration_error:
                con.rollback()
                return json_error(registration_error, 409)
            existing_item = con.execute(
                'SELECT active FROM pluggy_items WHERE item_id=?', (item_id,)
            ).fetchone()
            was_disconnected = bool(existing_item and int(existing_item['active'] or 0) == 0)
            con.execute(
                """INSERT INTO pluggy_items(item_id,label,connector_name,status,consent_expires_at,active,last_synced_at,created_at,updated_at)
                   VALUES(?,?,?,?,?,1,'',?,?)
                   ON CONFLICT(item_id) DO UPDATE SET label=excluded.label,
                   connector_name=excluded.connector_name,status=excluded.status,
                   consent_expires_at=excluded.consent_expires_at,
                   last_synced_at=CASE WHEN pluggy_items.active=0 THEN '' ELSE pluggy_items.last_synced_at END,
                   active=1,removed_at='',updated_at=excluded.updated_at""",
                (item_id, label or connector_name, connector_name, status, consent_expires, now_text, now_text)
            )
            if was_disconnected:
                con.execute('DELETE FROM pluggy_sync_runs WHERE item_id=?', (item_id,))
            con.commit()
        except Exception:
            con.rollback()
            raise
        _pluggy_set_connection_progress(item_id,10,'Conexão cadastrada')
        try:
            sync_started = _start_pluggy_item_sync_after_add(item_id)
        except Exception:
            sync_started = False
            app.logger.exception('Não foi possível enfileirar a sincronização imediata da conexão Pluggy recém-adicionada.')
        if not sync_started:
            _pluggy_set_connection_progress(item_id,100,'Conexão cadastrada. A sincronização automática fará uma nova tentativa.',status='completed')
        return jsonify(
            ok=True,
            item={'item_id':item_id,'label':label or connector_name,'connector_name':connector_name,'status':status},
            sync_started=bool(sync_started),
            sync_message='Sincronização iniciada em segundo plano.' if sync_started else 'A conexão foi cadastrada; a sincronização automática fará uma nova tentativa.'
        )
    except requests.HTTPError as exc:
        code = exc.response.status_code if exc.response is not None else 502
        detail = ''
        try: detail = (exc.response.json() or {}).get('message') or (exc.response.json() or {}).get('code') or ''
        except Exception: pass
        message='Não foi possível validar o itemId na Pluggy. HTTP %s %s' % (code,safe_error_text(detail,100))
        current=_pluggy_get_connection_progress(item_id)
        _pluggy_set_connection_progress(item_id,current.get('progress',3),'Falha ao validar conexão',status='failed',error=message)
        return json_error(message,400)
    except Exception as exc:
        message='Falha ao validar conexão Pluggy: '+safe_error_text(exc,120)
        current=_pluggy_get_connection_progress(item_id)
        _pluggy_set_connection_progress(item_id,current.get('progress',3),'Falha ao validar conexão',status='failed',error=message)
        return json_error(message,400)


@app.route('/api/pluggy/items/<item_id>/clear', methods=['POST'])
def pluggy_clear_item_data(item_id):
    """Apaga dados importados somente depois que a conexão foi removida."""
    if not PLUGGY_SYNC_LOCK.acquire(blocking=False):
        return json_error('Aguarde a sincronização Pluggy terminar antes de excluir os dados.', 409)
    con = db()
    try:
        item = con.execute(
            'SELECT item_id,label,active FROM pluggy_items WHERE item_id=?',
            (item_id,)
        ).fetchone()
        if not item:
            return json_error('Conexão Pluggy não encontrada.', 404)
        if int(item['active'] or 0) == 1:
            return json_error(
                'Desative a conexão MeuPluggy antes de excluir os dados importados.',
                409
            )
        try:
            # IDs externos e investimentos são necessários para eliminar também
            # snapshots auxiliares persistidos em SQLite.
            external_ids = [r[0] for r in con.execute(
                'SELECT transaction_id FROM pluggy_investment_transactions WHERE item_id=?',
                (item_id,)
            ).fetchall()]
            investment_ids = [r[0] for r in con.execute(
                'SELECT investment_id FROM pluggy_investments WHERE item_id=?',
                (item_id,)
            ).fetchall()]
            event_rows = []
            if external_ids:
                for offset in range(0, len(external_ids), 400):
                    chunk = external_ids[offset:offset + 400]
                    marks = ','.join('?' for _ in chunk)
                    event_rows.extend(con.execute(
                        f"SELECT external_id,event_type,target_id FROM pluggy_imported_events WHERE external_id IN ({marks})",
                        chunk
                    ).fetchall())
            provento_ids = [
                int(row['target_id']) for row in event_rows
                if row['event_type'] == 'provento' and row['target_id'] is not None
            ]

            # Remove only operations generated by this connection. Manual/B3
            # operations merely reconciled with Pluggy remain untouched.
            operation_ids = []
            for row in con.execute('SELECT id,detalhes FROM operacoes').fetchall():
                try:
                    metadata = json.loads(row['detalhes'] or '{}')
                except (TypeError, ValueError):
                    metadata = {}
                if (metadata.get('origem') == 'Pluggy' and metadata.get('item_id') == item_id
                        or metadata.get('pluggy_snapshot') == 'PluggySnapshot:' + item_id):
                    operation_ids.append(int(row['id']))
            for offset in range(0, len(operation_ids), 500):
                chunk = operation_ids[offset:offset + 500]
                marks = ','.join('?' for _ in chunk)
                con.execute(f'DELETE FROM operacoes WHERE id IN ({marks})', chunk)

            deleted_proventos = 0
            for offset in range(0, len(provento_ids), 500):
                chunk = provento_ids[offset:offset + 500]
                marks = ','.join('?' for _ in chunk)
                deleted_proventos += con.execute(
                    f'DELETE FROM proventos WHERE id IN ({marks})', chunk
                ).rowcount

            for offset in range(0, len(external_ids), 400):
                chunk = external_ids[offset:offset + 400]
                marks = ','.join('?' for _ in chunk)
                con.execute(
                    f'DELETE FROM pluggy_imported_events WHERE external_id IN ({marks})',
                    chunk
                )

            deleted = {}
            for table in (
                'pluggy_position_snapshots', 'pluggy_investment_transactions',
                'pluggy_investments', 'pluggy_transactions', 'pluggy_accounts'
            ):
                deleted[table] = con.execute(
                    f'DELETE FROM {table} WHERE item_id=?', (item_id,)
                ).rowcount

            deleted['import_status'] = con.execute(
                'DELETE FROM pluggy_import_status WHERE item_id=?', (item_id,)
            ).rowcount
            # Reset the retry throttle as part of an explicit data reset. Without
            # this, MAX(started_at) in _pluggy_local_poll_cycle can block the next
            # synchronization for five minutes even after last_synced_at is blank.
            deleted['sync_runs'] = con.execute(
                'DELETE FROM pluggy_sync_runs WHERE item_id=?', (item_id,)
            ).rowcount

            cache_keys = [
                'pluggy:item:' + str(item_id),
                'pluggy:investments:' + str(item_id),
            ]
            cache_keys.extend(
                'pluggy:investment-transactions:' + str(investment_id)
                for investment_id in investment_ids
            )
            for cache_key in cache_keys:
                con.execute(
                    'DELETE FROM wallet_snapshot_cache WHERE cache_key=?',
                    (cache_key,)
                )

            con.execute(
                'UPDATE pluggy_items SET last_synced_at=?,updated_at=? WHERE item_id=?',
                ('', datetime.now(TZ).isoformat(timespec='seconds'), item_id)
            )
            con.commit()
            CACHE.clear()
            _portfolio_history_cache().clear()
            _proventos_sync_cache().update(time=0, result=None, signature=None)
            return jsonify(
                ok=True,
                connection=item['label'],
                deleted={
                    **deleted,
                    'operacoes': len(operation_ids),
                    'proventos': deleted_proventos,
                    'eventos': len(event_rows),
                },
                next_step='Ative novamente esta conexão para iniciar uma nova sincronização automática.'
            )
        except Exception:
            con.rollback()
            raise
    finally:
        PLUGGY_SYNC_LOCK.release()


@app.route('/api/pluggy/items/<item_id>', methods=['DELETE'])
def pluggy_remove_item(item_id):
    """Unlink a Pluggy connection while retaining its imported history for cleanup."""
    if not PLUGGY_SYNC_LOCK.acquire(blocking=False):
        return json_error('Aguarde a sincronização Pluggy terminar antes de remover a conexão.', 409)
    try:
        con = db()
        now_text = datetime.now(TZ).isoformat(timespec='seconds')
        item = con.execute(
            "SELECT item_id FROM pluggy_items WHERE item_id=? AND COALESCE(removed_at,'')=''",
            (str(item_id),)
        ).fetchone()
        if not item:
            return json_error('Conexão Pluggy não encontrada ou já removida.', 404)
        con.execute(
            "UPDATE pluggy_items SET active=0,removed_at=?,updated_at=? WHERE item_id=?",
            (now_text, now_text, str(item_id))
        )
        con.commit()
        return jsonify(ok=True, removed=True, data_preserved=True)
    finally:
        PLUGGY_SYNC_LOCK.release()


PLUGGY_SYNC_LOCK = threading.Lock()

@app.route('/api/pluggy/items/<item_id>/status', methods=['PATCH'])
def pluggy_set_item_status(item_id):
    """Enable/disable one Pluggy Item without deleting its imported records."""
    payload = request.get_json(silent=True) or {}
    desired_active = payload.get('active')
    if not isinstance(desired_active, bool):
        return json_error('Informe se a conexão deve ficar ativada ou desativada.', 400)

    if not PLUGGY_SYNC_LOCK.acquire(blocking=False):
        return json_error('Aguarde a sincronização Pluggy terminar antes de alterar o estado da conexão.', 409)

    try:
        con = db()
        item = con.execute(
            'SELECT item_id,active,removed_at FROM pluggy_items WHERE item_id=?',
            (str(item_id),)
        ).fetchone()
        if not item:
            return json_error('Conexão Pluggy não encontrada.', 404)
        if str(item['removed_at'] or '').strip():
            return json_error('Esta conexão já foi removida. Cadastre o itemId novamente após limpar os dados importados.', 409)

        current_active = bool(int(item['active'] or 0))
        if current_active == desired_active:
            return jsonify(
                ok=True, active=desired_active, sync_started=False,
                message='Conexão já estava ' + ('ativada.' if desired_active else 'desativada.')
            )

        now_text = datetime.now(TZ).isoformat(timespec='seconds')
        if desired_active:
            # Existing imported external IDs remain in SQLite, preventing duplicate
            # transactions when this connection is synchronized again.
            con.execute(
                'UPDATE pluggy_items SET active=1,last_synced_at=?,updated_at=? WHERE item_id=?',
                ('', now_text, str(item_id))
            )
        else:
            # The automatic poller selects active=1 only. Imported records are preserved.
            con.execute(
                'UPDATE pluggy_items SET active=0,updated_at=? WHERE item_id=?',
                (now_text, str(item_id))
            )
        con.commit()
    finally:
        PLUGGY_SYNC_LOCK.release()

    if desired_active:
        _pluggy_set_connection_progress(
            item_id, 8, 'Preparando nova sincronização', status='running', reset=True
        )
        try:
            sync_started = _start_pluggy_item_sync_after_add(item_id)
        except Exception:
            sync_started = False
            app.logger.exception('Não foi possível iniciar a sincronização após reativar o Item Pluggy.')
        message = (
            'Conexão ativada. Nova sincronização iniciada em segundo plano.'
            if sync_started else
            'Conexão ativada. O agendador automático fará uma nova tentativa.'
        )
        return jsonify(ok=True, active=True, sync_started=bool(sync_started), message=message)

    _pluggy_set_connection_progress(
        item_id, 0, 'Sincronização desativada', status='disabled', reset=True
    )
    return jsonify(
        ok=True, active=False, sync_started=False,
        message='Conexão desativada. A sincronização automática foi interrompida e os dados foram preservados.'
    )

PLUGGY_CONNECTION_PROGRESS = {}
PLUGGY_CONNECTION_PROGRESS_LOCK = threading.RLock()


def _pluggy_set_connection_progress(item_id, progress, phase, status='running', error='', reset=False):
    key=(active_scope_key(),str(item_id or ''))
    now_text=datetime.now(TZ).isoformat(timespec='seconds')
    try: value=max(0,min(100,int(progress)))
    except (TypeError,ValueError,OverflowError): value=0
    with PLUGGY_CONNECTION_PROGRESS_LOCK:
        previous={} if reset else dict(PLUGGY_CONNECTION_PROGRESS.get(key) or {})
        if previous and status=='running' and previous.get('status')=='running':
            value=max(value,int(previous.get('progress') or 0))
        if status=='completed': value=100
        record={
            'item_id':str(item_id or ''),'progress':value,'phase':str(phase or ''),
            'status':str(status or 'running'),'error':str(error or ''),
            'started_at':previous.get('started_at') or now_text,'updated_at':now_text
        }
        PLUGGY_CONNECTION_PROGRESS[key]=record
        return dict(record)


def _pluggy_get_connection_progress(item_id):
    key=(active_scope_key(),str(item_id or ''))
    with PLUGGY_CONNECTION_PROGRESS_LOCK:
        record=dict(PLUGGY_CONNECTION_PROGRESS.get(key) or {})
    return record or {'item_id':str(item_id or ''),'progress':0,'phase':'Aguardando início','status':'pending','error':''}


@app.route('/api/pluggy/items/<item_id>/progress', methods=['GET'])
def pluggy_item_progress(item_id):
    return jsonify(_pluggy_get_connection_progress(item_id))


@app.route('/api/pluggy/sync', methods=['POST'])
def pluggy_sync():
    if not PLUGGY_SYNC_LOCK.acquire(blocking=False):
        return json_error('Já existe uma sincronização Pluggy em andamento.', 409)
    try:
        return _pluggy_sync_impl()
    finally:
        PLUGGY_SYNC_LOCK.release()


def _pluggy_retry_error(message, status=503, retry_after=30):
    try:
        delay = max(1, int(retry_after))
    except (TypeError, ValueError, OverflowError):
        delay = 30
    response = jsonify(ok=False, erro=str(message), retry_after=delay)
    response.status_code = int(status)
    response.headers['Retry-After'] = str(delay)
    return response


def _pluggy_finish_failed_run(sync_run_id, error):
    """Close only the still-running markers; already committed checkpoints remain intact."""
    try:
        db().execute(
            "UPDATE pluggy_sync_runs SET status='failed',finished_at=?,error=? WHERE run_id LIKE ? AND status='running'",
            (datetime.now(TZ).isoformat(timespec='seconds'), safe_error_text(error, 180), str(sync_run_id) + ':%')
        )
        db().commit()
    except sqlite3.Error:
        try:
            db().rollback()
        except sqlite3.Error:
            pass


def _pluggy_sync_impl():
    payload = request.get_json(silent=True) or {}
    requested_item_id = str(payload.get('item_id') or '').strip()
    connection_progress_item_id = requested_item_id if str(payload.get('source') or '') == 'connection_added' else ''
    if connection_progress_item_id:
        _pluggy_set_connection_progress(connection_progress_item_id,15,'Iniciando sincronização')
    if requested_item_id:
        all_items = db().execute(
            'SELECT * FROM pluggy_items WHERE active=1 AND item_id=? ORDER BY created_at',
            (requested_item_id,)
        ).fetchall()
        if not all_items:
            return json_error('Conexão Pluggy não encontrada ou inativa.', 404)
    else:
        all_items = db().execute('SELECT * FROM pluggy_items WHERE active=1 ORDER BY created_at').fetchall()
    if not all_items:
        return json_error('Adicione ao menos um itemId do MeuPluggy antes de sincronizar.')
    # A sincronização é acionada pelo verificador local periódico ou manualmente.
    items = list(all_items)
    summary = {'items':0,'investments':0,
               'investment_transactions':0,'operations_imported':0,'operations_matched':0,
               'dividends_imported':0,'duplicates_ignored':0,'b3_duplicates_reconciled':0,
               'warnings':[]}
    now_text = datetime.now(TZ).isoformat(timespec='seconds')
    sync_run_id = uuid.uuid4().hex
    try:
        for local_item in items:
            db().execute(
                "INSERT INTO pluggy_sync_runs(run_id,item_id,started_at,status) VALUES(?,?,?,'running')",
                (sync_run_id + ':' + str(local_item['item_id']), str(local_item['item_id']), now_text)
            )
        db().commit()
        _pluggy_api_key()
        summary['b3_duplicates_reconciled'] = _reconcile_existing_pluggy_b3_duplicates()
        for local_item in items:
            item_id = local_item['item_id']
            item_has_new_data = False
            if connection_progress_item_id:
                _pluggy_set_connection_progress(item_id,20,'Consultando a instituição')
            item = _pluggy_request('GET', '/items/' + item_id)
            investments = _pluggy_results('/investments', {'itemId':item_id})
            total_investments = len(investments) if isinstance(investments,list) else 0
            if connection_progress_item_id:
                _pluggy_set_connection_progress(item_id,25,f'Investimentos encontrados: {total_investments}')
            # Além das tabelas relacionais, preserva a resposta externa completa
            # para auditoria/recuperação após reinício. Respostas vazias nunca
            # substituem uma fotografia válida anterior.
            if isinstance(item, dict) and item:
                _wallet_snapshot_store(
                    'pluggy:item:' + str(item_id),
                    {'item': item, 'item_id': str(item_id), 'captured_at': now_text},
                    source='Pluggy · Item'
                )
            if isinstance(investments, list) and investments:
                _wallet_snapshot_store(
                    'pluggy:investments:' + str(item_id),
                    {'item_id': str(item_id), 'items': investments, 'captured_at': now_text},
                    source='Pluggy · investimentos'
                )
            summary['items'] += 1
            connector = item.get('connector') or {}
            db().execute(
                'UPDATE pluggy_items SET connector_name=?,status=?,consent_expires_at=?,updated_at=? WHERE item_id=?',
                (str(connector.get('name') or local_item['connector_name'] or 'MeuPluggy'),
                 str(item.get('status') or ''), str(item.get('consentExpiresAt') or ''),
                 now_text, item_id)
            )
            for investment_index, investment in enumerate(investments,start=1):
                if connection_progress_item_id:
                    current_progress=25+int(55*(investment_index-1)/max(1,total_investments))
                    _pluggy_set_connection_progress(item_id,current_progress,
                        f'Importando investimentos ({investment_index}/{total_investments})')
                investment_id = str(investment.get('id') or '')
                if not investment_id: continue
                previous_investment = db().execute(
                    """SELECT code,name,investment_type,subtype,quantity,amount_original,balance,unit_value,status
                       FROM pluggy_investments WHERE investment_id=? AND item_id=?""",
                    (investment_id, item_id)
                ).fetchone()
                if not previous_investment:
                    item_has_new_data = True
                else:
                    current_text = {
                        'code': str(investment.get('code') or ''),
                        'name': str(investment.get('name') or ''),
                        'investment_type': str(investment.get('type') or ''),
                        'subtype': str(investment.get('subtype') or ''),
                        'status': str(investment.get('status') or ''),
                    }
                    current_numbers = {
                        'quantity': float(investment.get('quantity') or 0),
                        'amount_original': float(investment.get('amountOriginal') or 0),
                        'balance': float(investment.get('balance') or 0),
                        'unit_value': float(investment.get('value') or 0),
                    }
                    item_has_new_data = item_has_new_data or any(
                        str(previous_investment[key] or '') != value
                        for key, value in current_text.items()
                    ) or any(
                        abs(float(previous_investment[key] or 0) - value) > 1e-8
                        for key, value in current_numbers.items()
                    )
                db().execute(
                    """INSERT INTO pluggy_investments(investment_id,item_id,code,name,investment_type,subtype,quantity,
                       amount_original,balance,unit_value,status,raw_json,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(investment_id) DO UPDATE SET item_id=excluded.item_id,code=excluded.code,name=excluded.name,
                       investment_type=excluded.investment_type,subtype=excluded.subtype,quantity=excluded.quantity,
                       amount_original=excluded.amount_original,balance=excluded.balance,unit_value=excluded.unit_value,
                       status=excluded.status,raw_json=excluded.raw_json,updated_at=excluded.updated_at""",
                    (investment_id,item_id,str(investment.get('code') or ''),str(investment.get('name') or ''),
                     str(investment.get('type') or ''),str(investment.get('subtype') or ''),
                     float(investment.get('quantity') or 0),float(investment.get('amountOriginal') or 0),
                     float(investment.get('balance') or 0),float(investment.get('value') or 0),
                     str(investment.get('status') or ''),json.dumps(investment,ensure_ascii=False),now_text)
                )
                summary['investments'] += 1
                asset_type = _refine_pluggy_asset_type(investment)
                if asset_type == 'outros':
                    summary['warnings'].append(
                        'Tipo de investimento não reconhecido pela classificação automática: ' +
                        str(investment.get('name') or investment.get('type') or investment_id)[:90]
                    )
                inv_transactions = _pluggy_results('/investments/' + investment_id + '/transactions')
                if isinstance(inv_transactions, list) and inv_transactions:
                    _wallet_snapshot_store(
                        'pluggy:investment-transactions:' + investment_id,
                        {
                            'item_id': str(item_id),
                            'investment_id': investment_id,
                            'items': inv_transactions,
                            'captured_at': now_text,
                        },
                        source='Pluggy · movimentações de investimento'
                    )
                for movement in inv_transactions:
                    summary['investment_transactions'] += 1
                    external_id = str(movement.get('id') or '').strip()
                    if external_id and not db().execute(
                        'SELECT 1 FROM pluggy_investment_transactions WHERE transaction_id=? AND item_id=?',
                        (external_id, item_id)
                    ).fetchone():
                        item_has_new_data = True
                    if asset_type == 'renda_fixa':
                        _pluggy_import_investment_transaction(item_id,investment,movement,now_text)
                        continue
                    prior = db().execute(
                        'SELECT import_state,imported_operation_id,raw_json FROM pluggy_investment_transactions WHERE transaction_id=?',
                        (external_id,)
                    ).fetchone() if external_id else None
                    if prior and prior['import_state'] in ('imported_operation','imported_provento','matched_existing','provento_duplicado_ignorado'):
                        if prior['imported_operation_id']:
                            if prior['import_state'] == 'imported_operation':
                                try: old_movement = json.loads(prior['raw_json'] or '{}')
                                except (TypeError, ValueError): old_movement = {}
                                old_qty = abs(float(old_movement.get('quantity') or 0))
                                old_price = abs(float(old_movement.get('value') or 0))
                                if old_price <= 0 and old_qty > 0:
                                    old_price = abs(float(old_movement.get('amount') or 0)) / old_qty
                                db().execute('UPDATE operacoes SET tipo=?,preco=?,custos=? WHERE id=?',
                                    (_refine_pluggy_asset_type(investment), old_price,
                                     _pluggy_expenses_total(old_movement), int(prior['imported_operation_id'])))
                            else:
                                db().execute('UPDATE operacoes SET tipo=? WHERE id=?',
                                    (_refine_pluggy_asset_type(investment), int(prior['imported_operation_id'])))
                        summary['duplicates_ignored'] += 1
                        continue
                    state = _pluggy_import_investment_transaction(item_id, investment, movement, now_text)
                    if state == 'imported_operation': summary['operations_imported'] += 1
                    elif state == 'matched_existing': summary['operations_matched'] += 1
                    elif state == 'imported_provento': summary['dividends_imported'] += 1
                    elif state == 'provento_duplicado_ignorado': summary['duplicates_ignored'] += 1
                db().execute(
                    "UPDATE pluggy_sync_runs SET last_investment_id=? WHERE run_id=? AND status='running'",
                    (investment_id, sync_run_id + ':' + str(item_id))
                )
                if connection_progress_item_id:
                    done_progress=25+int(55*investment_index/max(1,total_investments))
                    _pluggy_set_connection_progress(item_id,done_progress,
                        f'Investimentos processados ({investment_index}/{total_investments})')
            fixed_cleanup=_pluggy_clear_fixed_income_imports(item_id,investments,now_text)
            summary['fixed_income_transactions_ignored']=int(fixed_cleanup.get('transactions') or 0)
            summary['fixed_income_operations_removed']=int(fixed_cleanup.get('operations') or 0)
            summary['fixed_income_dividends_removed']=int(fixed_cleanup.get('dividends') or 0)
            if connection_progress_item_id:
                _pluggy_set_connection_progress(item_id,86,'Consolidando posições de renda variável')
            pluggy_snapshot_date = snapshot_date_for() or datetime.now(TZ).date().isoformat()
            snapshot_fixed, snapshot_market, skipped_fixed = _pluggy_fixed_income_snapshot_rows(
                item_id, investments, pluggy_snapshot_date, now_text
            )
            summary['fixed_income_positions'] = summary.get('fixed_income_positions', 0) + snapshot_fixed
            summary['market_positions'] = summary.get('market_positions', 0) + snapshot_market
            summary['fixed_income_skipped_missing_data'] = summary.get('fixed_income_skipped_missing_data', 0) + skipped_fixed
            if skipped_fixed:
                summary['warnings'].append(f'{skipped_fixed} posição(ões) de renda fixa não importada(s): faltam indexador ou taxa contratual.')
            if connection_progress_item_id:
                _pluggy_set_connection_progress(item_id,92,'Salvando dados importados')
            if item_has_new_data:
                db().execute(
                    """INSERT INTO pluggy_import_status(item_id,last_imported_at) VALUES(?,?)
                       ON CONFLICT(item_id) DO UPDATE SET last_imported_at=excluded.last_imported_at""",
                    (item_id, now_text)
                )
            db().execute('UPDATE pluggy_items SET last_synced_at=?,updated_at=? WHERE item_id=?',
                         (now_text,now_text,item_id))
            db().execute(
                "UPDATE pluggy_sync_runs SET status='completed',finished_at=?,last_investment_id=?,error='' WHERE run_id=?",
                (datetime.now(TZ).isoformat(timespec='seconds'), investment_id if investments else '', sync_run_id + ':' + str(item_id))
            )
            db().commit()
    except ProviderCooldownError as exc:
        db().rollback()
        _pluggy_finish_failed_run(sync_run_id, exc)
        app.logger.info(
            'Sincronização Pluggy pausada pelo controle local de intervalo; nova tentativa permitida em %ss.',
            exc.retry_after
        )
        return _pluggy_retry_error(
            'A Pluggy está temporariamente em pausa para respeitar o limite de consultas. A sincronização poderá ser retomada automaticamente.',
            exc.http_status, exc.retry_after
        )
    except requests.HTTPError as exc:
        db().rollback()
        _pluggy_finish_failed_run(sync_run_id, exc)
        response = exc.response
        code = response.status_code if response is not None else 502
        if code == 429 or code in (408, 425) or code >= 500:
            default_delay = 60 if code == 429 else 30
            minimum_delay = 60 if code == 429 else 1
            retry_after = _retry_after_seconds(
                (response.headers or {}).get('Retry-After') if response is not None else None,
                default=default_delay, minimum=minimum_delay
            )
            app.logger.warning(
                'Pluggy retornou HTTP %s durante a sincronização; checkpoints confirmados foram preservados e a tentativa será reagendada.',
                code
            )
            return _pluggy_retry_error(
                f'A Pluggy está temporariamente indisponível (HTTP {code}). A sincronização será tentada novamente.',
                429 if code == 429 else 503, retry_after
            )
        return json_error('Falha ao sincronizar Pluggy (HTTP %s). Confira itemId, autorização MeuPluggy e credenciais.' % code, 400)
    except requests.Timeout as exc:
        db().rollback()
        _pluggy_finish_failed_run(sync_run_id, exc)
        _provider_set_cooldown('pluggy', 30, 0, 'network_timeout')
        app.logger.warning(
            'Tempo limite excedido em uma chamada Pluggy; checkpoints confirmados foram preservados e a sincronização será retomada após o intervalo de segurança.'
        )
        return _pluggy_retry_error(
            'A Pluggy demorou mais que o tempo permitido para responder. Os dados já confirmados foram preservados e a sincronização poderá ser retomada automaticamente.',
            503, 30
        )
    except requests.RequestException as exc:
        db().rollback()
        _pluggy_finish_failed_run(sync_run_id, exc)
        _provider_set_cooldown('pluggy', 30, 0, 'network_error')
        app.logger.warning(
            'Falha temporária de comunicação com a Pluggy; checkpoints confirmados foram preservados e a sincronização será retomada após o intervalo de segurança: %s',
            safe_error_text(exc, 120)
        )
        return _pluggy_retry_error(
            'Não foi possível estabelecer comunicação com a Pluggy. Os dados já confirmados foram preservados e a sincronização poderá ser retomada automaticamente.',
            503, 30
        )
    except Exception as exc:
        db().rollback()
        _pluggy_finish_failed_run(sync_run_id, exc)
        app.logger.exception('Falha durante sincronização Pluggy; os checkpoints concluídos foram preservados e a próxima execução poderá retomar pelos IDs externos já importados.')
        return json_error('Falha na sincronização Pluggy: ' + safe_error_text(exc, 140), 400)
    if connection_progress_item_id:
        _pluggy_set_connection_progress(connection_progress_item_id,95,'Atualizando o Resumo')
    # Após confirmar os registros, reconstrói imediatamente o snapshot persistente
    # do Resumo com cotações já armazenadas. A fila sequencial continua responsável
    # por renovar cotações externas, sem deixar a interface presa ao dashboard antigo.
    try:
        summary['dashboard_snapshot'] = _run_background_cache_refresh_task(('dashboard', None))
    except Exception as dashboard_exc:
        app.logger.warning(
            'Não foi possível reconstruir o snapshot do Resumo após a sincronização Pluggy: %s',
            safe_error_text(dashboard_exc, 140)
        )
        summary['warnings'].append(
            'Os dados Pluggy foram importados, mas o Resumo ainda aguarda a reconstrução do cache local.'
        )
    # O dashboard já enfileira proventos; esta chamada também cobre cenários em que
    # a reconstrução foi adiada por outra atualização completa em andamento.
    try:
        current_items = (carteira(use_cached_quotes=True).json or {}).get('itens', [])
        summary['proventos_sync'] = _queue_proventos_sync(force=False, quote_items=current_items, active_items=current_items)
    except Exception as dividend_exc:
        summary['warnings'].append('Não foi possível atualizar proventos após a sincronização: ' + safe_error_text(dividend_exc, 120))
    if connection_progress_item_id:
        _pluggy_set_connection_progress(connection_progress_item_id,99,'Finalizando conexão')
    return jsonify(ok=True, summary=summary, synced_at=now_text)


# Local-only polling: the ZimaOS container initiates HTTPS requests to Pluggy.
# No public callback, domain, reverse proxy, or browser session is required.
PLUGGY_POLL_INTERVAL_SECONDS = 300
PLUGGY_SCHEDULER_CHECK_SECONDS = 60
PLUGGY_SCHEDULER_STOP = threading.Event()
PLUGGY_SCHEDULER_THREAD_LOCK = threading.Lock()
PLUGGY_SCHEDULER_THREAD = None


def _pluggy_sync_is_due(last_synced_at, now=None, interval_seconds=PLUGGY_POLL_INTERVAL_SECONDS):
    """Return whether an Item needs its next local server-side poll."""
    if not str(last_synced_at or '').strip():
        return True
    try:
        synced_at = datetime.fromisoformat(str(last_synced_at).strip().replace('Z', '+00:00'))
        current = now or datetime.now(TZ)
        if synced_at.tzinfo is None:
            synced_at = synced_at.replace(tzinfo=TZ)
        if current.tzinfo is None:
            current = current.replace(tzinfo=TZ)
        return (current - synced_at).total_seconds() >= max(1, int(interval_seconds))
    except (TypeError, ValueError, OverflowError):
        return True


def _pluggy_local_poll_cycle(now=None):
    """Check all wallets and sync only Items whose last successful poll is stale."""
    cycle_now = now or datetime.now(TZ)
    for wallet_context in _all_wallet_contexts():
        context_token = ACTIVE_WALLET_CONTEXT.set(wallet_context)
        try:
            with app.app_context():
                if not _pluggy_is_configured():
                    continue
                active_items = db().execute(
                    """SELECT item_id,last_synced_at,
                              (SELECT MAX(started_at) FROM pluggy_sync_runs r
                               WHERE r.item_id=pluggy_items.item_id) AS last_attempt_at
                       FROM pluggy_items WHERE active=1 ORDER BY created_at"""
                ).fetchall()
                for local_item in active_items:
                    item_id = str(local_item['item_id'] or '').strip()
                    if not item_id:
                        continue
                    if not _pluggy_sync_is_due(local_item['last_synced_at'], cycle_now):
                        continue
                    # Em uma falha, não repete o mesmo Item no minuto seguinte.
                    # O intervalo de cinco minutos também vale para tentativas.
                    if not _pluggy_sync_is_due(local_item['last_attempt_at'], cycle_now):
                        continue
                    # Manual and automatic syncs share the same lock, preventing concurrent imports.
                    if not PLUGGY_SYNC_LOCK.acquire(blocking=False):
                        app.logger.debug('Verificação Pluggy local adiada: já existe uma sincronização em andamento.')
                        return False
                    try:
                        with app.test_request_context(
                            '/api/pluggy/sync', method='POST',
                            json={'item_id':item_id, 'source':'local_scheduler'}
                        ):
                            result = _pluggy_sync_impl()
                        response = result[0] if isinstance(result, tuple) and result else result
                        status_code = result[1] if isinstance(result, tuple) and len(result) > 1 else getattr(response, 'status_code', 200)
                        response_data = response.get_json(silent=True) if hasattr(response, 'get_json') else {}
                        if status_code >= 400 or (isinstance(response_data, dict) and response_data.get('ok') is False):
                            message = (response_data or {}).get('erro') or (response_data or {}).get('error') or f'HTTP {status_code}'
                            app.logger.warning('Verificação local Pluggy não concluída para uma conexão: %s', safe_error_text(message, 160))
                        else:
                            summary = (response_data or {}).get('summary') or {}
                            app.logger.info(
                                'Verificação local Pluggy concluída: %s investimento(s), %s movimentação(ões), %s compra(s)/venda(s) e %s provento(s) importado(s).',
                                int(summary.get('investments') or 0),
                                int(summary.get('investment_transactions') or 0),
                                int(summary.get('operations_imported') or 0),
                                int(summary.get('dividends_imported') or 0)
                            )
                    except Exception:
                        app.logger.exception('Falha inesperada durante a verificação local da Pluggy.')
                    finally:
                        PLUGGY_SYNC_LOCK.release()
                    # No máximo um Item Pluggy é consultado por ciclo do scheduler.
                    return True
        except Exception:
            app.logger.exception('Não foi possível verificar as conexões Pluggy de uma carteira.')
        finally:
            ACTIVE_WALLET_CONTEXT.reset(context_token)
    return False


BACKGROUND_CACHE_REFRESH_STATE_KEY = 'background-cache-refresh:v1'
BACKGROUND_CACHE_REFRESH_LOCK = threading.Lock()
BACKGROUND_CACHE_REFRESH_WALLET_CURSOR = 0
BACKGROUND_CACHE_REFRESH_STARTUP_GRACE_SECONDS = 120
BACKGROUND_CACHE_REFRESH_STARTED_AT = time.monotonic()
# Cotações têm um agendador independente: sincronizações longas de Pluggy,
# histórico ou proventos não podem atrasar o próximo turno do rodízio.
PORTFOLIO_QUOTE_SCHEDULER_CHECK_SECONDS = 15
PORTFOLIO_QUOTE_SCHEDULER_STOP = threading.Event()
PORTFOLIO_QUOTE_SCHEDULER_THREAD = None
PORTFOLIO_QUOTE_SCHEDULER_THREAD_LOCK = threading.Lock()
PORTFOLIO_QUOTE_REFRESH_LOCK = threading.Lock()
PORTFOLIO_QUOTE_REFRESH_WALLET_CURSOR = 0


def _background_cache_refresh_tasks():
    """Queue one variable external dataset per cycle, in a stable and fair order."""
    # This read is deliberately SQLite/memory-only. It identifies the current
    # positions without starting network lookups.
    portfolio_response = carteira(use_cached_quotes=True)
    portfolio_payload = portfolio_response.get_json(silent=True) if hasattr(portfolio_response, 'get_json') else {}
    portfolio_items = (portfolio_payload or {}).get('itens') or []
    fixed_types = {'renda_fixa', 'tesouro', 'tesouro_direto', 'fundos', 'fundos_de_investimento'}
    portfolio_quote_tasks = [
        ('portfolio-quote', str(item.get('ticker') or '').strip().upper())
        for item in portfolio_items
        if str(item.get('ticker') or '').strip()
        and str(item.get('tipo') or '').strip().lower() not in fixed_types
    ]

    # Rebuild the dashboard after at most five individual ticker updates.
    # This keeps the visible cache reasonably fresh without rebuilding it after
    # every quote or waiting for a large portfolio to finish.
    tasks = []
    for position, task in enumerate(portfolio_quote_tasks, start=1):
        tasks.append(task)
        if position % 5 == 0:
            tasks.append(('dashboard', None))
    if portfolio_quote_tasks and len(portfolio_quote_tasks) % 5:
        tasks.append(('dashboard', None))
    if not portfolio_quote_tasks:
        tasks.append(('dashboard', None))

    tasks.extend([
        ('market-overview', 'indices'),
        ('market-overview', 'moedas'),
        ('market-overview', 'commodities'),
        # The public ranking page is shared by all four parsed asset categories.
        ('asset-rankings', 'acao'),
        ('benchmark', 'CDI'),
        ('benchmark', 'IPCA'),
        ('benchmark', 'IBOV'),
        ('benchmark', 'IFIX'),
        ('benchmark', 'SMLL'),
        ('benchmark', 'IDIV'),
        ('benchmark', 'IVVB11'),
        ('patrimony-classifications', None),
    ])
    favorites = db().execute(
        'SELECT ticker,tipo,nome,logo,provider FROM watchlist_assets '
        'ORDER BY tipo COLLATE NOCASE,ticker COLLATE NOCASE'
    ).fetchall()
    tasks.extend(('favorite', dict(row)) for row in favorites)
    return tasks


def _run_background_cache_refresh_task(task):
    """Refresh exactly one persisted dataset; all outbound HTTP is globally serialized."""
    task_type, value = task
    if task_type == 'portfolio-quote':
        ticker = str(value or '').strip().upper()
        if not ticker:
            raise ValueError('Ticker vazio na fila de cotações da carteira.')
        quote = cotacao(ticker, force_refresh=True)
        price = _first_positive_price(
            quote.get('regularMarketPrice'), quote.get('close'), quote.get('price')
        )
        return {
            'task': 'portfolio-quote:' + ticker,
            'records': 1 if price > 0 else 0,
            'stale': bool(quote.get('quoteIsStale')),
            'provider': str(quote.get('quoteProvider') or ''),
        }

    if task_type == 'portfolio-quotes-round':
        round_config = value if isinstance(value, dict) else {'tickers': value}
        tickers = sorted({
            str(symbol or '').strip().upper()
            for symbol in (round_config.get('tickers') or []) if str(symbol or '').strip()
        })
        providers = _quote_rotation_providers()
        quote_source = str(round_config.get('quote_source') or _quote_rotation_provider_for_ticker()).strip().lower()
        if quote_source not in providers:
            quote_source = providers[0] if providers else 'brapi'
        try:
            next_provider_index = int(round_config.get('next_provider_index'))
        except (TypeError, ValueError, OverflowError):
            try:
                current_index = providers.index(quote_source)
            except ValueError:
                current_index = 0
            next_provider_index = (current_index + 1) % max(1, len(providers))

        updated = stale = failed = 0
        source_ok = source_failed = 0
        source_failures = []
        market_closed = False
        for ticker in tickers:
            if not _b3_market_session_open():
                market_closed = True
                break
            try:
                quote = cotacao(ticker, force_refresh=True, quote_source=quote_source)
                price = _first_positive_price(
                    quote.get('regularMarketPrice'), quote.get('close'), quote.get('price')
                )
                source_candidate = _load_market_quote_candidate(ticker, quote_source) or {}
                if source_candidate:
                    source_ok += 1
                else:
                    source_failed += 1
                    if len(source_failures) < 8:
                        source_failures.append(ticker)
                    app.logger.warning(
                        'Fonte %s não entregou candidato para %s; o preço exibido permanece vindo do cache de outra fonte.',
                        quote_source, ticker
                    )
                if price > 0:
                    updated += 1
                    stale += int(bool(quote.get('quoteIsStale')))
                else:
                    failed += 1
            except Exception as exc:
                failed += 1
                app.logger.warning(
                    'Cotação adiada para %s durante a rodada sequencial da fonte %s: %s',
                    ticker, quote_source, safe_error_text(exc, 140)
                )

        round_payload = {
            'schema_version': 2,
            'tickers': len(tickers),
            'updated': updated,
            'stale': stale,
            'failed': failed,
            'source_success': source_ok,
            'source_failed': source_failed,
            'source_failures_sample': source_failures,
            'source_provider': quote_source,
            # If the market closes mid-round, resume this provider next session.
            'next_provider_index': (
                providers.index(quote_source) if market_closed and quote_source in providers
                else next_provider_index
            ),
            'round_incomplete_market_closed': bool(market_closed),
            'rotation_interval_seconds': _quote_rotation_interval_seconds(),
            'last_run_at': datetime.now(TZ).isoformat(timespec='seconds'),
        }
        _wallet_snapshot_store(
            'portfolio-quote-round:v1', round_payload,
            source='Rodízio sequencial BRAPI, HG Brasil e Yahoo Finance'
        )

        dashboard_result = {}
        try:
            if not DASHBOARD_FULL_REFRESH_LOCK.locked():
                dashboard_result = _run_background_cache_refresh_task(('dashboard', None))
        except Exception as exc:
            app.logger.warning(
                'Cotações atualizadas, mas o snapshot do Resumo será reconstruído depois: %s',
                safe_error_text(exc, 160)
            )
        return {
            'task': 'portfolio-quotes-round',
            'provider': quote_source,
            'records': updated,
            'stale': stale,
            'failed': failed,
            'source_success': source_ok,
            'source_failed': source_failed,
            'source_failures_sample': source_failures,
            'market_closed': bool(market_closed),
            'dashboard_updated': not bool(dashboard_result.get('cached', False)),
        }


    if task_type == 'dashboard':
        # Rebuild from already persisted market quotes. External price lookups
        # are separate queue items and are never fanned out by this task.
        with app.test_request_context(
            '/api/dashboard?full=1&refresh_quotes=0&cache_only=1', method='GET'
        ):
            response = dashboard()
        if isinstance(response, tuple):
            response = response[0]
        status = int(getattr(response, 'status_code', 200) or 200)
        payload = response.get_json(silent=True) if hasattr(response, 'get_json') else None
        if status >= 400 or not isinstance(payload, dict) or not isinstance(payload.get('itens'), list):
            raise RuntimeError('A atualização automática do Resumo não retornou um snapshot válido.')
        if (payload.get('cache_info') or {}).get('cache_error'):
            raise RuntimeError('O snapshot do Resumo não pôde ser persistido no SQLite.')
        return {
            'task': 'dashboard',
            'records': len(payload.get('itens') or []),
            'cached': bool((payload.get('cache_info') or {}).get('cached')),
        }

    if task_type == 'market-overview':
        result = _market_overview_snapshot(str(value), force_refresh=False)
        if not result.get('ok'):
            raise RuntimeError(result.get('mensagem') or f'Não foi possível atualizar {value}.')
        return {'task': 'market-overview:' + str(value), 'records': len(result.get('itens') or [])}

    if task_type == 'asset-rankings':
        result = _investidor10_asset_rankings_snapshot(str(value), force_refresh=False)
        if not result.get('ok'):
            raise RuntimeError(result.get('mensagem') or 'Não foi possível atualizar o cache de rankings.')
        return {'task': 'asset-rankings', 'records': int(result.get('total') or 0)}

    if task_type == 'benchmark':
        code = str(value or '').strip().upper()
        cached = _wallet_snapshot_get('benchmark-series:' + code) or {}
        age = time.time() - float(cached.get('updated_at') or 0)
        if isinstance(cached.get('payload'), dict) and cached.get('payload', {}).get('series') and age < BENCHMARK_CACHE_TTL:
            return {'task': 'benchmark:' + code, 'cached': True, 'records': len(cached['payload'].get('series') or [])}
        result = _build_benchmarks_snapshot(only_code=code)
        if not isinstance(result, dict) or not (result.get('series') or {}).get(code):
            raise RuntimeError('A série de benchmark ' + code + ' não foi atualizada.')
        return {'task': 'benchmark:' + code, 'records': len((result['series'] or {}).get(code) or [])}

    if task_type == 'patrimony-classifications':
        response = patrimonio_classificacoes(max_external_lookups=1)
        if isinstance(response, tuple):
            response = response[0]
        status = int(getattr(response, 'status_code', 200) or 200)
        payload = response.get_json(silent=True) if hasattr(response, 'get_json') else None
        if status >= 400 or not isinstance(payload, dict) or payload.get('ok') is not True:
            raise RuntimeError((payload or {}).get('error') or 'Não foi possível conferir o cache das classificações.')
        return {
            'task': 'patrimony-classifications',
            'records': len(payload.get('classificacoes') or {}),
            'consulted': int(payload.get('ativos_consultados') or 0),
        }

    if task_type == 'favorite':
        result = _favorite_asset_quote_worker(dict(value or {}), force_refresh=False)
        return {
            'task': 'favorite:' + str(value.get('tipo') or '') + ':' + str(value.get('ticker') or ''),
            'records': 1 if isinstance(result, dict) else 0,
            'stale': bool(result.get('desatualizada')) if isinstance(result, dict) else True,
        }

    raise ValueError('Tipo de atualização automática desconhecido: ' + str(task_type))


def _background_portfolio_quotes_refresh_cycle():
    """Refresh the full portfolio quote round independently of long-running workers.

    Only one provider is used in each round and tickers are processed sequentially.
    The shared EXTERNAL_HTTP_REQUEST_LOCK serializes each outbound request with
    Pluggy and the other integrations, but their long-running jobs no longer
    suppress the quote scheduler itself.
    """
    global PORTFOLIO_QUOTE_REFRESH_WALLET_CURSOR
    if time.monotonic() - BACKGROUND_CACHE_REFRESH_STARTED_AT < BACKGROUND_CACHE_REFRESH_STARTUP_GRACE_SECONDS:
        return False
    if not PORTFOLIO_QUOTE_REFRESH_LOCK.acquire(blocking=False):
        return False

    context_token = None
    try:
        wallet_contexts = _all_wallet_contexts()
        if not wallet_contexts:
            return False
        wallet_index = PORTFOLIO_QUOTE_REFRESH_WALLET_CURSOR % len(wallet_contexts)
        wallet_context = wallet_contexts[wallet_index]
        PORTFOLIO_QUOTE_REFRESH_WALLET_CURSOR = (wallet_index + 1) % len(wallet_contexts)
        context_token = ACTIVE_WALLET_CONTEXT.set(wallet_context)

        with app.app_context():
            if not _b3_market_session_open():
                return False
            tasks = _background_cache_refresh_tasks()
            quote_tickers = [
                str(item[1] or '').strip().upper()
                for item in tasks
                if item[0] == 'portfolio-quote' and str(item[1] or '').strip()
            ]
            if not quote_tickers:
                return False

            quote_round = _wallet_snapshot_get('portfolio-quote-round:v1') or {}
            last_quote_round = float(quote_round.get('updated_at') or 0)
            providers = _quote_rotation_providers()
            quote_round_interval = _quote_rotation_interval_seconds(providers=providers)
            quote_round_due = bool(quote_tickers) and _b3_market_session_open() and (
                not last_quote_round or time.time() - last_quote_round >= quote_round_interval
            )
            if not quote_round_due:
                return False

            rotation_payload = quote_round.get('payload') if isinstance(quote_round, dict) else {}
            rotation_payload = rotation_payload if isinstance(rotation_payload, dict) else {}
            try:
                provider_index = max(0, int(rotation_payload.get('next_provider_index') or 0))
            except (TypeError, ValueError, OverflowError):
                provider_index = 0
            quote_source = _quote_rotation_source_for_index(provider_index, providers)
            next_provider_index = (provider_index + 1) % max(1, len(providers))

            task = ('portfolio-quotes-round', {
                'tickers': quote_tickers,
                'quote_source': quote_source,
                'next_provider_index': next_provider_index,
            })
            result = _run_background_cache_refresh_task(task) or {}

            # Keep generic queue progress and quote-round diagnostics in the
            # same durable snapshot without overwriting its task cursor.
            cached_state = _wallet_snapshot_get(BACKGROUND_CACHE_REFRESH_STATE_KEY) or {}
            state_payload = cached_state.get('payload') if isinstance(cached_state, dict) else {}
            state_payload = dict(state_payload) if isinstance(state_payload, dict) else {}
            state_payload.update({
                'last_quote_task': 'portfolio-quotes-round:' + quote_source,
                'last_quote_status': 'success' if int(result.get('failed') or 0) == 0 else 'partial',
                'last_quote_run_at': datetime.now(TZ).isoformat(timespec='seconds'),
                'last_quote_result': result,
                'quote_rotation_interval_seconds': quote_round_interval,
            })
            _wallet_snapshot_store(
                BACKGROUND_CACHE_REFRESH_STATE_KEY,
                state_payload,
                source='Agendador independente de cotações da carteira'
            )
            app.logger.info(
                'Rodada automática de cotações concluída: fonte=%s, ativos=%s, preços disponíveis=%s, respostas da fonte=%s, falhas da fonte=%s, intervalo=%ss.',
                quote_source,
                len(quote_tickers),
                int(result.get('records') or 0),
                int(result.get('source_success') or 0),
                int(result.get('source_failed') or 0),
                quote_round_interval
            )
            return True
    except Exception:
        app.logger.exception('Falha no agendador independente de cotações da carteira.')
        return False
    finally:
        if context_token is not None:
            ACTIVE_WALLET_CONTEXT.reset(context_token)
        PORTFOLIO_QUOTE_REFRESH_LOCK.release()


def _portfolio_quote_scheduler_loop():
    """Check the quote rotation every 15 seconds, independently of Pluggy polling."""
    while not PORTFOLIO_QUOTE_SCHEDULER_STOP.is_set():
        try:
            _background_portfolio_quotes_refresh_cycle()
        except Exception:
            app.logger.exception('Falha no loop independente de atualização das cotações.')
        if PORTFOLIO_QUOTE_SCHEDULER_STOP.wait(PORTFOLIO_QUOTE_SCHEDULER_CHECK_SECONDS):
            break


def _background_cache_refresh_cycle():
    """Run one queued cache task for one wallet per scheduler cycle.

    The cursor is persisted in each wallet's SQLite snapshot table. The process
    selects only one wallet and one task per minute, then yields until the next
    Pluggy scheduler tick. This avoids a burst when Docker starts or restarts.
    """
    global BACKGROUND_CACHE_REFRESH_WALLET_CURSOR
    if time.monotonic() - BACKGROUND_CACHE_REFRESH_STARTED_AT < BACKGROUND_CACHE_REFRESH_STARTUP_GRACE_SECONDS:
        return False
    if not BACKGROUND_CACHE_REFRESH_LOCK.acquire(blocking=False):
        return False
    context_token = None
    try:
        wallet_contexts = _all_wallet_contexts()
        if not wallet_contexts:
            return False
        wallet_index = BACKGROUND_CACHE_REFRESH_WALLET_CURSOR % len(wallet_contexts)
        wallet_context = wallet_contexts[wallet_index]
        BACKGROUND_CACHE_REFRESH_WALLET_CURSOR = (wallet_index + 1) % len(wallet_contexts)
        context_token = ACTIVE_WALLET_CONTEXT.set(wallet_context)
        with app.app_context():
            # Não inicia outro dataset enquanto os workers duráveis do Resumo
            # ou uma sincronização Pluggy ainda estiverem trabalhando.
            if PLUGGY_SYNC_LOCK.locked():
                return False
            if _proventos_sync_state().get('status') == 'running':
                return False
            if _performance_history_state().get('status') == 'running':
                return False
            tasks = _background_cache_refresh_tasks()
            if not tasks:
                return False
            cached_state = _wallet_snapshot_get(BACKGROUND_CACHE_REFRESH_STATE_KEY) or {}
            state_payload = cached_state.get('payload') if isinstance(cached_state, dict) else {}
            state_payload = state_payload if isinstance(state_payload, dict) else {}

            quote_tasks = [item for item in tasks if item[0] == 'portfolio-quote']
            quote_tickers = [str(item[1]).strip().upper() for item in quote_tasks if item[1]]
            # O agendador independente cuida das cotações. Esta fila fica
            # responsável somente pelos demais conjuntos de dados.
            other_tasks = [
                item for item in tasks
                if item[0] not in ('portfolio-quote', 'dashboard')
            ]
            if not quote_tickers:
                other_tasks = [item for item in tasks if item[0] != 'portfolio-quote']
            if not other_tasks:
                return False
            try:
                task_index = int(state_payload.get('next_task_index') or 0) % len(other_tasks)
            except (TypeError, ValueError):
                task_index = 0
            task = other_tasks[task_index]
            next_index = (task_index + 1) % len(other_tasks)
            task_count = len(other_tasks)

            if task[0] == 'dashboard' and DASHBOARD_FULL_REFRESH_LOCK.locked():
                return False
            task_name = str(task[0]) + (':' + str(task[1]) if task[1] is not None and task[0] not in ('favorite', 'portfolio-quotes-round') else '')
            if task[0] == 'favorite':
                task_name = 'favorite:' + str(task[1].get('tipo') or '') + ':' + str(task[1].get('ticker') or '')
            if task[0] == 'portfolio-quotes-round':
                round_config = task[1] if isinstance(task[1], dict) else {'tickers': task[1]}
                task_name = 'portfolio-quotes-round:' + str(round_config.get('quote_source') or '') + ' (' + str(len(round_config.get('tickers') or [])) + ' ativos)'
            error = ''
            result = {}
            try:
                result = _run_background_cache_refresh_task(task) or {}
            except Exception as exc:
                error = safe_error_text(exc, 220)
                app.logger.warning(
                    'Atualização sequencial de cache adiada (%s): %s',
                    task_name, error
                )
            persisted = _wallet_snapshot_store(
                BACKGROUND_CACHE_REFRESH_STATE_KEY,
                {
                    'schema_version': 1,
                    'next_task_index': next_index,
                    'task_count': task_count,
                    'last_task': task_name,
                    'last_status': 'failed' if error else 'success',
                    'last_error': error or 'none',
                    'last_run_at': datetime.now(TZ).isoformat(timespec='seconds'),
                    'last_result': result if not error else {},
                },
                source='Atualizador sequencial de caches externos'
            )
            if not persisted:
                app.logger.warning('Não foi possível salvar o cursor da atualização automática de caches no SQLite.')
            elif not error:
                app.logger.debug('Cache externo atualizado em segundo plano: %s', task_name)
            return not bool(error)
    except Exception:
        app.logger.exception('Falha no ciclo sequencial de atualização dos caches externos.')
        return False
    finally:
        if context_token is not None:
            ACTIVE_WALLET_CONTEXT.reset(context_token)
        BACKGROUND_CACHE_REFRESH_LOCK.release()


def _pluggy_local_scheduler_loop():
    """Poll Pluggy and process non-quote cache tasks in the background."""
    while not PLUGGY_SCHEDULER_STOP.is_set():
        pluggy_work_started = False
        try:
            pluggy_work_started = bool(_pluggy_local_poll_cycle())
        except Exception:
            app.logger.exception('Falha no agendador local da Pluggy.')
        # A fila geral cede durante a sincronização Pluggy; as cotações têm
        # um loop separado e continuam verificando seu próprio vencimento.
        if not pluggy_work_started:
            try:
                _background_cache_refresh_cycle()
            except Exception:
                app.logger.exception('Falha no atualizador sequencial de caches externos.')
        if PLUGGY_SCHEDULER_STOP.wait(PLUGGY_SCHEDULER_CHECK_SECONDS):
            break


def _start_pluggy_local_scheduler():
    """Start the Pluggy and independent quote pollers in the single-worker deployment."""
    global PLUGGY_SCHEDULER_THREAD, PORTFOLIO_QUOTE_SCHEDULER_THREAD
    with PLUGGY_SCHEDULER_THREAD_LOCK:
        if PLUGGY_SCHEDULER_THREAD is None or not PLUGGY_SCHEDULER_THREAD.is_alive():
            PLUGGY_SCHEDULER_STOP.clear()
            PLUGGY_SCHEDULER_THREAD = threading.Thread(
                target=_pluggy_local_scheduler_loop,
                name='pluggy-local-polling',
                daemon=True
            )
            PLUGGY_SCHEDULER_THREAD.start()




@app.route('/api/integracoes', methods=['GET'])
def api_integrations_list():
    rows = {row['provider']: row for row in token_db().execute('SELECT provider,token_encrypted,enabled,updated_at FROM api_credentials').fetchall()}
    providers = []
    for key, meta in API_PROVIDERS.items():
        row = rows.get(key)
        token = _get_api_token(key) if meta['auth'] and key != 'pluggy' else ''
        pluggy_credentials = _get_pluggy_credentials() if key == 'pluggy' else {}
        configured = bool(row) if key == 'pluggy' else bool(row)
        if row and meta['auth'] and key != 'pluggy' and not token:
            try: token = _api_fernet().decrypt(row['token_encrypted'].encode()).decode()
            except Exception: token = ''
        if row and key == 'pluggy' and not pluggy_credentials:
            try:
                packed = _api_fernet().decrypt(row['token_encrypted'].encode()).decode()
                pluggy_credentials = json.loads(packed)
            except Exception: pluggy_credentials = {}
        providers.append({'id':key, **meta, 'connected':key in ('brapi','hgbrasil','bcb','dadosb3','bolsai','coingecko'), 'configured':configured, 'enabled':bool(row['enabled']) if row else bool(token or pluggy_credentials), 'masked':('••••••••' + token[-4:]) if token else '', 'client_id_masked':(('••••••••' + pluggy_credentials.get('client_id','')[-4:]) if pluggy_credentials.get('client_id') else ''), 'updated_at':row['updated_at'] if row else None})
    return jsonify({'providers':providers})


@app.route('/api/integracoes/<provider>', methods=['POST','DELETE'])
def api_integrations_save(provider):
    if provider not in API_PROVIDERS or not API_PROVIDERS[provider]['auth']:
        return jsonify({'error':'Este provedor não aceita token nesta tela.'}), 400
    if request.method == 'DELETE':
        token_db().execute('DELETE FROM api_credentials WHERE provider=?', (provider,)); token_db().commit()
        if provider == 'pluggy': _pluggy_auth_cache().update(api_key='', expires_at=0)
        if provider in ('brapi','hgbrasil','dadosb3','bolsai','fred','coingecko'):
            CACHE.clear(); _portfolio_history_cache().clear(); BENCHMARK_CACHE.clear(); _proventos_sync_cache().update(time=0, result=None, signature=None)
        return jsonify({'ok':True})
    payload = request.get_json(silent=True) or {}
    if 'enabled' in payload and not any(k in payload for k in ('token','client_id','client_secret')):
        enabled = 1 if bool(payload.get('enabled')) else 0
        token_db().execute('UPDATE api_credentials SET enabled=?,updated_at=? WHERE provider=?',
                     (enabled, datetime.now(TZ).isoformat(timespec='seconds'), provider))
        token_db().commit()
        if provider == 'pluggy' and not enabled:
            _pluggy_auth_cache().update(api_key='', expires_at=0)
        if provider in ('brapi','hgbrasil','dadosb3','bolsai','fred','coingecko'):
            CACHE.clear(); _portfolio_history_cache().clear(); BENCHMARK_CACHE.clear(); _proventos_sync_cache().update(time=0, result=None, signature=None)
        return jsonify({'ok':True,'enabled':bool(enabled),'configured':bool(token_db().execute('SELECT 1 FROM api_credentials WHERE provider=?',(provider,)).fetchone())})
    if provider == 'pluggy':
        client_id = str(payload.get('client_id') or '').strip()
        client_secret = str(payload.get('client_secret') or '').strip()
        if not client_id or not client_secret:
            return jsonify({'error':'Informe Client ID e Client Secret.'}), 400
        packed = json.dumps({'client_id':client_id,'client_secret':client_secret}, separators=(',',':'))
        encrypted = _api_fernet().encrypt(packed.encode()).decode()
        token_db().execute('INSERT INTO api_credentials(provider,token_encrypted,enabled,updated_at) VALUES(?,?,?,?) ON CONFLICT(provider) DO UPDATE SET token_encrypted=excluded.token_encrypted,enabled=excluded.enabled,updated_at=excluded.updated_at', ('pluggy',encrypted,1,datetime.now(TZ).isoformat(timespec='seconds')))
        token_db().commit()
        _pluggy_auth_cache().update(api_key='', expires_at=0)
        return jsonify({'ok':True,'configured':True})
    token = str(payload.get('token') or '').strip()
    enabled = bool(payload.get('enabled', True))
    if token:
        encrypted = _api_fernet().encrypt(token.encode()).decode()
        token_db().execute('INSERT INTO api_credentials(provider,token_encrypted,enabled,updated_at) VALUES(?,?,?,?) ON CONFLICT(provider) DO UPDATE SET token_encrypted=excluded.token_encrypted,enabled=excluded.enabled,updated_at=excluded.updated_at', (provider,encrypted,1 if enabled else 0,datetime.now(TZ).isoformat(timespec='seconds')))
    else:
        token_db().execute('UPDATE api_credentials SET enabled=?,updated_at=? WHERE provider=?', (1 if enabled else 0,datetime.now(TZ).isoformat(timespec='seconds'),provider))
    token_db().commit()
    if provider in ('brapi','hgbrasil','dadosb3','bolsai','fred','coingecko'):
        CACHE.clear(); _portfolio_history_cache().clear(); BENCHMARK_CACHE.clear(); _proventos_sync_cache().update(time=0, result=None, signature=None)
    return jsonify({'ok':True,'configured':bool(_get_api_token(provider))})


@app.route('/api/integracoes/consumo', methods=['GET'])
def api_integrations_usage():
    """Retorna estatísticas locais sem consumir uma requisição de nenhum provedor."""
    _api_cache_cleanup()
    return jsonify({'brapi': _api_usage_snapshot()})


@app.route('/api/integracoes/<provider>/test', methods=['POST'])
def api_integrations_test(provider):
    if provider not in API_PROVIDERS:
        return jsonify({'ok':False,'message':'Provedor desconhecido.'}), 404
    if provider in ('bcb','ibge','tesouro','cvm','b3','yahoo'):
        return jsonify({'ok':False,'message':'Esta fonte não usa token cadastrado. A disponibilidade e os requisitos estão descritos no catálogo.'}), 400
    if provider == 'pluggy':
        credentials = _get_pluggy_credentials()
        if not credentials.get('client_id') or not credentials.get('client_secret'):
            return jsonify({'ok':False,'message':'Cadastre Client ID e Client Secret antes de testar.'}), 400
        try:
            api_key = _pluggy_api_key(force=False)
            if not api_key:
                raise ValueError('A Pluggy não retornou uma API Key.')
            return jsonify({'ok':True,'message':'Credenciais autenticadas. API Key válida; o fluxo pessoal MeuPluggy usa itemIds cadastrados manualmente.'})
        except (requests.RequestException, ValueError) as exc:
            return jsonify({'ok':False,'message':'Não foi possível autenticar na Pluggy. Confira as credenciais e tente novamente.'}), 400
    token = _get_api_token(provider)
    if not token:
        return jsonify({'ok':False,'message':'Cadastre um token antes de testar.'}), 400
    try:
        if provider == 'brapi':
            response = _brapi_get('https://brapi.dev/api/v2/user/usage', headers={'Authorization':f'Bearer {token}'}, timeout=15, cache_ttl=15 * 60, stale_ttl=6 * 3600)
        elif provider == 'hgbrasil':
            response = _provider_get(
                'hgbrasil', 'https://api.hgbrasil.com/v2/finance/quotes',
                params={'key':token, 'tickers':'B3:PETR4'},
                timeout=15, cache_ttl=0, stale_ttl=15 * 60
            )
        elif provider == 'fred':
            response = _provider_get('fred', 'https://api.stlouisfed.org/fred/series', params={'series_id':'GDP','api_key':token,'file_type':'json'}, timeout=15, cache_ttl=15 * 60, stale_ttl=15 * 60)
        elif provider == 'dadosb3':
            response = _provider_get(
                'dadosb3', 'https://dadosb3.com/empresas/WEGE3/veredito',
                headers={'X-API-Key':token, 'Accept':'application/json'},
                timeout=15, cache_ttl=0, stale_ttl=15 * 60
            )
        elif provider == 'bolsai':
            response = _provider_get(
                'bolsai', 'https://api.usebolsai.com/api/v1/stocks/PETR4/quote',
                headers={'X-API-Key':token, 'Accept':'application/json'},
                timeout=15, cache_ttl=5 * 60, stale_ttl=60 * 60
            )
        elif provider == 'coingecko':
            response = _provider_get('coingecko', 'https://api.coingecko.com/api/v3/ping',
                                     headers={'x-cg-demo-api-key': token, 'Accept': 'application/json'},
                                     timeout=15, cache_ttl=15 * 60, stale_ttl=60 * 60)
        response.raise_for_status()
        data = response.json()
        if provider == 'hgbrasil':
            results = data.get('results') if isinstance(data, dict) else []
            if not any(isinstance(item, dict) and isinstance(item.get('quote'), dict) for item in (results or [])):
                raise ValueError('A HG Brasil não retornou uma cotação válida para PETR4.')
        if provider == 'dadosb3':
            items = data.get('itens') if isinstance(data, dict) else {}
            if not isinstance(items, dict) or not any(
                _first_positive_price((items.get(metric) or {}).get('valor_preco_atual')) > 0
                for metric in ('pl', 'pvp') if isinstance(items.get(metric), dict)
            ):
                raise ValueError('A Dados B3 não retornou o último fechamento de validação para WEGE3.')
        if provider == 'bolsai' and _first_positive_price(data.get('close')) <= 0:
            raise ValueError('A Bolsai não retornou uma cotação válida para PETR4.')
        return jsonify({'ok':True,'message':'Conexão autenticada. A cobertura de cada ticker e endpoint ainda depende do plano e do provedor.'})
    except (requests.RequestException, ValueError) as exc:
        message = 'Não foi possível validar a integração. Confira as credenciais, a disponibilidade do provedor e tente novamente.'
        return jsonify({'ok':False,'message':message}), 400


def _fundamental_rating(quote, asset_type=''):
    """Nota automática conservadora: pontua somente indicadores realmente recebidos da API."""
    if not isinstance(quote, dict) or asset_type in ('renda_fixa', 'tesouro', 'cripto', 'outros'):
        return {'score': None, 'coverage': 0, 'label': 'Dados fundamentalistas indisponíveis', 'details': []}
    def number(*keys):
        for key in keys:
            value = quote.get(key)
            try:
                if value is not None and value != '':
                    n = float(value)
                    if n == n and abs(n) != float('inf'):
                        return n
            except (TypeError, ValueError):
                continue
        return None
    metrics = []
    # Cada métrica contribui apenas quando o provedor devolve um valor válido.
    pe = number('priceEarnings', 'trailingPE', 'peRatio')
    if pe is not None and pe > 0:
        metrics.append(('Valuation P/L', 8 if pe <= 10 else 7 if pe <= 15 else 5 if pe <= 25 else 3, 'P/L %.2f' % pe))
    pb = number('priceToBook', 'priceToBookRatio', 'priceToBookValue')
    if pb is not None and pb > 0:
        metrics.append(('Valuation P/VP', 8 if pb <= 1.2 else 7 if pb <= 2 else 5 if pb <= 4 else 3, 'P/VP %.2f' % pb))
    roe = number('returnOnEquity', 'roe')
    if roe is not None:
        roe = roe * 100 if abs(roe) <= 1 else roe
        metrics.append(('Rentabilidade ROE', 9 if roe >= 20 else 8 if roe >= 15 else 6 if roe >= 10 else 4 if roe >= 0 else 1, 'ROE %.1f%%' % roe))
    margin = number('profitMargins', 'netProfitMargin', 'margemLiquida')
    if margin is not None:
        margin = margin * 100 if abs(margin) <= 1 else margin
        metrics.append(('Margem líquida', 9 if margin >= 20 else 8 if margin >= 12 else 6 if margin >= 6 else 4 if margin >= 0 else 1, 'Margem %.1f%%' % margin))
    op_margin = number('operatingMargins', 'operatingMargin')
    if op_margin is not None:
        op_margin = op_margin * 100 if abs(op_margin) <= 1 else op_margin
        metrics.append(('Eficiência operacional', 9 if op_margin >= 20 else 8 if op_margin >= 12 else 6 if op_margin >= 6 else 4 if op_margin >= 0 else 1, 'Margem operacional %.1f%%' % op_margin))
    debt = number('debtToEquity', 'debtToEquityRatio')
    if debt is not None:
        metrics.append(('Endividamento', 9 if debt <= 30 else 8 if debt <= 60 else 6 if debt <= 100 else 3 if debt <= 200 else 1, 'Dívida/PL %.1f' % debt))
    current = number('currentRatio', 'current_ratio')
    if current is not None and current > 0:
        metrics.append(('Liquidez corrente', 9 if current >= 2 else 8 if current >= 1.5 else 6 if current >= 1 else 3, 'Liquidez corrente %.2f' % current))
    quick = number('quickRatio', 'quick_ratio')
    if quick is not None and quick > 0:
        metrics.append(('Liquidez imediata', 9 if quick >= 1.5 else 8 if quick >= 1 else 6 if quick >= .7 else 3, 'Liquidez rápida %.2f' % quick))
    market_price = number('regularMarketPrice', 'close', 'price')
    high_52 = number('fiftyTwoWeekHigh', '52WeekHigh', 'yearHigh')
    if market_price and high_52 and high_52 > 0:
        drawdown = (market_price / high_52 - 1) * 100
        metrics.append(('Queda desde máxima de 52 semanas', 9 if drawdown >= -10 else 7 if drawdown >= -20 else 5 if drawdown >= -35 else 2, 'Distância da máxima de 52 semanas %.1f%%' % drawdown))
    revenue_growth = number('revenueGrowth', 'revenueQuarterlyGrowth')
    if revenue_growth is not None:
        revenue_growth = revenue_growth * 100 if abs(revenue_growth) <= 1 else revenue_growth
        metrics.append(('Crescimento de receita', 9 if revenue_growth >= 20 else 8 if revenue_growth >= 10 else 6 if revenue_growth >= 0 else 2, 'Crescimento de receita %.1f%%' % revenue_growth))
    operating_cash = number('operatingCashflow', 'operatingCashFlow')
    free_cash = number('freeCashflow', 'freeCashFlow')
    if operating_cash is not None and free_cash is not None:
        metrics.append(('Geração de caixa', 9 if operating_cash > 0 and free_cash > 0 else 5 if operating_cash > 0 else 1, 'Fluxo operacional e fluxo de caixa livre disponíveis'))
    earnings = number('earningsGrowth', 'earningsQuarterlyGrowth')
    if earnings is not None:
        earnings = earnings * 100 if abs(earnings) <= 1 else earnings
        metrics.append(('Geração de lucro', 9 if earnings >= 20 else 8 if earnings >= 10 else 6 if earnings >= 0 else 2, 'Crescimento de lucro %.1f%%' % earnings))
    dividend_yield = number('dividendYield', 'yield')
    payout = number('payoutRatio', 'payout')
    if payout is not None:
        payout = payout * 100 if abs(payout) <= 1 else payout
        metrics.append(('Sustentabilidade dos proventos', 9 if 0 <= payout <= 60 else 7 if payout <= 80 else 4 if payout <= 100 else 1, 'Payout %.1f%%' % payout))
    if dividend_yield is not None and dividend_yield > 0:
        dividend_yield = dividend_yield * 100 if dividend_yield <= 1 else dividend_yield
        metrics.append(('Histórico de proventos', 8 if dividend_yield <= 12 else 6 if dividend_yield <= 18 else 3, 'Dividend yield %.1f%%' % dividend_yield))
    coverage = len(metrics)
    if coverage < 3:
        return {'score': None, 'coverage': coverage, 'label': 'Análise incompleta · aguardando fundamentos', 'providers': quote.get('fundamentalProviders') or ([quote.get('quoteProvider')] if quote.get('quoteProvider') else []), 'details': [m[2] for m in metrics]}
    score = round(sum(m[1] for m in metrics) / coverage, 1)
    label = 'Excelente' if score >= 8.5 else 'Boa' if score >= 7 else 'Atenção' if score >= 5 else 'Risco elevado'
    return {'score': score, 'coverage': coverage, 'label': label, 'providers': quote.get('fundamentalProviders') or ([quote.get('quoteProvider')] if quote.get('quoteProvider') else []), 'details': [m[2] for m in metrics]}


def _enrich_quote_fundamentals(ticker, quote):
    """Preserva os fundamentos já retornados pelas fontes ainda ativas."""
    enriched = dict(quote or {})
    if enriched.get('priceEarnings') is not None or enriched.get('returnOnEquity') is not None:
        providers = list(enriched.get('fundamentalProviders') or [])
        if enriched.get('quoteProvider') == 'brapi' and 'brapi' not in providers:
            providers.append('brapi')
        enriched['fundamentalProviders'] = providers
    return enriched


def _first_positive_price(*values):
    """Return the first finite positive price, ignoring zero/invalid provider placeholders."""
    for value in values:
        try:
            parsed = float(value)
            if math.isfinite(parsed) and parsed > 0:
                return parsed
        except (TypeError, ValueError):
            continue
    return 0.0


def _quote_timestamp(value):
    """Normalize provider quote timestamps (epoch or ISO) to São Paulo ISO format."""
    if value in (None, ''):
        return None
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().isdigit()):
            stamp = float(value)
            if stamp > 10_000_000_000:
                stamp /= 1000.0
            if stamp > 0:
                return datetime.fromtimestamp(stamp, TZ).isoformat(timespec='seconds')
    except (TypeError, ValueError, OSError, OverflowError):
        pass
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=TZ)
        return parsed.astimezone(TZ).isoformat(timespec='seconds')
    except (TypeError, ValueError, OverflowError):
        return None


def _latest_quote_fetch_info(candidates):
    """Return API name and timestamp from the same latest successful cache record."""
    provider_names = {
        'brapi': 'BRAPI',
        'hgbrasil': 'HG Brasil',
        'yahoo': 'Yahoo Finance',
        'bolsai': 'Bolsai · fechamento diário',
        'dadosb3': 'Dados B3 · fechamento diário',
    }
    fetched = []
    for provider, candidate in (candidates or {}).items():
        if not isinstance(candidate, dict):
            continue
        normalized = _quote_timestamp(candidate.get('quoteFetchedAt'))
        if normalized:
            provider_id = str(provider or '').strip().lower()
            fetched.append((
                normalized,
                provider_id,
                provider_names.get(provider_id, str(provider or 'API').strip() or 'API'),
            ))
    if not fetched:
        return None
    fetched_at, provider_id, provider_name = max(fetched, key=lambda item: item[0])
    return {
        'provider_id': provider_id,
        'provider_name': provider_name,
        'fetched_at': fetched_at,
    }


def _latest_quote_fetch_at(candidates):
    """Compatibility helper returning only the time of the latest cache response."""
    info = _latest_quote_fetch_info(candidates)
    return info.get('fetched_at') if info else None


def _quote_updated_at(quote):
    """Get the actual quote/close date supplied by a provider when possible."""
    if not isinstance(quote, dict) or quote.get('quoteTimestampUnavailable'):
        return None
    for key in ('quoteLastUpdated', 'regularMarketTime', 'updatedAt', 'updated_at', 'lastUpdated', 'last_updated', 'date'):
        value = quote.get(key)
        if isinstance(value, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', value.strip()):
            return value.strip()
        normalized = _quote_timestamp(value)
        if normalized:
            return normalized
    return None


def _quote_timestamp_epoch(quote):
    """Return the market timestamp as epoch seconds; never substitute the fetch time."""
    updated_at = _quote_updated_at(quote)
    if not updated_at:
        return None
    try:
        parsed = datetime.fromisoformat(str(updated_at).strip().replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=TZ)
        return parsed.timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _quote_source_age_seconds(quote, now=None):
    """Age of the provider's actual quote timestamp; date-only values are not intraday timestamps."""
    if not isinstance(quote, dict) or quote.get('quoteTimestampUnavailable'):
        return None
    raw_value = next((quote.get(key) for key in (
        'quoteLastUpdated', 'regularMarketTime', 'updatedAt', 'updated_at',
        'lastUpdated', 'last_updated', 'date'
    ) if quote.get(key) not in (None, '')), None)
    if raw_value is None:
        return None
    if isinstance(raw_value, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw_value.strip()):
        return None
    normalized = _quote_timestamp(raw_value)
    if not normalized:
        return None
    try:
        updated = datetime.fromisoformat(normalized)
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=TZ)
        current = now or datetime.now(TZ)
        if current.tzinfo is None:
            current = current.replace(tzinfo=TZ)
        return max(0.0, (current.astimezone(TZ) - updated.astimezone(TZ)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


def _b3_market_session_open(now=None):
    current = now or datetime.now(TZ)
    if current.tzinfo is None:
        current = current.replace(tzinfo=TZ)
    return current.weekday() < 5 and MARKET_OPEN <= current.astimezone(TZ).time() <= MARKET_CLOSE


def _quote_is_fresh_for_market(quote, now=None):
    """Only call a quote fresh during the session when its own source timestamp is <=10 minutes old."""
    if not isinstance(quote, dict) or not _first_positive_price(
        quote.get('regularMarketPrice'), quote.get('close'), quote.get('price')
    ):
        return False
    if quote.get('quoteIsStale'):
        return False
    if not _b3_market_session_open(now):
        return True
    age = _quote_source_age_seconds(quote, now=now)
    return age is not None and age <= QUOTE_FRESHNESS_MAX_AGE_SECONDS


def _should_use_fallback_quote(current, fallback):
    """Use a fallback only when its actual market timestamp is newer.

    A fresh response from a secondary API is not necessarily a newer quote.
    Fetch time is intentionally excluded because it only says when this server
    contacted the provider, not when the market price was observed.
    """
    current = current if isinstance(current, dict) else {}
    fallback = fallback if isinstance(fallback, dict) else {}
    fallback_price = _first_positive_price(
        fallback.get('regularMarketPrice'), fallback.get('close'), fallback.get('price')
    )
    if fallback_price <= 0:
        return False
    current_price = _first_positive_price(
        current.get('regularMarketPrice'), current.get('close'), current.get('price')
    )
    if current_price <= 0:
        return True
    fallback_timestamp = _quote_timestamp_epoch(fallback)
    if fallback_timestamp is None:
        # An undated response (including Investidor10) cannot displace a quote
        # that is already available, even when that older source was just fetched.
        return False
    current_timestamp = _quote_timestamp_epoch(current)
    if current_timestamp is None:
        return True
    return fallback_timestamp > current_timestamp





def _quote_candle_date(value):
    """Retorna o dia de negociação do candle diário Yahoo sem deslocá-lo de fuso."""
    if value in (None, ''):
        return None
    try:
        stamp = float(value)
        if stamp > 10_000_000_000:
            stamp /= 1000.0
        if stamp > 0:
            return datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        pass
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except (TypeError, ValueError):
        return None


def _load_last_valid_quote(ticker):
    """Retorna a última cotação válida do SQLite, identificada como desatualizada."""
    symbol = str(ticker or '').upper()
    cached = _wallet_snapshot_get('quote:' + symbol)
    record = cached.get('payload') if cached else None
    if not isinstance(record, dict):
        # Migração transparente do arquivo JSON usado por versões anteriores.
        try:
            with QUOTE_HISTORY_LOCK:
                with open(QUOTE_HISTORY_PATH, 'r', encoding='utf-8') as handle:
                    records = json.load(handle)
            record = records.get(symbol) if isinstance(records, dict) else None
            if isinstance(record, dict):
                _wallet_snapshot_store('quote:' + symbol, record, source='Migração do cache de cotações')
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            record = None
    if not isinstance(record, dict):
        return {}
    try:
        price = float(record.get('regularMarketPrice') or 0)
    except (TypeError, ValueError):
        return {}
    if not math.isfinite(price) or price <= 0:
        return {}
    record = dict(record)
    record['regularMarketPrice'] = price
    record['quoteIsStale'] = True
    if record.get('quoteTimestampUnavailable'):
        record['quoteLastUpdated'] = None
    else:
        record['quoteLastUpdated'] = record.get('quoteLastUpdated')
    record['quoteProvider'] = record.get('quoteProvider') or 'Última cotação salva'
    return record


def cotacao_cacheada(ticker):
    """Retorna a cotação canônica SQLite; recorre ao snapshot antigo só na migração."""
    symbol = str(ticker or '').strip().upper()
    canonical = _load_canonical_quote(symbol)
    if canonical:
        if _b3_market_session_open() and not _quote_is_fresh_for_market(canonical):
            canonical['quoteIsStale'] = True
        return canonical
    cached = CACHE.get(symbol)
    if cached:
        cached_at, payload = cached
        if isinstance(payload, dict) and payload:
            result = dict(payload)
            if time.time() - float(cached_at or 0) >= CACHE_TTL:
                result['quoteIsStale'] = True
            return result
    return _load_last_valid_quote(symbol)


def _store_canonical_quote(ticker, quote):
    """Persist the frontend-compatible quote payload in the authoritative quotes table."""
    if not isinstance(quote, dict):
        return False
    symbol = str(ticker or '').strip().upper()
    price = _first_positive_price(
        quote.get('regularMarketPrice'), quote.get('close'), quote.get('price')
    )
    quoted_at = iso_market_datetime(
        quote.get('quoteLastUpdated') or _quote_updated_at(quote)
    )
    if not symbol or price <= 0 or not quoted_at or quote.get('quoteTimestampUnavailable'):
        return False
    fetched_at = iso_market_datetime(quote.get('quoteFetchedAt')) or datetime.now(TZ).isoformat(timespec='seconds')
    status = (
        'closing' if quote.get('quoteDailyClose')
        else ('stale' if quote.get('quoteIsStale') else 'fresh')
    )
    candidate = {
        'ticker': symbol,
        'price': price,
        'currency': quote.get('currency') or 'BRL',
        'source': quote.get('quoteProvider') or quote.get('quoteFetchedProvider') or 'Provedor de cotação',
        'quoted_at': quoted_at,
        'fetched_at': fetched_at,
        'status': status,
        'change_percent': quote.get('regularMarketChangePercent'),
        'payload': dict(quote),
    }
    connection = None
    try:
        # Dedicated short-lived connection avoids inheriting a request's open transaction.
        connection = sqlite3.connect(active_db_path(), timeout=15)
        connection.execute('PRAGMA busy_timeout=15000')
        return upsert_quote(connection, candidate)
    except (sqlite3.Error, TypeError, ValueError, OSError) as exc:
        app.logger.warning('Não foi possível gravar a cotação canônica de %s: %s', symbol, safe_error_text(exc, 140))
        return False
    finally:
        if connection is not None:
            connection.close()


def _save_last_valid_quote(ticker, quote):
    """Persiste somente preços positivos e finitos no SQLite e mantém o fallback legado."""
    try:
        price = _first_positive_price(quote.get('regularMarketPrice'), quote.get('close'), quote.get('price'))
        if price <= 0:
            return
        record = {
            'regularMarketPrice': price,
            'quoteProvider': quote.get('quoteProvider') or 'Provedor de cotação',
            # Never replace a missing source timestamp with the local fetch time.
            'quoteLastUpdated': _quote_updated_at(quote),
            'quoteTimestampUnavailable': not bool(_quote_updated_at(quote)),
            'quoteFetchedAt': quote.get('quoteFetchedAt') or datetime.now(TZ).isoformat(timespec='seconds'),
            'quoteFetchedProvider': quote.get('quoteFetchedProvider') or quote.get('quoteProvider') or 'API',
            'longName': quote.get('longName') or quote.get('shortName') or str(ticker).upper(),
        }
        symbol = str(ticker).upper()
        stored = _wallet_snapshot_store('quote:' + symbol, record, source=record['quoteProvider'])
        _store_canonical_quote(symbol, quote)
        if stored:
            return
        # Preserve quote availability even when the SQLite cache is temporarily busy.
        with QUOTE_HISTORY_LOCK:
            os.makedirs(os.path.dirname(QUOTE_HISTORY_PATH) or '.', exist_ok=True)
            try:
                with open(QUOTE_HISTORY_PATH, 'r', encoding='utf-8') as handle:
                    records = json.load(handle)
                if not isinstance(records, dict):
                    records = {}
            except (OSError, ValueError, json.JSONDecodeError):
                records = {}
            records[symbol] = record
            temporary = QUOTE_HISTORY_PATH + '.tmp'
            with open(temporary, 'w', encoding='utf-8') as handle:
                json.dump(records, handle, ensure_ascii=False, separators=(',', ':'))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, QUOTE_HISTORY_PATH)
    except (OSError, ValueError, TypeError, sqlite3.Error):
        # Falha no cache persistente não deve interromper a consulta da carteira.
        pass


def cotacao(ticker, force_refresh=False, quote_source=None):
    now = time.time()
    ticker = str(ticker or '').strip().upper()
    if not ticker:
        return {}
    if not force_refresh:
        # Ordinary portfolio reads never make HTTP requests; the worker updates SQLite.
        return cotacao_cacheada(ticker)
    if not force_refresh and ticker in CACHE and now - CACHE[ticker][0] < CACHE_TTL:
        return CACHE[ticker][1]

    providers = _quote_rotation_providers()
    selected_provider = str(quote_source or _quote_rotation_provider_for_ticker(ticker)).strip().lower()
    if selected_provider not in providers:
        selected_provider = providers[0] if providers else 'brapi'

    # Exactly one market-data provider is contacted during this quote cycle.
    # Other provider snapshots are read from SQLite and compared by market time.
    if selected_provider == 'brapi':
        data = {}
        brapi_token = _brapi_token()
        headers = {'Authorization': f'Bearer {brapi_token}'} if brapi_token else {}
        params = {'fundamental': 'true', 'dividends': 'true'}
        if brapi_token:
            params['token'] = brapi_token
        try:
            quote_cache_ttl = _brapi_portfolio_quote_cache_ttl(ticker)
            response = _brapi_get(
                f'https://brapi.dev/api/quote/{ticker}',
                params=params, headers=headers, timeout=8,
                cache_ttl=quote_cache_ttl,
                stale_ttl=max(7 * 86400, quote_cache_ttl * 4)
            )
            response.raise_for_status()
            results = response.json().get('results') or []
            if results and isinstance(results[0], dict):
                data = {**results[0], 'quoteProvider': 'brapi'}
                if response.headers.get('X-LonelyWallet-Cache') == 'stale':
                    data['quoteIsStale'] = True
        except Exception:
            data = {}

        # The list endpoint belongs to BRAPI too, so it stays inside this
        # BRAPI-only cycle and is used only when the ticker endpoint has no price.
        has_price = _first_positive_price(data.get('regularMarketPrice'), data.get('close'), data.get('price')) > 0
        if not has_price and ticker:
            try:
                list_url = 'https://brapi.dev/api/quote/list'
                list_params = {'search': ticker, 'limit': 20, 'sortBy': 'name', 'sortOrder': 'asc'}
                response = _brapi_get(list_url, params=list_params, headers=headers, timeout=8)
                if response.status_code in (401, 403) and headers:
                    response = _brapi_get(
                        list_url, params=list_params, headers={'User-Agent': USER_AGENT},
                        timeout=8, cache_ttl=6 * 3600, stale_ttl=7 * 86400
                    )
                response.raise_for_status()
                stocks = response.json().get('stocks') or []
                def matches_symbol(item):
                    candidate = str(item.get('stock') or item.get('symbol') or '').upper()
                    return candidate == ticker or candidate.removesuffix('.SA') == ticker
                match = next((item for item in stocks if matches_symbol(item)), None)
                if match:
                    data = {**data, **match}
                    if response.headers.get('X-LonelyWallet-Cache') == 'stale':
                        data['quoteIsStale'] = True
                    list_close = _first_positive_price(match.get('close'), match.get('price'))
                    if list_close > 0 and _first_positive_price(match.get('regularMarketPrice')) <= 0:
                        data['regularMarketPrice'] = list_close
                        data['quoteProvider'] = 'brapi · último fechamento'
                        data['quoteIsStale'] = True
                        data['quoteLastUpdated'] = _quote_updated_at(match)
            except Exception:
                pass

        if _first_positive_price(data.get('regularMarketPrice'), data.get('close'), data.get('price')) > 0:
            data['quoteLastUpdated'] = _quote_updated_at(data)
            data['quoteTimestampUnavailable'] = not bool(data['quoteLastUpdated'])
            data['quoteFetchedAt'] = response.headers.get('X-LonelyWallet-Fetched-At') or data.get('quoteFetchedAt') or datetime.now(TZ).isoformat(timespec='seconds')
            if data.get('quoteTimestampUnavailable'):
                data['quoteIsStale'] = True
            _store_market_quote_candidate(ticker, 'brapi', data)
    elif selected_provider in providers:
        _fallback_market_quote(ticker, selected_provider=selected_provider)

    # Compare the actual market timestamps from this and earlier provider turns.
    cached_candidates = {
        provider: _load_market_quote_candidate(ticker, provider)
        for provider in providers
    }
    dated_candidates = [
        candidate for candidate in cached_candidates.values()
        if _first_positive_price(candidate.get('regularMarketPrice'), candidate.get('close'), candidate.get('price')) > 0
        and _quote_timestamp_epoch(candidate) is not None
    ]
    if dated_candidates:
        selected_candidate = max(dated_candidates, key=_quote_timestamp_epoch)
    else:
        available_candidates = [
            cached_candidates.get(provider) or {}
            for provider in (selected_provider, *providers)
            if provider in providers
        ]
        selected_candidate = next((
            candidate for candidate in available_candidates
            if _first_positive_price(candidate.get('regularMarketPrice'), candidate.get('close'), candidate.get('price')) > 0
        ), {})

    # Preserve BRAPI fundamentals when another provider has the newest quote.
    data = dict(cached_candidates.get('brapi') or {})
    if selected_candidate:
        data.update(selected_candidate)
    if not _first_positive_price(data.get('regularMarketPrice'), data.get('close'), data.get('price')):
        data = _load_last_valid_quote(ticker)

    # O preço continua vindo do candidato com o timestamp de mercado mais novo.
    # O tooltip usa a consulta bem-sucedida mais recente entre todas as fontes,
    # inclusive quando uma fonte consultada agora não supera o preço escolhido.
    latest_fetch_info = _latest_quote_fetch_info(cached_candidates)
    if latest_fetch_info:
        # Nome da API e horário pertencem ao mesmo registro de resposta em cache.
        data['quoteFetchedAt'] = latest_fetch_info['fetched_at']
        data['quoteFetchedProvider'] = latest_fetch_info['provider_name']

    has_valid_price = _first_positive_price(data.get('regularMarketPrice'), data.get('close'), data.get('price')) > 0
    if has_valid_price:
        data['quoteLastUpdated'] = _quote_updated_at(data)
        data['quoteTimestampUnavailable'] = not bool(data['quoteLastUpdated'])
        data['quoteFetchedAt'] = data.get('quoteFetchedAt') or datetime.now(TZ).isoformat(timespec='seconds')
        if data.get('quoteLastUpdated'):
            try:
                updated = datetime.fromisoformat(str(data['quoteLastUpdated']))
                if updated.tzinfo is None:
                    updated = updated.replace(tzinfo=TZ)
                age_days = (datetime.now(TZ) - updated.astimezone(TZ)).total_seconds() / 86400
                if age_days > 5:
                    data['quoteIsStale'] = True
            except (TypeError, ValueError, OverflowError):
                pass
        if _b3_market_session_open() and not _quote_is_fresh_for_market(data):
            data['quoteIsStale'] = True
        data['quoteIsStale'] = bool(data.get('quoteIsStale'))
        _save_last_valid_quote(ticker, data)
    else:
        data = _load_last_valid_quote(ticker)
    data = _enrich_quote_fundamentals(ticker, data)
    CACHE[ticker] = (now, data)
    return data


def _load_canonical_quote(ticker):
    """Read the current portfolio quote from SQLite; never perform HTTP here."""
    symbol = str(ticker or '').strip().upper()
    if not symbol:
        return {}
    try:
        if has_app_context():
            return load_quote(db(), symbol)
        connection = sqlite3.connect(active_db_path(), timeout=15)
        try:
            connection.execute('PRAGMA busy_timeout=15000')
            connection.execute('PRAGMA journal_mode=WAL')
            return load_quote(connection, symbol)
        finally:
            connection.close()
    except (sqlite3.Error, ValueError, TypeError, OSError):
        return {}


def _refresh_quote_from_existing_providers(ticker, force_refresh=False, quote_source=None):
    """Compatibility alias for explicit background/on-demand provider refreshes."""
    return cotacao(ticker, force_refresh=True, quote_source=quote_source)




def _investidor10_market_quote(ticker):
    """Investidor10 last-resort quote; its public page has no verifiable trade timestamp."""
    symbol = str(ticker or '').strip().upper()
    if not symbol:
        return {}
    try:
        tipo = _asset_type_map().get(symbol)
    except Exception:
        tipo = None
    if not tipo:
        try:
            position_type = db().execute(
                "SELECT s.asset_type FROM pluggy_position_snapshots s "
                "JOIN pluggy_items i ON i.item_id=s.item_id "
                "WHERE i.active=1 AND UPPER(s.ticker)=? "
                "ORDER BY s.snapshot_at DESC LIMIT 1",
                (symbol,)
            ).fetchone()
            tipo = str(position_type['asset_type'] or '').strip().lower() if position_type else None
        except Exception:
            # Outside Flask request/app contexts, keep the alternate source optional.
            tipo = None
    tipo_normalized = unicodedata.normalize('NFKD', str(tipo or '').strip().lower())
    tipo_normalized = ''.join(ch for ch in tipo_normalized if not unicodedata.combining(ch))
    tipo = {
        'acoes': 'acao', 'acao': 'acao', 'fundo imobiliario': 'fii',
        'fundos imobiliarios': 'fii', 'fundos imobiliarios listados': 'fii',
        'fii': 'fii', 'etfs': 'etf', 'etf': 'etf', 'bdrs': 'bdr', 'bdr': 'bdr',
        'stocks': 'stocks', 'reit': 'reit', 'reits': 'reit',
    }.get(tipo_normalized, tipo_normalized)
    routes = {
        'acao': 'acoes', 'fii': 'fiis', 'etf': 'etfs', 'internacional': 'etfs',
        'bdr': 'bdrs', 'stocks': 'stocks', 'reit': 'reits',
    }
    route = routes.get(str(tipo or '').lower())
    if not route:
        return {}
    url = f'https://investidor10.com.br/{route}/{symbol.lower()}/'
    headers = {
        'User-Agent': USER_AGENT,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'pt-BR,pt;q=0.9,en-US;q=0.7',
        'Referer': f'https://investidor10.com.br/{route}/',
    }
    try:
        response = _provider_get(
            'investidor10', url, headers=headers, timeout=12,
            cache_ttl=_brapi_market_cache_ttl(), stale_ttl=7 * 86400
        )
        if not 200 <= int(getattr(response, 'status_code', 0) or 0) < 300:
            return {}
        parsed = parse_favorite_asset_quote(getattr(response, 'text', '') or '', tipo, symbol)
        price = finite_number(parsed.get('price'))
        if price is None or price <= 0:
            return {}
        return {
            'regularMarketPrice': price,
            'regularMarketChangePercent': finite_number(parsed.get('change_percent')),
            'currency': parsed.get('currency') or ('USD' if tipo in ('stocks', 'reit') else 'BRL'),
            'longName': symbol,
            'quoteProvider': 'Investidor10 · horário não informado',
            'quoteLastUpdated': None,
            'quoteTimestampUnavailable': True,
            'quoteFetchedAt': datetime.now(TZ).isoformat(timespec='seconds'),
            'quoteIsStale': True,
        }
    except Exception as exc:
        app.logger.debug('Cotação alternativa do Investidor10 indisponível para %s: %s', symbol, safe_error_text(exc, 120))
        return {}


def _quote_rotation_providers():
    """Return every enabled API that can contribute a price candidate for the portfolio."""
    providers = ['brapi']
    for provider in ('hgbrasil', 'bolsai', 'dadosb3'):
        try:
            if _get_api_token(provider):
                providers.append(provider)
        except Exception:
            continue
    # Yahoo remains the public fallback source already used by existing wallets.
    providers.insert(2 if 'hgbrasil' in providers else 1, 'yahoo')
    return providers


QUOTE_SOURCE_REVISIT_WINDOWS = {
    # The configured market-data window is 30 minutes for each rotating source.
    # BRAPI may require a longer delay depending on its verified plan/quota.
    'hgbrasil': 30 * 60,
    'yahoo': 30 * 60,
    'bolsai': 30 * 60,
    'dadosb3': 30 * 60,
}


def _quote_rotation_max_wait_seconds(providers=None):
    """Return the longest source revisit window among the enabled quote APIs."""
    active = list(providers or _quote_rotation_providers())
    windows = []
    if 'brapi' in active:
        windows.append(max(1, int(_quote_rotation_provider_cache_ttl())))
    windows.extend(
        QUOTE_SOURCE_REVISIT_WINDOWS[provider]
        for provider in active
        if provider in QUOTE_SOURCE_REVISIT_WINDOWS
    )
    return max(windows) if windows else 30 * 60


def _quote_rotation_provider_cache_ttl():
    """Read the last verified BRAPI plan without making a network request."""
    if not _b3_market_session_open():
        return 12 * 60 * 60
    token = _brapi_token()
    if not token:
        return BRAPI_PLAN_MARKET_DELAYS['free']
    cached = _wallet_snapshot_get(BRAPI_ACCOUNT_USAGE_CACHE_KEY) or {}
    payload = cached.get('payload') if isinstance(cached, dict) else {}
    payload = payload if isinstance(payload, dict) else {}
    fingerprint = hashlib.sha256(token.encode('utf-8')).hexdigest()[:20]
    if payload.get('token_fingerprint') != fingerprint:
        return BRAPI_PLAN_MARKET_DELAYS['free']
    usage = payload.get('usage') if isinstance(payload.get('usage'), dict) else {}
    plan = str(usage.get('planName') or 'free').strip().lower()
    return BRAPI_PLAN_MARKET_DELAYS.get(plan, BRAPI_PLAN_MARKET_DELAYS['free'])


def _quote_rotation_interval_seconds(ticker=None, providers=None):
    """Use max(source wait) / number of enabled APIs participating in the quote."""
    active = list(providers or _quote_rotation_providers())
    if not active:
        return 30 * 60
    max_wait = _quote_rotation_max_wait_seconds(active)
    return max(60, int(math.ceil(max_wait / len(active))))


def _quote_rotation_source_for_index(index, providers=None):
    active = list(providers or _quote_rotation_providers())
    if not active:
        return 'brapi'
    try:
        normalized = max(0, int(index or 0))
    except (TypeError, ValueError, OverflowError):
        normalized = 0
    return active[normalized % len(active)]


def _quote_source_for_page_reload():
    """Select one source per manual page reload and advance the persisted cursor."""
    providers = _quote_rotation_providers()
    rotation = _wallet_snapshot_get('portfolio-quote-round:v1') or {}
    payload = rotation.get('payload') if isinstance(rotation, dict) else {}
    payload = payload if isinstance(payload, dict) else {}
    try:
        provider_index = max(0, int(payload.get('next_provider_index') or 0))
    except (TypeError, ValueError, OverflowError):
        provider_index = 0
    selected = _quote_rotation_source_for_index(provider_index, providers)
    next_index = (provider_index + 1) % max(1, len(providers))
    return selected, next_index, providers


def _quote_rotation_provider_for_ticker(ticker=None, provider_index=None):
    """Read the persisted round-robin cursor so source order survives restarts."""
    if provider_index is None:
        state = _wallet_snapshot_get('portfolio-quote-round:v1') or {}
        payload = state.get('payload') if isinstance(state, dict) else {}
        payload = payload if isinstance(payload, dict) else {}
        provider_index = payload.get('next_provider_index', 0)
    return _quote_rotation_source_for_index(provider_index)


def _market_quote_candidate_cache_key(ticker, provider):
    return f"market-quote-candidate:{str(provider or '').strip().lower()}:{str(ticker or '').strip().upper()}"


def _load_market_quote_candidate(ticker, provider):
    cached = _wallet_snapshot_get(_market_quote_candidate_cache_key(ticker, provider))
    payload = cached.get('payload') if isinstance(cached, dict) else None
    if not isinstance(payload, dict):
        return {}
    if _first_positive_price(payload.get('regularMarketPrice'), payload.get('close'), payload.get('price')) <= 0:
        return {}
    return payload


def _store_market_quote_candidate(ticker, provider, candidate):
    if not isinstance(candidate, dict):
        return False
    if _first_positive_price(candidate.get('regularMarketPrice'), candidate.get('close'), candidate.get('price')) <= 0:
        return False
    payload = dict(candidate)
    payload['quoteCandidateProvider'] = str(provider or '').strip().lower()
    return _wallet_snapshot_store(
        _market_quote_candidate_cache_key(ticker, provider),
        payload,
        source=f'Cotação complementar · {provider}'
    )


def _daily_market_close_timestamp(value):
    """Map an end-of-day provider's trading date to the official B3 close in São Paulo time."""
    if value in (None, ''):
        return None
    try:
        trade_day = date.fromisoformat(str(value).strip()[:10])
        return datetime.combine(trade_day, MARKET_CLOSE, tzinfo=TZ).isoformat(timespec='seconds')
    except (TypeError, ValueError, OverflowError):
        return None


def _fallback_daily_quote_candidate(ticker, provider):
    """Read one configured daily-close API and persist its dated price candidate."""
    symbol = str(ticker or '').strip().upper()
    if not symbol:
        return {}

    raw_asset_type = str(_asset_type_map().get(symbol) or '').strip().lower()
    raw_asset_type = (raw_asset_type
        .replace('á', 'a').replace('ã', 'a').replace('â', 'a')
        .replace('é', 'e').replace('ê', 'e')
        .replace('í', 'i').replace('ó', 'o').replace('ô', 'o').replace('õ', 'o')
        .replace('ú', 'u').replace('ç', 'c'))
    if raw_asset_type in ('fii', 'fiis', 'fundo imobiliario', 'fundos imobiliarios'):
        asset_type = 'fii'
    elif raw_asset_type in ('etf', 'etfs', 'fiagro', 'fiagros'):
        asset_type = 'etf'
    elif raw_asset_type in ('acao', 'acoes', 'stock', 'stocks', 'bdr', 'bdrs', 'bdri'):
        asset_type = 'acao'
    else:
        asset_type = raw_asset_type
    token = _get_api_token(provider)
    if not token:
        app.logger.warning('Fonte %s selecionada para %s, mas não há chave ativa no banco de integrações.', provider, symbol)
        return {}

    headers = {'Accept':'application/json', 'X-API-Key':token}
    base_cache_ttl = 12 * 60 * 60
    try:
        if provider == 'bolsai':
            if asset_type == 'fii':
                url = f'https://api.usebolsai.com/api/v1/fiis/{requests.utils.quote(symbol, safe="")}'
            else:
                # A rota stocks atende ações, ETFs e BDRs; FIIs possuem endpoint próprio.
                url = f'https://api.usebolsai.com/api/v1/stocks/{requests.utils.quote(symbol, safe="")}/quote'
            response = _provider_get(
                'bolsai', url, headers=headers, timeout=12,
                cache_ttl=base_cache_ttl, stale_ttl=7 * 86400
            )
            response.raise_for_status()
            payload = response.json() if isinstance(response.json(), dict) else {}
            if asset_type == 'fii':
                price = _first_positive_price(payload.get('close_price'))
                trade_date = payload.get('reference_date')
            else:
                price = _first_positive_price(payload.get('close'), payload.get('price'))
                trade_date = payload.get('trade_date') or payload.get('date')
            provider_name = 'Bolsai · fechamento diário'
        elif provider == 'dadosb3':
            if asset_type == 'fii':
                url = f'https://dadosb3.com/fiis/{requests.utils.quote(symbol, safe="")}'
            elif asset_type == 'etf':
                url = f'https://dadosb3.com/etfs/{requests.utils.quote(symbol, safe="")}'
            elif asset_type in ('acao', 'acoes'):
                # veredito.pl/pvp contém o último preço de fechamento, separado
                # do preço histórico usado no múltiplo do exercício.
                url = f'https://dadosb3.com/empresas/{requests.utils.quote(symbol, safe="")}/veredito'
            else:
                return {}
            response = _provider_get(
                'dadosb3', url, headers=headers, timeout=12,
                cache_ttl=base_cache_ttl, stale_ttl=7 * 86400
            )
            response.raise_for_status()
            payload = response.json() if isinstance(response.json(), dict) else {}
            if asset_type in ('fii', 'etf'):
                close = payload.get('ultimo_fechamento') if isinstance(payload.get('ultimo_fechamento'), dict) else {}
                if asset_type == 'fii':
                    daily_yield = payload.get('dy_12m') if isinstance(payload.get('dy_12m'), dict) else {}
                    price = _first_positive_price(daily_yield.get('preco'), close.get('fechamento'))
                    trade_date = daily_yield.get('data_preco') or close.get('data')
                else:
                    price = _first_positive_price(close.get('fechamento'), close.get('close'))
                    trade_date = close.get('data') or close.get('data_preco')
            else:
                items = payload.get('itens') if isinstance(payload.get('itens'), dict) else {}
                price = 0
                trade_date = None
                for metric in ('pl', 'pvp'):
                    item = items.get(metric) if isinstance(items.get(metric), dict) else {}
                    candidate_price = _first_positive_price(item.get('valor_preco_atual'))
                    candidate_date = item.get('data_preco_atual')
                    if candidate_price > 0 and candidate_date:
                        price, trade_date = candidate_price, candidate_date
                        break
            provider_name = 'Dados B3 · fechamento diário'
        else:
            return {}

        market_timestamp = _daily_market_close_timestamp(trade_date)
        if price <= 0 or not market_timestamp:
            app.logger.warning(
                'Fonte diária %s não retornou preço/data válidos para %s (tipo=%s; campos=%s).',
                provider, symbol, asset_type, ','.join(sorted(str(key) for key in payload.keys())[:20])
            )
            return {}
        fetched_at = response.headers.get('X-LonelyWallet-Fetched-At') or datetime.now(TZ).isoformat(timespec='seconds')
        candidate = {
            'regularMarketPrice':price,
            'longName':payload.get('name') or payload.get('nome') or symbol,
            'quoteProvider':provider_name,
            'quoteFetchedProvider':provider_name,
            'quoteLastUpdated':market_timestamp,
            'quoteTimestampUnavailable':False,
            'quoteFetchedAt':fetched_at,
            'quoteIsStale':True,
            'quoteDailyClose':True,
            'currency':'BRL',
        }
        _store_market_quote_candidate(symbol, provider, candidate)
        return candidate
    except (requests.RequestException, ValueError, TypeError, AttributeError) as exc:
        app.logger.warning('Falha na consulta diária %s para %s: %s', provider, symbol, safe_error_text(exc, 180))
        return {}


def _fallback_market_quote(ticker, current_quote=None, selected_provider=None):
    """Fetch exactly one selected secondary provider; never fan out across sources."""
    symbol = str(ticker or '').strip().upper()
    if not symbol:
        return {}
    provider = str(selected_provider or _quote_rotation_provider_for_ticker(symbol)).strip().lower()
    headers = {'User-Agent': USER_AGENT}

    if provider in ('bolsai', 'dadosb3'):
        candidate = _fallback_daily_quote_candidate(symbol, provider)
        if candidate:
            return candidate

    elif provider == 'hgbrasil':
        token = _get_api_token('hgbrasil')
        if not token:
            return {}
        try:
            response = _provider_get(
                'hgbrasil', 'https://api.hgbrasil.com/v2/finance/quotes',
                params={'key': token, 'tickers': f'B3:{symbol}'}, headers=headers, timeout=10,
                cache_ttl=0, stale_ttl=7 * 86400
            )
            response.raise_for_status()
            payload = response.json() or {}
            results = payload.get('results') or []
            item = next((
                row for row in results if isinstance(row, dict)
                and str(row.get('symbol') or '').strip().upper() == symbol
            ), None)
            if item is None:
                item = next((
                    row for row in results if isinstance(row, dict)
                    and str(row.get('ticker') or '').strip().upper() in (f'B3:{symbol}', symbol)
                ), {})
            quote_data = item.get('quote') if isinstance(item.get('quote'), dict) else {}
            price = _first_positive_price(quote_data.get('value'))
            change = quote_data.get('change_percent')
            updated = _quote_timestamp(quote_data.get('updated_at'))
            if price > 0:
                candidate = {
                    'regularMarketPrice': price,
                    'regularMarketChangePercent': float(change) if change is not None else None,
                    'longName': item.get('name') or item.get('full_name') or symbol,
                    'quoteProvider': 'HG Brasil',
                    'quoteLastUpdated': updated,
                    'quoteTimestampUnavailable': not bool(updated),
                    'quoteFetchedAt': response.headers.get('X-LonelyWallet-Fetched-At') or datetime.now(TZ).isoformat(timespec='seconds'),
                    'quoteIsStale': not bool(updated) or response.headers.get('X-LonelyWallet-Cache') == 'stale',
                    'currency': item.get('currency') or 'BRL',
                }
                _store_market_quote_candidate(symbol, 'hgbrasil', candidate)
            else:
                app.logger.warning(
                    'HG Brasil respondeu sem cotação utilizável para %s (HTTP %s; results=%s).',
                    symbol, getattr(response, 'status_code', '?'), len(results)
                )
        except (requests.RequestException, ValueError, TypeError, AttributeError) as exc:
            app.logger.warning('Falha na consulta HG Brasil para %s: %s', symbol, safe_error_text(exc, 180))

    elif provider == 'yahoo':
        yahoo_candidates = []
        yahoo_symbols = [symbol] if '.' in symbol else [symbol + '.SA', symbol]
        for yahoo_symbol in yahoo_symbols:
            try:
                response = _provider_get(
                    'yahoo',
                    f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(yahoo_symbol, safe="")}',
                    params={'range': '5d', 'interval': '1m' if _b3_market_session_open() else '1d'},
                    headers=headers, timeout=10, cache_ttl=0, stale_ttl=7 * 86400
                )
                response.raise_for_status()
                result = next(iter(response.json().get('chart', {}).get('result') or []), None)
                if not result:
                    continue
                meta = result.get('meta') or {}
                returned_symbol = str(meta.get('symbol') or yahoo_symbol).upper()
                if returned_symbol != yahoo_symbol.upper():
                    continue
                price = _first_positive_price(meta.get('regularMarketPrice'))
                previous = _first_positive_price(meta.get('chartPreviousClose'), meta.get('previousClose'))
                quote_time = meta.get('regularMarketTime')
                candle_date = None
                stale_close = False
                candles = ((result.get('indicators') or {}).get('quote') or [{}])[0]
                closes = candles.get('close') or []
                timestamps = result.get('timestamp') or []
                last_index = next((
                    idx for idx in range(len(closes) - 1, -1, -1)
                    if _first_positive_price(closes[idx]) > 0
                ), None)
                if price <= 0 and last_index is not None:
                    price = _first_positive_price(closes[last_index])
                    quote_time = timestamps[last_index] if last_index < len(timestamps) else quote_time
                    candle_date = _quote_candle_date(quote_time)
                    stale_close = True
                elif quote_time is None and last_index is not None:
                    quote_time = timestamps[last_index] if last_index < len(timestamps) else None
                    candle_date = _quote_candle_date(quote_time)
                    stale_close = True
                updated_at = candle_date or _quote_timestamp(quote_time)
                candidate = {
                    'regularMarketPrice': price,
                    'regularMarketChangePercent': ((price / previous) - 1) * 100 if price > 0 and previous > 0 else None,
                    'longName': meta.get('longName') or meta.get('shortName') or symbol,
                    'quoteProvider': 'Yahoo Finance · último fechamento' if stale_close else 'Yahoo Finance',
                    'quoteIsStale': stale_close or response.headers.get('X-LonelyWallet-Cache') == 'stale' or not bool(updated_at),
                    'quoteLastUpdated': updated_at,
                    'quoteTimestampUnavailable': not bool(updated_at),
                    'quoteFetchedAt': response.headers.get('X-LonelyWallet-Fetched-At') or datetime.now(TZ).isoformat(timespec='seconds'),
                    'currency': meta.get('currency') or 'BRL',
                }
                if price > 0:
                    yahoo_candidates.append(candidate)
            except (requests.RequestException, ValueError, TypeError, AttributeError):
                continue
        if yahoo_candidates:
            dated_yahoo = [item for item in yahoo_candidates if _quote_timestamp_epoch(item) is not None]
            best_yahoo = max(dated_yahoo, key=_quote_timestamp_epoch) if dated_yahoo else yahoo_candidates[-1]
            _store_market_quote_candidate(symbol, 'yahoo', best_yahoo)

    # No other API is contacted here. The caller compares persisted source
    # snapshots only after the selected provider's turn has finished.
    return _load_market_quote_candidate(symbol, provider) if provider in ('hgbrasil', 'yahoo') else {}



def _load_sgs_cache_from_disk():
    """Load validated SGS series from wallet SQLite, with legacy JSON migration."""
    global SGS_CACHE_LOADED
    with SGS_CACHE_LOCK:
        if SGS_CACHE_LOADED:
            return
        SGS_CACHE_LOADED = True
        cached_snapshot = _wallet_snapshot_get('macro:sgs')
        raw = cached_snapshot.get('payload') if cached_snapshot else None
        if not isinstance(raw, dict):
            try:
                if os.path.isfile(SGS_CACHE_PATH) and os.path.getsize(SGS_CACHE_PATH) <= 12 * 1024 * 1024:
                    with open(SGS_CACHE_PATH, 'r', encoding='utf-8') as handle:
                        raw = json.load(handle)
                    if isinstance(raw, dict):
                        _wallet_snapshot_store('macro:sgs', raw, source='Migração do cache SGS JSON')
            except (OSError, ValueError, TypeError) as exc:
                app.logger.warning('Não foi possível carregar o cache legado SGS: %s', type(exc).__name__)
                raw = None
        try:
            entries = raw.get('series', {}) if isinstance(raw, dict) else {}
            if not isinstance(entries, dict):
                return
            for cache_key, record in entries.items():
                try:
                    parts = str(cache_key).split('|')
                    if len(parts) != 3 or not isinstance(record, dict):
                        continue
                    key = (int(parts[0]), date.fromisoformat(parts[1]).isoformat(), date.fromisoformat(parts[2]).isoformat())
                    cached_at = float(record.get('cached_at') or 0)
                    raw_points = record.get('points') or []
                    points = []
                    if cached_at <= 0 or not isinstance(raw_points, list):
                        continue
                    for point in raw_points:
                        if not isinstance(point, (list, tuple)) or len(point) != 2:
                            continue
                        point_date = date.fromisoformat(str(point[0])[:10])
                        point_value = float(point[1])
                        if math.isfinite(point_value):
                            points.append((point_date, point_value))
                    if points:
                        points.sort(key=lambda item: item[0])
                        SGS_CACHE[key] = (cached_at, points)
                except (TypeError, ValueError, OverflowError):
                    continue
        except (OSError, ValueError, TypeError) as exc:
            app.logger.warning('Não foi possível carregar o cache persistente SGS: %s', type(exc).__name__)


def _persist_sgs_cache():
    """Persist the bounded in-memory SGS cache using an atomic, private file."""
    with SGS_CACHE_LOCK:
        entries = {}
        now = time.time()
        for key, record in list(SGS_CACHE.items())[-120:]:
            try:
                cached_at, points = record
                if now - float(cached_at) > 8 * 86400:
                    continue
                serialized_points = [[point_day.isoformat(), float(value)]
                                     for point_day, value in points if math.isfinite(float(value))]
                if not serialized_points:
                    continue
                entries[f'{int(key[0])}|{key[1]}|{key[2]}'] = {
                    'cached_at': float(cached_at), 'points': serialized_points
                }
            except (TypeError, ValueError, IndexError):
                continue
        snapshot_payload = {'version': 1, 'series': entries}
        snapshot_store = globals().get('_wallet_snapshot_store')
        if callable(snapshot_store):
            snapshot_store('macro:sgs', snapshot_payload, source='Banco Central do Brasil · SGS')
        payload = json.dumps(snapshot_payload, ensure_ascii=False, separators=(',', ':'))
        directory = os.path.dirname(SGS_CACHE_PATH) or '.'
        os.makedirs(directory, exist_ok=True)
        tmp_path = SGS_CACHE_PATH + f'.tmp-{os.getpid()}-{threading.get_ident()}'
        try:
            with open(tmp_path, 'w', encoding='utf-8') as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, SGS_CACHE_PATH)
        except OSError as exc:
            app.logger.warning('Não foi possível persistir o cache SGS: %s', type(exc).__name__)
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass


def _sgs_series(series_id, start_date, end_date):
    """Busca séries oficiais SGS com retry e fallback de cache recente."""
    start = date.fromisoformat(str(start_date)[:10])
    end = date.fromisoformat(str(end_date)[:10])
    if end < start:
        return []
    key = (int(series_id), start.isoformat(), end.isoformat())
    _load_sgs_cache_from_disk()
    cached = SGS_CACHE.get(key)
    cached_age = (time.time() - cached[0]) if cached else None
    if cached and cached_age < SGS_CACHE_TTL:
        return cached[1]

    stale_points = cached[1] if cached and cached_age is not None and cached_age <= 7 * 86400 else None
    points = []
    cursor = start
    while cursor <= end:
        chunk_end = min(end, cursor + timedelta(days=8 * 365))
        params = {
            'formato': 'json',
            'dataInicial': cursor.strftime('%d/%m/%Y'),
            'dataFinal': chunk_end.strftime('%d/%m/%Y')
        }
        url = f'https://api.bcb.gov.br/dados/serie/bcdata.sgs.{int(series_id)}/dados'
        payload = None
        last_error = None
        try:
            payload, response = _provider_json_get(
                'bcb', url, params=params, headers={'Accept': 'application/json'},
                timeout=18, cache_ttl=SGS_CACHE_TTL, stale_ttl=7 * 86400,
                expected_type=list, invalid_retries=2
            )
            if response.headers.get('X-LonelyWallet-Cache') == 'stale':
                app.logger.warning('BCB SGS série %s utilizando resposta HTTP antiga em cache.', int(series_id))
        except (requests.RequestException, ValueError, TypeError) as exc:
            last_error = exc
            if stale_points is not None:
                app.logger.warning(
                    'BCB SGS indisponível para série %s; utilizando cache local recente (%s)',
                    int(series_id), type(last_error).__name__
                )
                return stale_points
            reason = 'resposta vazia ou não JSON' if isinstance(last_error, ValueError) else type(last_error).__name__
            raise ValueError(f'BCB SGS indisponível para série {int(series_id)}: {reason}') from last_error

        for row in payload:
            try:
                d = datetime.strptime(row['data'], '%d/%m/%Y').date()
                value = float(str(row['valor']).replace(',', '.'))
                if math.isfinite(value):
                    points.append((d, value))
            except (KeyError, TypeError, ValueError):
                continue
        cursor = chunk_end + timedelta(days=1)
    points.sort(key=lambda item: item[0])
    # Uma resposta servida como stale pelo cache HTTP não pode ganhar um novo
    # prazo de validade no cache SGS local. Isso fazia dados antigos parecerem
    # recém-atualizados por mais 12 horas.
    provider_stale = bool(response and response.headers.get('X-LonelyWallet-Cache') == 'stale')
    if provider_stale:
        if stale_points and (not points or stale_points[-1][0] >= points[-1][0]):
            return stale_points
        return points
    with SGS_CACHE_LOCK:
        SGS_CACHE[key] = (time.time(), points)
    _persist_sgs_cache()
    return points


def _fixed_income_expected_business_sessions(start_date, end_date):
    """Pregões B3 no intervalo [início, fim), respeitando fins de semana e feriados."""
    start = date.fromisoformat(str(start_date)[:10])
    end = date.fromisoformat(str(end_date)[:10])
    sessions = []
    current = start
    holidays_by_year = {}
    while current < end:
        if current.year not in holidays_by_year:
            holidays_by_year[current.year] = set(b3_holidays(current.year))
        if current.weekday() < 5 and current not in holidays_by_year[current.year]:
            sessions.append(current)
        current += timedelta(days=1)
    return sessions


def _fixed_income_daily_series_current(points, end_date, today=None, max_stale_sessions=1):
    """Valida a última observação de uma série diária no intervalo [início, fim)."""
    try:
        cutoff = date.fromisoformat(str(end_date)[:10])
        current_day = today or datetime.now(TZ).date()
        if not points:
            return False
        latest = max(point[0] for point in points)
        expected = _fixed_income_expected_business_sessions(cutoff - timedelta(days=20), cutoff)
        if not expected:
            return True
        expected_day = expected[-1]
    except (TypeError, ValueError, IndexError, AttributeError):
        return False
    minimum_acceptable = expected_day
    sessions = _fixed_income_expected_business_sessions(cutoff - timedelta(days=20), cutoff)
    for _ in range(max(0, int(max_stale_sessions))):
        try:
            minimum_acceptable = sessions[sessions.index(minimum_acceptable) - 1]
        except (ValueError, IndexError):
            break
    # Para uma data histórica, a série também precisa terminar no último pregão
    # anterior ao fim exclusivo, nunca no próprio dia de encerramento.
    return latest >= minimum_acceptable and latest <= expected_day


def _fixed_income_b3_daily_index_factor(annual_rate_percent):
    """Fator diário de CDI/Selic conforme a precisão publicada pela B3.

    A taxa DI é informada em % a.a. com duas casas. A base 1 + taxa/100 é
    truncada a seis casas, 1/252 a nove casas e o fator diário é arredondado
    a oito casas decimais.
    """
    with localcontext() as ctx:
        ctx.prec = 40
        rate = Decimal(str(annual_rate_percent)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        base = (Decimal('1') + rate / Decimal('100')).quantize(Decimal('0.000001'), rounding=ROUND_DOWN)
        exponent = (Decimal('1') / Decimal('252')).quantize(Decimal('0.000000001'), rounding=ROUND_DOWN)
        if base <= 0:
            raise ValueError('Taxa anual inválida')
        return ((base ** exponent) - Decimal('1')).quantize(Decimal('0.00000001'), rounding=ROUND_HALF_UP)


def _fixed_income_b3_accumulate_rate_points(points, index_percent=100, spread_percent=0, spread_periodicity='annual'):
    """Acumula fator diário B3, com truncamento de 16 casas a cada pregão."""
    with localcontext() as ctx:
        ctx.prec = 40
        pct = Decimal(str(index_percent)).quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP) / Decimal('100')
        spread = Decimal(str(spread_percent or 0))
        spread_daily = _fixed_income_periodic_daily_factor(spread, spread_periodicity) if spread else Decimal('0')
        accumulated = Decimal('1')
        for point in points or []:
            if len(point) >= 3 and str(point[2]).lower() == 'daily':
                daily_index = (Decimal(str(point[1])) / Decimal('100')).quantize(Decimal('0.00000001'), rounding=ROUND_HALF_UP)
            else:
                daily_index = _fixed_income_b3_daily_index_factor(point[1])
            daily_multiplier = Decimal('1') + daily_index * pct
            if spread:
                daily_multiplier *= (Decimal('1') + spread_daily)
            accumulated = (accumulated * daily_multiplier).quantize(
                Decimal('0.0000000000000001'), rounding=ROUND_DOWN
            )
        return float(accumulated.quantize(Decimal('0.00000001'), rounding=ROUND_HALF_UP))


def _fixed_income_rate_terms(indexer, form, rate_text):
    """Interpreta percentuais indexados e estruturas híbridas."""
    raw = str(rate_text or '').strip()
    normalized = unicodedata.normalize('NFKD', raw).encode('ascii', 'ignore').decode('ascii').upper()
    form_normalized = unicodedata.normalize('NFKD', str(form or '')).encode('ascii', 'ignore').decode('ascii').lower()
    parts = re.split(r'\s*\+\s*', normalized, maxsplit=1)
    if len(parts) == 2:
        left, right = parts
        left_number = _rate_number(left)
        right_number = _rate_number(right)
        index_token = str(indexer or '').upper().replace('-', '').replace(' ', '')
        tokens = tuple(token for token in (index_token, 'CDI', 'DI', 'SELIC', 'IPCA', 'IPCA15', 'IGPM', 'IGPDI', 'INPC', 'TR', 'INCC', 'IPCFIPE', 'POUPANCA', 'DOLAR', 'USD', 'EURO', 'EUR') if token)
        left_compact = left.replace('-', '').replace(' ', '')
        right_compact = right.replace('-', '').replace(' ', '')
        left_has_index = any(token in left_compact for token in tokens)
        right_has_index = any(token in right_compact for token in tokens)
        if right_has_index and not left_has_index:
            return 100.0, left_number, True
        return (left_number if left_number > 0 else 100.0), right_number, True
    rate = _rate_number(normalized)
    explicit_index_percentage = bool(re.search(
        r'(CDI|\bDI\b|SELIC|IPCA|IGP\s*-?\s*M|IGP\s*-?\s*DI|INPC|\bTR\b|INCC|IPC\s*-?\s*FIPE|POUPANCA|DOLAR|\bUSD\b|EURO|\bEUR\b)',
        normalized
    ))
    if form_normalized in ('hibrido', 'hibrida') and not explicit_index_percentage:
        return 100.0, rate, True
    return rate, 0.0, False


def _fixed_income_rate_periodicity(rate_text, default='annual'):
    """Identifica a unidade contratual da taxa: diária, mensal, semestral ou anual."""
    normalized = unicodedata.normalize('NFKD', str(rate_text or '')).encode('ascii', 'ignore').decode('ascii').upper()
    if re.search(r'(?:\bA\.?D\.?\b|AO\s+DIA|DIARIA)', normalized):
        return 'daily'
    if re.search(r'(?:\bA\.?M\.?\b|AO\s+MES|MENSAL)', normalized):
        return 'monthly'
    if re.search(r'(?:\bA\.?S\.?\b|AO\s+SEMESTRE|SEMESTRAL|SEMESTERLY)', normalized):
        return 'semiannual'
    if re.search(r'(?:\bA\.?A\.?\b|AO\s+ANO|ANUAL|YEARLY)', normalized):
        return 'annual'
    return default if default in ('annual', 'monthly', 'semiannual', 'daily') else 'annual'


def _fixed_income_periodic_daily_factor(rate_percent, periodicity='annual'):
    """Converte taxa contratual em fator por pregão sem confundir a periodicidade."""
    if periodicity == 'annual':
        return _fixed_income_b3_daily_index_factor(rate_percent)
    with localcontext() as ctx:
        ctx.prec = 40
        rate = Decimal(str(rate_percent)).quantize(Decimal('0.00000001'), rounding=ROUND_HALF_UP)
        if periodicity in ('monthly', 'semiannual'):
            base = (Decimal('1') + rate / Decimal('100')).quantize(Decimal('0.00000001'), rounding=ROUND_DOWN)
            period_sessions = 21 if periodicity == 'monthly' else 126
            exponent = (Decimal('1') / Decimal(str(period_sessions))).quantize(Decimal('0.000000001'), rounding=ROUND_DOWN)
            if base <= 0:
                raise ValueError('Taxa periódica inválida')
            return ((base ** exponent) - Decimal('1')).quantize(Decimal('0.00000001'), rounding=ROUND_HALF_UP)
        if periodicity == 'daily':
            return (rate / Decimal('100')).quantize(Decimal('0.00000001'), rounding=ROUND_HALF_UP)
    raise ValueError('Periodicidade contratual inválida')


def _fixed_income_monthly_spread_factor(spread_percent, business_days, periodicity='annual'):
    """Acumula spread com periodicidade informada sobre os pregões do período."""
    try:
        days = max(0, int(business_days))
        if days == 0 or float(spread_percent or 0) == 0:
            return 1.0
        daily = _fixed_income_periodic_daily_factor(spread_percent, periodicity)
        acc = Decimal('1')
        with localcontext() as ctx:
            ctx.prec = 40
            for _ in range(days):
                acc = (acc * (Decimal('1') + daily)).quantize(
                    Decimal('0.0000000000000001'), rounding=ROUND_DOWN
                )
            return float(acc.quantize(Decimal('0.00000001'), rounding=ROUND_HALF_UP))
    except (TypeError, ValueError, ArithmeticError):
        return None


def _fixed_income_add_months(value, months):
    month_index = value.year * 12 + value.month - 1 + int(months)
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    return date(year, month, min(value.day, calendar.monthrange(year, month)[1]))


def _fixed_income_savings_factor(start_date, end_date, index_percent=100.0):
    """Usa o rendimento mensal por data de início do período (BCB SGS 195)."""
    start = date.fromisoformat(str(start_date)[:10])
    end = date.fromisoformat(str(end_date)[:10])
    if start.day >= 29:
        anchor = date(start.year + (start.month == 12), 1 if start.month == 12 else start.month + 1, 1)
    else:
        anchor = start
    if end <= anchor:
        return 1.0, None
    points = _sgs_series(195, anchor, end)
    by_date = {day: float(value) for day, value in points if math.isfinite(float(value))}
    factor = Decimal('1')
    current = anchor
    applied = 0
    pct = Decimal(str(index_percent)) / Decimal('100')
    while True:
        next_anniversary = _fixed_income_add_months(current, 1)
        if next_anniversary > end:
            break
        rate = by_date.get(current)
        if rate is None:
            return None, f'Histórico da poupança incompleto na data {current:%d/%m/%Y}'
        with localcontext() as ctx:
            ctx.prec = 40
            daily_period_factor = Decimal('1') + (Decimal(str(rate)) / Decimal('100')) * pct
            factor = (factor * daily_period_factor).quantize(Decimal('0.0000000000000001'), rounding=ROUND_DOWN)
        current = next_anniversary
        applied += 1
    return float(factor.quantize(Decimal('0.00000001'), rounding=ROUND_HALF_UP)), None


def _fixed_income_currency_factor(series_id, start_date, end_date, index_percent=100.0, spread_percent=0.0, spread_periodicity='annual'):
    """Acumula variação cambial oficial BCB e eventual spread contratual."""
    start = date.fromisoformat(str(start_date)[:10])
    end = date.fromisoformat(str(end_date)[:10])
    if end <= start:
        return 1.0, None
    query_start = start - timedelta(days=10)
    last_included = end - timedelta(days=1)
    points = _sgs_series(series_id, query_start, last_included)
    by_date = {day: float(value) for day, value in points if float(value) > 0 and math.isfinite(float(value))}
    reference_dates = [day for day in by_date if day <= start]
    if not reference_dates:
        return None, 'Cotação cambial anterior à aplicação não disponível'
    previous = max(reference_dates)
    previous_value = by_date[previous]
    sessions = _fixed_income_expected_business_sessions(start, end)
    if not sessions:
        return 1.0, None
    factor = Decimal('1')
    index_pct = Decimal(str(index_percent)) / Decimal('100')
    spread_daily = _fixed_income_periodic_daily_factor(spread_percent, spread_periodicity) if spread_percent else Decimal('0')
    with localcontext() as ctx:
        ctx.prec = 40
        for day in sessions:
            current_value = by_date.get(day)
            if current_value is None:
                return None, f'Cotação cambial indisponível em {day:%d/%m/%Y}'
            daily_change = Decimal(str(current_value)) / Decimal(str(previous_value)) - Decimal('1')
            multiplier = Decimal('1') + daily_change * index_pct
            if spread_percent:
                multiplier *= Decimal('1') + spread_daily
            factor = (factor * multiplier).quantize(Decimal('0.0000000000000001'), rounding=ROUND_DOWN)
            previous_value = current_value
    return float(factor.quantize(Decimal('0.00000001'), rounding=ROUND_HALF_UP)), None


def _fixed_income_sidra_monthly_series(indexer, start_date, end_date):
    """Fallback gratuito do IBGE SIDRA para IPCA e INPC mensais."""
    start = date.fromisoformat(str(start_date)[:10])
    end = date.fromisoformat(str(end_date)[:10])
    if end < start:
        return []
    sidra = {'IPCA': (1737, 63), 'IPCA-15': (7062, 355), 'INPC': (1736, 44)}
    table, variable = sidra.get(indexer, (None, None))
    if not table:
        raise ValueError(f'IBGE SIDRA não possui fallback configurado para {indexer}')
    period = f'{start:%Y%m}-{end:%Y%m}'
    url = f'https://apisidra.ibge.gov.br/values/t/{table}/n1/1/v/{variable}/p/{period}'
    payload, response = _provider_json_get(
        'ibge', url, headers={'Accept': 'application/json'}, timeout=18,
        cache_ttl=12 * 3600, stale_ttl=7 * 86400, expected_type=list, invalid_retries=1
    )
    results = []
    rows = payload or []
    # A resposta do SIDRA pode trazer uma primeira linha de cabeçalho, mas
    # também há formatos e caches que entregam diretamente as observações.
    if rows and isinstance(rows[0], dict):
        first_code = str(rows[0].get('D3C') or rows[0].get('Mês (Código)') or '').strip()
        if not re.fullmatch(r'\d{6}', first_code):
            rows = rows[1:]
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get('D3C') or row.get('Mês (Código)') or '').strip()
        value = str(row.get('V') or row.get('Valor') or '').strip()
        if not re.fullmatch(r'\d{6}', code) or value in ('', '-', '...', '..'):
            continue
        try:
            point_date = date(int(code[:4]), int(code[4:]), 1)
            point_value = float(value.replace(',', '.'))
            if start <= point_date <= end and math.isfinite(point_value):
                results.append((point_date, point_value))
        except (TypeError, ValueError, OverflowError):
            continue
    results.sort(key=lambda item: item[0])
    if not results:
        raise ValueError(f'IBGE SIDRA não retornou competências de {indexer} válidas')
    return results


def _fixed_income_cdi_mirror_annual_points(start_date, end_date):
    """Fallback gratuito e espelhado da série SGS 4389 (CDI anualizado).

    O espelho publica os mesmos registros do BCB/SGS; não é tratado como fonte
    primária e não substitui observações diárias da série SGS 12.
    """
    start = date.fromisoformat(str(start_date)[:10])
    end = date.fromisoformat(str(end_date)[:10])
    url = 'https://observatoriodetaxas.tec.br/data/4389_history.json'
    payload, response = _provider_json_get(
        'bcb_cdi_mirror', url, headers={'Accept': 'application/json'}, timeout=18,
        cache_ttl=6 * 3600, stale_ttl=24 * 3600, expected_type=list, invalid_retries=1
    )
    results = []
    for row in payload or []:
        if not isinstance(row, dict):
            continue
        try:
            point_date = datetime.strptime(str(row.get('data') or '').strip(), '%d/%m/%Y').date()
            value = float(str(row.get('valor') or '').replace(',', '.'))
        except (TypeError, ValueError):
            continue
        if start <= point_date < end and math.isfinite(value):
            results.append((point_date, value))
    results.sort(key=lambda item: item[0])
    if not results:
        raise ValueError('O espelho público da série SGS 4389 não contém observações no intervalo')
    return results, response


def _fixed_income_get_annual_index_points(annual_series_id, daily_series_id, start_date, end_date):
    """Prioriza o CDI/SELIC diário e usa a série anualizada oficial só nas lacunas.

    As séries são públicas do SGS/BCB. O intervalo é [início, fim), conforme a
    convenção de acumulação do DI da B3. Cada pregão precisa ter uma observação
    diária ou anualizada; não se interpola nem se inventa taxa ausente.
    """
    start = date.fromisoformat(str(start_date)[:10])
    end = date.fromisoformat(str(end_date)[:10])
    last_included = end - timedelta(days=1)
    if last_included < start:
        return [], None
    expected = _fixed_income_expected_business_sessions(start, end)
    if not expected:
        return [], None

    daily = {}
    annual = {}
    daily_error = None
    annual_error = None
    if daily_series_id:
        try:
            daily = {
                day: float(value)
                for day, value in _sgs_series(daily_series_id, start, last_included)
                if math.isfinite(float(value))
            }
        except (requests.RequestException, ValueError, TypeError) as exc:
            daily_error = exc
            app.logger.warning('BCB SGS diário %s indisponível: %s', daily_series_id, type(exc).__name__)

    missing_daily = [day for day in expected if day not in daily]
    if missing_daily:
        try:
            annual = {
                day: float(value)
                for day, value in _sgs_series(annual_series_id, start, last_included)
                if math.isfinite(float(value))
            }
        except (requests.RequestException, ValueError, TypeError) as exc:
            annual_error = exc
            app.logger.warning('BCB SGS anualizado %s indisponível para completar lacunas: %s', annual_series_id, type(exc).__name__)
        # O espelho é usado apenas para a série CDI anualizada (4389), somente
        # nas datas que faltarem no SGS oficial. A verificação de atualidade
        # abaixo continua obrigatória e rejeita um espelho atrasado.
        if annual_series_id == 4389:
            missing_annual = [day for day in expected if day not in annual]
            if missing_annual or annual_error:
                try:
                    mirror_points, _mirror_response = _fixed_income_cdi_mirror_annual_points(start, end)
                    for day, value in mirror_points:
                        if day not in annual:
                            annual[day] = value
                except (requests.RequestException, ValueError, TypeError) as exc:
                    app.logger.warning('Espelho público do CDI indisponível para completar lacunas: %s', type(exc).__name__)

    points = []
    unresolved = []
    for day in expected:
        # SGS 12/11 publica a taxa diária observada. Ela tem prioridade sobre
        # a conversão da taxa anualizada SGS 4389/1178.
        if day in daily:
            points.append((day, daily[day], 'daily'))
        elif day in annual:
            points.append((day, annual[day], 'annual'))
        else:
            unresolved.append(day)

    publication_warning = None
    if unresolved:
        # O BCB/SGS pode publicar o CDI/Selic do último pregão somente depois
        # da abertura do dia seguinte. Aceitamos exclusivamente um pregão
        # ausente no fim da série e calculamos até a última taxa efetivamente
        # publicada. Lacunas intermediárias ou atraso maior continuam bloqueados.
        is_trailing_gap = bool(points) and len(unresolved) == 1 and expected[-1] == unresolved[0]
        if not is_trailing_gap:
            first = unresolved[0].strftime('%d/%m/%Y')
            details = ' (fontes diária e anualizada indisponíveis)' if daily_error and annual_error else ''
            return points, f'Histórico do indexador incompleto: falta a observação de {first}{details}'
        latest = max((point[0] for point in points), default=None)
        latest_label = latest.strftime('%d/%m/%Y') if latest else 'indisponível'
        missing_label = unresolved[0].strftime('%d/%m/%Y')
        publication_warning = (
            f'Último pregão do indexador ainda não publicado ({missing_label}); '
            f'cálculo atualizado até a última observação oficial ({latest_label}).'
        )

    if not _fixed_income_daily_series_current([(day, value) for day, value, _kind in points], end, max_stale_sessions=1):
        latest = max((point[0] for point in points), default=None)
        latest_label = latest.strftime('%d/%m/%Y') if latest else 'indisponível'
        return points, f'Histórico do indexador desatualizado (último dado: {latest_label})'
    return points, publication_warning

def _fixed_income_monthly_index_points(indexer, start_date, end_date):
    """Consulta índices mensais do BCB, com fallback IBGE para IPCA/IPCA-15/INPC."""
    series_ids = {'IPCA': 433, 'IPCA-15': 7478, 'IGP-M': 189, 'IGP-DI': 190, 'INPC': 188, 'IPC-FIPE': 193, 'INCC': 192, 'TR': 7811}
    series_id = series_ids.get(indexer)
    if not series_id:
        raise ValueError(f'Indexador mensal {indexer} não possui série pública configurada')
    start = date.fromisoformat(str(start_date)[:10])
    end = date.fromisoformat(str(end_date)[:10])
    expected = []
    current = date(start.year, start.month, 1)
    last = date(end.year, end.month, 1)
    while current <= last:
        expected.append(current)
        current = date(current.year + (current.month == 12), 1 if current.month == 12 else current.month + 1, 1)
    try:
        points = _sgs_series(series_id, start, end)
        by_month = {day.replace(day=1): float(value) for day, value in points}
        if any(month not in by_month for month in expected):
            raise ValueError('Série SGS mensal incompleta')
        return [(month, by_month[month]) for month in expected]
    except (requests.RequestException, ValueError, TypeError) as exc:
        if indexer not in ('IPCA', 'IPCA-15', 'INPC'):
            raise
        app.logger.warning('BCB SGS %s indisponível/incompleto; utilizando IBGE SIDRA como fallback: %s', series_id, type(exc).__name__)
        sidra = _fixed_income_sidra_monthly_series(indexer, start_date, end_date)
        by_month = {day.replace(day=1): float(value) for day, value in sidra}
        if any(month not in by_month for month in expected):
            raise ValueError('BCB SGS e IBGE SIDRA não cobrem todas as competências de IPCA necessárias')
        return [(month, by_month[month]) for month in expected]


def _fixed_income_merge_cdi_series(daily_points, annual_points, start_date, end_date):
    """Combina CDI diário e anualizado, priorizando o diário em cada pregão."""
    start = date.fromisoformat(str(start_date)[:10])
    end = date.fromisoformat(str(end_date)[:10])
    merged = {}
    for point_date, value in (annual_points or []):
        if start <= point_date < end and math.isfinite(float(value)):
            merged[point_date] = (float(value), 'annual')
    for point_date, value in (daily_points or []):
        if start <= point_date < end and math.isfinite(float(value)):
            merged[point_date] = (float(value), 'daily')
    return [(day, value, kind) for day, (value, kind) in sorted(merged.items())]

def _fixed_income_currency_number(value):
    """Converte valores monetários digitados no padrão brasileiro ou internacional."""
    if value is None or value == '':
        return 0.0
    raw = str(value).strip().replace('R$', '').replace(' ', '')
    if ',' in raw:
        raw = raw.replace('.', '').replace(',', '.')
    try:
        amount = float(raw)
    except (TypeError, ValueError):
        raise ValueError('Desconto adicional inválido')
    if not math.isfinite(amount) or amount < 0:
        raise ValueError('Desconto adicional inválido')
    return amount


def _rate_number(value):
    """Extrai a primeira taxa numérica de campos como '120% do CDI' ou '6,5% a.a.'."""
    raw = str(value or '').strip().replace(',', '.')
    match = re.search(r'(-?\d+(?:\.\d+)?)', raw)
    return float(match.group(1)) if match else 0.0


def _fixed_income_factor(details, start_date, end_date):
    """Fator bruto de acumulação por indexador, sem impostos ou descontos de resgate."""
    details = details if isinstance(details, dict) else {}
    raw_indexer = str(details.get('indexador') or '').strip().upper()
    indexer_aliases = {
        'DI': 'CDI', 'DI OVER': 'CDI', 'CDI OVER': 'CDI',
        'SELIC OVER': 'SELIC', 'TAXA REFERENCIAL': 'TR',
        'IGPM': 'IGP-M', 'IGP M': 'IGP-M', 'IGP DI': 'IGP-DI',
        'IPC FIPE': 'IPC-FIPE', 'IPCA 15': 'IPCA-15', 'PRÉ-FIXADO': 'PREFIXADO',
        'PRE-FIXADO': 'PREFIXADO', 'POUPANÇA': 'POUPANCA', 'USD': 'DOLAR',
        'DÓLAR': 'DOLAR', 'US DOLLAR': 'DOLAR', 'DOLAR COMERCIAL': 'DOLAR', 'EURO COMERCIAL': 'EURO', 'EUR': 'EURO', 'IPCA 15': 'IPCA-15', 'IPC FIPE': 'IPC-FIPE', 'IGP M': 'IGP-M', 'IGP DI': 'IGP-DI', 'PRE-FIXADO': 'PREFIXADO'
    }
    indexer = indexer_aliases.get(raw_indexer, raw_indexer)
    form = str(details.get('forma') or '').strip()
    rate_text = str(details.get('taxa') or '').strip()
    index_percent, spread_percent, hybrid = _fixed_income_rate_terms(indexer, form, rate_text)
    spread_periodicity = _fixed_income_rate_periodicity(rate_text, 'annual')
    if not indexer or not rate_text or (index_percent <= 0 and spread_percent <= 0):
        return None, 'Indexador ou taxa não informado'
    try:
        start = date.fromisoformat(str(start_date)[:10])
        end = date.fromisoformat(str(end_date)[:10])
    except (TypeError, ValueError):
        return None, 'Data da aplicação inválida'
    if end <= start:
        return 1.0, None

    calculation_warning = None
    try:
        factor = 1.0
        if indexer in ('CDI', 'SELIC'):
            annual_series, daily_series = (4389, 12) if indexer == 'CDI' else (1178, 11)
            points, error = _fixed_income_get_annual_index_points(annual_series, daily_series, start, end)
            if error:
                if str(error).startswith('Último pregão do indexador ainda não publicado'):
                    calculation_warning = error
                else:
                    return None, error
            if not points:
                return None, f'Histórico do {indexer} indisponível'
            factor = _fixed_income_b3_accumulate_rate_points(points, index_percent or 100.0, spread_percent, spread_periodicity)
        elif indexer in ('IPCA', 'IPCA-15', 'IGP-M', 'IGP-DI', 'INPC', 'IPC-FIPE', 'INCC', 'TR'):
            # Índices mensais entram somente após a competência completa posterior
            # ao mês da aplicação. Isso evita creditar inflação de mês parcial.
            first_month = date(start.year + (start.month == 12), 1 if start.month == 12 else start.month + 1, 1)
            last_complete_month = date(end.year, end.month, 1) - timedelta(days=1)
            if first_month <= last_complete_month:
                monthly_points = _fixed_income_monthly_index_points(indexer, first_month, last_complete_month)
                holidays_by_year = {}
                for point_date, monthly_pct in monthly_points:
                    if point_date < first_month or point_date > last_complete_month:
                        continue
                    current = point_date
                    month_end = date(point_date.year + (point_date.month == 12), 1 if point_date.month == 12 else point_date.month + 1, 1)
                    business_days = 0
                    while current < month_end:
                        holidays = holidays_by_year.setdefault(current.year, set(b3_holidays(current.year)))
                        if current.weekday() < 5 and current not in holidays:
                            business_days += 1
                        current += timedelta(days=1)
                    monthly_index_factor = 1 + (max(-99.0, float(monthly_pct)) / 100.0) * (index_percent / 100.0)
                    spread_factor = _fixed_income_monthly_spread_factor(spread_percent, business_days, spread_periodicity) if spread_percent else 1.0
                    if spread_factor is None or monthly_index_factor <= 0:
                        return None, 'Taxa híbrida inválida para o período'
                    factor *= monthly_index_factor * spread_factor
        elif indexer == 'PREFIXADO':
            # Taxas prefixadas: anual (base 252), mensal (base 21) ou diária,
            # respeitando a unidade escrita no cadastro do título.
            business_days = len(_fixed_income_expected_business_sessions(start, end))
            factor = _fixed_income_monthly_spread_factor(index_percent, business_days, spread_periodicity)
            if factor is None:
                return None, 'Taxa prefixada inválida para o período'
        elif indexer == 'POUPANCA':
            factor, error = _fixed_income_savings_factor(start, end, index_percent or 100.0)
            if error:
                return None, error
        elif indexer in ('DOLAR', 'EURO'):
            series_id = 1 if indexer == 'DOLAR' else 21619
            factor, error = _fixed_income_currency_factor(series_id, start, end, index_percent or 100.0, spread_percent, spread_periodicity)
            if error:
                return None, error
        else:
            return None, f'Indexador {indexer} ainda não suportado; escolha CDI, Selic, IPCA, IPCA-15, IGP-M, IGP-DI, INPC, IPC-Fipe, INCC, TR, Prefixado, Poupança, Dólar ou Euro.'
    except Exception as exc:
        app.logger.warning('Falha ao calcular renda fixa (%s): %s', indexer, exc)
        return None, 'Não foi possível consultar ou calcular o histórico do indexador'
    if not math.isfinite(float(factor)) or factor <= 0:
        return None, 'O fator de atualização calculado é inválido'
    return max(0.01, float(factor)), calculation_warning

def _fixed_income_return_percentages(invested, gross_balance, net_balance):
    """Separa a variação bruta da rentabilidade líquida de renda fixa."""
    try:
        principal = float(invested or 0)
        gross = float(gross_balance or 0)
        if not all(math.isfinite(value) for value in (principal, gross)) or principal <= 0:
            return None, None
        gross_pct = round((gross / principal - 1.0) * 100.0, 2)
        if net_balance is None or net_balance == '':
            return gross_pct, None
        net = float(net_balance)
        if not math.isfinite(net):
            return gross_pct, None
        return gross_pct, round((net / principal - 1.0) * 100.0, 2)
    except (TypeError, ValueError, OverflowError):
        return None, None


def _fixed_income_position_value(ticker, invested_cost, fallback_value, as_of=None):
    """Recalcula renda fixa por lote e não deixa snapshot de outro ticker ocultar operações."""
    cutoff = as_of or datetime.now(TZ).date().isoformat()
    base_date = snapshot_date_for(cutoff)
    imported = imported_balance(ticker, cutoff) if base_date else None

    def rows(where_sql='', params=()):
        query = "SELECT * FROM operacoes WHERE UPPER(ticker)=? AND tipo='renda_fixa' AND status='executada' "
        query += where_sql + ' ORDER BY data,id'
        return db().execute(query, (str(ticker).upper(), *params)).fetchall()

    def apply_rows(operations, lots):
        for op in operations:
            quantity = max(0.0, float(op['quantidade'] or 0))
            if quantity <= 1e-8:
                continue
            amount = quantity * max(0.0, float(op['preco'] or 0))
            if op['lado'] == 'compra':
                try:
                    details = json.loads(op['detalhes'] or '{}')
                    if not isinstance(details, dict):
                        details = {}
                except Exception:
                    details = {}
                application_date = _fixed_income_application_date(details, op['data'])
                is_pluggy_snapshot_without_start = bool(details.get('pluggy_snapshot')) and application_date is None
                try:
                    institutional_balance = max(0.0, float(details.get('saldo_atual') or 0)) if is_pluggy_snapshot_without_start else 0.0
                except (TypeError, ValueError):
                    institutional_balance = 0.0
                valuation_date = application_date.isoformat() if application_date else (None if is_pluggy_snapshot_without_start else op['data'])
                lots.append({'quantity': quantity, 'principal': amount + max(0.0, float(op['custos'] or 0)),
                             'date': valuation_date, 'details': details, 'institutional_balance': institutional_balance,
                             'legacy': False})
            else:
                remaining_quantity = quantity
                for lot in lots:
                    if remaining_quantity <= 1e-8:
                        break
                    lot_quantity = max(0.0, float(lot.get('quantity') or 0))
                    if lot_quantity <= 1e-8:
                        continue
                    consumed = min(lot_quantity, remaining_quantity)
                    fraction = max(0.0, (lot_quantity - consumed) / lot_quantity)
                    lot['principal'] = max(0.0, float(lot['principal']) * fraction)
                    if lot.get('institutional_balance', 0) > 0:
                        lot['institutional_balance'] = max(0.0, float(lot['institutional_balance']) * fraction)
                    lot['quantity'] = lot_quantity - consumed
                    remaining_quantity -= consumed

    lots = []
    if imported:
        imported_qty = max(0.0, float(imported['quantidade'] or 0))
        pre_ops = rows('AND data<=?', (base_date,))
        post_ops = rows('AND data>? AND data<=?', (base_date, cutoff))
        reconstructed_qty = sum(
            max(0.0, float(op['quantidade'] or 0)) * (1 if op['lado'] == 'compra' else -1)
            for op in pre_ops
        )
        tolerance = max(0.0001, imported_qty * 0.0001)
        if pre_ops and abs(reconstructed_qty - imported_qty) <= tolerance:
            apply_rows(pre_ops, lots)
        else:
            base_cost = imported_qty * max(0.0, float(imported['preco_medio'] or 0))
            if base_cost > 0:
                lots.append({'quantity': imported_qty, 'principal': base_cost, 'date': base_date,
                             'details': {}, 'legacy': True})
        apply_rows(post_ops, lots)
    else:
        apply_rows(rows('AND data<=?', (cutoff,)), lots)

    total_cost = sum(max(0.0, lot['principal']) for lot in lots)
    total_value = 0.0
    has_calculated = False
    has_uncalculated_lot = False
    warnings = []
    for lot in lots:
        principal = max(0.0, lot['principal'])
        if principal <= 0:
            continue
        if lot.get('institutional_balance', 0) > 0 and not lot.get('date'):
            total_value += float(lot['institutional_balance'])
            has_calculated = True
            warnings.append('Saldo atual informado pela instituição; data original da aplicação indisponível')
            continue
        factor, error = _fixed_income_factor(lot['details'], lot['date'], cutoff)
        if factor is None:
            has_uncalculated_lot = True
            warnings.append(error)
        else:
            total_value += principal * factor
            has_calculated = True
            if error:
                warnings.append(error)
    if not lots:
        return invested_cost, fallback_value, False, 'Sem histórico de aplicação'
    if has_uncalculated_lot or not has_calculated:
        # Não mistura o saldo de lotes calculados com o principal dos lotes
        # sem histórico válido: essa soma parcial aparentava ser um saldo real.
        return total_cost, fallback_value if fallback_value > 0 else total_cost, False, warnings[0] if warnings else 'Histórico insuficiente'
    return total_cost, total_value, True, ' | '.join(warnings) if warnings else None


def _rolling_monthly_arithmetic_average(monthly_returns, window=12):
    """Média aritmética dos retornos mensais de ganho de capital, sem proventos.

    Usa até os últimos 12 meses calculáveis; lacunas históricas não transformam
    meses sem dados em retorno zero nem impedem a média dos meses disponíveis.
    """
    rolling = []
    series = []
    for row in monthly_returns or []:
        try:
            value = float(row.get('retorno'))
            if not math.isfinite(value):
                continue
        except (TypeError, ValueError, AttributeError):
            continue
        rolling.append(value)
        if len(rolling) > max(1, int(window or 12)):
            rolling.pop(0)
        average = sum(rolling) / len(rolling)
        series.append({
            'mes': str(row.get('mes') or ''),
            'valor': round(average * 100, 4),
            'ganho_prejuizo_mes': round(float(row.get('resultado') or 0), 2),
            'meses_base': len(rolling)
        })
    last_count = len(rolling)
    average_percent = round((sum(rolling) / last_count) * 100, 2) if last_count else None
    return series, average_percent, last_count


_FIXED_INCOME_IOF_PERCENT = (
    96, 93, 90, 86, 83, 80, 76, 73, 70, 66,
    63, 60, 56, 53, 50, 46, 43, 40, 36, 33,
    30, 26, 23, 20, 16, 13, 10, 6, 3
)


def _fixed_income_iof_percent(days):
    """Percentual do rendimento retido como IOF nos primeiros 29 dias."""
    try:
        day_count = max(0, int(days))
    except (TypeError, ValueError):
        return None
    if day_count <= 0 or day_count >= 30:
        return 0.0
    return float(_FIXED_INCOME_IOF_PERCENT[day_count - 1])


def _fixed_income_ir_percent(days):
    """Alíquota regressiva de IR para pessoa física em renda fixa tributável."""
    try:
        day_count = max(0, int(days))
    except (TypeError, ValueError):
        return None
    if day_count <= 180:
        return 22.5
    if day_count <= 360:
        return 20.0
    if day_count <= 720:
        return 17.5
    return 15.0


def _fixed_income_tax_profile(details, ticker=''):
    """Identifica a tributação de pessoa física pelo tipo legal do título.

    O emissor é usado como identificação contratual, não para inferir sozinho o
    tipo fiscal. Quando o título é genérico/desconhecido, não presume tributação.
    """
    details = details if isinstance(details, dict) else {}
    explicit_title = ' '.join(str(details.get(key) or '') for key in
                              ('titulo', 'title', 'subtipo', 'subtype'))
    normalized_explicit = unicodedata.normalize('NFKD', explicit_title).encode('ascii', 'ignore').decode('ascii').upper()
    normalized_explicit = re.sub(r'[^A-Z0-9]+', ' ', normalized_explicit).strip()
    # O nome do produto/ticker serve apenas como fallback quando o campo de título
    # não foi preenchido. O nome do emissor/banco nunca determina a classificação.
    if normalized_explicit and re.search(r'\bOUTRO\b', normalized_explicit):
        return None
    raw = explicit_title if normalized_explicit else ' '.join(
        str(details.get(key) or '') for key in ('nome', 'name', 'ticker')
    )
    normalized = unicodedata.normalize('NFKD', raw).encode('ascii', 'ignore').decode('ascii').upper()
    normalized = re.sub(r'[^A-Z0-9]+', ' ', normalized)

    profile = None
    if re.search(r'\b(LCA|CRA|CRI|CDCA)\b', normalized):
        title = next(token for token in ('LCA', 'CRA', 'CRI', 'CDCA') if re.search(rf'\b{token}\b', normalized))
        profile = {'titulo': title, 'ir': False, 'iof': False}
    elif re.search(r'\b(LCI|LH|LIG)\b', normalized):
        title = next(token for token in ('LCI', 'LH', 'LIG') if re.search(rf'\b{token}\b', normalized))
        profile = {'titulo': title, 'ir': False, 'iof': True}
    elif 'DEBENTURE' in normalized:
        incentivada = any(token in normalized for token in ('INCENTIVADA', 'INFRAESTRUTURA', 'LEI 12431'))
        profile = {'titulo': 'Debênture', 'ir': not incentivada, 'iof': False}
    elif re.search(r'\bLF\b', normalized):
        profile = {'titulo': 'LF', 'ir': True, 'iof': False}
    elif re.search(r'\b(CDB|RDB|LC|CCB|DPGE|COE)\b', normalized):
        title = next((token for token in ('CDB', 'RDB', 'LC', 'CCB', 'DPGE', 'COE') if re.search(rf'\b{token}\b', normalized)), 'Renda fixa')
        profile = {'titulo': title, 'ir': True, 'iof': True}
    elif any(token in normalized for token in ('TESOURO', 'LFT', 'LTN', 'NTN')):
        profile = {'titulo': 'Tesouro', 'ir': True, 'iof': True}
    elif 'POUPANCA' in normalized:
        profile = {'titulo': 'Poupança', 'ir': False, 'iof': False}

    if not profile:
        return None

    explicit_ir_exempt = details.get('ir_isento', details.get('isento_ir'))
    explicit_iof_exempt = details.get('iof_isento', details.get('isento_iof'))
    if explicit_ir_exempt is True or str(explicit_ir_exempt or '').strip().lower() in ('sim', 'true', '1', 'isento'):
        profile['ir'] = False
    if explicit_iof_exempt is True or str(explicit_iof_exempt or '').strip().lower() in ('sim', 'true', '1', 'isento'):
        profile['iof'] = False
    return profile


def _fixed_income_application_date(details, operation_date=''):
    """Usa a data contratual explícita; na ausência, usa a data da compra manual.

    Datas de snapshots Pluggy não são tratadas como datas de aplicação.
    """
    details = details if isinstance(details, dict) else {}
    is_pluggy = bool(details.get('pluggy_snapshot')) or str(details.get('origem') or '').strip().lower() == 'pluggy'
    # Operações manuais/B3 têm uma data própria por lançamento. Ela precisa ter
    # precedência sobre metadados de contrato copiados do cadastro do ativo, pois
    # esses metadados podem repetir a data de outra aplicação do mesmo ticker.
    if not is_pluggy:
        try:
            return date.fromisoformat(str(operation_date or '')[:10])
        except (TypeError, ValueError):
            pass

    sources = [details]
    for nested_key in ('contract', 'contrato', 'investment', 'aplicacao'):
        nested = details.get(nested_key)
        if isinstance(nested, dict):
            sources.append(nested)
    keys = (
        'data_aplicacao', 'application_date', 'applicationDate',
        'investment_date', 'investmentDate', 'start_date', 'startDate',
        'applied_at', 'appliedAt', 'data_inicio', 'dataInicio', 'openedAt'
    )
    for source in sources:
        for key in keys:
            value = source.get(key)
            if not value:
                continue
            try:
                if isinstance(value, date):
                    return value
                raw = str(value).strip()
                try:
                    return date.fromisoformat(raw[:10])
                except ValueError:
                    parsed = datetime.fromisoformat(raw.replace('Z', '+00:00'))
                    if parsed.tzinfo:
                        parsed = parsed.astimezone(TZ)
                    return parsed.date()
            except (TypeError, ValueError):
                continue
    # Uma linha sintética da Pluggy é criada na data do snapshot. Sem data
    # contratual explícita, ela não pode definir o prazo de IR/IOF.
    if is_pluggy:
        return None
    return None

def _fixed_income_tax_amounts_for_gain(gain, days, profile):
    """Calcula IOF primeiro e IR sobre o rendimento líquido de IOF."""
    gain = max(0.0, float(gain or 0))
    if not profile:
        return None
    iof = 0.0
    if profile.get('iof'):
        iof_percent = _fixed_income_iof_percent(days)
        if iof_percent is None:
            return None
        iof = min(gain, gain * iof_percent / 100.0)
    ir = 0.0
    if profile.get('ir'):
        ir_percent = _fixed_income_ir_percent(days)
        if ir_percent is None:
            return None
        ir = max(0.0, gain - iof) * ir_percent / 100.0
    return {'iof': round(iof, 2), 'ir': round(ir, 2)}


def _fixed_income_net_balance_estimate(ticker, gross_balance, as_of=None):
    """Estima saldo líquido de renda fixa após IR/IOF, por título e lote.

    O cálculo utiliza os dados de contratação e o indexador registrado. Se faltar
    data, título, taxa ou histórico que permita identificar a base tributável,
    retorna saldo None em vez de inventar alíquota. Não estima deságio/spread ou
    penalidade contratual de resgate antecipado.
    """
    try:
        cutoff = date.fromisoformat(str(as_of or datetime.now(TZ).date().isoformat())[:10])
        gross_balance = max(0.0, float(gross_balance or 0))
        if not math.isfinite(gross_balance):
            raise ValueError('Saldo inválido')
    except (TypeError, ValueError):
        return {'saldo': None, 'iof': None, 'ir': None, 'mensagem': 'Dados insuficientes para estimar os descontos.'}
    if gross_balance <= 0:
        return {'saldo': 0.0, 'iof': 0.0, 'ir': 0.0, 'mensagem': 'Sem saldo positivo.'}

    symbol = str(ticker or '').strip().upper()
    base_date = snapshot_date_for(cutoff.isoformat())
    imported = imported_balance(symbol, cutoff.isoformat()) if base_date else None
    lots = []

    def operation_rows(where_sql='', params=()):
        query = "SELECT * FROM operacoes WHERE UPPER(ticker)=? AND tipo='renda_fixa' AND status='executada' "
        query += where_sql + ' ORDER BY data,id'
        return [dict(row) for row in db().execute(query, (symbol, *params)).fetchall()]

    def apply_operations(rows, destination):
        for operation in rows:
            try:
                quantity = max(0.0, float(operation.get('quantidade') or 0))
                unit_price = max(0.0, float(operation.get('preco') or 0))
                costs = max(0.0, float(operation.get('custos') or 0))
            except (TypeError, ValueError):
                continue
            if quantity <= 0:
                continue
            if operation.get('lado') == 'compra':
                try:
                    details = json.loads(operation.get('detalhes') or '{}')
                    if not isinstance(details, dict):
                        details = {}
                except (TypeError, ValueError):
                    details = {}
                destination.append({
                    'quantity': quantity,
                    'principal': quantity * unit_price + costs,
                    'details': details,
                    'extra_discount': _fixed_income_currency_number(details.get('desconto_resgate')),
                    'date': _fixed_income_application_date(details, operation.get('data'))
                })
            elif operation.get('lado') == 'venda':
                # Reduz a base de cada lote pela fração da quantidade resgatada,
                # não pelo valor bruto recebido na venda (que inclui rendimento).
                remaining_quantity = quantity
                for lot in destination:
                    if remaining_quantity <= 1e-8:
                        break
                    lot_quantity = max(0.0, float(lot.get('quantity') or 0))
                    if lot_quantity <= 1e-8:
                        continue
                    consumed = min(lot_quantity, remaining_quantity)
                    remaining_fraction = max(0.0, (lot_quantity - consumed) / lot_quantity)
                    lot['principal'] = max(0.0, float(lot.get('principal') or 0) * remaining_fraction)
                    lot['extra_discount'] = max(0.0, float(lot.get('extra_discount') or 0) * remaining_fraction)
                    lot['quantity'] = lot_quantity - consumed
                    remaining_quantity -= consumed

    if imported:
        imported_qty = max(0.0, float(imported.get('quantidade') or 0))
        pre_rows = operation_rows('AND data<=?', (base_date,))
        post_rows = operation_rows('AND data>? AND data<=?', (base_date, cutoff.isoformat()))
        reconstructed_qty = sum(
            (1.0 if row.get('lado') == 'compra' else -1.0) * max(0.0, float(row.get('quantidade') or 0))
            for row in pre_rows
        )
        tolerance = max(0.0001, imported_qty * 0.0001)
        if pre_rows and abs(reconstructed_qty - imported_qty) <= tolerance:
            apply_operations(pre_rows, lots)
        else:
            imported_principal = imported_qty * max(0.0, float(imported.get('preco_medio') or 0))
            if imported_principal > 0:
                legacy_details = {
                    'nome': imported.get('nome') or '',
                    'titulo': imported.get('titulo') or '',
                    'emissor': imported.get('emissor') or '',
                    'origem': imported.get('origem') or '',
                    'desconto_resgate': imported.get('desconto_resgate') or 0
                }
                lots.append({'quantity': imported_qty, 'principal': imported_principal,
                             'details': legacy_details,
                             'extra_discount': _fixed_income_currency_number(legacy_details.get('desconto_resgate')),
                             'date': None})
        apply_operations(post_rows, lots)
    else:
        rows = operation_rows('AND data<=?', (cutoff.isoformat(),))
        apply_operations(rows, lots)

    lots = [lot for lot in lots if float(lot.get('quantity') or 0) > 1e-8 and float(lot.get('principal') or 0) > 0.01]
    if not lots:
        return {'saldo': None, 'iof': None, 'ir': None, 'mensagem': 'Histórico dos aportes insuficiente para estimar os descontos.'}

    total_extra_discount = sum(max(0.0, float(lot.get('extra_discount') or 0)) for lot in lots)
    profiles = [_fixed_income_tax_profile(lot.get('details') or {}, symbol) for lot in lots]
    if any(profile is None for profile in profiles):
        return {'saldo': None, 'iof': None, 'ir': None, 'mensagem': 'Tipo de título não identificado; confira o título e o emissor.'}
    profile_signatures = {(bool(profile.get('ir')), bool(profile.get('iof'))) for profile in profiles}
    if len(profile_signatures) > 1:
        return {'saldo': None, 'iof': None, 'ir': None, 'mensagem': 'A posição reúne títulos com tratamentos tributários diferentes; separe os investimentos.'}

    # Títulos integralmente isentos não exigem reconstruir o rendimento para o
    # cálculo tributário: o saldo bruto conhecido também é o saldo líquido.
    if all(not profile.get('ir') and not profile.get('iof') for profile in profiles):
        net = max(0.0, gross_balance - total_extra_discount)
        return {'saldo': round(net, 2), 'iof': 0.0, 'ir': 0.0,
                'outros': round(total_extra_discount, 2),
                'mensagem': 'Título classificado como isento de IR e IOF; outros descontos informados foram aplicados.'}

    # Para produtos sujeitos apenas a IOF (ex.: LCI conforme contrato), após 30
    # dias não há desconto. O prazo precisa estar disponível para confirmar isso.
    lot_dates = []
    for lot in lots:
        start_date = lot.get('date')
        if not start_date or start_date > cutoff:
            return {'saldo': None, 'iof': None, 'ir': None,
                    'mensagem': 'Data original da aplicação não disponível; não é seguro estimar a tributação.'}
        lot_dates.append((start_date, (cutoff - start_date).days))

    active_iof = any(profile.get('iof') and days < 30 for profile, (_, days) in zip(profiles, lot_dates))
    active_ir = any(profile.get('ir') for profile in profiles)
    if not active_iof and not active_ir:
        net = max(0.0, gross_balance - total_extra_discount)
        return {'saldo': round(net, 2), 'iof': 0.0, 'ir': 0.0,
                'outros': round(total_extra_discount, 2),
                'mensagem': 'Sem IR ou IOF estimado para os prazos atuais; outros descontos informados foram aplicados.'}

    total_iof = total_ir = estimated_gross = 0.0
    for lot, profile, (start_date, days) in zip(lots, profiles, lot_dates):
        principal = max(0.0, float(lot['principal']))
        if profile.get('ir') or (profile.get('iof') and days < 30):
            factor, error = _fixed_income_factor(lot.get('details') or {}, start_date.isoformat(), cutoff.isoformat())
            if factor is None:
                return {'saldo': None, 'iof': None, 'ir': None,
                        'mensagem': error or 'Indexador ou taxa indisponível para estimar os descontos.'}
            lot_gross = principal * factor
            gain = max(0.0, lot_gross - principal)
            taxes = _fixed_income_tax_amounts_for_gain(gain, days, profile)
            if taxes is None:
                return {'saldo': None, 'iof': None, 'ir': None, 'mensagem': 'Não foi possível determinar as alíquotas deste título.'}
            total_iof += taxes['iof']
            total_ir += taxes['ir']
            estimated_gross += lot_gross
        else:
            # Lote sem tributo aplicável no prazo atual: assume apenas sua
            # parcela do saldo bruto proporcional ao principal, sem inventar ganho.
            estimated_gross += principal

    tolerance = max(2.0, gross_balance * 0.015)
    if abs(estimated_gross - gross_balance) > tolerance:
        return {'saldo': None, 'iof': None, 'ir': None,
                'mensagem': 'O histórico dos aportes não reconcilia com o saldo atual; confira os lançamentos.'}
    net = max(0.0, gross_balance - total_iof - total_ir - total_extra_discount)
    return {
        'saldo': round(net, 2), 'iof': round(total_iof, 2), 'ir': round(total_ir, 2),
        'outros': round(total_extra_discount, 2),
        'mensagem': 'Estimativa de resgate hoje. Inclui os descontos adicionais informados no lançamento; não estima descontos contratuais que não tenham sido cadastrados.'
    }


def snapshot_date_for(reference_date=None):
    # Última data-base global válida para a data consultada.
    cutoff = reference_date or datetime.now(TZ).date().isoformat()
    row = db().execute(
        'SELECT MAX(data_base) AS data_base FROM saldos_importados WHERE data_base<=?',
        (cutoff,)
    ).fetchone()
    return row['data_base'] if row and row['data_base'] else None


def imported_balance(ticker, reference_date=None):
    base_date = snapshot_date_for(reference_date)
    if not base_date:
        return None
    row = db().execute(
        'SELECT * FROM saldos_importados WHERE ticker=? AND data_base=?',
        (str(ticker).upper(), base_date)
    ).fetchone()
    return dict(row) if row else None


def asset_type_for_ticker(ticker, reference_date=None):
    key = str(ticker or '').strip().upper()
    row = db().execute('SELECT tipo FROM operacoes WHERE upper(ticker)=? ORDER BY data,id LIMIT 1', (key,)).fetchone()
    if row:
        return str(row['tipo'] or '').lower()
    balance = imported_balance(key, reference_date)
    if balance and balance.get('tipo'):
        return str(balance['tipo']).lower()
    row = db().execute('SELECT asset_type FROM pluggy_position_snapshots WHERE upper(ticker)=? ORDER BY snapshot_at DESC LIMIT 1', (key,)).fetchone()
    if row and row['asset_type']:
        return str(row['asset_type']).lower()
    row = db().execute('SELECT investment_type,subtype FROM pluggy_investments WHERE upper(code)=? OR upper(name)=? ORDER BY updated_at DESC LIMIT 1', (key, key)).fetchone()
    if row:
        raw = str(row['subtype'] or row['investment_type'] or '').lower()
        mapping = {'stock':'acao','equity':'acao','fii':'fii','reit':'reit','etf':'etf','fixed_income':'renda_fixa','bond':'renda_fixa','treasury':'tesouro','crypto':'cripto'}
        return mapping.get(raw, raw if raw in ('acao','fii','etf','bdr','internacional','renda_fixa','cripto','stocks','reit','tesouro','fundo','outros') else 'outros')
    return None


def posicao(ticker, as_of=None):
    """Calcula posição usando o último saldo-base e apenas operações posteriores.

    A fotografia é global e completa: ativos ausentes nela começam com saldo zero.
    Isso evita somar novamente todo o histórico anterior à importação.
    """
    cutoff = as_of or datetime.now(TZ).date().isoformat()
    base_date = snapshot_date_for(cutoff)
    balance = imported_balance(ticker, cutoff) if base_date else None
    if base_date:
        qtd = float(balance['quantidade']) if balance else 0.0
        custo = qtd * float(balance['preco_medio'] or 0) if balance else 0.0
        ops = db().execute(
            "SELECT * FROM operacoes WHERE ticker=? AND status='executada' AND data>? AND data<=? ORDER BY data,id",
            (str(ticker).upper(), base_date, cutoff)
        ).fetchall()
    else:
        qtd = custo = 0.0
        ops = db().execute(
            "SELECT * FROM operacoes WHERE ticker=? AND status='executada' AND data<=? ORDER BY data,id",
            (str(ticker).upper(), cutoff)
        ).fetchall()
    for op in ops:
        q = float(op['quantidade']); valor = q * float(op['preco'])
        # Preço médio = soma dos valores efetivos de compra / quantidade adquirida.
        # Taxas/custos operacionais não alteram o preço médio unitário solicitado.
        if op['lado'] == 'compra':
            qtd += q; custo += valor
        elif qtd > 0:
            pm = custo / qtd
            vendido = min(q, qtd)
            qtd -= vendido; custo = max(0.0, custo - vendido * pm)
    return max(qtd, 0), (custo / qtd if qtd > 0 else 0)


def json_error(message, status=400):
    return jsonify(ok=False, erro=message), status


@app.errorhandler(RequestEntityTooLarge)
def handle_request_too_large(_error):
    return json_error('Arquivo grande demais. O limite de envio é 16 MB.', 413)


def safe_error_text(error, limit=180):
    """Redact credentials, query strings and bearer values before returning errors."""
    text = str(error or 'Erro desconhecido')
    text = re.sub(r'(?i)(authorization\s*[:=]\s*bearer\s+)\S+', r'\1[REDACTED]', text)
    text = re.sub(r'(?i)(access[_-]?token|refresh[_-]?token|client[_-]?secret|clientsecret|api[_-]?key|apikey|token|secret|password|senha)(\s*[=:]\s*)[^&\s,;]+', r'\1\2[REDACTED]', text)
    text = re.sub(r"""https?://[^\s"'<>]+""", lambda m: _redact_url(m.group(0)), text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text[:max(20, int(limit))]


def _redact_url(value):
    from urllib.parse import urlsplit
    try:
        parsed = urlsplit(value.rstrip('.,);]'))
        host = parsed.hostname or 'host'
        port = f':{parsed.port}' if parsed.port else ''
        suffix = '…' if parsed.path and parsed.path != '/' else ''
        return f'{parsed.scheme}://{host}{port}/{suffix}'
    except Exception:
        return '[URL removida]'


def easter_sunday(year):
    a=year%19; b=year//100; c=year%100; d=b//4; e=b%4; f=(b+8)//25; g=(b-f+1)//3
    h=(19*a+b-d-g+15)%30; i=c//4; k=c%4; l=(32+2*e+2*i-h-k)%7; m=(a+11*h+22*l)//451
    month=(h+l-7*m+114)//31; day=((h+l-7*m+114)%31)+1
    return date(year,month,day)


def b3_holidays(year):
    easter=easter_sunday(year)
    dates={date(year,1,1),date(year,4,21),date(year,5,1),date(year,9,7),date(year,10,12),date(year,11,2),date(year,11,15),date(year,11,20),date(year,12,25),date(year,12,24),date(year,12,31)}
    dates.update({easter-timedelta(days=48),easter-timedelta(days=47),easter-timedelta(days=2),easter+timedelta(days=60)})
    return dates


def session_open(day):
    easter=easter_sunday(day.year)
    return clock_time(13,0) if day==easter-timedelta(days=46) else MARKET_OPEN


def next_b3_session(requested):
    candidate=requested.astimezone(TZ).replace(second=0,microsecond=0)
    while candidate.weekday()>=5 or candidate.date() in b3_holidays(candidate.year):
        candidate=(candidate+timedelta(days=1)).replace(hour=10,minute=0)
    opening=session_open(candidate.date())
    if candidate.time()<opening:
        candidate=candidate.replace(hour=opening.hour,minute=opening.minute)
    elif candidate.time()>=MARKET_CLOSE:
        candidate=(candidate+timedelta(days=1)).replace(hour=10,minute=0)
        while candidate.weekday()>=5 or candidate.date() in b3_holidays(candidate.year):
            candidate=(candidate+timedelta(days=1)).replace(hour=10,minute=0)
    return candidate


_DUE_OPERATIONS_LOCK = threading.Lock()

def _promote_due_operations(con, now=None):
    """Promote due scheduled operations without taking needless write locks."""
    now = now or datetime.now(TZ).isoformat(timespec='minutes')
    with _DUE_OPERATIONS_LOCK:
        due = con.execute(
            "SELECT 1 FROM operacoes WHERE status='agendada' AND data_execucao<=? LIMIT 1", (now,)
        ).fetchone()
        if not due:
            return 0
        cursor = con.execute(
            "UPDATE operacoes SET status='executada', data=substr(data_execucao,1,10) WHERE status='agendada' AND data_execucao<=?",
            (now,)
        )
        changed = max(0, int(cursor.rowcount or 0))
        con.commit()
        return changed


def process_due_operations():
    con = db()
    try:
        return _promote_due_operations(con)
    except sqlite3.OperationalError as exc:
        message = str(exc).lower()
        if 'locked' in message or 'busy' in message:
            # This is housekeeping; leave due rows pending for the next request/tick
            # instead of making the entire dashboard return HTTP 500.
            app.logger.warning('Operações agendadas aguardando liberação do SQLite: %s', exc)
            try: con.rollback()
            except sqlite3.Error: pass
            return 0
        raise


def scheduler_loop():
    # Promove operações agendadas separadamente em cada carteira isolada.
    while True:
        for wallet_context in _all_wallet_contexts():
            context_token = ACTIVE_WALLET_CONTEXT.set(wallet_context)
            try:
                with app.app_context():
                    _promote_due_operations(db())
            except sqlite3.OperationalError as exc:
                message = str(exc).lower()
                if 'locked' in message or 'busy' in message:
                    app.logger.warning('Agendador de operações aguardando liberação do SQLite: %s', exc)
                else:
                    app.logger.exception('Falha no agendador de operações')
            except Exception:
                app.logger.exception('Falha no agendador de operações')
            finally:
                ACTIVE_WALLET_CONTEXT.reset(context_token)
        time.sleep(30)


threading.Thread(target=scheduler_loop,daemon=True,name='b3-operation-scheduler').start()


def _operation_effective_date(row):
    if str(row.get('status') or '').lower() == 'agendada':
        return str(row.get('data_execucao') or row.get('data') or '')[:10]
    return str(row.get('data') or '')[:10]


def _timestamp_after(value, reference):
    """Compare ISO timestamps safely, including optional timezone offsets."""
    try:
        left = datetime.fromisoformat(str(value or '').strip().replace('Z', '+00:00'))
        right = datetime.fromisoformat(str(reference or '').strip().replace('Z', '+00:00'))
        if left.tzinfo is None:
            left = left.replace(tzinfo=TZ)
        if right.tzinfo is None:
            right = right.replace(tzinfo=TZ)
        return left > right
    except (TypeError, ValueError):
        return str(value or '') > str(reference or '')


def _operation_after_pluggy_snapshot(row, snapshot_at):
    """Return whether a local ledger operation is newer than the durable checkpoint."""
    try:
        details = json.loads(row['detalhes'] or '{}')
        if not isinstance(details, dict):
            details = {}
    except (TypeError, ValueError):
        details = {}
    if str(details.get('origem') or '').strip().lower() == 'pluggy':
        # Provider-confirmed transactions are already represented in its latest
        # position snapshot and must never be applied a second time.
        return False
    if details.get('pluggy_snapshot_reflected_at'):
        # A later provider position change has already absorbed this local trade.
        return False

    registered_at = str(row['data_registro'] or '').strip()
    execution_at = str(row['data_execucao'] or '').strip()
    return (
        (bool(registered_at) and _timestamp_after(registered_at, snapshot_at))
        or (bool(execution_at) and _timestamp_after(execution_at, snapshot_at))
    )


def _pluggy_mark_snapshot_reflected_operations(previous_snapshots, current_quantities, now_text):
    """Mark local BUY/SELL rows absorbed by a newer provider quantity checkpoint."""
    previous_by_ticker = {}
    for row in previous_snapshots or []:
        ticker = str(row.get('ticker') or '').strip().upper()
        if not ticker:
            continue
        entry = previous_by_ticker.setdefault(ticker, {'quantity': 0.0, 'baselines': []})
        entry['quantity'] += max(0.0, float(row.get('quantity') or 0))
        baseline = str(row.get('baseline_at') or row.get('snapshot_at') or '').strip()
        if baseline:
            entry['baselines'].append(baseline)

    for ticker, previous in previous_by_ticker.items():
        baselines = previous['baselines']
        if not baselines:
            continue
        baseline_at = min(baselines)
        previous_quantity = float(previous['quantity'] or 0)
        current_quantity = max(0.0, float((current_quantities or {}).get(ticker, 0.0) or 0))
        delta = current_quantity - previous_quantity
        tolerance = max(0.0001, previous_quantity * 0.0001)
        if abs(delta) <= tolerance:
            continue

        rows = db().execute(
            "SELECT * FROM operacoes WHERE UPPER(ticker)=? AND status='executada' ORDER BY data,id",
            (ticker,)
        ).fetchall()
        pending = {'compra': [], 'venda': []}
        for row in rows:
            try:
                details = json.loads(row['detalhes'] or '{}')
                if not isinstance(details, dict):
                    details = {}
            except (TypeError, ValueError):
                details = {}
            if str(details.get('origem') or '').strip().lower() == 'pluggy':
                continue
            if details.get('pluggy_snapshot_reflected_at'):
                continue
            registered_at = str(row['data_registro'] or '').strip()
            execution_at = str(row['data_execucao'] or '').strip()
            if not (
                (registered_at and _timestamp_after(registered_at, baseline_at))
                or (execution_at and _timestamp_after(execution_at, baseline_at))
            ):
                continue
            side = str(row['lado'] or '').strip().lower()
            if side not in pending:
                continue
            pending[side].append((row, details, max(0.0, float(row['quantidade'] or 0))))

        buys = sum(quantity for _row, _details, quantity in pending['compra'])
        sells = sum(quantity for _row, _details, quantity in pending['venda'])
        reflected_sides = []
        if buys > tolerance and sells > tolerance:
            if abs(delta - (buys - sells)) <= max(tolerance, (buys + sells) * 0.0001):
                reflected_sides = ['compra', 'venda']
        elif sells > tolerance and delta < 0 and abs(delta) + tolerance >= sells:
            reflected_sides = ['venda']
        elif buys > tolerance and delta > 0 and delta + tolerance >= buys:
            reflected_sides = ['compra']

        for side in reflected_sides:
            for row, details, _quantity in pending[side]:
                details['pluggy_snapshot_reflected_at'] = str(now_text or datetime.now(TZ).isoformat(timespec='seconds'))
                details['pluggy_snapshot_reflected_quantity_delta'] = round(delta, 6)
                db().execute(
                    'UPDATE operacoes SET detalhes=? WHERE id=?',
                    (json.dumps(details, ensure_ascii=False), int(row['id']))
                )


def _quantity_as_of_excluding(ticker, cutoff, exclude_ids=None):
    """Rebuild a raw quantity (without clamping) at cutoff, excluding edited/deleted rows."""
    symbol = str(ticker or '').upper()
    excluded = {int(value) for value in (exclude_ids or set())}
    base_date = snapshot_date_for(cutoff)
    balance = imported_balance(symbol, cutoff) if base_date else None
    quantity = float(balance['quantidade'] or 0) if balance else 0.0
    clauses = ['UPPER(ticker)=?', "status='executada'", 'data<=?']
    params = [symbol, cutoff]
    if base_date:
        clauses.append('data>?')
        params.append(base_date)
    if excluded:
        clauses.append('id NOT IN (' + ','.join('?' for _ in excluded) + ')')
        params.extend(sorted(excluded))
    rows = db().execute('SELECT id,lado,quantidade,data FROM operacoes WHERE ' + ' AND '.join(clauses) + ' ORDER BY data,id', params).fetchall()
    for row in rows:
        quantity += float(row['quantidade'] or 0) * (1 if row['lado'] == 'compra' else -1)

    # Pluggy's latest position is a checkpoint. Reapply only operations that
    # happened after that checkpoint or manual operations recorded after it.
    pluggy = db().execute(
        "SELECT MIN(CASE WHEN s.baseline_at<>'' THEN s.baseline_at ELSE s.snapshot_at END) AS baseline_at, "
        "MAX(s.snapshot_at) AS latest_snapshot_at, SUM(s.quantity) AS quantity "
        "FROM pluggy_position_snapshots s JOIN pluggy_items i ON i.item_id=s.item_id "
        "WHERE i.active=1 AND UPPER(s.ticker)=?", (symbol,)
    ).fetchone()
    # baseline_at controls which local trades must be replayed; latest_snapshot_at
    # controls whether the provider position is newer than the global balance base.
    pluggy_snapshot_at = str(pluggy['baseline_at'] or '') if pluggy else ''
    pluggy_latest_at = str(pluggy['latest_snapshot_at'] or pluggy_snapshot_at) if pluggy else ''
    pluggy_date = pluggy_latest_at[:10]
    if pluggy_date and pluggy_date <= cutoff and (not base_date or pluggy_date >= base_date):
        quantity = float(pluggy['quantity'] or 0)
        clauses = ['UPPER(ticker)=?', "status='executada'", 'data<=?']
        params = [symbol, cutoff]
        if base_date:
            clauses.append('data>=?')
            params.append(base_date)
        if excluded:
            clauses.append('id NOT IN (' + ','.join('?' for _ in excluded) + ')')
            params.extend(sorted(excluded))
        rows = db().execute(
            'SELECT id,ticker,lado,quantidade,data,data_execucao,data_registro,detalhes FROM operacoes WHERE ' +
            ' AND '.join(clauses) + ' ORDER BY data,id', params
        ).fetchall()
        for row in rows:
            if not _operation_after_pluggy_snapshot(row, pluggy_snapshot_at):
                continue
            quantity += float(row['quantidade'] or 0) * (1 if row['lado'] == 'compra' else -1)
    return quantity


def sale_breaks_future_position(ticker, operation_date, quantity_delta=0.0, exclude_ids=None):
    """Return True when a proposed ledger change makes any later position negative."""
    symbol = str(ticker or '').upper()
    day = str(operation_date or '')[:10]
    try:
        date.fromisoformat(day)
        delta = float(quantity_delta)
        if not math.isfinite(delta):
            return True
    except (TypeError, ValueError):
        return True
    excluded = {int(value) for value in (exclude_ids or set())}
    quantity = _quantity_as_of_excluding(symbol, day, excluded) + delta
    if quantity < -1e-8:
        return True

    clauses = ['UPPER(ticker)=?', "((status='executada' AND data>?) OR (status='agendada' AND substr(COALESCE(data_execucao,data),1,10)>=?))"]
    params = [symbol, day, day]
    if excluded:
        clauses.append('id NOT IN (' + ','.join('?' for _ in excluded) + ')')
        params.extend(sorted(excluded))
    rows = db().execute(
        'SELECT id,lado,quantidade,status,data,data_execucao FROM operacoes WHERE ' + ' AND '.join(clauses) +
        " ORDER BY CASE WHEN status='agendada' THEN substr(COALESCE(data_execucao,data),1,10) ELSE data END, "
        'COALESCE(data_execucao,data),id', params
    ).fetchall()
    checkpoints = db().execute(
        'SELECT data_base,quantidade FROM saldos_importados WHERE UPPER(ticker)=? AND data_base>? ORDER BY data_base',
        (symbol, day)
    ).fetchall()
    checkpoints_by_date = {str(row['data_base']): float(row['quantidade'] or 0) for row in checkpoints}
    events_by_date = {}
    for row in rows:
        event_day = _operation_effective_date(dict(row))
        if not event_day or event_day < day:
            continue
        events_by_date.setdefault(event_day, []).append(row)
    for event_day in sorted(set(events_by_date) | set(checkpoints_by_date)):
        for row in events_by_date.get(event_day, []):
            quantity += float(row['quantidade'] or 0) * (1 if row['lado'] == 'compra' else -1)
            if quantity < -1e-8:
                return True
        if event_day in checkpoints_by_date:
            # An imported position snapshot is an authoritative end-of-day checkpoint.
            quantity = checkpoints_by_date[event_day]
    return False


def valid_operation(data):
    try:
        ticker=str(data.get('ticker','')).strip().upper(); tipo=str(data.get('tipo','acao')).lower(); lado=str(data.get('lado','compra')).lower()
        qtd=float(data.get('quantidade',0)); preco=float(data.get('preco',0)); custos=float(data.get('custos',0) or 0)
        dt=str(data.get('data','')); date.fromisoformat(dt)
        if not all(math.isfinite(v) for v in (qtd, preco, custos)):
            raise ValueError('Valores financeiros precisam ser finitos.')
        allowed_types=('acao','fii','etf','bdr','internacional','renda_fixa','cripto','stocks','reit','tesouro','fundo','outros')
        if not ticker or len(ticker)>80 or tipo not in allowed_types: raise ValueError()
        if lado not in ('compra','venda') or qtd<=0 or preco<0 or custos<0: raise ValueError()
        if lado=='venda':
            existing_type=asset_type_for_ticker(ticker, dt)
            if not existing_type or existing_type!=tipo:
                return None,'O ativo selecionado não pertence à categoria informada. Escolha o ativo dentro da categoria correta.'
        raw=str(data.get('data_hora') or (dt+'T10:00'))
        requested=datetime.fromisoformat(raw)
        if requested.tzinfo is None: requested=requested.replace(tzinfo=TZ)
        now=datetime.now(TZ); now_minute=now.replace(second=0,microsecond=0)
        # Datas anteriores são lançamentos históricos; não devem ser empurradas para o próximo pregão.
        if requested.date()<now.date():
            execution=requested; status='executada'
        # Renda fixa (CDB, LCI, LCA etc.) não depende do pregão da bolsa:
        # registra imediatamente, sem criar operação agendada.
        elif tipo=='renda_fixa':
            execution=now; status='executada'
        elif requested.date()==now.date() and now.weekday()<5 and now.date() not in b3_holidays(now.year) and MARKET_OPEN<=requested.time()<MARKET_CLOSE and requested<=now_minute:
            execution=requested; status='executada'
        else:
            execution=next_b3_session(requested)
            status='executada' if execution<=now_minute else 'agendada'
        effective_day = execution.date().isoformat()
        if lado == 'venda' and sale_breaks_future_position(ticker, effective_day, -qtd):
            return None,'A venda deixaria a posição negativa em uma data posterior, considerando compras, vendas agendadas e saldos importados.'
        details=data.get('detalhes') or {}
        if isinstance(details,str): details=json.loads(details)
        if not isinstance(details, dict):
            details = {}
        if tipo == 'renda_fixa' and lado == 'compra':
            details['desconto_resgate'] = round(_fixed_income_currency_number(details.get('desconto_resgate')), 2)
        return (ticker,tipo,lado,qtd,preco,execution.date().isoformat(),custos,status,now.isoformat(timespec='minutes'),execution.isoformat(timespec='minutes'),json.dumps(details,ensure_ascii=False)),None
    except Exception:
        return None,'Confira ativo, tipo, quantidade, preço, custos e data da operação.'


@app.route('/api/health', methods=['GET'])
def health():
    try:
        db().execute('SELECT 1').fetchone()
        token_db().execute('SELECT 1').fetchone()
        charts = _chart_assets_status()
        if charts['status'] == 'unhealthy':
            return jsonify(
                ok=False,
                status='unhealthy',
                version=APP_VERSION,
                charts=charts,
            ), 503
        overall_status = 'degraded' if charts['status'] == 'degraded' else 'healthy'
        # Keep the public endpoint backward-compatible (HTTP 200 for a usable
        # fallback renderer), but provide a strict mode for Docker healthchecks.
        strict = str(request.args.get('strict') or '').strip().lower() in ('1', 'true', 'yes')
        http_status = 503 if strict and overall_status != 'healthy' else 200
        return jsonify(
            ok=(http_status == 200),
            status=overall_status,
            version=APP_VERSION,
            charts=charts,
            healthcheck_mode='strict' if strict else 'normal',
        ), http_status
    except Exception:
        app.logger.exception('Healthcheck failed')
        return jsonify(ok=False, status='unhealthy', version=APP_VERSION), 503


@app.route('/')
def index(): return render_template('index.html')


@app.route('/api/operacoes/exportar', methods=['GET'])
def exportar_operacoes_b3():
    con = db()
    wb = Workbook()
    ws = wb.active
    ws.title = 'Movimentações'
    ws.append(['Entrada/Saída','Data','Movimentação','Produto','Instituição','Código de Negociação','Quantidade','Preço unitário','Valor da Operação'])
    operations = con.execute("SELECT * FROM operacoes ORDER BY date(data),id").fetchall()
    for op in operations:
        side = str(op['lado'] or '').lower()
        product = f"{op['ticker']} - {op['tipo']}"
        qty = float(op['quantidade'] or 0)
        price = float(op['preco'] or 0)
        ws.append(['Débito' if side == 'venda' else 'Crédito', date.fromisoformat(str(op['data'])[:10]),
                   'Compra / Venda', product, 'Lonely Wallet', op['ticker'], qty, price, qty * price])
    dividends = con.execute("SELECT ticker,valor_total,data FROM proventos ORDER BY date(data)").fetchall()
    for item in dividends:
        ws.append(['Crédito', date.fromisoformat(str(item['data'])[:10]), 'Rendimento',
                   f"{item['ticker']} - provento", 'Lonely Wallet', item['ticker'], 0, 0,
                   float(item['valor_total'] or 0)])
    for col,width in {'A':16,'B':14,'C':22,'D':38,'E':22,'F':22,'G':16,'H':18,'I':20}.items():
        ws.column_dimensions[col].width=width
    ws.freeze_panes='A2'
    output=io.BytesIO()
    wb.save(output); output.seek(0)
    return send_file(output, as_attachment=True, download_name='Lonely-Wallet-Lancamentos-B3.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


def is_pluggy_operation(row):
    """Return True for Pluggy-imported operations, which are read-only."""
    try:
        details = row['detalhes'] if hasattr(row, 'keys') else row.get('detalhes')
        meta = json.loads(details or '{}') if isinstance(details, (str, bytes)) else (details or {})
        return isinstance(meta, dict) and str(meta.get('origem') or '').strip().lower() == 'pluggy'
    except Exception:
        return False


@app.route('/api/operacoes', methods=['GET','POST'])
def operacoes():
    if request.method == 'GET':
        process_due_operations()
        rows = db().execute('SELECT * FROM operacoes ORDER BY COALESCE(data_execucao,data) DESC,id DESC').fetchall()
        return jsonify(itens=[dict(r) for r in rows])
    process_due_operations()
    payload, error = valid_operation(request.get_json(silent=True) or {})
    if error: return json_error(error)
    db().execute('INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) VALUES(?,?,?,?,?,?,?,?,?,?,?)', payload)
    db().commit(); CACHE.pop(payload[0], None)
    return jsonify(ok=True,status=payload[7],data_execucao=payload[9])


def clear_seed_snapshot_when_empty():
    """Remove a fotografia fixa quando o usuário exclui o último lançamento.

    Proventos pagos/recebidos permanecem como histórico financeiro independente;
    apenas as posições importadas que sustentavam o patrimônio atual são limpas.
    """
    remaining = int(db().execute('SELECT COUNT(*) FROM operacoes').fetchone()[0])
    if remaining == 0:
        db().execute(
            "DELETE FROM saldos_importados WHERE data_base=? AND origem=?",
            ('2026-10-31', 'Posição final informada pelo usuário (captura de 31/10/2026)')
        )
        db().execute(
            "INSERT INTO integracao_estado(chave,valor) VALUES(?,?) "
            "ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
            ('snapshot_20261031_lifecycle_v45', 'reset_empty')
        )


def cleanup_b3_operation_refs(operation_ids):
    ids=[int(x) for x in operation_ids if x is not None]
    if not ids:
        return
    con=db()
    batch_ids=set()
    for start in range(0,len(ids),500):
        chunk=ids[start:start+500]
        marks=','.join('?' for _ in chunk)
        batch_ids.update(r[0] for r in con.execute(
            f"SELECT DISTINCT lote_id FROM b3_importados WHERE categoria='operacao' AND registro_id IN ({marks}) AND lote_id IS NOT NULL", chunk
        ).fetchall())
        con.execute(f"DELETE FROM b3_importados WHERE categoria='operacao' AND registro_id IN ({marks})", chunk)
    for batch_id in batch_ids:
        counts=con.execute("SELECT COUNT(*) FROM b3_importados WHERE lote_id=? AND categoria='operacao'",(batch_id,)).fetchone()[0]
        con.execute('UPDATE b3_import_lotes SET operacoes=? WHERE id=?',(int(counts),batch_id))



def cleanup_pluggy_asset_refs(scope, tipo='', ticker='', operation_ids=None, investment_ids=None):
    """Remove Pluggy investment cache/transactions linked to assets explicitly removed in the asset manager.
    Keeps Pluggy connections and credentials intact; only investment data is handled by the integration.
    """
    con = db()
    operation_ids = [int(x) for x in (operation_ids or []) if x is not None]
    investment_ids = list(dict.fromkeys(str(x) for x in (investment_ids or []) if x))
    if scope == 'todas':
        inv_ids = [r[0] for r in con.execute('SELECT investment_id FROM pluggy_investments').fetchall()]
        deleted_tx = con.execute('SELECT COUNT(*) FROM pluggy_investment_transactions').fetchone()[0]
        con.execute('DELETE FROM pluggy_investment_transactions')
        con.execute('DELETE FROM pluggy_investments')
        # Pluggy event ledger is investment/dividend import provenance, not the bank account feed.
        deleted_events = con.execute("SELECT COUNT(*) FROM pluggy_imported_events").fetchone()[0]
        con.execute('DELETE FROM pluggy_imported_events')
        return {'pluggy_investments': len(inv_ids), 'pluggy_transactions': int(deleted_tx), 'pluggy_events': int(deleted_events)}
    ticker = str(ticker or '').strip().upper()
    if not ticker:
        return {'pluggy_investments': 0, 'pluggy_transactions': 0, 'pluggy_events': 0}
    inv_ids = [r[0] for r in con.execute(
        "SELECT investment_id FROM pluggy_investments WHERE upper(code)=? OR upper(name)=?",
        (ticker, ticker)
    ).fetchall()]
    # Include investment ids found through their cached transaction ticker.
    extra_ids = [r[0] for r in con.execute(
        "SELECT DISTINCT investment_id FROM pluggy_investment_transactions WHERE upper(ticker)=?",
        (ticker,)
    ).fetchall()]
    inv_ids = list(dict.fromkeys(inv_ids + extra_ids + investment_ids))
    deleted_tx = 0
    if inv_ids:
        for start in range(0, len(inv_ids), 400):
            chunk = inv_ids[start:start+400]
            marks = ','.join('?' for _ in chunk)
            deleted_tx += con.execute(
                f'DELETE FROM pluggy_investment_transactions WHERE investment_id IN ({marks})', chunk
            ).rowcount
            con.execute(f'DELETE FROM pluggy_investments WHERE investment_id IN ({marks})', chunk)
    deleted_tx += con.execute(
        'DELETE FROM pluggy_investment_transactions WHERE upper(ticker)=?', (ticker,)
    ).rowcount
    deleted_events = con.execute(
        'DELETE FROM pluggy_imported_events WHERE upper(ticker)=?', (ticker,)
    ).rowcount
    # Remove any remaining Pluggy transaction-to-operation links for deleted operations.
    if operation_ids:
        for start in range(0, len(operation_ids), 500):
            chunk = operation_ids[start:start+500]
            marks = ','.join('?' for _ in chunk)
            con.execute(
                f"UPDATE pluggy_investment_transactions SET imported_operation_id=NULL, import_state='imported_only' WHERE imported_operation_id IN ({marks})",
                chunk
            )
    return {'pluggy_investments': len(inv_ids), 'pluggy_transactions': int(deleted_tx), 'pluggy_events': int(deleted_events)}


def rotate_predelete_backups(backup_root=None, keep=10):
    """Keep the newest complete backups; tolerate concurrent removal of old folders."""
    root = Path(backup_root or os.environ.get('BACKUP_DIR', '/data/backups'))
    keep = max(1, int(keep))
    candidates = []
    try:
        paths = list(root.glob('pre-exclusao-*'))
    except OSError as exc:
        app.logger.warning('Não foi possível listar backups preventivos: %s', exc)
        return []
    for path in paths:
        try:
            if path.is_symlink() or not path.is_dir():
                continue
            stat = path.stat()
            candidates.append((stat.st_mtime_ns, path.name, path))
        except FileNotFoundError:
            # Another cleanup process may have removed this directory after glob().
            continue
        except OSError as exc:
            app.logger.warning('Não foi possível inspecionar backup preventivo %s: %s', path.name, exc)
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    removed = []
    for _mtime, _name, old in candidates[keep:]:
        try:
            # Recheck type/existence immediately before deletion to avoid following symlinks.
            if old.is_symlink() or not old.is_dir():
                continue
            shutil.rmtree(old)
            removed.append(old.name)
        except FileNotFoundError:
            continue
        except OSError as exc:
            app.logger.warning('Não foi possível remover backup preventivo antigo %s: %s', old.name, exc)
    return removed


def create_predelete_backup():
    """Cria cópias SQLite consistentes antes de exclusões em massa."""
    backup_root = Path(os.environ.get('BACKUP_DIR', '/data/backups'))
    backup_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(TZ).strftime('%Y%m%d-%H%M%S-%f')
    folder = backup_root / f'pre-exclusao-{stamp}'
    folder.mkdir(mode=0o700)
    try:
        for source, connection in ((Path(active_db_path()), db()), (Path(active_token_db_path()), token_db())):
            target = folder / source.name
            dest = sqlite3.connect(str(target), timeout=30)
            try:
                connection.backup(dest)
                if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise RuntimeError('Falha ao validar backup preventivo.')
            finally:
                dest.close()
        rotate_predelete_backups(backup_root, keep=10)
        return str(folder)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


@app.route('/api/operacoes/gerenciar', methods=['DELETE'])
def excluir_operacoes_em_massa():
    con=db()
    payload=request.get_json(silent=True) or {}
    scope=str(payload.get('escopo') or '').lower()
    if scope=='todas':
        all_rows=con.execute('SELECT id,detalhes FROM operacoes').fetchall()
        ids=[int(r['id']) for r in all_rows if not is_pluggy_operation(r)]
        ticker=''
        tipo=''
    elif scope=='ativo':
        tipo=str(payload.get('tipo') or '').strip().lower()
        ticker=str(payload.get('ticker') or '').strip().upper()
        if not tipo or not ticker:
            return json_error('Selecione a classe e o ativo para excluir os lançamentos.')
        asset_rows=con.execute('SELECT id,detalhes FROM operacoes WHERE lower(tipo)=? AND upper(ticker)=?',(tipo,ticker)).fetchall()
        ids=[int(r['id']) for r in asset_rows if not is_pluggy_operation(r)]
    else:
        return json_error('Escopo de exclusão inválido.')
    if payload.get('confirmar') is not True:
        return json_error('Confirme explicitamente a exclusão para continuar.', 409)
    try:
        if ids:
            selected = db().execute(
                'SELECT id,ticker,data,lado,quantidade,status,data_execucao FROM operacoes WHERE id IN (' + ','.join('?' for _ in ids) + ')', ids
            ).fetchall()
            for ticker in {str(row['ticker']).upper() for row in selected}:
                ticker_rows = [row for row in selected if str(row['ticker']).upper() == ticker]
                first_day = min(_operation_effective_date(dict(row)) for row in ticker_rows)
                if sale_breaks_future_position(ticker, first_day, 0.0, set(ids)):
                    return json_error(f'A exclusão deixaria uma venda posterior de {ticker} sem quantidade suficiente. Ajuste os lançamentos antes de excluir.', 409)
        backup_path = create_predelete_backup()
        pluggy_investment_ids = []
        if ids:
            for start in range(0, len(ids), 500):
                chunk = ids[start:start+500]
                marks = ','.join('?' for _ in chunk)
                for row in con.execute(f'SELECT detalhes FROM operacoes WHERE id IN ({marks})', chunk).fetchall():
                    try:
                        meta = json.loads(row[0] or '{}')
                        if meta.get('origem') == 'Pluggy' and meta.get('investment_id'):
                            pluggy_investment_ids.append(str(meta['investment_id']))
                    except Exception:
                        pass
        cleanup_b3_operation_refs(ids)
        for start in range(0,len(ids),500):
            chunk=ids[start:start+500]
            marks=','.join('?' for _ in chunk)
            con.execute(f'DELETE FROM operacoes WHERE id IN ({marks})',chunk)
        # Pluggy-imported operations and their source cache are immutable and excluded above.
        pluggy_removed = {'pluggy_investments': 0, 'pluggy_transactions': 0, 'pluggy_events': 0}
        if scope == 'todas':
            # Limpeza integral da carteira: lançamentos, snapshots/importações e cache de posições.
            # Mantém tokens, conexões Pluggy e transações bancárias para permitir nova sincronização.
            con.execute('DELETE FROM saldos_importados')
            con.execute('DELETE FROM proventos_api')
            con.execute('DELETE FROM proventos')
            con.execute('DELETE FROM b3_importados')
            con.execute('DELETE FROM b3_import_lotes')
            # Preserve Pluggy source records and imported-event ledger.
            con.execute('DELETE FROM integracao_estado WHERE chave LIKE ?', ('snapshot_%',))
            pluggy_removed = {'pluggy_investments': pluggy_removed.get('pluggy_investments',0),
                              'pluggy_transactions': pluggy_removed.get('pluggy_transactions',0),
                              'pluggy_events': pluggy_removed.get('pluggy_events',0)}
            CACHE.clear(); _portfolio_history_cache().clear()
            _proventos_sync_cache().update(time=0, result=None, signature=None)
        clear_seed_snapshot_when_empty()
        con.commit()
    except Exception:
        con.rollback()
        raise
    return jsonify(ok=True,excluidos=len(ids),pluggy_removidos=pluggy_removed,backup=backup_path)


@app.route('/api/operacoes/<int:op_id>', methods=['DELETE','PUT'])
def delete_operacao(op_id):
    current=db().execute('SELECT * FROM operacoes WHERE id=?',(op_id,)).fetchone()
    if not current: return json_error('Lançamento não encontrado.',404)
    if is_pluggy_operation(current):
        return json_error('Lançamentos importados pela Pluggy são somente leitura e não podem ser editados ou excluídos.', 403)
    if request.method == 'DELETE':
        effective_day = _operation_effective_date(dict(current))
        if sale_breaks_future_position(current['ticker'], effective_day, 0.0, {op_id}):
            return json_error('Não é possível excluir este lançamento: a alteração deixaria uma venda posterior sem quantidade suficiente.', 409)
        cleanup_b3_operation_refs([op_id])
        db().execute('DELETE FROM operacoes WHERE id=?', (op_id,))
        clear_seed_snapshot_when_empty()
        db().commit()
        return jsonify(ok=True)
    j=request.get_json(silent=True) or {}
    try:
        ticker=str(j.get('ticker',current['ticker'])).strip().upper()
        tipo=str(j.get('tipo',current['tipo'])).lower()
        lado=str(j.get('lado',current['lado'])).lower()
        qtd=float(j.get('quantidade',current['quantidade']))
        preco=float(j.get('preco',current['preco']))
        custos=float(j.get('custos',current['custos'] or 0))
        dt=str(j.get('data') or current['data'])
        allowed_types=('acao','fii','etf','bdr','internacional','renda_fixa','cripto','stocks','reit','tesouro','fundo','outros')
        date.fromisoformat(dt)
        if not all(math.isfinite(v) for v in (qtd, preco, custos)):
            raise ValueError('Valores financeiros precisam ser finitos.')
        if not ticker or len(ticker)>80 or tipo not in allowed_types or lado not in ('compra','venda') or qtd<=0 or preco<0 or custos<0: raise ValueError()
        if lado=='venda':
            existing_type=asset_type_for_ticker(ticker, dt)
            if not existing_type or existing_type!=tipo:
                return json_error('O ativo selecionado não pertence à categoria informada. Escolha o ativo dentro da categoria correta.')
        raw=str(j.get('data_hora') or (dt+'T10:00'))
        requested=datetime.fromisoformat(raw)
        if requested.tzinfo is None: requested=requested.replace(tzinfo=TZ)
        now=datetime.now(TZ); now_minute=now.replace(second=0,microsecond=0)
        if requested.date()<now.date():
            execution=requested; status='executada'
        elif tipo=='renda_fixa':
            execution=now; status='executada'
        elif requested.date()==now.date() and now.weekday()<5 and now.date() not in b3_holidays(now.year) and MARKET_OPEN<=requested.time()<MARKET_CLOSE and requested<=now_minute:
            execution=requested; status='executada'
        else:
            execution=next_b3_session(requested); status='executada' if execution<=now_minute else 'agendada'
        effective_day = execution.date().isoformat()
        old_effective_day = _operation_effective_date(dict(current))
        if sale_breaks_future_position(current['ticker'], old_effective_day, 0.0, {op_id}):
            return json_error('A edição deixaria uma venda posterior do ativo original sem quantidade suficiente.', 409)
        delta = qtd if lado == 'compra' else -qtd
        if sale_breaks_future_position(ticker, effective_day, delta, {op_id}):
            return json_error('A edição deixaria a posição negativa em uma data posterior, considerando compras, vendas agendadas e saldos importados.', 409)
        details=j.get('detalhes',current['detalhes'] or '{}')
        if isinstance(details,dict): details=json.dumps(details,ensure_ascii=False)
        else:
            parsed=json.loads(details or '{}'); details=json.dumps(parsed,ensure_ascii=False)
        db().execute('UPDATE operacoes SET ticker=?,tipo=?,lado=?,quantidade=?,preco=?,custos=?,data=?,status=?,data_execucao=?,detalhes=? WHERE id=?',
            (ticker,tipo,lado,qtd,preco,custos,execution.date().isoformat(),status,execution.isoformat(timespec='minutes'),details,op_id))
        db().commit(); CACHE.pop(current['ticker'],None); CACHE.pop(ticker,None)
        return jsonify(ok=True,status=status,data_execucao=execution.isoformat(timespec='minutes'))
    except Exception:
        return json_error('Confira ativo, tipo, operação, quantidade, preço, custos e data do lançamento.')


@app.route('/api/proventos', methods=['GET'])
def proventos():
    try:
        rows = db().execute('SELECT * FROM proventos ORDER BY data DESC,id DESC').fetchall()
        payload = {'itens': [dict(r) for r in rows]}
        _wallet_snapshot_store('proventos:manual', payload, source='SQLite · lançamentos manuais')
        return jsonify(payload)
    except sqlite3.Error:
        cached = _wallet_snapshot_get('proventos:manual')
        if cached and isinstance(cached.get('payload'), dict):
            payload = dict(cached['payload'])
            payload['cache_info'] = {'cached': True, 'stale': True, 'updated_at': datetime.fromtimestamp(cached.get('updated_at') or 0, TZ).isoformat(timespec='seconds')}
            return jsonify(payload)
        raise


@app.route('/api/proventos/sincronizar', methods=['POST'])
def sincronizar_proventos():
    portfolio = carteira(use_cached_quotes=True).json or {}
    result = _queue_proventos_sync(
        force=True, quote_items=portfolio.get('itens', []),
        active_items=portfolio.get('itens', [])
    )
    return jsonify(result)


@app.route('/api/proventos/sincronizar/status', methods=['GET'])
def status_sincronizacao_proventos():
    return jsonify(_proventos_sync_status(request.args.get('signature')))


def _b3_normalize(value):
    raw = unicodedata.normalize('NFKD', str(value or '').strip().lower())
    return ''.join(ch for ch in raw if not unicodedata.combining(ch))


def _b3_number(value):
    if value is None or value == '-':
        return 0.0
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        raw = str(value).strip().replace('R$', '').replace(' ', '')
        if not raw or raw == '-':
            return 0.0
        if ',' in raw:
            raw = raw.replace('.', '').replace(',', '.')
        number = float(raw)
    if not math.isfinite(number):
        raise ValueError('A planilha B3 contém um valor numérico não finito.')
    return number


def _b3_date(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    raw = str(value or '').strip()
    for fmt in ('%d/%m/%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError('Data inválida na planilha B3: ' + raw)


def _b3_asset(product):
    name = str(product or '').strip()
    parts = name.rsplit(' - ', 1)
    ticker = parts[0].strip().upper()
    suffix = _b3_normalize(parts[1]) if len(parts) == 2 else ''
    explicit_types = {
        'acao':'acao','acoes':'acao','fii':'fii','etf':'etf','bdr':'bdr',
        'internacional':'internacional','stocks':'stocks','reit':'reit',
        'cripto':'cripto','criptomoeda':'cripto','renda_fixa':'renda_fixa',
        'tesouro':'tesouro','fundo':'fundo','outros':'outros'
    }
    if suffix in explicit_types:
        return ticker[:80], explicit_types[suffix]
    if not ticker:
        return '', 'outros'
    if _b3_normalize(name).startswith(('lca ', 'lci ', 'cdb ', 'rdb ', 'tesouro ')) or ticker.startswith(('LCA', 'LCI', 'CDB', 'RDB')):
        return ticker[:80], 'renda_fixa'
    if re.fullmatch(r'[A-Z]{4}11', ticker):
        return ticker, 'fii' if ('fii' in _b3_normalize(name) or 'imob' in _b3_normalize(name)) else 'etf'
    if re.fullmatch(r'[A-Z]{4}(3[0-9]|[4-9][0-9])', ticker):
        return ticker, 'bdr'
    if re.fullmatch(r'[A-Z]{4}[0-9]{1,2}', ticker):
        return ticker, 'acao'
    return ticker[:80], 'outros'


MAX_B3_UPLOAD_BYTES = 16 * 1024 * 1024
MAX_B3_XLSX_UNCOMPRESSED_BYTES = 128 * 1024 * 1024
MAX_B3_XLSX_ENTRIES = 512
MAX_B3_XLSX_SINGLE_XML_BYTES = 64 * 1024 * 1024
MAX_B3_XLSX_ROWS = 200_000
MAX_B3_XLSX_COLUMNS = 64


def _validate_b3_xlsx_container(raw):
    """Reject malformed/oversized ZIP containers before OpenPyXL parses XML."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            if not infos or len(infos) > MAX_B3_XLSX_ENTRIES:
                raise ValueError('A planilha contém uma quantidade inválida de arquivos internos.')
            names = {info.filename for info in infos}
            if '[Content_Types].xml' not in names or 'xl/workbook.xml' not in names:
                raise ValueError('O arquivo não possui a estrutura esperada de uma planilha XLSX.')
            if 'xl/vbaProject.bin' in names:
                raise ValueError('Planilhas com macros não são aceitas. Exporte novamente como .xlsx sem macros.')
            expanded_total = 0
            for info in infos:
                if info.is_dir():
                    continue
                if info.file_size < 0 or info.compress_size < 0:
                    raise ValueError('A planilha contém metadados ZIP inválidos.')
                expanded_total += info.file_size
                if expanded_total > MAX_B3_XLSX_UNCOMPRESSED_BYTES:
                    raise ValueError('A planilha descompactada ultrapassa o limite seguro de 128 MB.')
                if info.file_size > MAX_B3_XLSX_SINGLE_XML_BYTES:
                    raise ValueError('Um componente interno da planilha ultrapassa o limite seguro de 64 MB.')
                if info.file_size > 1_000_000 and info.compress_size > 0:
                    if info.file_size / info.compress_size > 200:
                        raise ValueError('A planilha apresenta uma taxa de compressão suspeita.')
            if not any(name.startswith('xl/worksheets/sheet') and name.endswith('.xml') for name in names):
                raise ValueError('A planilha não contém uma aba de dados válida.')
    except zipfile.BadZipFile as exc:
        raise ValueError('O arquivo XLSX está corrompido ou não é um ZIP válido.') from exc


def _parse_b3_workbook(file_storage):
    if not file_storage or not str(file_storage.filename or '').lower().endswith('.xlsx'):
        raise ValueError('Selecione uma planilha Excel da B3 no formato .xlsx.')
    raw = file_storage.read(MAX_B3_UPLOAD_BYTES + 1)
    if len(raw) > MAX_B3_UPLOAD_BYTES:
        raise RequestEntityTooLarge()
    if not raw:
        raise ValueError('O arquivo selecionado está vazio.')
    _validate_b3_xlsx_container(raw)
    # OpenPyXL uses defusedxml when installed. Fail closed rather than process
    # untrusted workbook XML with an unprotected parser.
    from openpyxl.xml import DEFUSEDXML
    if not DEFUSEDXML:
        raise RuntimeError('Proteção XML indisponível. Instale a dependência defusedxml.')
    wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        ws = wb.active
        if ws is None or (ws.max_column or 0) > MAX_B3_XLSX_COLUMNS:
            raise ValueError('A planilha excede o limite de 64 colunas suportadas.')
        rows = ws.iter_rows(values_only=True)
        header = next(rows, None)
        if not header:
            raise ValueError('A planilha não contém cabeçalho.')
        headers = {_b3_normalize(v): i for i, v in enumerate(header) if v is not None}
        required = ['entrada/saida', 'data', 'movimentacao', 'produto', 'quantidade', 'preco unitario', 'valor da operacao']
        missing = [h for h in required if h not in headers]
        if missing:
            raise ValueError('Não reconheci o formato da planilha. Confira se é a planilha de movimentações exportada pela B3.')
        parsed = []
        for row_number, row in enumerate(rows, start=2):
            if row_number > MAX_B3_XLSX_ROWS + 1:
                raise ValueError('A planilha ultrapassa o limite de 200.000 linhas.')
            if not row or not any(v is not None for v in row):
                continue
            get = lambda key: row[headers[key]] if headers[key] < len(row) else None
            movement = str(get('movimentacao') or '').strip()
            movement_norm = _b3_normalize(movement)
            entry = _b3_normalize(get('entrada/saida'))
            product = str(get('produto') or '').strip()
            ticker, asset_type = _b3_asset(product)
            if not ticker:
                continue
            dt = _b3_date(get('data'))
            qty = _b3_number(get('quantidade'))
            price = _b3_number(get('preco unitario'))
            amount = _b3_number(get('valor da operacao'))
            category = None
            record = None
            if movement_norm in ('rendimento', 'juros sobre capital proprio', 'dividendo'):
                if amount <= 0:
                    continue
                category = 'provento'
                record = {'ticker': ticker, 'valor_total': amount, 'data': dt, 'tipo_evento': movement}
            elif movement_norm in ('transferencia - liquidacao', 'compra / venda'):
                if qty <= 0 or amount <= 0:
                    continue
                side = 'venda' if entry in ('debito', 'saida', 'saída') else 'compra'
                if movement_norm == 'compra / venda' and asset_type == 'renda_fixa':
                    side = 'compra' if entry not in ('debito', 'saida', 'saída') else 'venda'
                category = 'operacao'
                record = {'ticker': ticker, 'tipo': asset_type, 'lado': side, 'quantidade': qty,
                          'preco': price if price > 0 else amount / qty, 'data': dt, 'custos': 0.0,
                          'status': 'executada', 'detalhes': {'origem': 'Importação B3',
                          'movimentacao': movement, 'produto': product}}
            else:
                # Eventos sem valor negociado não viram compra/venda ou provento.
                continue
            fingerprint = hashlib.sha256(json.dumps(
                [row_number, category, entry, dt, movement_norm, product, qty, price, amount],
                ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
            parsed.append({'fingerprint': fingerprint, 'categoria': category, 'registro': record})
        return parsed
    finally:
        wb.close()


@app.route('/api/importar-b3/lotes', methods=['GET'])
def listar_lotes_b3():
    con = db()
    batches = [dict(r) for r in con.execute("""
        SELECT l.id, l.arquivo, l.importado_em, l.operacoes, l.proventos,
               COUNT(i.fingerprint) AS registros
        FROM b3_import_lotes l LEFT JOIN b3_importados i ON i.lote_id=l.id
        GROUP BY l.id ORDER BY l.importado_em DESC
    """).fetchall()]
    legacy = [dict(r) for r in con.execute("""
        SELECT importado_em, SUM(CASE WHEN categoria='operacao' THEN 1 ELSE 0 END) AS operacoes,
               SUM(CASE WHEN categoria='provento' THEN 1 ELSE 0 END) AS proventos,
               COUNT(*) AS registros
        FROM b3_importados WHERE lote_id IS NULL GROUP BY importado_em ORDER BY importado_em DESC
    """).fetchall()]
    return jsonify(lotes=batches, legados=legacy)


@app.route('/api/importar-b3/lotes/<lote_id>', methods=['DELETE'])
def excluir_lote_b3(lote_id):
    con = db()
    lote = con.execute('SELECT * FROM b3_import_lotes WHERE id=?', (lote_id,)).fetchone()
    if not lote:
        return jsonify(error='Importação não encontrada ou sem vínculo seguro.'), 404
    rows = con.execute('SELECT categoria,registro_id FROM b3_importados WHERE lote_id=?', (lote_id,)).fetchall()
    deleted_ops = deleted_provs = 0
    try:
        for row in rows:
            if not row['registro_id']:
                continue
            if row['categoria'] == 'operacao':
                cur = con.execute("DELETE FROM operacoes WHERE id=? AND detalhes LIKE '%Importação B3%'", (row['registro_id'],))
                deleted_ops += cur.rowcount
            elif row['categoria'] == 'provento':
                cur = con.execute('DELETE FROM proventos WHERE id=?', (row['registro_id'],))
                deleted_provs += cur.rowcount
        con.execute('DELETE FROM b3_importados WHERE lote_id=?', (lote_id,))
        con.execute('DELETE FROM b3_import_lotes WHERE id=?', (lote_id,))
        con.commit()
    except Exception:
        con.rollback()
        raise
    return jsonify(ok=True, operacoes=deleted_ops, proventos=deleted_provs)


def _b3_semantic_duplicate(item):
    """Detecta duplicatas apenas contra registros já persistidos, na mesma data.

    Não aproxima datas em uma janela de dias: execuções parciais e aportes iguais
    em dias diferentes são operações legítimas. A deduplicação do mesmo arquivo
    continua sendo feita pelo fingerprint exato da linha B3.
    """
    rec=item['registro']
    if item['categoria']=='operacao':
        row=db().execute(
            """SELECT id FROM operacoes WHERE upper(ticker)=? AND lower(tipo)=? AND lower(lado)=?
               AND date(data)=date(?)
               AND ABS(quantidade-?)<=0.00000001
               AND ABS(preco-?)<=0.00000001 LIMIT 1""",
            (str(rec['ticker']).upper(),str(rec['tipo']).lower(),str(rec['lado']).lower(),
             rec['data'],float(rec['quantidade']),float(rec['preco']))
        ).fetchone()
        return row['id'] if row else None
    row=db().execute(
        """SELECT id FROM proventos WHERE upper(ticker)=? AND date(data)=date(?)
           AND ABS(valor_total-?)<=0.00000001 LIMIT 1""",
        (str(rec['ticker']).upper(),rec['data'],float(rec['valor_total']))
    ).fetchone()
    return row['id'] if row else None
@app.route('/api/importar-b3', methods=['POST'])
def importar_b3():
    try:
        upload = request.files.get('arquivo')
        parsed=_parse_b3_workbook(upload)
        filename = os.path.basename(upload.filename or 'Planilha B3.xlsx')
        mode=request.form.get('modo','preview')
        existing={r['fingerprint'] for r in db().execute('SELECT fingerprint FROM b3_importados').fetchall()}
        new_rows=[]; semantic_duplicates=0
        # A fotografia de duplicatas é tomada antes de inserir qualquer linha do lote.
        # Assim, duas execuções legítimas e iguais no mesmo arquivo não se eliminam.
        for item in parsed:
            if item['fingerprint'] in existing or _b3_semantic_duplicate(item):
                semantic_duplicates+=1
            else:
                new_rows.append(item)
        if mode != 'importar':
            return jsonify(ok=True,total=len(parsed),novos=len(new_rows),duplicados=semantic_duplicates,
                operacoes=sum(1 for r in new_rows if r['categoria']=='operacao'),
                proventos=sum(1 for r in new_rows if r['categoria']=='provento'))
        inserted_ops=inserted_provs=0
        duplicates=semantic_duplicates
        con=db()
        if not new_rows:
            return jsonify(ok=True,importadas=0,operacoes=0,proventos=0,duplicados=len(parsed),lote_id=None)
        lote_id=uuid.uuid4().hex
        imported_at=datetime.now(TZ).isoformat(timespec='seconds')
        con.execute('INSERT INTO b3_import_lotes(id,arquivo,importado_em,operacoes,proventos) VALUES(?,?,?,?,?)',
                    (lote_id,filename,imported_at,0,0))
        for item in new_rows:
            # Fingerprints já existentes foram filtrados antes da transação; a
            # restrição PRIMARY KEY permanece como última defesa contra reimportação.
            if con.execute('SELECT 1 FROM b3_importados WHERE fingerprint=?',(item['fingerprint'],)).fetchone():
                duplicates+=1; continue
            rec=item['registro']
            if item['categoria']=='operacao':
                cur=con.execute("INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (rec['ticker'],rec['tipo'],rec['lado'],rec['quantidade'],rec['preco'],rec['data'],0.0,'executada',rec['data'],rec['data']+'T10:00:00-03:00',json.dumps(rec['detalhes'],ensure_ascii=False)))
                record_id=cur.lastrowid; inserted_ops+=1
            else:
                cur=con.execute('INSERT INTO proventos(ticker,valor_total,data) VALUES(?,?,?)',(rec['ticker'],rec['valor_total'],rec['data']))
                record_id=cur.lastrowid; inserted_provs+=1
            con.execute('INSERT INTO b3_importados(fingerprint,categoria,importado_em,lote_id,registro_id) VALUES(?,?,?,?,?)',
                        (item['fingerprint'],item['categoria'],imported_at,lote_id,record_id))
        con.execute('UPDATE b3_import_lotes SET operacoes=?,proventos=? WHERE id=?',(inserted_ops,inserted_provs,lote_id))
        con.commit()
        # A importação altera a carteira: verifica eventos de proventos dos ativos que permaneceram em posição.
        dividend_sync = None
        try:
            current_items = (carteira(use_cached_quotes=True).json or {}).get('itens', [])
            dividend_sync = _queue_proventos_sync(force=False, quote_items=current_items, active_items=current_items)
        except Exception as dividend_exc:
            dividend_sync = {'ok': False, 'mensagem': safe_error_text(dividend_exc, 120)}
        return jsonify(ok=True,importadas=inserted_ops+inserted_provs,operacoes=inserted_ops,proventos=inserted_provs,duplicados=duplicates,lote_id=lote_id, sincronizacao_proventos=dividend_sync)
    except RequestEntityTooLarge:
        return json_error('Arquivo grande demais. O limite de envio é 16 MB.', 413)
    except ValueError as exc:
        return json_error(str(exc))
    except Exception as exc:
        app.logger.exception('Falha ao importar planilha B3: %s', exc)
        return json_error('Não foi possível ler a planilha B3. Confira o arquivo e tente novamente.')


def _pluggy_total_return(ticker, current_value, dividends=0.0):
    """Retorno total desde a primeira compra usando o histórico importado da Pluggy."""
    rows = db().execute(
        "SELECT movement_type, transaction_date, quantity, unit_value, amount, raw_json "
        "FROM pluggy_investment_transactions WHERE UPPER(ticker)=? "
        "ORDER BY transaction_date, transaction_id",
        (str(ticker or '').upper(),)
    ).fetchall()
    if not rows:
        return None
    buys = sells = 0.0
    first_buy = None
    for row in rows:
        movement = str(row['movement_type'] or '').upper()
        amount = abs(float(row['amount'] or 0))
        qty = abs(float(row['quantity'] or 0))
        unit = abs(float(row['unit_value'] or 0))
        if amount <= 0 and qty > 0 and unit > 0:
            amount = qty * unit
        try:
            raw = json.loads(row['raw_json'] or '{}')
        except (TypeError, ValueError):
            raw = {}
        expenses = _pluggy_expenses_total(raw)
        if movement == 'BUY':
            buys += amount + expenses
            if first_buy is None:
                first_buy = str(row['transaction_date'] or '')[:10] or None
        elif movement == 'SELL':
            sells += max(0.0, amount - expenses)
    if buys <= 0:
        return None
    # Variação considera somente resultado de preço e operações realizadas.
    # Rentabilidade total acrescenta os proventos recebidos no período.
    variation_value = float(current_value or 0) + sells - buys
    total_return_value = variation_value + float(dividends or 0)
    return {
        'variation_pct': round(variation_value / buys * 100, 2),
        'variation_value': round(variation_value, 2),
        'total_pct': round(total_return_value / buys * 100, 2),
        'total_value': round(total_return_value, 2),
        'invested': round(buys, 2), 'first_buy': first_buy
    }


def _cotacao_worker(symbol, force_refresh=False, quote_source=None):
    with app.app_context():
        return cotacao(symbol, force_refresh=force_refresh, quote_source=quote_source)


def _prefetch_quotes_parallel(tickers):
    """Aquece o cache de cotações em sequência, respeitando o intervalo da brapi."""
    symbols = sorted({str(t or '').strip().upper() for t in tickers if str(t or '').strip()})
    now = time.time()
    pending = [s for s in symbols if s not in CACHE or now - CACHE[s][0] >= CACHE_TTL]
    for symbol in pending:
        try:
            _cotacao_worker(symbol)
        except Exception:
            # Uma falha individual não impede o cache dos próximos ativos.
            continue


@app.route('/api/carteira')
def carteira(use_cached_quotes=False, force_refresh_quotes=False, use_cached_market_quotes=False, quote_source=None):
    process_due_operations()
    base_date = snapshot_date_for()
    ticker_rows = db().execute('SELECT DISTINCT ticker FROM operacoes').fetchall()
    tickers = {str(row[0]).upper() for row in ticker_rows}
    tickers.update(str(row[0]).upper() for row in db().execute(
        "SELECT DISTINCT s.ticker FROM pluggy_position_snapshots s "
        "JOIN pluggy_items i ON i.item_id=s.item_id WHERE i.active=1"
    ).fetchall())
    if base_date:
        tickers.update(str(row[0]).upper() for row in db().execute(
            'SELECT ticker FROM saldos_importados WHERE data_base=?', (base_date,)
        ).fetchall())
    refreshed_quotes = {}
    if force_refresh_quotes and tickers:
        quote_types = {}
        for row in db().execute("SELECT ticker,tipo FROM operacoes WHERE status='executada' ORDER BY id").fetchall():
            quote_types[str(row['ticker']).upper()] = str(row['tipo'] or '').strip().lower()
        if base_date:
            for row in db().execute('SELECT ticker,tipo FROM saldos_importados WHERE data_base=?', (base_date,)).fetchall():
                quote_types[str(row['ticker']).upper()] = str(row['tipo'] or '').strip().lower()
        for row in db().execute(
            "SELECT s.ticker,s.asset_type FROM pluggy_position_snapshots s "
            "JOIN pluggy_items i ON i.item_id=s.item_id WHERE i.active=1"
        ).fetchall():
            quote_types[str(row['ticker']).upper()] = str(row['asset_type'] or '').strip().lower()
        market_tickers = [
            ticker for ticker in sorted(tickers)
            if quote_types.get(ticker) not in ('renda_fixa', 'fundo')
            and not ticker.startswith(('FND', 'ISIN', 'PLG'))
        ]
        if market_tickers:
            # Atualiza um ativo por vez. Reaproveita cada resposta no payload
            # para evitar uma segunda chamada ao mesmo provedor na montagem.
            for ticker in market_tickers:
                try:
                    refreshed_quotes[ticker] = (
                        _cotacao_worker(ticker, True, quote_source=quote_source)
                        if quote_source else _cotacao_worker(ticker, True)
                    )
                except Exception:
                    # cotacao() preserva a última cotação válida quando uma fonte falha.
                    refreshed_quotes[ticker] = cotacao_cacheada(ticker)
    itens=[]; invested=actual=received=0.0
    receipt_totals = received_proventos_by_ticker(tickers)
    for ticker in sorted(tickers):
        qty, avg = posicao(ticker)
        pluggy_position = db().execute(
            "SELECT s.asset_type, SUM(s.quantity) AS quantity, "
            "SUM(s.amount_original) AS amount_original, SUM(s.balance) AS balance, "
            "MAX(s.snapshot_at) AS snapshot_at, MIN(s.snapshot_at) AS oldest_snapshot_at, "
            "MAX(v.name) AS position_name "
            "FROM pluggy_position_snapshots s JOIN pluggy_items i ON i.item_id=s.item_id "
            "LEFT JOIN pluggy_investments v ON v.item_id=s.item_id AND v.investment_id=s.investment_id "
            "WHERE i.active=1 AND UPPER(s.ticker)=? GROUP BY UPPER(s.ticker)",
            (ticker,)
        ).fetchone()
        snapshot_quantity = max(0.0, float(pluggy_position['quantity'] or 0)) if pluggy_position else 0.0
        if pluggy_position:
            # A fotografia da Pluggy é um ponto de partida, não deve apagar
            # compras/vendas locais posteriores que ainda não estejam refletidas nela.
            portfolio_cutoff = datetime.now(TZ).date().isoformat()
            qty = max(0.0, float(_quantity_as_of_excluding(ticker, portfolio_cutoff)))
            original = float(pluggy_position['amount_original'] or 0)
            history_average = _pluggy_average_purchase_price(ticker)
            avg = history_average if history_average and history_average > 0 else (original / snapshot_quantity if original > 0 and snapshot_quantity > 0 else avg)
        if qty <= 1e-8: continue
        imported = imported_balance(ticker)
        op_kind = db().execute('SELECT tipo FROM operacoes WHERE ticker=? ORDER BY id LIMIT 1',(ticker,)).fetchone()
        kind = (pluggy_position['asset_type'] if pluggy_position else None) or (imported.get('tipo') if imported else None) or (op_kind['tipo'] if op_kind else 'outros')
        # Renda fixa usa o indexador e a data de cada aplicação, não cotação de bolsa.
        quote = {} if kind in ('renda_fixa', 'fundo') or ticker.startswith(('FND', 'ISIN', 'PLG')) else (cotacao_cacheada(ticker) if (use_cached_quotes or use_cached_market_quotes) else (refreshed_quotes.get(ticker) or cotacao_cacheada(ticker) if force_refresh_quotes else cotacao(ticker)))
        observed_price = _first_positive_price(
            quote.get('regularMarketPrice'), quote.get('close'), quote.get('price')
        )
        quote_is_stale = bool(quote.get('quoteIsStale'))
        market_quote_available = observed_price > 0 and not quote_is_stale
        stale_quote_available = observed_price > 0 and quote_is_stale
        imported_price = float(imported.get('preco_base') or 0) if imported else 0.0
        snapshot_balance = float(pluggy_position['balance'] or 0) if pluggy_position else 0.0
        pluggy_snapshot_date = str(pluggy_position['snapshot_at'] or '')[:10] if pluggy_position else ''
        pluggy_snapshot_is_base = bool(
            pluggy_snapshot_date and pluggy_snapshot_date <= datetime.now(TZ).date().isoformat()
            and (not base_date or pluggy_snapshot_date >= base_date)
        )
        if pluggy_snapshot_is_base and snapshot_quantity > 1e-8:
            # Se houve venda local depois da fotografia, ajusta o saldo institucional
            # proporcionalmente à quantidade que ainda permanece na carteira.
            snapshot_balance = max(0.0, snapshot_balance * qty / snapshot_quantity)
        snapshot_balance_available = (
            pluggy_snapshot_is_base and math.isfinite(snapshot_balance) and snapshot_balance > 0
        )
        # O Investidor10 mantém o preço médio separado da cotação atual.
        # Havendo cotação, o valor de mercado é sempre quantidade × cotação.
        # Sem cotação, o saldo institucional pode ser mostrado apenas como
        # referência de posição, nunca convertido em preço unitário.
        if market_quote_available or stale_quote_available:
            price = observed_price
            value = qty * price
            quote_source = quote.get('quoteProvider') or 'brapi'
        elif snapshot_balance_available:
            price = avg
            value = snapshot_balance
            quote_source = 'Saldo institucional da Pluggy (referência sem cotação)'
        elif imported_price > 0:
            price = imported_price
            value = qty * price
            quote_source = 'Preço-base importado (referência histórica)'
        else:
            price = avg
            value = qty * price
            quote_source = 'Custo médio (estimativa sem cotação atual)'
        quote_available = market_quote_available
        price_reference_available = market_quote_available or stale_quote_available
        valuation_price = observed_price
        dividends = float(receipt_totals.get(ticker, 0.0))
        divs = (quote.get('dividendsData') or {}).get('cashDividends',[])[:12]
        annual_div = sum(float(x.get('rate') or 0) for x in divs)
        ceiling = annual_div / .06 if annual_div else None
        cost = qty * avg
        fixed_calc_ok = False
        fixed_calc_warning = None
        fixed_tax_estimate = {'saldo': None, 'iof': None, 'ir': None, 'mensagem': 'Aguardando atualização do indexador.'}
        if kind == 'renda_fixa':
            if use_cached_quotes:
                # Não consulta BCB/SGS na primeira pintura; usa o saldo-base ou
                # custo médio como referência temporária até a atualização completa.
                fixed_calc_ok = False
                fixed_calc_warning = 'Atualização do indexador em segundo plano'
                quote_available = False
                quote_source = 'Atualização do indexador'
            else:
                cost, value, fixed_calc_ok, fixed_calc_warning = _fixed_income_position_value(ticker, cost, value)
                price = value / qty if qty > 0 else value
                quote_available = fixed_calc_ok
                price_reference_available = fixed_calc_ok
                quote_source = ('Saldo atual informado pela instituição'
                                if fixed_calc_warning and 'saldo atual informado pela instituição' in str(fixed_calc_warning).lower()
                                else 'Indexador' if fixed_calc_ok else 'Sem indexador')
                if fixed_calc_ok and not quote.get('quoteLastUpdated'):
                    # Quando o último pregão ainda não foi publicado, identifica
                    # a data real da última observação usada no cálculo, sem
                    # carimbar o resultado como se tivesse sido atualizado agora.
                    last_official_match = re.search(
                        r'observação oficial \((\d{2}/\d{2}/\d{4})\)',
                        str(fixed_calc_warning or ''), re.IGNORECASE
                    )
                    if last_official_match:
                        try:
                            quote['quoteLastUpdated'] = datetime.strptime(
                                last_official_match.group(1), '%d/%m/%Y'
                            ).date().isoformat()
                        except ValueError:
                            quote['quoteLastUpdated'] = None
                    if not quote.get('quoteLastUpdated'):
                        quote['quoteLastUpdated'] = datetime.now(TZ).isoformat(timespec='seconds')
                fixed_tax_estimate = _fixed_income_net_balance_estimate(ticker, value)
        pluggy_return = _pluggy_total_return(ticker, value, dividends) if pluggy_position else None
        invested += cost; actual += value; received += (0.0 if kind == 'renda_fixa' else dividends)
        default_name = (
            (pluggy_position['position_name'] if pluggy_position and pluggy_position['position_name'] else None)
            or (imported.get('nome') if imported else None)
        )
        if not default_name and kind == 'renda_fixa':
            snapshot_operation = db().execute(
                "SELECT detalhes FROM operacoes WHERE UPPER(ticker)=? AND detalhes LIKE '%PluggySnapshot:%' ORDER BY id DESC LIMIT 1",
                (ticker,)
            ).fetchone()
            if snapshot_operation:
                try:
                    snapshot_details = json.loads(snapshot_operation['detalhes'] or '{}')
                except (TypeError, ValueError):
                    snapshot_details = {}
                default_name = snapshot_details.get('nome')
        default_name = str(default_name or ticker)
        daily_variation = quote.get('regularMarketChangePercent') if quote.get('regularMarketChangePercent') is not None else quote.get('changePercent')
        # Variação individual: crescimento bruto do capital, antes de tributos/descontos.
        # Rentabilidade da renda fixa: crescimento líquido estimado após IOF/IR.
        # Nas demais classes, preserva-se a regra de preço + proventos recebidos.
        has_usable_valuation = price_reference_available or (kind == 'renda_fixa' and fixed_calc_ok)
        if kind == 'renda_fixa' and fixed_calc_ok:
            variation_value = value - cost
            variation_pct, profitability_pct = _fixed_income_return_percentages(
                cost, value, fixed_tax_estimate.get('saldo')
            )
            net_profit_value = (float(fixed_tax_estimate['saldo']) - cost
                                if fixed_tax_estimate.get('saldo') is not None else None)
        elif price_reference_available and avg > 0:
            variation_value = (valuation_price - avg) * qty
            variation_pct = round((valuation_price / avg - 1) * 100, 2)
            price_result = variation_value
            profitability_pct = round((price_result + dividends) / cost * 100, 2) if cost else 0.0
            net_profit_value = variation_value + dividends
        else:
            variation_value = None
            variation_pct = None
            # Sem cotação/valuation utilizável, rentabilidade é desconhecida.
            # Não publicar 0% como se fosse resultado efetivamente calculado.
            profitability_pct = None
            net_profit_value = None
        if kind == 'renda_fixa' and fixed_calc_ok:
            display_price = price
        elif price_reference_available:
            display_price = valuation_price
        else:
            display_price = None
        itens.append({'ticker':ticker,'nome':default_name,'tipo':kind,'quantidade':round(qty,6),'preco_medio':round(avg,2), 'preco_atual':round(display_price,8) if display_price is not None else None,'cotacao_disponivel':quote_available,'cotacao_desatualizada':stale_quote_available,'cotacao_referencia_disponivel':price_reference_available,'valor_atual_origem':quote_source,'rentabilidade_parcial':(not has_usable_valuation) or (kind=='renda_fixa' and profitability_pct is None),'cotacao_ultima_atualizacao':quote.get('quoteLastUpdated'),'cotacao_ultima_consulta':quote.get('quoteFetchedAt'),'cotacao_api_consultada':quote.get('quoteFetchedProvider') or quote.get('quoteProvider') or quote_source,'cotacao_horario_nao_informado':('sim' if quote.get('quoteTimestampUnavailable') else 'nao'),'cotacao_origem':quote_source,'investido':round(cost,2),'valor_atual':round(value,2),'lucro':round(net_profit_value,2) if net_profit_value is not None else (round(variation_value,2) if kind!='renda_fixa' and variation_value is not None else None),'lucro_pct':profitability_pct,'variacao_valor':round(variation_value,2) if variation_value is not None else None,'variacao_pct':variation_pct,'rentabilidade_liquida_disponivel':(profitability_pct is not None) if kind=='renda_fixa' else None,'pluggy_variacao_pct':pluggy_return['variation_pct'] if pluggy_return else None,'pluggy_variacao_valor':pluggy_return['variation_value'] if pluggy_return else None,'pluggy_retorno_pct':pluggy_return['total_pct'] if pluggy_return else None,'pluggy_retorno_valor':pluggy_return['total_value'] if pluggy_return else None,'pluggy_investido_historico':pluggy_return['invested'] if pluggy_return else None,'pluggy_primeira_compra':pluggy_return['first_buy'] if pluggy_return else None,'proventos':0.0 if kind=='renda_fixa' else round(dividends,2),'calculo_indexador':fixed_calc_ok if kind=='renda_fixa' else None,'aviso_calculo':fixed_calc_warning if kind=='renda_fixa' else None,'saldo_com_descontos':fixed_tax_estimate.get('saldo') if kind=='renda_fixa' else None,'desconto_iof_estimado':fixed_tax_estimate.get('iof') if kind=='renda_fixa' else None,'desconto_ir_estimado':fixed_tax_estimate.get('ir') if kind=='renda_fixa' else None,'desconto_outros_estimado':fixed_tax_estimate.get('outros') if kind=='renda_fixa' else None,'aviso_saldo_com_descontos':fixed_tax_estimate.get('mensagem') if kind=='renda_fixa' else None,'pl':quote.get('priceEarnings'),'pvp':quote.get('priceToBook') or quote.get('priceToBookRatio') or quote.get('priceToBookValue'),'avaliacao':_fundamental_rating(quote, kind),'preco_teto_bazin':round(ceiling,2) if ceiling else None,'abaixo_do_teto':bool(ceiling and market_quote_available and observed_price and observed_price<=ceiling),'nome':quote.get('longName') or quote.get('shortName') or default_name or ticker,'logo':quote.get('logourl') or quote.get('logo') or ('/static/lonely-wallet-logo.png' if kind=='renda_fixa' else f'https://icons.brapi.dev/icons/{ticker}.svg'),'variacao_dia':variation_pct,'pluggy_snapshot_at':pluggy_position['snapshot_at'] if pluggy_position else None,'pluggy_snapshot':bool(pluggy_position)})
    allocation={}
    for item in itens: allocation[item['tipo']]=allocation.get(item['tipo'],0)+item['valor_atual']
    payload = {
        'itens': itens,
        'resumo': {
            'investido': round(invested, 2), 'atual': round(actual, 2),
            'lucro': round(actual - invested, 2),
            'lucro_pct': round((actual / invested - 1) * 100, 2) if invested else 0,
            'proventos': round(received, 2), 'ativos': len(itens)
        },
        'alocacao': allocation
    }
    return jsonify(**_reconcile_market_position_values(payload))


def _patrimony_classification_cache_read(connection, ticker, kind):
    row = connection.execute(
        'SELECT payload_json,status FROM patrimony_classification_cache WHERE ticker=? AND tipo=?',
        (str(ticker).upper(), str(kind).lower())
    ).fetchone()
    if not row:
        return None
    try:
        payload = json.loads(row[0] or '{}')
    except (TypeError, ValueError):
        payload = {}
    return {
        'payload': payload if isinstance(payload, dict) else {},
        'status': str(row[1] or 'unclassified'),
    }


def _patrimony_classification_cache_write(connection, ticker, kind, payload, status):
    connection.execute(
        '''INSERT INTO patrimony_classification_cache(ticker,tipo,payload_json,status,checked_at)
           VALUES(?,?,?,?,?)
           ON CONFLICT(tipo,ticker) DO UPDATE SET
             payload_json=excluded.payload_json,
             status=excluded.status,
             checked_at=excluded.checked_at''',
        (
            str(ticker).upper(), str(kind).lower(),
            json.dumps(payload if isinstance(payload, dict) else {}, ensure_ascii=False, separators=(',', ':')),
            str(status or 'unclassified'), time.time(),
        )
    )
    connection.commit()


@app.route('/api/patrimonio/classificacoes')
def patrimonio_classificacoes(max_external_lookups=None):
    """Use the wallet's persistent cache; query Investidor10 only for newly added assets."""
    portfolio_response = carteira(use_cached_quotes=True)
    portfolio = portfolio_response.get_json(silent=True) if hasattr(portfolio_response, 'get_json') else {}
    portfolio_items = (portfolio or {}).get('itens') or []
    eligible = []
    seen = set()
    for item in portfolio_items:
        kind = str(item.get('tipo') or '').strip().lower()
        ticker = str(item.get('ticker') or '').strip().upper()
        if kind not in ('acao', 'fii') or not re.fullmatch(r'[A-Z0-9.-]{2,16}', ticker):
            continue
        key = (kind, ticker)
        if key in seen:
            continue
        seen.add(key)
        eligible.append((kind, ticker))

    connection = None
    try:
        connection = _api_cache_connection()
        cached_by_key = {}
        missing_assets = []
        temporarily_unavailable = []
        classifications = {}
        unavailable = []

        # First pass is SQLite-only. Existing assets are never re-requested on F5.
        for kind, ticker in eligible:
            cached = _patrimony_classification_cache_read(connection, ticker, kind)
            if cached is None:
                missing_assets.append((kind, ticker))
                continue
            cached_by_key[(kind, ticker)] = cached
            if cached['payload']:
                classifications[ticker] = cached['payload']
            else:
                unavailable.append(ticker)
                if cached['status'] == 'unavailable':
                    temporarily_unavailable.append((kind, ticker))

        # A new asset is the only automatic cache invalidation signal.
        # On that event, retry prior transport failures once; a normal page reload
        # does not trigger any request to Investidor10.
        fetch_targets = list(missing_assets)
        if missing_assets:
            fetch_targets.extend(
                item for item in temporarily_unavailable if item not in fetch_targets
            )
        if max_external_lookups is not None:
            try:
                lookup_limit = max(1, min(20, int(max_external_lookups)))
            except (TypeError, ValueError):
                lookup_limit = 1
            fetch_targets = fetch_targets[:lookup_limit]

        headers = {
            'User-Agent': USER_AGENT,
            'Accept': 'text/html,application/xhtml+xml',
            'Accept-Language': 'pt-BR,pt;q=0.9',
        }
        consulted = 0
        for kind, ticker in fetch_targets:
            consulted += 1
            category_path = 'acoes' if kind == 'acao' else 'fiis'
            url = f'https://investidor10.com.br/{category_path}/{ticker}/'
            try:
                response = _provider_get(
                    'investidor10', url, headers=headers, timeout=20,
                    cache_ttl=12 * 3600, stale_ttl=30 * 86400
                )
                if int(getattr(response, 'status_code', 0) or 0) != 200:
                    _patrimony_classification_cache_write(connection, ticker, kind, {}, 'unavailable')
                    if ticker not in unavailable:
                        unavailable.append(ticker)
                    continue
                parsed = parse_investidor10_patrimony_classification(
                    response.text or '', kind, ticker=ticker
                )
                if parsed:
                    parsed['desatualizado'] = response.headers.get('X-LonelyWallet-Cache') == 'stale'
                    classifications[ticker] = parsed
                    _patrimony_classification_cache_write(connection, ticker, kind, parsed, 'ready')
                    if ticker in unavailable:
                        unavailable.remove(ticker)
                else:
                    _patrimony_classification_cache_write(connection, ticker, kind, {}, 'unclassified')
                    if ticker not in unavailable:
                        unavailable.append(ticker)
            except (requests.RequestException, ValueError, TypeError) as exc:
                app.logger.info(
                    'Classificação pública do Investidor10 indisponível para %s: %s',
                    ticker, safe_error_text(exc, 120)
                )
                _patrimony_classification_cache_write(connection, ticker, kind, {}, 'unavailable')
                if ticker not in unavailable:
                    unavailable.append(ticker)

        return jsonify(
            ok=True,
            fonte='Investidor10',
            classificacoes=classifications,
            nao_classificados=unavailable,
            ativos_consultados=consulted,
            cache_persistente=True,
        )
    except sqlite3.Error as exc:
        app.logger.exception('Não foi possível acessar o cache persistente das classificações do Patrimônio.')
        return jsonify(ok=False, error='Não foi possível acessar o cache local das classificações.'), 503
    finally:
        if connection is not None:
            connection.close()


def position_quantity_on_date_details(ticker, reference_date):
    """Retorna a quantidade estimada na data-com e informa a origem do cálculo.

    O saldo-base de 31/10/2026 é a fotografia mais confiável da carteira. Como o
    histórico importado pode não conter todas as operações anteriores, a quantidade
    retroativa é reconstruída revertendo as operações conhecidas. Se a reversão
    resultar em zero/negativo apesar de haver saldo-base, mantém-se uma estimativa
    pelo saldo-base, com aviso explícito, em vez de descartar silenciosamente o evento.
    """
    symbol = str(ticker or '').strip().upper()
    try:
        ref = date.fromisoformat(str(reference_date)[:10])
    except (TypeError, ValueError):
        return 0.0, 'data inválida'

    base_date = snapshot_date_for()
    if base_date:
        base_day = date.fromisoformat(base_date)
        if ref < base_day:
            base_row = db().execute(
                'SELECT quantidade FROM saldos_importados WHERE ticker=? AND data_base=?',
                (symbol, base_date)
            ).fetchone()
            if base_row:
                base_quantity = max(0.0, float(base_row['quantidade'] or 0))
                quantity = base_quantity
                later_ops = db().execute(
                    "SELECT lado,quantidade FROM operacoes WHERE ticker=? AND status='executada' AND data>? AND data<=? ORDER BY data DESC,id DESC",
                    (symbol, ref.isoformat(), base_date)
                ).fetchall()
                for operation in later_ops:
                    amount = float(operation['quantidade'] or 0)
                    if operation['lado'] == 'compra':
                        quantity -= amount
                    else:
                        quantity += amount
                if quantity > 1e-8:
                    return round(quantity, 8), f'estimada pela reversão do saldo-base de {base_date}; confirme o histórico de operações'
                if base_quantity > 1e-8:
                    return round(base_quantity, 8), f'estimada pelo saldo-base de {base_date}; histórico parcial não permite determinar a quantidade exata na data-com'
                return 0.0, 'sem saldo-base; quantidade depende do histórico de operações'

    quantity = posicao(symbol, as_of=ref.isoformat())[0]
    return round(max(0.0, quantity), 8), 'histórico de operações'


def position_quantity_on_date(ticker, reference_date):
    """Quantidade detida na data, respeitando saldo-base e operações posteriores."""
    return position_quantity_on_date_details(ticker, reference_date)[0]


def previous_b3_session(day):
    """Retorna o pregão anterior quando a fonte só informa a data ex."""
    candidate = day - timedelta(days=1)
    while candidate.weekday() >= 5 or candidate in b3_holidays(candidate.year):
        candidate -= timedelta(days=1)
    return candidate


def _api_date(value):
    """Normaliza datas ISO/date-time da brapi sem deslocar o dia por fuso horário."""
    if value in (None, ''):
        return ''
    raw = str(value).strip()
    if len(raw) >= 10 and raw[4:5] == '-' and raw[7:8] == '-':
        candidate = raw[:10]
        try:
            return date.fromisoformat(candidate).isoformat()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(raw.replace('Z', '+00:00')).date().isoformat()
    except ValueError:
        for fmt in ('%d/%m/%Y', '%Y/%m/%d'):
            try:
                return datetime.strptime(raw[:10], fmt).date().isoformat()
            except ValueError:
                continue
    return ''


def _asset_type_map():
    types = {}
    for row in db().execute("SELECT ticker,tipo FROM operacoes WHERE status='executada' ORDER BY id").fetchall():
        types[str(row['ticker']).upper()] = str(row['tipo'] or 'outros').lower()
    base_date = snapshot_date_for()
    if base_date:
        for row in db().execute('SELECT ticker,tipo FROM saldos_importados WHERE data_base=?', (base_date,)).fetchall():
            types[str(row['ticker']).upper()] = str(row['tipo'] or 'outros').lower()
    return types


def _fetch_brapi_dividend_events(asset_type, symbols, start_date):
    """Busca eventos em dinheiro usando os endpoints v2 dedicados de ações e FIIs."""
    if not symbols:
        return [], []
    headers = {'Authorization': f'Bearer {_brapi_token()}'} if _brapi_token() else {}
    events, errors = [], []
    if asset_type == 'fii':
        url = 'https://brapi.dev/api/v2/fii/dividends'
        response_key = 'dividends'
    else:
        url = 'https://brapi.dev/api/v2/stocks/dividends'
        response_key = 'results'
    batch_size = BRAPI_MAX_TICKERS_PER_REQUEST
    for offset in range(0, len(symbols), batch_size):
        batch = symbols[offset:offset + batch_size]
        params = {'symbols': ','.join(batch), 'sortBy': 'paymentDate', 'sortOrder': 'asc'}
        if start_date:
            params['startDate'] = start_date
        # Algumas respostas limitam a janela padrão ao passado. Abrir endDate
        # permite receber pagamentos já anunciados para os próximos 12 meses.
        params['endDate'] = (datetime.now(TZ).date() + timedelta(days=365)).isoformat()
        if asset_type != 'fii' and _brapi_token():
            params['includeRaw'] = 'true'
        try:
            response = _brapi_get(url, params=params, headers=headers, timeout=18, cache_ttl=12 * 3600, stale_ttl=30 * 86400)
            if response.status_code in (400, 403) and params.get('includeRaw') == 'true':
                params.pop('includeRaw', None)
                response = _brapi_get(url, params=params, headers=headers, timeout=18, cache_ttl=12 * 3600, stale_ttl=30 * 86400)
            response.raise_for_status()
            payload = response.json()
            if asset_type == 'fii':
                events.extend(payload.get(response_key) or [])
            else:
                for result in payload.get(response_key) or []:
                    symbol = str(result.get('requestedSymbol') or result.get('symbol') or '').upper()
                    data = result.get('data') or {}
                    for event in data.get('cashDividends') or []:
                        events.append({**event, 'symbol': event.get('symbol') or symbol})
        except requests.RequestException as exc:
            code = getattr(getattr(exc, 'response', None), 'status_code', None)
            errors.append(f'{asset_type}: HTTP {code or "falha de conexão"} ao consultar {", ".join(batch)}')
        except (ValueError, TypeError):
            errors.append(f'{asset_type}: resposta inválida para {", ".join(batch)}')
    return events, errors






def _fetch_investidor10_provento_history(ticker, asset_type):
    """Fetch Investidor10 cash-distribution history as a secondary source.

    The provider response is persisted for 24 hours. Calls are made one ticker
    at a time and only for tickers whose Pluggy-confirmed receipts lack details.
    """
    symbol = str(ticker or '').strip().upper()
    raw_kind = unicodedata.normalize('NFKD', str(asset_type or '').strip().lower())
    kind_key = ''.join(ch for ch in raw_kind if not unicodedata.combining(ch))
    kind_aliases = {
        'acao': 'acao', 'acoes': 'acao', 'stock': 'acao',
        'fii': 'fii', 'fiis': 'fii', 'fundo imobiliario': 'fii',
        'fundos imobiliarios': 'fii', 'fundo imobiliario listado': 'fii',
        'fundos imobiliarios listados': 'fii',
        'etf': 'etf', 'etfs': 'etf',
        'internacional': 'internacional', 'etf_internacional': 'etf',
        'bdr': 'bdr', 'bdrs': 'bdr',
        'stocks': 'stocks', 'reit': 'reit', 'reits': 'reit',
    }
    kind = kind_aliases.get(kind_key, kind_key)
    routes = {
        'acao': 'acoes', 'fii': 'fiis', 'etf': 'etfs',
        'internacional': 'etfs', 'bdr': 'bdrs',
        'stocks': 'stocks', 'reit': 'reits',
    }
    route = routes.get(kind)
    if not route or not re.fullmatch(r'[A-Z0-9.-]{1,20}', symbol):
        return [], 'Ativo sem rota pública de histórico no Investidor10.'

    url = f'https://investidor10.com.br/{route}/{symbol.lower()}/'
    headers = {
        'User-Agent': USER_AGENT,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'pt-BR,pt;q=0.9,en-US;q=0.7',
        'Referer': f'https://investidor10.com.br/{route}/',
    }
    try:
        response = _provider_get(
            'investidor10', url, headers=headers, timeout=18,
            cache_ttl=24 * 3600, stale_ttl=30 * 86400
        )
        status = int(getattr(response, 'status_code', 0) or 0)
        if status < 200 or status >= 300:
            return [], f'Investidor10 respondeu HTTP {status}.'
        parsed = parse_favorite_asset_calculator_data(
            getattr(response, 'text', '') or '', kind
        )
        dividends = parsed.get('dividends') if isinstance(parsed, dict) else []
        events = []
        for row in dividends or []:
            if not isinstance(row, dict):
                continue
            record_date = _api_date(row.get('record_date') or row.get('recordDate'))
            payment_date = _api_date(
                row.get('paymentDate') or row.get('date') or row.get('payment_date')
            )
            rate = finite_number(row.get('value'))
            if not record_date or not payment_date or rate is None or rate <= 0:
                continue
            raw_label = str(row.get('type') or '').strip()
            label = _normalize_provento_category(raw_label, symbol)
            if label == 'AMORTIZACAO':
                continue
            if not label:
                label = 'RENDIMENTO' if kind in ('fii', 'fiis') else 'DIVIDENDO'
            events.append({
                'symbol': symbol,
                'lastDatePrior': record_date,
                'paymentDate': payment_date,
                'rawRate': float(rate),
                'label': label,
                'remarks': '',
                'source': 'Investidor10',
            })
        return events, ''
    except Exception as exc:
        return [], 'Investidor10: ' + safe_error_text(exc, 140)



def _normalize_provento_category(value, ticker=None, description='', raw_movement=None):
    """Read explicit income labels without mistaking Pluggy's cash direction for a category.

    Pluggy's type=INTEREST is generic and movementType is only CREDIT/DEBIT
    direction. Neither field alone distinguishes JCP from dividends.
    """
    if isinstance(raw_movement, str):
        try:
            raw_movement = json.loads(raw_movement or '{}')
        except (TypeError, ValueError):
            raw_movement = {}
    descriptors = [str(value or ''), str(description or '')]
    descriptor_keys = {
        'type', 'description', 'category', 'categoryname', 'subcategory',
        'subtype', 'eventtype', 'incometype', 'distributiontype',
        'financialeventtype', 'classification', 'label', 'title',
        'details', 'detail', 'memo', 'narrative', 'transactiondescription',
        'operationtype', 'transactiontype', 'comment', 'notes',
    }
    def collect_descriptors(item):
        if isinstance(item, dict):
            for key, child in item.items():
                normalized_key = re.sub(r'[^a-z0-9]', '', str(key).lower())
                if isinstance(child, str) and normalized_key in descriptor_keys:
                    descriptors.append(child)
                elif isinstance(child, (dict, list)):
                    collect_descriptors(child)
        elif isinstance(item, list):
            for child in item:
                collect_descriptors(child)
    collect_descriptors(raw_movement)
    # CREDIT/DEBIT is only cash direction. Keep nonstandard legacy values
    # such as JCP/AMORTIZATION as compatibility hints from older connectors.
    if isinstance(raw_movement, dict):
        legacy_movement_type = str(raw_movement.get('movementType') or '').strip()
        if legacy_movement_type.upper() not in ('', 'CREDIT', 'DEBIT'):
            descriptors.append(legacy_movement_type)
    raw = unicodedata.normalize('NFKD', ' '.join(descriptors))
    text = ''.join(ch for ch in raw if not unicodedata.combining(ch)).upper()
    if 'AMORTIZ' in text:
        return 'AMORTIZACAO'
    if (
        'JUROS SOBRE CAPITAL' in text or 'JUROS S/ CAPITAL' in text
        or re.search(r'\bJCP\b', text) or re.search(r'\bJSCP\b', text)
        or 'INTEREST_ON_EQUITY' in text or 'INTEREST ON EQUITY' in text
    ):
        return 'JCP'
    raw_asset_kind = unicodedata.normalize(
        'NFKD', str(typesafe_asset_type(ticker) or '').strip().lower()
    )
    asset_kind = ''.join(ch for ch in raw_asset_kind if not unicodedata.combining(ch)).replace('_', ' ')
    is_fii = asset_kind in {
        'fii', 'fiis', 'fundo imobiliario', 'fundos imobiliarios',
        'fundo imobiliario listado', 'fundos imobiliarios listados',
    }
    if re.search(r'\bDIVIDENDS?\b|\bDIVIDENDOS?\b', text):
        return 'RENDIMENTO' if is_fii else 'DIVIDENDO'
    if any(token in text for token in ('RENDIMENT', 'RENTAL', 'ALUGUEL', 'COUPON')):
        return 'RENDIMENTO'
    if is_fii and any(token in text for token in ('INTEREST', 'DISTRIBUTION', 'INCOME')):
        return 'RENDIMENTO'
    return None



def _pluggy_amount_candidates(raw_movement, fallback=None):
    """Return documented gross/net transaction totals for safe income matching.

    Pluggy exposes `amount` as gross transaction value and `netAmount` as the
    value after expenses. For JCP these may differ because of withholding.
    Never infer arbitrary values: only compare fields actually supplied by Pluggy.
    """
    if isinstance(raw_movement, str):
        try:
            raw_movement = json.loads(raw_movement or '{}')
        except (TypeError, ValueError):
            raw_movement = {}
    if not isinstance(raw_movement, dict):
        raw_movement = {}
    values = []
    for key in ('grossAmount', 'amount', 'netAmount'):
        raw_value = raw_movement.get(key)
        try:
            number = abs(float(raw_value))
        except (TypeError, ValueError):
            continue
        if math.isfinite(number) and number > 0 and all(abs(number - item) > 0.000001 for item in values):
            values.append(number)
    if fallback is not None:
        try:
            number = abs(float(fallback))
        except (TypeError, ValueError):
            number = 0.0
        if math.isfinite(number) and number > 0 and all(abs(number - item) > 0.000001 for item in values):
            values.append(number)
    return values


def _pluggy_income_receipt_amount(movement, fallback=None):
    """Use Pluggy's netAmount for the credited cash, preserving gross in raw_json."""
    candidates = _pluggy_amount_candidates(movement, fallback=fallback)
    try:
        net_amount = abs(float((movement or {}).get('netAmount') or 0))
    except (TypeError, ValueError, AttributeError):
        net_amount = 0.0
    if math.isfinite(net_amount) and net_amount > 0:
        return round(net_amount, 2)
    try:
        gross_amount = abs(float((movement or {}).get('grossAmount') or (movement or {}).get('amount') or fallback or 0))
    except (TypeError, ValueError, AttributeError):
        gross_amount = 0.0
    if math.isfinite(gross_amount) and gross_amount > 0:
        return round(gross_amount, 2)
    return round(candidates[0], 2) if candidates else 0.0


def _pluggy_record_date(raw_movement):
    if isinstance(raw_movement, str):
        try:
            raw_movement = json.loads(raw_movement or '{}')
        except (TypeError, ValueError):
            raw_movement = {}
    if not isinstance(raw_movement, dict):
        return ''
    for key in ('recordDate', 'lastDatePrior', 'referenceDate', 'exDate'):
        value = _api_date(raw_movement.get(key))
        if value:
            return value
    return ''


def _pluggy_match_tolerance(amount):
    """A distribution is matched to a broker credit only within two cents."""
    return 0.02


def _pluggy_confirmed_provento_exists(ticker, payment_date, amount, event_type=None, record_date=None):
    """Return True only for a close, category-compatible Pluggy credit.

    Matching is intentionally stricter than older releases: same ticker, at
    most one calendar day of date drift, at most R$0.02 of amount drift, and no
    conflict between known income categories or available record dates.
    """
    symbol = str(ticker or '').strip().upper()
    day = _api_date(payment_date)
    try:
        value = float(amount or 0)
    except (TypeError, ValueError):
        return False
    if not symbol or not day or not math.isfinite(value) or value <= 0:
        return False
    rows = db().execute(
        """SELECT pe.external_id,pe.event_date,pe.amount,tx.movement_type,
                  tx.description,tx.raw_json
           FROM pluggy_imported_events pe
           JOIN pluggy_investment_transactions tx ON tx.transaction_id=pe.external_id
           JOIN proventos p ON p.id=pe.target_id AND UPPER(p.ticker)=UPPER(pe.ticker)
           WHERE pe.event_type='provento'
             AND pe.target_id IS NOT NULL
             AND NULLIF(TRIM(COALESCE(pe.external_id,'')),'') IS NOT NULL
             AND COALESCE(pe.import_state,'') IN ('imported','matched_existing')
             AND COALESCE(tx.import_state,'') IN ('imported_provento','matched_existing')
             AND UPPER(pe.ticker)=?
             AND UPPER(tx.ticker)=UPPER(pe.ticker)
             AND date(pe.event_date) BETWEEN date(?,'-1 day') AND date(?,'+1 day')
             AND date(tx.transaction_date)=date(pe.event_date)
           ORDER BY ABS(julianday(pe.event_date)-julianday(?)),pe.external_id""",
        (symbol, day, day, day)
    ).fetchall()
    expected_category = _normalize_provento_category(event_type, symbol)
    expected_record_date = _api_date(record_date)
    for raw in rows:
        row = dict(raw)
        if not _is_pluggy_income_movement(
            row.get('movement_type'), row.get('description'), row.get('raw_json')
        ):
            continue
        amount_candidates = _pluggy_amount_candidates(row.get('raw_json'), fallback=row.get('amount'))
        if not any(abs(candidate - value) <= _pluggy_match_tolerance(value)
                   for candidate in amount_candidates):
            continue
        confirmed_category = _normalize_provento_category(
            row.get('movement_type'), symbol, row.get('description'), row.get('raw_json')
        )
        if expected_category and confirmed_category and expected_category != confirmed_category:
            continue
        confirmed_record_date = _pluggy_record_date(row.get('raw_json'))
        if expected_record_date and confirmed_record_date and expected_record_date != confirmed_record_date:
            continue
        if expected_category and not confirmed_category:
            ambiguous = False
            for candidate_amount in amount_candidates:
                competing = db().execute(
                    """SELECT tipo_evento,data_com FROM proventos_api
                       WHERE UPPER(ticker)=?
                         AND date(data_pagamento) BETWEEN date(?,'-1 day') AND date(?,'+1 day')
                         AND ABS(COALESCE(valor_total,0)-?)<=?""",
                    (symbol, day, day, candidate_amount, _pluggy_match_tolerance(candidate_amount))
                ).fetchall()
                for competing_row in competing:
                    competing_category = _normalize_provento_category(competing_row['tipo_evento'], symbol)
                    if not competing_category or competing_category == expected_category:
                        continue
                    competing_record_date = _api_date(competing_row['data_com'])
                    if confirmed_record_date and competing_record_date and confirmed_record_date != competing_record_date:
                        continue
                    ambiguous = True
                    break
                if ambiguous:
                    break
            if ambiguous:
                continue
        return True
    return False


def _mark_matching_api_forecast_paid(external_id, ticker, payment_date, amount, movement_type=None,
                                     description='', raw_movement=None, alternate_amounts=None):
    """Mark one forecast only after its exact Pluggy credit is persisted and linked."""
    external_id = str(external_id or '').strip()
    symbol = str(ticker or '').strip().upper()
    day = _api_date(payment_date)
    if not external_id:
        return 0
    persisted = db().execute(
        """SELECT pe.ticker,pe.event_date,pe.amount,pe.import_state,pe.target_id,
                  tx.ticker AS transaction_ticker,tx.transaction_date,tx.amount AS transaction_amount,
                  tx.movement_type,tx.description,tx.raw_json,
                  tx.import_state AS transaction_state,p.ticker AS target_ticker
           FROM pluggy_imported_events pe
           JOIN pluggy_investment_transactions tx ON tx.transaction_id=pe.external_id
           JOIN proventos p ON p.id=pe.target_id
           WHERE pe.external_id=? AND pe.event_type='provento'
             AND pe.target_id IS NOT NULL
             AND COALESCE(pe.import_state,'') IN ('imported','matched_existing')
             AND COALESCE(tx.import_state,'') IN ('imported_provento','matched_existing')
             AND UPPER(pe.ticker)=UPPER(tx.ticker)
             AND UPPER(pe.ticker)=UPPER(p.ticker)
             AND date(pe.event_date)=date(tx.transaction_date)""",
        (external_id,)
    ).fetchone()
    if not persisted:
        return 0
    persisted_row = dict(persisted)
    if not _is_pluggy_income_movement(
        persisted_row.get('movement_type'), persisted_row.get('description'), persisted_row.get('raw_json')
    ):
        return 0
    if str(persisted_row.get('ticker') or '').strip().upper() != symbol:
        return 0
    if not day or _api_date(persisted_row.get('event_date')) == '' or abs(
        (date.fromisoformat(day) - date.fromisoformat(_api_date(persisted_row.get('event_date')))).days
    ) > 1:
        return 0
    try:
        value = float(amount or 0)
    except (TypeError, ValueError):
        return 0
    if not symbol or not day or not math.isfinite(value) or value <= 0:
        return 0
    rows = db().execute(
        """SELECT event_key,tipo_evento,data_com,data_pagamento,valor_total
           FROM proventos_api
           WHERE UPPER(ticker)=?
             AND date(data_pagamento) BETWEEN date(?,'-1 day') AND date(?,'+1 day')
             AND status<>'Pago'""",
        (symbol, day, day)
    ).fetchall()
    # Use the persisted Pluggy row as the source of truth, not only the
    # request payload that triggered this helper.
    persisted_raw = persisted_row.get('raw_json') or '{}'
    confirmed_category = _normalize_provento_category(
        persisted_row.get('movement_type'), symbol, persisted_row.get('description'), persisted_row.get('raw_json')
    )
    confirmed_record_date = _pluggy_record_date(persisted_raw)
    amount_candidates = _pluggy_amount_candidates(
        persisted_raw, fallback=persisted_row.get('transaction_amount')
    )
    for persisted_amount in (persisted_row.get('amount'), persisted_row.get('transaction_amount')):
        try:
            candidate_amount = abs(float(persisted_amount))
        except (TypeError, ValueError):
            continue
        if math.isfinite(candidate_amount) and candidate_amount > 0 and all(
            abs(candidate_amount - existing) > 0.000001 for existing in amount_candidates
        ):
            amount_candidates.append(candidate_amount)
    for alternate in alternate_amounts or []:
        try:
            candidate_amount = abs(float(alternate))
        except (TypeError, ValueError):
            continue
        if math.isfinite(candidate_amount) and candidate_amount > 0 and all(
            abs(candidate_amount - existing) > 0.000001 for existing in amount_candidates
        ):
            amount_candidates.append(candidate_amount)
    if not amount_candidates:
        amount_candidates = [value]
    candidates = []
    for raw in rows:
        row = dict(raw)
        try:
            forecast_amount = float(row.get('valor_total') or 0)
        except (TypeError, ValueError):
            continue
        amount_difference = min(abs(forecast_amount - candidate) for candidate in amount_candidates)
        if not math.isfinite(forecast_amount) or amount_difference > _pluggy_match_tolerance(forecast_amount):
            continue
        forecast_category = _normalize_provento_category(row.get('tipo_evento'), symbol)
        if forecast_category and confirmed_category and forecast_category != confirmed_category:
            continue
        forecast_record_date = _api_date(row.get('data_com'))
        if forecast_record_date and confirmed_record_date and forecast_record_date != confirmed_record_date:
            continue
        forecast_day = _api_date(row.get('data_pagamento'))
        try:
            date_distance = abs((date.fromisoformat(forecast_day) - date.fromisoformat(day)).days)
        except (TypeError, ValueError):
            date_distance = 99
        score = (date_distance, amount_difference, 0 if forecast_category == confirmed_category and forecast_category else 1)
        candidates.append((score, str(row.get('event_key') or '')))
    if not candidates:
        return 0
    if not confirmed_category:
        matching_categories = set()
        for raw in rows:
            row = dict(raw)
            try:
                forecast_amount = float(row.get('valor_total') or 0)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(forecast_amount) or min(
                (abs(forecast_amount - candidate) for candidate in amount_candidates), default=float('inf')
            ) > _pluggy_match_tolerance(forecast_amount):
                continue
            forecast_record_date = _api_date(row.get('data_com'))
            if confirmed_record_date and forecast_record_date and confirmed_record_date != forecast_record_date:
                continue
            category = _normalize_provento_category(row.get('tipo_evento'), symbol)
            if category:
                matching_categories.add(category)
        if len(matching_categories) > 1:
            return 0
    candidates.sort(key=lambda item: item[0])
    best_key = candidates[0][1]
    if not best_key:
        return 0
    cursor = db().execute("UPDATE proventos_api SET status='Pago' WHERE event_key=?", (best_key,))
    return int(cursor.rowcount or 0)


def sync_brapi_proventos(force=False, quote_items=None, active_items=None):
    """Synchronize announced distributions for current and historically held market assets."""
    now_ts = time.time()
    if active_items is None:
        try:
            active_items = (carteira().json or {}).get('itens', [])
        except Exception:
            active_items = []
    # Current holdings plus the full known asset universe. Sold assets can
    # still have payments announced for a record date when they were owned.
    types = _asset_type_map()
    for item in (active_items or []):
        symbol = str(item.get('ticker') or '').strip().upper()
        if symbol:
            types[symbol] = str(item.get('tipo') or types.get(symbol) or 'outros').lower()
    for item in (quote_items or []):
        symbol = str(item.get('ticker') or '').strip().upper()
        if symbol:
            types[symbol] = str(item.get('tipo') or types.get(symbol) or 'outros').lower()
    signature = tuple(sorted(types.items()))
    if (not force and _proventos_sync_cache().get('result')
            and _proventos_sync_cache().get('signature') == signature
            and now_ts - _proventos_sync_cache()['time'] < PROVENTOS_SYNC_TTL):
        return _proventos_sync_cache()['result']

    if not types:
        result = {'ok': True, 'importados': 0, 'ignorados': 0, 'erros': [], 'mensagem': 'Carteira sem posições: consulta de proventos pausada; os registros históricos foram preservados.'}
        _proventos_sync_cache().update(time=now_ts, result=result, signature=signature)
        return result

    # O intervalo começa no primeiro registro conhecido. Quando só existe saldo-base,
    # não presumimos que a posição já existia antes da fotografia.
    first_dates = [str(row['data'])[:10] for row in db().execute("SELECT data FROM operacoes WHERE status='executada'").fetchall() if row['data']]
    snapshot = snapshot_date_for()
    history_floor = (datetime.now(TZ).date() - timedelta(days=365)).isoformat()
    # Inclui pelo menos 12 meses de eventos, mesmo quando a primeira operação
    # cadastrada é recente ou o histórico foi importado como saldo-base.
    date_candidates = first_dates + ([snapshot] if snapshot else []) + [history_floor]
    start_date = min(date_candidates) if date_candidates else history_floor
    stock_types = {'acao', 'ações', 'bdr', 'etf', 'etfs', 'unit', 'indice', 'stocks', 'stock', 'internacional', 'etf_internacional'}
    stock_symbols = sorted(symbol for symbol, kind in types.items() if kind in stock_types)
    fii_symbols = sorted(symbol for symbol, kind in types.items() if kind in {'fii', 'fiis', 'fundo_imobiliario', 'fundos_imobiliarios'})

    # Sem token, evita enviar lotes com tickers protegidos. O sandbox da brapi documenta
    # apenas MXRF11/HGLG11 para FIIs; as ações são sincronizadas quando o endpoint autorizar.
    if not _brapi_token():
        fii_symbols = [symbol for symbol in fii_symbols if symbol in {'MXRF11', 'HGLG11'}]
        stock_symbols = [symbol for symbol in stock_symbols if symbol in {'PETR4', 'MGLU3', 'VALE3', 'ITUB4'}]

    fetched, errors = [], []
    stock_events, stock_errors = _fetch_brapi_dividend_events('acao', stock_symbols, start_date)
    fii_events, fii_errors = _fetch_brapi_dividend_events('fii', fii_symbols, start_date)
    fetched.extend((event, 'fii') for event in fii_events)
    fetched.extend((event, 'acao') for event in stock_events)
    errors.extend(stock_errors + fii_errors)

    # Complementa tickers com recebimentos Pluggy que ainda não têm data-com,
    # quantidade, valor unitário ou categoria JCP/DIVIDENDO identificável.
    # As consultas são sequenciais e usam cache persistente de 24h.
    missing_distribution_tickers = set()
    try:
        for receipt in _received_proventos_records():
            ticker = str(receipt.get('ticker') or '').strip().upper()
            if not ticker:
                continue
            quantity = finite_number(receipt.get('quantidade'))
            unit_value = finite_number(receipt.get('valor_por_ativo'))
            # Always refresh from Investidor10 when the displayed details still
            # come only from Pluggy/secondary data. Generic INTEREST may remain
            # "PROVENTO" by design; that ambiguity must not trigger category guessing.
            official_source_missing = (
                str(receipt.get('fonte_detalhes') or '').strip().casefold() != 'investidor10'
            )
            if (official_source_missing
                    or not _api_date(receipt.get('data_com'))
                    or quantity is None or quantity <= 0
                    or unit_value is None or unit_value <= 0):
                missing_distribution_tickers.add(ticker)
    except Exception as exc:
        app.logger.debug(
            'Não foi possível identificar os tickers com detalhes de proventos ausentes: %s',
            safe_error_text(exc, 120)
        )

    investidor10_count = 0
    for ticker in sorted(missing_distribution_tickers):
        asset_kind = types.get(ticker, 'outros')
        history, history_error = _fetch_investidor10_provento_history(ticker, asset_kind)
        if history_error:
            app.logger.debug(
                'Histórico complementar de proventos indisponível para %s: %s',
                ticker, safe_error_text(history_error, 140)
            )
        for event in history:
            fetched.append((event, 'fii' if asset_kind in ('fii', 'fiis') else 'acao'))
            investidor10_count += 1

    # Fallback compatível com a cotação v1 usada pela versão estável: ela ainda
    # pode trazer eventos em dividendsData.cashDividends quando o endpoint v2
    # não está habilitado/coberto para determinado ticker. A data-com continua
    # obrigatória; não se presume elegibilidade usando exDate ou data atual.
    if quote_items is None:
        try:
            quote_items = carteira().json.get('itens', [])
        except Exception:
            quote_items = []
    # O fallback também consulta tickers que já foram vendidos: eles continuam
    # tendo histórico de proventos, mesmo sem posição atual na carteira.
    quote_symbols = set(types)
    quote_symbols.update(str(item.get('ticker') or '').upper() for item in (quote_items or []))
    active_quote_symbols = {str(item.get('ticker') or '').strip().upper()
                            for item in (active_items or []) if str(item.get('ticker') or '').strip()}
    for ticker in sorted(symbol for symbol in quote_symbols if symbol):
        kind = types.get(ticker, 'outros')
        if kind not in stock_types and kind not in {'fii', 'fiis', 'fundo_imobiliario', 'fundos_imobiliarios'}:
            continue
        # Current holdings may refresh their quote. Sold assets use local cache
        # only here; historical dividend endpoints above remain authoritative,
        # avoiding one extra live quote request per previously-held ticker.
        quote = cotacao(ticker) if ticker in active_quote_symbols else cotacao_cacheada(ticker)
        for event in ((quote.get('dividendsData') or {}).get('cashDividends') or []):
            fetched.append(({**event, 'symbol': ticker}, 'fii' if kind in {'fii','fiis','fundo_imobiliario','fundos_imobiliarios'} else 'acao'))

    imported = ignored = 0
    conn = db()
    reconciliation = {}
    for event, source_type in fetched:
        ticker = str(event.get('symbol') or event.get('requestedSymbol') or '').strip().upper()
        if not ticker or ticker not in types:
            ignored += 1
            continue
        official_record_date = _api_date(event.get('lastDatePrior'))
        payment_date = _api_date(event.get('paymentDate'))
        ex_date = _api_date(event.get('exDate'))
        approved_date = _api_date(event.get('approvedOn'))
        # lastDatePrior é a data-com oficial. Se a fonte legada não a trouxer,
        # a véspera do exDate é usada apenas como estimativa e fica sinalizada.
        record_date = official_record_date
        estimated_date = False
        if not record_date and ex_date:
            try:
                record_date = previous_b3_session(date.fromisoformat(ex_date)).isoformat()
                estimated_date = True
            except ValueError:
                record_date = ''
        try:
            rate = float(event.get('rawRate') or event.get('rate') or event.get('value') or 0)
        except (TypeError, ValueError):
            rate = 0
        if rate <= 0:
            ignored += 1
            continue
        is_investidor10_event = str(event.get('source') or '').strip().casefold() == 'investidor10'
        try:
            if record_date:
                qty, quantity_method = position_quantity_on_date_details(ticker, record_date)
            else:
                current_row = next((item for item in (quote_items or []) if str(item.get('ticker') or '').upper() == ticker), None)
                qty = float((current_row or {}).get('quantidade') or posicao(ticker)[0])
                quantity_method = 'posição atual (data-com ausente na fonte)'
        except Exception:
            qty, quantity_method = 0.0, 'quantidade indisponível'
        if qty <= 1e-8 and not is_investidor10_event:
            ignored += 1
            continue
        # Preserve Investidor10's official event date and unit value even when
        # the local trade history cannot yet establish the position quantity.
        # The paid Pluggy receipt can reconcile that quantity independently.
        total = round(qty * rate, 2) if qty > 1e-8 else 0.0
        if total <= 0 and not (is_investidor10_event and record_date and payment_date):
            ignored += 1
            continue
        raw_label = str(event.get('label') or event.get('type') or '').strip().upper()
        label = _normalize_provento_category(raw_label, ticker) or ('RENDIMENTO' if source_type == 'fii' else 'DIVIDENDO')
        if label == 'AMORTIZACAO':
            ignored += 1
            continue
        # Primeiro grava todas as previsões como pendentes. A reconciliação
        # acontece depois do lote completo, permitindo detectar categorias
        # ambíguas entre eventos com mesmo ticker/data/valor.
        status = 'A receber'
        # Data de pagamento pode ser corrigida pela fonte; não faz parte da chave.
        event_anchor = record_date or payment_date or approved_date or 'sem-data'
        event_key = '|'.join((ticker, label, event_anchor, f'{rate:.10f}'))
        remarks_parts = [str(event.get('remarks') or '').strip()]
        if is_investidor10_event:
            remarks_parts.append('Fonte oficial do evento e do valor por ativo: Investidor10.')
            if qty <= 1e-8:
                remarks_parts.append('Quantidade pendente de reconciliação com o recebimento confirmado da Pluggy.')
        if estimated_date:
            remarks_parts.append('Data-com estimada pela véspera do exDate; confira o informe oficial.')
        if quantity_method.startswith('reconstruída'):
            remarks_parts.append('Quantidade reconstruída a partir do saldo-base; depende da completude das operações cadastradas.')
        elif quantity_method.startswith('posição atual'):
            remarks_parts.append('Quantidade estimada pela posição atual, pois a fonte não informou data-com.')
        remarks_text = ' '.join(part for part in remarks_parts if part)
        conn.execute('''
          INSERT INTO proventos_api (event_key,ticker,tipo_ativo,tipo_evento,data_aprovacao,data_com,data_ex,data_pagamento,valor_por_ativo,quantidade,valor_total,status,remarks,sincronizado_em)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(event_key) DO UPDATE SET
            tipo_ativo=excluded.tipo_ativo,tipo_evento=excluded.tipo_evento,data_aprovacao=excluded.data_aprovacao,
            data_ex=excluded.data_ex,data_pagamento=excluded.data_pagamento,
            valor_por_ativo=CASE WHEN excluded.valor_por_ativo>0 THEN excluded.valor_por_ativo ELSE proventos_api.valor_por_ativo END,
            quantidade=CASE WHEN excluded.quantidade>0 THEN excluded.quantidade ELSE proventos_api.quantidade END,
            valor_total=CASE WHEN excluded.valor_total>0 THEN excluded.valor_total ELSE proventos_api.valor_total END,
            status=excluded.status,
            remarks=CASE WHEN excluded.remarks<>'' THEN excluded.remarks ELSE proventos_api.remarks END,
            sincronizado_em=excluded.sincronizado_em
        ''', (event_key,ticker,types[ticker],label,approved_date,record_date,ex_date,payment_date,rate,qty,total,status,remarks_text,datetime.now(TZ).isoformat(timespec='seconds')))
        imported += 1
        reconciliation[event_key] = (ticker, payment_date, total, label, record_date)

    for event_key, (ticker, payment_date, total, label, record_date) in reconciliation.items():
        status = 'Pago' if _pluggy_confirmed_provento_exists(
            ticker, payment_date, total, event_type=label, record_date=record_date
        ) else 'A receber'
        conn.execute('UPDATE proventos_api SET status=? WHERE event_key=?', (status, event_key))

    conn.execute('INSERT INTO integracao_estado(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor',
                 ('brapi_proventos_ultima_sincronizacao', datetime.now(TZ).isoformat(timespec='seconds')))
    conn.commit()
    result = {
        'ok': not errors, 'importados': imported, 'ignorados': ignored, 'erros': [safe_error_text(error, 120) for error in errors],
        'mensagem': (
            f'{imported} evento(s) elegível(is) sincronizado(s), incluindo {investidor10_count} registro(s) histórico(s) complementar(es) do Investidor10.'
            if imported else
            'Nenhum evento elegível retornado para os ativos cadastrados. Verifique cobertura das fontes de mercado.'
        ),
        'historico_complementar_investidor10': investidor10_count,
        'ultima_sincronizacao': datetime.now(TZ).isoformat(timespec='minutes')
    }
    _proventos_sync_cache().update(time=now_ts, result=result, signature=signature)
    return result



def _proventos_sync_signature(quote_items=None, active_items=None):
    """Stable signature for the asset universe used by the dividend sync."""
    types = _asset_type_map()
    for item in list(active_items or []) + list(quote_items or []):
        ticker = str(item.get('ticker') or '').strip().upper()
        if ticker:
            types[ticker] = str(item.get('tipo') or types.get(ticker) or 'outros').lower()
    return tuple(sorted(types.items()))


def _proventos_sync_persist_state():
    """Persist the active and pending proventos jobs before returning to HTTP."""
    state = _proventos_sync_state()
    current_inputs = state.get('inputs') if isinstance(state.get('inputs'), dict) else {}
    pending = _proventos_sync_pending() if isinstance(_proventos_sync_pending(), dict) else None
    db().execute(
      'INSERT INTO proventos_sync_queue_state '
      '(id,status,signature,inputs_json,pending_signature,pending_inputs_json,result_json,error,updated_at) '
      'VALUES(1,?,?,?,?,?,?,?,?) '
      'ON CONFLICT(id) DO UPDATE SET '
      'status=excluded.status,signature=excluded.signature,inputs_json=excluded.inputs_json,'
      'pending_signature=excluded.pending_signature,pending_inputs_json=excluded.pending_inputs_json,'
      'result_json=excluded.result_json,error=excluded.error,updated_at=excluded.updated_at',
      (
        str(state.get('status') or 'idle'),
        str(state.get('signature') or ''),
        json.dumps(current_inputs, ensure_ascii=False, separators=(',', ':')),
        str(state.get('pending_signature') or ''),
        json.dumps(pending.get('inputs', {}), ensure_ascii=False, separators=(',', ':')) if pending else '{}',
        json.dumps(state.get('result') or {}, ensure_ascii=False, separators=(',', ':'), default=str),
        str(state.get('error') or '')[:1000],
        str(state.get('updated_at') or datetime.now(TZ).isoformat(timespec='seconds')),
      )
    )
    db().commit()


def _start_proventos_sync_worker(inputs, signature):
    """Start exactly one in-process worker after its job has been persisted."""
    context = contextvars.copy_context()
    thread = threading.Thread(
        target=lambda: context.run(_proventos_sync_worker, inputs, signature),
        name='proventos-api-sync', daemon=True
    )
    thread.start()
    return thread


def _proventos_sync_worker(inputs, signature):
    """Run durable queued jobs serially; unfinished jobs are recovered at startup."""
    current_inputs = inputs
    current_signature = signature
    while True:
        result = None
        error = None
        try:
            with app.app_context():
                result = sync_brapi_proventos(**current_inputs)
        except Exception as exc:
            error = safe_error_text(exc, 300)
            app.logger.exception('Falha na sincronização de proventos em segundo plano')

        with PROVENTOS_SYNC_LOCK:
            if error:
                _proventos_sync_state().update({
                    'status': 'failed', 'signature': current_signature,
                    'inputs': current_inputs, 'result': None, 'error': error,
                    'updated_at': datetime.now(TZ).isoformat(timespec='seconds')
                })
            else:
                _proventos_sync_state().update({
                    'status': 'completed', 'signature': current_signature,
                    'inputs': current_inputs, 'result': result or {}, 'error': '',
                    'updated_at': datetime.now(TZ).isoformat(timespec='seconds')
                })

            pending = _proventos_sync_pending()
            _set_proventos_sync_pending(None)
            if not pending:
                _proventos_sync_state()['pending_signature'] = ''
                try:
                    with app.app_context():
                        _proventos_sync_persist_state()
                except Exception:
                    app.logger.exception('Não foi possível persistir o estado final da sincronização de proventos.')
                return

            current_inputs = pending['inputs']
            current_signature = pending['signature']
            _proventos_sync_state().update({
                'status': 'running', 'signature': current_signature,
                'inputs': current_inputs, 'pending_signature': '',
                'result': None, 'error': '',
                'updated_at': datetime.now(TZ).isoformat(timespec='seconds')
            })
            try:
                with app.app_context():
                    _proventos_sync_persist_state()
            except Exception:
                # Keep the request queued in memory if SQLite is temporarily busy.
                _set_proventos_sync_pending(pending)
                _proventos_sync_state()['pending_signature'] = current_signature
                app.logger.exception('Não foi possível promover a próxima sincronização persistida.')
                return


def _queue_proventos_sync(force=False, quote_items=None, active_items=None):
    """Persist API proventos sync request and start/append to the durable queue."""
    quote_copy = [dict(item) for item in (quote_items or []) if isinstance(item, dict)]
    active_copy = [dict(item) for item in (active_items or []) if isinstance(item, dict)]
    cache_signature = _proventos_sync_signature(quote_copy, active_copy)
    signature = hashlib.sha256(
        json.dumps(cache_signature, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    ).hexdigest()
    inputs = {'force': bool(force), 'quote_items': quote_copy, 'active_items': active_copy}
    now = time.time()

    with PROVENTOS_SYNC_LOCK:
        state = dict(_proventos_sync_state())
        if state.get('status') == 'running':
            if state.get('signature') == signature:
                return {'ok': True, 'status': 'running', 'signature': signature,
                        'mensagem': 'Sincronização de proventos em segundo plano.'}
            if _proventos_sync_pending() and _proventos_sync_pending().get('signature') == signature:
                return {'ok': True, 'status': 'queued', 'signature': signature,
                        'mensagem': 'Atualização de proventos aguardando a execução atual.'}
            _set_proventos_sync_pending({'inputs': inputs, 'signature': signature})
            _proventos_sync_state()['pending_signature'] = signature
            _proventos_sync_state()['updated_at'] = datetime.now(TZ).isoformat(timespec='seconds')
            _proventos_sync_persist_state()
            return {'ok': True, 'status': 'queued', 'signature': signature,
                    'mensagem': 'Atualização de proventos enfileirada e salva para recuperação automática.'}

        if (not force and _proventos_sync_cache().get('result')
                and _proventos_sync_cache().get('signature') == cache_signature
                and now - float(_proventos_sync_cache().get('time') or 0) < PROVENTOS_SYNC_TTL):
            cached_result = dict(_proventos_sync_cache()['result'])
            _proventos_sync_state().update({
                'status': 'completed', 'signature': signature, 'inputs': inputs,
                'result': cached_result, 'error': '',
                'updated_at': datetime.now(TZ).isoformat(timespec='seconds')
            })
            _set_proventos_sync_pending(None)
            _proventos_sync_persist_state()
            return {'ok': True, 'status': 'completed', 'signature': signature, **cached_result}

        _proventos_sync_state().update({
            'status': 'running', 'signature': signature, 'inputs': inputs,
            'pending_signature': '', 'result': None, 'error': '',
            'updated_at': datetime.now(TZ).isoformat(timespec='seconds')
        })
        _set_proventos_sync_pending(None)
        # Persist before starting: an interrupted daemon job is recovered at startup.
        _proventos_sync_persist_state()
        try:
            _start_proventos_sync_worker(inputs, signature)
        except Exception as exc:
            _proventos_sync_state().update({
                'status': 'failed', 'error': safe_error_text(exc, 300),
                'updated_at': datetime.now(TZ).isoformat(timespec='seconds')
            })
            _proventos_sync_persist_state()
            raise
    return {'ok': True, 'status': 'running', 'signature': signature,
            'mensagem': 'Sincronização de proventos iniciada e persistida em segundo plano.'}


def _restore_proventos_sync_queue():
    """Resume a sync interrupted by a container or Gunicorn process restart."""
    with app.app_context():
        row = db().execute('SELECT * FROM proventos_sync_queue_state WHERE id=1').fetchone()
        if not row:
            return False
        record = dict(row)
        status = str(record.get('status') or 'idle')
        try:
            current_inputs = json.loads(record.get('inputs_json') or '{}')
        except (TypeError, ValueError):
            current_inputs = {}
        try:
            pending_inputs = json.loads(record.get('pending_inputs_json') or '{}')
        except (TypeError, ValueError):
            pending_inputs = {}
        if not isinstance(current_inputs, dict):
            current_inputs = {}
        if not isinstance(pending_inputs, dict):
            pending_inputs = {}
        try:
            result = json.loads(record.get('result_json') or '{}')
        except (TypeError, ValueError):
            result = {}
        if not isinstance(result, dict):
            result = {}

        with PROVENTOS_SYNC_LOCK:
            _proventos_sync_state().update({
                'status': status,
                'signature': str(record.get('signature') or ''),
                'pending_signature': str(record.get('pending_signature') or ''),
                'inputs': current_inputs,
                'result': result if status == 'completed' else None,
                'error': str(record.get('error') or ''),
                'updated_at': str(record.get('updated_at') or ''),
            })
            pending_signature = str(record.get('pending_signature') or '')
            _set_proventos_sync_pending(
                {'inputs': pending_inputs, 'signature': pending_signature}
                if pending_signature and pending_inputs else None
            )
            # A persisted running row belongs to the previous process: its daemon
            # thread died at shutdown, so safely retry the idempotent API upsert.
            if status in ('running', 'queued'):
                signature = str(record.get('signature') or '')
                valid_inputs = (
                    bool(signature) and isinstance(current_inputs, dict)
                    and isinstance(current_inputs.get('quote_items', []), list)
                    and isinstance(current_inputs.get('active_items', []), list)
                )
                if not valid_inputs:
                    _proventos_sync_state().update({
                        'status': 'failed',
                        'error': 'Registro persistido da sincronização inválido; solicite uma nova sincronização.',
                        'pending_signature': '',
                        'updated_at': datetime.now(TZ).isoformat(timespec='seconds')
                    })
                    _set_proventos_sync_pending(None)
                    _proventos_sync_persist_state()
                    app.logger.error('Registro persistido de sincronização de proventos inválido; recuperação automática ignorada.')
                    return False
                _proventos_sync_state().update({
                    'status': 'running',
                    'updated_at': datetime.now(TZ).isoformat(timespec='seconds'),
                    'error': '',
                })
                _proventos_sync_persist_state()
                _start_proventos_sync_worker(current_inputs, signature)
                app.logger.info('Sincronização de proventos interrompida recuperada automaticamente após reinicialização.')
                return True
        return False


def _proventos_sync_status(signature=None):
    with PROVENTOS_SYNC_LOCK:
        state = dict(_proventos_sync_state())
        if signature and signature not in (state.get('signature'), state.get('pending_signature')):
            return {'ok': True, 'status': 'superseded', 'mensagem': 'A solicitação foi substituída por uma atualização mais recente.'}
        if signature and signature == state.get('pending_signature'):
            return {'ok': True, 'status': 'queued', 'mensagem': 'Aguardando a sincronização atual.'}
        result = state.get('result') if isinstance(state.get('result'), dict) else {}
        payload = {
            'ok': state.get('status') != 'failed',
            'status': state.get('status'), 'signature': state.get('signature'),
            'updated_at': state.get('updated_at'), 'mensagem': '',
        }
        if state.get('status') == 'failed':
            payload['erro'] = state.get('error') or 'Não foi possível sincronizar os proventos.'
            payload['mensagem'] = payload['erro']
        else:
            payload.update(result)
            if state.get('status') == 'running':
                payload['mensagem'] = 'Sincronização de proventos em andamento.'
            elif state.get('status') == 'queued':
                payload['mensagem'] = 'Sincronização de proventos aguardando execução.'
            elif state.get('status') == 'completed':
                payload['mensagem'] = result.get('mensagem') or 'Histórico de proventos atualizado.'
        return payload


def _is_income_event(event_type):
    return 'AMORTIZA' not in str(event_type or '').upper()


def _is_pluggy_income_movement(movement_type, description='', raw_movement=None):
    """Accept Pluggy income events and explicit descriptions, excluding trades/taxes/amortization.

    Pluggy documents INTEREST as the generic enum for dividends, FII rental
    income, JCP and coupon payments. movementType is only CREDIT/DEBIT direction.
    """
    kind = str(movement_type or '').strip().upper()
    if isinstance(raw_movement, str):
        try:
            raw_movement = json.loads(raw_movement or '{}')
        except (TypeError, ValueError):
            raw_movement = {}
    raw_type = str((raw_movement or {}).get('type') or '').strip().upper() if isinstance(raw_movement, dict) else ''
    legacy_movement_type = str((raw_movement or {}).get('movementType') or '').strip().upper() if isinstance(raw_movement, dict) else ''
    if legacy_movement_type in ('AMORTIZATION', 'AMORTIZACAO'):
        return False
    combined = ' '.join((kind, raw_type, str(description or '')))
    normalized_combined = unicodedata.normalize('NFKD', combined)
    normalized_combined = ''.join(
        character for character in normalized_combined
        if not unicodedata.combining(character)
    ).upper()
    if 'AMORTIZ' in normalized_combined:
        return False
    if kind in ('BUY', 'SELL', 'TAX', 'TRANSFER', 'AMORTIZATION'):
        return False
    if raw_type in ('BUY', 'SELL', 'TAX', 'TRANSFER', 'AMORTIZATION'):
        return False
    income_types = ('INTEREST', 'DIVIDEND', 'INTEREST_ON_EQUITY', 'JCP', 'DISTRIBUTION', 'INCOME')
    if kind in income_types or raw_type in income_types:
        return True
    category = _normalize_provento_category(kind or raw_type, None, description, raw_movement)
    return category in ('JCP', 'DIVIDENDO', 'RENDIMENTO')


def _pluggy_related_income_transactions(ticker, payment_date, amount_candidates,
                                           record_date=None, exclude_transaction_id=None):
    """Search every imported Pluggy investment transaction for a matching income event."""
    symbol = str(ticker or '').strip().upper()
    payment_day = _api_date(payment_date)
    if not symbol or not payment_day:
        return []
    candidates = []
    for raw_amount in amount_candidates or []:
        try:
            number = abs(float(raw_amount))
        except (TypeError, ValueError):
            continue
        if math.isfinite(number) and number > 0 and all(
            abs(number - existing) > 0.000001 for existing in candidates
        ):
            candidates.append(number)
    expected_record_date = _api_date(record_date)
    try:
        rows = db().execute(
            """SELECT transaction_id,transaction_date,movement_type,description,
                      amount,quantity,unit_value,raw_json
               FROM pluggy_investment_transactions
               WHERE UPPER(ticker)=?
                 AND date(transaction_date) BETWEEN date(?,'-1 day') AND date(?,'+1 day')
                 AND COALESCE(import_state,'')<>'fixed_income_ignored'
               ORDER BY ABS(julianday(transaction_date)-julianday(?)),transaction_id""",
            (symbol, payment_day, payment_day, payment_day)
        ).fetchall()
    except Exception:
        return []
    matched = []
    for raw in rows:
        row = dict(raw)
        if exclude_transaction_id and str(row.get('transaction_id') or '') == str(exclude_transaction_id):
            continue
        if not _is_pluggy_income_movement(
            row.get('movement_type'), row.get('description'), row.get('raw_json')
        ):
            continue
        peer_raw = row.get('raw_json') or '{}'
        if isinstance(peer_raw, str):
            try:
                peer_raw = json.loads(peer_raw or '{}')
            except (TypeError, ValueError):
                peer_raw = {}
        if not isinstance(peer_raw, dict):
            peer_raw = {}
        peer_record_date = ''
        for key in ('recordDate', 'lastDatePrior', 'referenceDate'):
            peer_record_date = _api_date(peer_raw.get(key))
            if peer_record_date:
                break
        if expected_record_date and peer_record_date and expected_record_date != peer_record_date:
            continue
        peer_amounts = _pluggy_amount_candidates(peer_raw, fallback=row.get('amount'))
        amount_difference = min(
            (abs(left - right) for left in candidates for right in peer_amounts),
            default=float('inf')
        )
        record_date_match = bool(expected_record_date and peer_record_date == expected_record_date)
        tolerance = _pluggy_match_tolerance(next(iter(candidates), 0.0))
        if amount_difference > tolerance and not record_date_match:
            continue
        try:
            date_distance = abs((
                date.fromisoformat(_api_date(row.get('transaction_date'))) -
                date.fromisoformat(payment_day)
            ).days)
        except (TypeError, ValueError):
            continue
        score = (
            date_distance, 0 if record_date_match else 1,
            amount_difference if math.isfinite(amount_difference) else 0.0
        )
        matched.append((score, row, peer_raw, peer_record_date))
    if not matched:
        return []
    best_score = min(item[0] for item in matched)
    return [
        {'row': row, 'raw': peer_raw, 'record_date': peer_record_date, 'score': score}
        for score, row, peer_raw, peer_record_date in matched if score == best_score
    ]


def _pluggy_infer_provento_category(ticker, payment_date, movement_type='',
                                    description='', raw_movement=None,
                                    receipt_amount=None, transaction_id=None):
    """Infer category from Pluggy descriptions, all imported peers, and unique matched market events."""
    symbol = str(ticker or '').strip().upper()
    payment_day = _api_date(payment_date)
    movement = raw_movement
    if isinstance(movement, str):
        try:
            movement = json.loads(movement or '{}')
        except (TypeError, ValueError):
            movement = {}
    if not isinstance(movement, dict):
        movement = {}
    if not symbol or not payment_day:
        return None

    explicit = _normalize_provento_category(movement_type, symbol, description, movement)
    if explicit in ('JCP', 'DIVIDENDO', 'RENDIMENTO'):
        return explicit

    amounts = _pluggy_amount_candidates(movement, fallback=receipt_amount)
    record_date = ''
    for key in ('recordDate', 'lastDatePrior', 'referenceDate'):
        record_date = _api_date(movement.get(key))
        if record_date:
            break

    # Search all Pluggy imports, including peer rows not linked to this receipt.
    peers = _pluggy_related_income_transactions(
        symbol, payment_day, amounts, record_date=record_date,
        exclude_transaction_id=transaction_id
    )
    peer_categories = {
        _normalize_provento_category(
            item['row'].get('movement_type'), symbol,
            item['row'].get('description'), item.get('raw')
        )
        for item in peers
    }
    peer_categories.discard(None)
    peer_categories.discard('AMORTIZACAO')
    if len(peer_categories) == 1:
        return next(iter(peer_categories))
    if len(peer_categories) > 1:
        return None

    # A specific withholding-tax reconciliation is an auxiliary JCP signal.
    # It is accepted only when the explicit tax equals the gross/net difference.
    if str(movement.get('type') or movement_type).strip().upper() == 'INTEREST':
        asset_kind = str(typesafe_asset_type(symbol) or '').strip().lower()
        expenses = movement.get('expenses') if isinstance(movement.get('expenses'), dict) else {}
        try:
            gross = abs(float(movement.get('grossAmount') or movement.get('amount') or 0))
            net = abs(float(movement.get('netAmount') or 0))
            income_tax = abs(float(expenses.get('incomeTax') or movement.get('incomeTax') or 0))
        except (TypeError, ValueError):
            gross = net = income_tax = 0.0
        if (
            asset_kind in ('acao', 'acoes', 'stock', 'stocks')
            and gross > net > 0 and income_tax > 0
            and math.isfinite(gross) and math.isfinite(net) and math.isfinite(income_tax)
            and abs((gross - net) - income_tax) <= _pluggy_match_tolerance(gross)
        ):
            return 'JCP'

    # A unique payment-date/amount or payment-date/record-date calendar match
    # can distinguish a generic Pluggy INTEREST movement.
    try:
        forecasts = db().execute(
            """SELECT tipo_evento,data_com,data_pagamento,valor_total
               FROM proventos_api
               WHERE UPPER(ticker)=?
                 AND date(data_pagamento) BETWEEN date(?,'-1 day') AND date(?,'+1 day')
               ORDER BY ABS(julianday(data_pagamento)-julianday(?))""",
            (symbol, payment_day, payment_day, payment_day)
        ).fetchall()
    except Exception:
        forecasts = []
    forecast_matches = []
    for raw in forecasts:
        row = dict(raw)
        category = _normalize_provento_category(row.get('tipo_evento'), symbol)
        if category not in ('JCP', 'DIVIDENDO', 'RENDIMENTO'):
            continue
        forecast_day = _api_date(row.get('data_pagamento'))
        forecast_record = _api_date(row.get('data_com'))
        try:
            date_distance = abs((
                date.fromisoformat(forecast_day) - date.fromisoformat(payment_day)
            ).days)
            forecast_total = abs(float(row.get('valor_total') or 0))
        except (TypeError, ValueError):
            continue
        if record_date and forecast_record and record_date != forecast_record:
            continue
        amount_difference = min(
            (abs(forecast_total - candidate) for candidate in amounts),
            default=float('inf')
        )
        record_match = bool(record_date and forecast_record == record_date)
        if amount_difference > _pluggy_match_tolerance(forecast_total) and not record_match:
            continue
        score = (
            date_distance, 0 if record_match else 1,
            amount_difference if math.isfinite(amount_difference) else 0.0
        )
        forecast_matches.append((score, category))
    if forecast_matches:
        best_score = min(item[0] for item in forecast_matches)
        categories = {category for score, category in forecast_matches if score == best_score}
        if len(categories) == 1:
            return next(iter(categories))
        if len(categories) > 1:
            return None

    if typesafe_asset_type(symbol) == 'fii' and str(
        movement.get('type') or movement_type
    ).upper() == 'INTEREST':
        return 'RENDIMENTO'
    return None


def _pluggy_received_provento_details(ticker, payment_date, event_type, raw_movement,
                                      receipt_amount, transaction_id=None):
    """Recover record date and per-unit details only from matching source records.

    A confirmed Pluggy credit is reconciled with the corresponding announced
    event using ticker, payment date, category, record date and gross/net values.
    When no unique forecast is available, explicit Pluggy quantity/value fields
    are accepted only if their product reconciles with a persisted transaction
    amount. A quantity reconstructed from the position ledger is marked as an
    estimate in remarks.
    """
    symbol = str(ticker or '').strip().upper()
    payment_day = _api_date(payment_date)
    if not symbol or not payment_day:
        return {'data_com': None, 'quantidade': None, 'valor_por_ativo': None, 'remarks': ''}

    movement = raw_movement
    if isinstance(movement, str):
        try:
            movement = json.loads(movement or '{}')
        except (TypeError, ValueError):
            movement = {}
    if not isinstance(movement, dict):
        movement = {}

    record_date = ''
    estimated_record_date = False
    for key in ('recordDate', 'lastDatePrior', 'referenceDate'):
        record_date = _api_date(movement.get(key))
        if record_date:
            break
    if not record_date:
        ex_date = _api_date(movement.get('exDate'))
        if ex_date:
            try:
                record_date = previous_b3_session(date.fromisoformat(ex_date)).isoformat()
                estimated_record_date = True
            except (TypeError, ValueError):
                record_date = ''

    amount_candidates = _pluggy_amount_candidates(movement, fallback=receipt_amount)
    try:
        fallback_amount = abs(float(receipt_amount or 0))
    except (TypeError, ValueError):
        fallback_amount = 0.0
    if math.isfinite(fallback_amount) and fallback_amount > 0 and all(
        abs(fallback_amount - item) > 0.000001 for item in amount_candidates
    ):
        amount_candidates.append(fallback_amount)

    peer_rows = _pluggy_related_income_transactions(
        symbol, payment_day, amount_candidates,
        record_date=record_date, exclude_transaction_id=transaction_id
    )
    if not record_date:
        peer_record_dates = {
            item.get('record_date') for item in peer_rows if item.get('record_date')
        }
        if len(peer_record_dates) == 1:
            record_date = next(iter(peer_record_dates))

    expected_category = _normalize_provento_category(event_type, symbol)
    forecasts = db().execute(
        """SELECT event_key,tipo_evento,data_com,data_pagamento,valor_por_ativo,
                  quantidade,valor_total,remarks
           FROM proventos_api
           WHERE UPPER(ticker)=?
             AND (
               date(data_pagamento) BETWEEN date(?,'-7 day') AND date(?,'+7 day')
               OR (?<>'' AND date(data_com)=date(?))
             )
           ORDER BY ABS(julianday(data_pagamento)-julianday(?)),event_key""",
        (symbol, payment_day, payment_day, record_date, record_date, payment_day)
    ).fetchall()

    matched = []
    metadata_matches = []
    for raw in forecasts:
        forecast = dict(raw)
        try:
            total = abs(float(forecast.get('valor_total') or 0))
        except (TypeError, ValueError):
            total = 0.0
        if not math.isfinite(total) or total < 0:
            continue

        forecast_category = _normalize_provento_category(
            forecast.get('tipo_evento'), symbol
        )
        if expected_category and forecast_category and expected_category != forecast_category:
            continue
        source_note = str(forecast.get('remarks') or '').casefold()
        is_investidor10_event = 'investidor10' in source_note
        forecast_record_date = _api_date(forecast.get('data_com'))
        # Investidor10 is the authoritative source for the event date. A stale
        # Pluggy recordDate must not block an otherwise matching official event.
        if (
            record_date and forecast_record_date and record_date != forecast_record_date
            and not is_investidor10_event
        ):
            continue
        forecast_payment_date = _api_date(forecast.get('data_pagamento'))
        try:
            date_distance = abs((
                date.fromisoformat(forecast_payment_date) -
                date.fromisoformat(payment_day)
            ).days)
        except (TypeError, ValueError):
            continue

        amount_difference = (
            min(abs(total - candidate) for candidate in amount_candidates)
            if total > 0 and amount_candidates else float('inf')
        )
        # Prefer Investidor10 over secondary calendar data when both describe
        # the same cash event. Amount proximity and payment-date distance then
        # disambiguate multiple events without inferring a generic INTEREST type.
        score = (
            0 if is_investidor10_event else 1,
            amount_difference,
            date_distance,
            0 if expected_category and forecast_category == expected_category else 1
        )
        if amount_difference <= _pluggy_match_tolerance(total):
            matched.append((score, forecast))
            continue

        # A unique official Investidor10 event can still supply the record date
        # and unit rate when the saved calendar total was built from an outdated
        # position quantity. The confirmed Pluggy amount is used for quantity.
        try:
            forecast_rate = float(forecast.get('valor_por_ativo') or 0)
        except (TypeError, ValueError):
            forecast_rate = 0.0
        if is_investidor10_event and math.isfinite(forecast_rate) and forecast_rate > 0:
            metadata_score = (
                0 if record_date and forecast_record_date == record_date else 1,
                date_distance
            )
            metadata_matches.append((metadata_score, forecast))

    forecast = None
    selected_matches = matched
    if not selected_matches and metadata_matches:
        nearest_score = min(item[0] for item in metadata_matches)
        nearest = [item for item in metadata_matches if item[0] == nearest_score]
        # Multiple equally-close events are safe only when the official record
        # date, category and per-unit value agree.
        signatures = set()
        for _, row in nearest:
            try:
                rate_value = float(row.get('valor_por_ativo') or 0)
            except (TypeError, ValueError):
                rate_value = 0.0
            signatures.add((
                _api_date(row.get('data_com')),
                _normalize_provento_category(row.get('tipo_evento'), symbol) if expected_category else '',
                round(rate_value, 8) if math.isfinite(rate_value) else 0.0
            ))
        if len(signatures) == 1:
            selected_matches = nearest

    if selected_matches:
        selected_matches.sort(key=lambda item: item[0])
        best_score = selected_matches[0][0]
        best = [item[1] for item in selected_matches if item[0] == best_score]
        # Do not pick arbitrarily when equally good events disagree on the
        # record date, quantity or per-unit value.
        distribution_signatures = set()
        for row in best:
            try:
                quantity_value = float(row.get('quantidade') or 0)
            except (TypeError, ValueError):
                quantity_value = 0.0
            try:
                rate_value = float(row.get('valor_por_ativo') or 0)
            except (TypeError, ValueError):
                rate_value = 0.0
            distribution_signatures.add((
                _api_date(row.get('data_com')),
                round(quantity_value, 8) if math.isfinite(quantity_value) else 0.0,
                round(rate_value, 8) if math.isfinite(rate_value) else 0.0
            ))
        if len(distribution_signatures) == 1:
            forecast = best[0]

    remarks = str((forecast or {}).get('remarks') or '').strip()
    is_investidor10_forecast = 'investidor10' in remarks.casefold()
    if forecast and _api_date(forecast.get('data_com')):
        record_date = _api_date(forecast.get('data_com'))

    quantity = None
    unit_value = None
    if forecast:
        try:
            candidate_quantity = float(forecast.get('quantidade') or 0)
            if math.isfinite(candidate_quantity) and candidate_quantity > 0:
                quantity = candidate_quantity
        except (TypeError, ValueError):
            pass
        try:
            candidate_rate = float(forecast.get('valor_por_ativo') or 0)
            if math.isfinite(candidate_rate) and candidate_rate > 0:
                unit_value = candidate_rate
        except (TypeError, ValueError):
            pass

    # Pluggy persists the movement's quantity and unit value separately.
    # Accept the pair only when quantity × unit value matches an amount explicitly
    # returned by the provider (gross or net), within the existing cent tolerance.
    try:
        raw_quantity = abs(float(movement.get('quantity') or 0))
        raw_unit_value = abs(float(movement.get('value') or 0))
    except (TypeError, ValueError):
        raw_quantity = raw_unit_value = 0.0
    if (
        raw_quantity > 0 and raw_unit_value > 0
        and math.isfinite(raw_quantity) and math.isfinite(raw_unit_value)
        and amount_candidates
        and any(
            abs(raw_quantity * raw_unit_value - candidate) <= _pluggy_match_tolerance(candidate)
            for candidate in amount_candidates
        )
    ):
        if quantity is None:
            quantity = raw_quantity
        if unit_value is None:
            unit_value = raw_unit_value

    # Reuse details from an equivalent Pluggy import only when its
    # quantity × unit value reconciles with this receipt.
    peer_pairs = set()
    for item in peer_rows:
        peer_raw = item.get('raw') if isinstance(item.get('raw'), dict) else {}
        try:
            peer_quantity = abs(float(peer_raw.get('quantity') or item['row'].get('quantity') or 0))
            peer_unit_value = abs(float(peer_raw.get('value') or item['row'].get('unit_value') or 0))
        except (TypeError, ValueError):
            continue
        if (
            peer_quantity > 0 and peer_unit_value > 0
            and math.isfinite(peer_quantity) and math.isfinite(peer_unit_value)
            and amount_candidates and any(
                abs(peer_quantity * peer_unit_value - candidate) <= _pluggy_match_tolerance(candidate)
                for candidate in amount_candidates
            )
        ):
            peer_pairs.add((round(peer_quantity, 8), round(peer_unit_value, 8)))
    if len(peer_pairs) == 1:
        peer_quantity, peer_unit_value = next(iter(peer_pairs))
        if quantity is None:
            quantity = peer_quantity
        if unit_value is None:
            unit_value = peer_unit_value
        remarks = (remarks + ' Quantidade e valor por ativo recuperados de outra transação Pluggy equivalente.').strip()

    # When the unit distribution value is known but the position ledger is
    # incomplete, the gross broker credit divided by the official unit value
    # recovers the number of entitled shares/quotas. Prefer Pluggy grossAmount
    # or amount; use the net credit only as a clearly labelled estimate.
    if unit_value is not None and math.isfinite(unit_value) and unit_value > 0:
        gross_total = 0.0
        gross_source = ''
        for key in ('grossAmount', 'amount'):
            try:
                candidate_total = abs(float(movement.get(key) or 0))
            except (TypeError, ValueError):
                candidate_total = 0.0
            if math.isfinite(candidate_total) and candidate_total > 0:
                gross_total = candidate_total
                gross_source = key
                break
        used_net_credit = False
        if gross_total <= 0 and math.isfinite(fallback_amount) and fallback_amount > 0:
            gross_total = fallback_amount
            used_net_credit = True
        if gross_total > 0:
            implied_quantity = gross_total / unit_value
            if math.isfinite(implied_quantity) and implied_quantity > 0:
                implied_total = implied_quantity * unit_value
                if abs(implied_total - gross_total) <= _pluggy_match_tolerance(gross_total):
                    existing_reconciles = (
                        quantity is not None and quantity > 0
                        and abs(quantity * unit_value - gross_total) <= _pluggy_match_tolerance(gross_total)
                    )
                    if is_investidor10_forecast and gross_source:
                        # The official Investidor10 rate is the source of truth.
                        # Recompute instead of preserving a position snapshot that
                        # may differ by less than the cent-level event tolerance.
                        quantity = implied_quantity
                        remarks = (remarks + f' Quantidade reconciliada pelo {gross_source} da Pluggy dividido pelo valor por ativo do Investidor10.').strip()
                    elif not existing_reconciles and (not used_net_credit or quantity is None):
                        quantity = implied_quantity
                        if used_net_credit:
                            remarks = (remarks + ' Quantidade estimada pelo crédito líquido dividido pelo valor unitário; pode divergir em JCP com retenção.').strip()
                        else:
                            remarks = (remarks + f' Quantidade reconciliada pelo {gross_source} da Pluggy dividido pelo valor por ativo.').strip()
                    elif used_net_credit and quantity is not None:
                        # Do not replace a position-derived quantity with a
                        # smaller JCP quantity caused by withholding tax.
                        remarks = (remarks + ' Quantidade preservada pelo histórico de posição; o crédito líquido da Pluggy não representa o valor bruto do provento.').strip()

    if quantity is None and record_date:
        try:
            reconstructed, method = position_quantity_on_date_details(symbol, record_date)
        except Exception:
            reconstructed, method = 0.0, ''
        if math.isfinite(float(reconstructed or 0)) and float(reconstructed or 0) > 0:
            quantity = float(reconstructed)
            if method and ('estimada' in str(method).lower() or 'reconstru' in str(method).lower()):
                remarks = (remarks + ' Quantidade estimada: ' + str(method) + '.').strip()

    if unit_value is None and quantity is not None and quantity > 0 and fallback_amount > 0:
        unit_value = fallback_amount / quantity
        remarks = (remarks + ' Valor por ativo calculado pelo crédito efetivamente recebido dividido pela quantidade.').strip()

    if quantity is not None and math.isfinite(quantity) and quantity > 0:
        remarks = remarks.replace(
            'Quantidade pendente de reconciliação com o recebimento confirmado da Pluggy.',
            ''
        ).strip()
    if estimated_record_date and record_date:
        remarks = (remarks + ' Data-com estimada pela última sessão B3 anterior ao ex-date informado pela Pluggy.').strip()

    details_source = (
        'Investidor10'
        if is_investidor10_forecast and unit_value is not None and unit_value > 0
        else ('Pluggy' if quantity is not None and unit_value is not None else '')
    )
    return {
        'data_com': record_date or None,
        'quantidade': round(quantity, 8) if quantity is not None and math.isfinite(quantity) and quantity > 0 else None,
        'valor_por_ativo': round(unit_value, 8) if unit_value is not None and math.isfinite(unit_value) and unit_value > 0 else None,
        'fonte_detalhes': details_source,
        'remarks': remarks
    }


def _received_proventos_records(active_tickers=None):
    """Return only income receipts backed by imported Pluggy transactions.

    Calendar events from market APIs and manual/B3 records are forecasts, not
    evidence that money reached the brokerage account. A passed payment date or
    an API status label must never promote an event to a received payment.
    Previously confirmed Pluggy receipts remain available in the local ledger
    even when the user later disconnects the integration.
    """
    active_set = None if active_tickers is None else {str(t).upper() for t in active_tickers}
    if active_set is not None and not active_set:
        return []

    sql = """SELECT pe.external_id,pe.event_date AS confirmed_date,pe.amount AS confirmed_amount,
                    pe.ticker AS confirmed_ticker,p.id,p.ticker,p.valor_total,p.data,
                    COALESCE(tx.movement_type,'') AS movement_type,
                    COALESCE(tx.description,'') AS movement_description,
                    COALESCE(tx.amount,0) AS transaction_amount,
                    COALESCE(tx.raw_json,'{}') AS movement_raw
             FROM pluggy_imported_events pe
             JOIN proventos p ON p.id=pe.target_id
             JOIN pluggy_investment_transactions tx ON tx.transaction_id=pe.external_id
             WHERE pe.event_type='provento' AND pe.target_id IS NOT NULL
               AND NULLIF(TRIM(COALESCE(pe.external_id,'')),'') IS NOT NULL
               AND COALESCE(pe.import_state,'') IN ('imported','matched_existing')
               AND COALESCE(tx.import_state,'') IN ('imported_provento','matched_existing')
               AND UPPER(tx.ticker)=UPPER(pe.ticker)
               AND UPPER(p.ticker)=UPPER(pe.ticker)
               AND date(tx.transaction_date)=date(pe.event_date)
             ORDER BY pe.event_date,pe.external_id"""
    rows = db().execute(sql).fetchall()
    records = []
    for raw in rows:
        row = dict(raw)
        ticker = str(row.get('confirmed_ticker') or row.get('ticker') or '').strip().upper()
        if not ticker or (active_set is not None and ticker not in active_set):
            continue
        payment_date = _api_date(row.get('confirmed_date') or row.get('data'))
        if not payment_date:
            continue
        amount = row.get('confirmed_amount')
        try:
            amount = float(amount if amount is not None else row.get('valor_total') or 0)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(amount) or amount <= 0 or not _is_pluggy_income_movement(
            row.get('movement_type'), row.get('movement_description'), row.get('movement_raw')
        ):
            continue

        # The imported-event amount is the value displayed in the receipt
        # ledger. Require it to agree with a value actually present in the
        # persisted Pluggy transaction (gross, amount, net, or stored amount).
        # This protects the dashboard from a stale/corrupted event row linked
        # to a valid transaction ID but carrying an unrelated financial value.
        transaction_amounts = _pluggy_amount_candidates(
            row.get('movement_raw'), fallback=row.get('transaction_amount')
        )
        if not transaction_amounts or not any(
            abs(candidate - amount) <= _pluggy_match_tolerance(amount)
            for candidate in transaction_amounts
        ):
            continue
        try:
            raw_movement_for_amount = row.get('movement_raw')
            if isinstance(raw_movement_for_amount, str):
                raw_movement_for_amount = json.loads(raw_movement_for_amount or '{}')
            net_amount = abs(float(
                raw_movement_for_amount.get('netAmount') or 0
            )) if isinstance(raw_movement_for_amount, dict) else 0.0
        except (TypeError, ValueError, json.JSONDecodeError):
            net_amount = 0.0
        if math.isfinite(net_amount) and net_amount > 0:
            amount = round(net_amount, 2)
        try:
            if date.fromisoformat(payment_date[:10]) > datetime.now(TZ).date():
                continue
        except ValueError:
            continue
        movement_type = str(row.get('movement_type') or '').upper()
        description = str(row.get('movement_description') or '').upper()
        event_type = _pluggy_infer_provento_category(
            ticker, payment_date[:10], movement_type, description,
            row.get('movement_raw'), amount,
            transaction_id=row.get('external_id')
        )
        category_remarks = ''
        if event_type not in ('JCP', 'DIVIDENDO', 'RENDIMENTO'):
            event_type = 'PROVENTO'
            category_remarks = (
                'A Pluggy informou a movimentação como INTEREST, sem distinguir '
                'JCP e dividendo neste registro. Categoria mantida sem suposição.'
            )
        distribution = _pluggy_received_provento_details(
            ticker, payment_date[:10], event_type, row.get('movement_raw'), amount,
            transaction_id=row.get('external_id')
        )
        records.append({
            'ticker': ticker, 'tipo': 'Provento', 'tipo_ativo': typesafe_asset_type(ticker),
            'status': 'Pago', 'data_com': distribution.get('data_com'),
            'data_pagamento': payment_date[:10],
            'quantidade': distribution.get('quantidade'),
            'valor_por_ativo': distribution.get('valor_por_ativo'),
            'valor_total': round(amount, 2),
            'origem': 'Pluggy', 'tipo_evento': event_type,
            'fonte_detalhes': distribution.get('fonte_detalhes') or '',
            'remarks': ' '.join(part for part in (
                distribution.get('remarks') or '', category_remarks
            ) if part),
            'pluggy_transaction_id': str(row.get('external_id') or ''),
            'confirmacao': 'confirmado_por_transacao_pluggy'
        })

    records.sort(key=lambda item: (str(item.get('data_pagamento') or ''), str(item.get('ticker') or ''), str(item.get('pluggy_transaction_id') or '')))
    return records


def _confirmed_received_proventos(records, as_of=None):
    """Keep only valid, date-eligible receipts supplied by the Pluggy ledger."""
    cutoff = as_of or datetime.now(TZ).date()
    confirmed = []
    for raw in records or []:
        row = dict(raw)
        if str(row.get('status') or '').strip().casefold() != 'pago':
            continue
        payment_date = _api_date(row.get('data_pagamento'))
        if not payment_date:
            continue
        try:
            paid_on = date.fromisoformat(payment_date[:10])
        except ValueError:
            continue
        if paid_on > cutoff or not _is_income_event(row.get('tipo_evento')):
            continue
        try:
            amount = float(row.get('valor_total') or 0)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(amount) or amount <= 0:
            continue
        row['data_pagamento'] = paid_on.isoformat()
        row['valor_total'] = round(amount, 2)
        confirmed.append(row)
    return confirmed


def _confirmed_received_proventos_by_month(records, month_keys, as_of=None):
    """Aggregate only Pluggy-confirmed receipt records by month."""
    allowed_months = {str(month) for month in month_keys}
    totals = {}
    for row in _confirmed_received_proventos(records, as_of=as_of):
        month = str(row['data_pagamento'])[:7]
        if month not in allowed_months:
            continue
        totals[month] = totals.get(month, 0.0) + float(row['valor_total'])
    return {month: round(value, 2) for month, value in totals.items()}


def _received_proventos_monthly_average(received_by_month, month_keys):
    """Average 12-month receipts over months that actually had paid income."""
    available_months = []
    for month in month_keys or []:
        try:
            amount = float((received_by_month or {}).get(str(month), 0.0) or 0.0)
        except (TypeError, ValueError):
            amount = 0.0
        if math.isfinite(amount) and amount > 0:
            available_months.append(amount)
    total = round(sum(available_months), 2)
    count = len(available_months)
    return {
        'total': total,
        'months': count,
        'average': round(total / count, 2) if count else 0.0,
    }


def _filter_current_future_proventos(upcoming, as_of=None):
    """Keep only valid unpaid events whose payment date is today or later.

    An elapsed payment date without a matching receipt is not displayed as
    expired and is not counted as a forecast. The source row remains persisted
    in SQLite; only this dashboard projection is excluded.
    """
    today = as_of or datetime.now(TZ).date()
    filtered = []
    for raw in upcoming or []:
        row = dict(raw)
        if str(row.get('status') or '').strip().casefold() != 'a receber':
            continue
        payment_date = _api_date(row.get('data_pagamento'))
        if not payment_date:
            continue
        try:
            paid_on = date.fromisoformat(payment_date[:10])
            amount = float(row.get('valor_total') or 0)
        except (TypeError, ValueError):
            continue
        if paid_on < today:
            continue
        if not math.isfinite(amount) or amount <= 0:
            continue
        if not _is_income_event(row.get('tipo_evento') or row.get('tipo')):
            continue
        row['data_pagamento'] = paid_on.isoformat()
        row['valor_total'] = round(amount, 2)
        row['status'] = 'A receber'
        filtered.append(row)
    return filtered


def _build_proventos_monthly_values(month_keys, received_by_month, upcoming=None, as_of=None):
    """Build monthly totals using receipts and forecasts due today or later."""
    today = as_of or datetime.now(TZ).date()
    allowed_months = {str(month) for month in (month_keys or [])}
    pending_totals = {month: 0.0 for month in allowed_months}

    for raw in upcoming or []:
        row = dict(raw)
        if str(row.get('status') or '').strip().casefold() != 'a receber':
            continue
        payment_date = _api_date(row.get('data_pagamento'))
        if not payment_date or len(payment_date) < 10:
            continue
        try:
            if date.fromisoformat(payment_date[:10]) < today:
                continue
        except ValueError:
            continue
        month = payment_date[:7]
        if month not in allowed_months:
            continue
        if not _is_income_event(row.get('tipo_evento') or row.get('tipo')):
            continue
        try:
            amount = float(row.get('valor_total') or 0)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(amount) or amount <= 0:
            continue
        pending_totals[month] += amount

    monthly_values = []
    for month in month_keys or []:
        month = str(month)
        try:
            received_amount = float((received_by_month or {}).get(month, 0.0) or 0.0)
        except (TypeError, ValueError):
            received_amount = 0.0
        if not math.isfinite(received_amount) or received_amount < 0:
            received_amount = 0.0
        received_amount = round(received_amount, 2)
        upcoming_amount = round(pending_totals.get(month, 0.0), 2)
        monthly_values.append({
            'mes': month,
            'recebido': received_amount,
            'a_receber': upcoming_amount,
            'total': round(received_amount + upcoming_amount, 2),
        })
    return monthly_values


def _confirmed_proventos_total_12m(received_total, upcoming, as_of=None):
    """Sum receipts from the last 12 calendar months and announced payments in the next 12 months.

    Upcoming entries must explicitly be marked ``A receber`` and have a valid
    future payment date and a positive, finite amount. Duplicate imported rows
    sharing ticker/date/amount are counted once, matching dashboard reconciliation.
    """
    today = as_of or datetime.now(TZ).date()
    try:
        received = float(received_total or 0)
    except (TypeError, ValueError):
        received = 0.0
    if not math.isfinite(received) or received < 0:
        received = 0.0

    try:
        horizon = date(today.year + 1, today.month, today.day)
    except ValueError:  # 29 de fevereiro em ano não bissexto.
        horizon = date(today.year + 1, today.month, 28)

    upcoming_total = 0.0
    seen = set()
    for raw in upcoming or []:
        row = dict(raw)
        if str(row.get('status') or '').strip().casefold() != 'a receber':
            continue
        if not _is_income_event(row.get('tipo_evento') or row.get('tipo')):
            continue
        payment_date = _api_date(row.get('data_pagamento'))
        if not payment_date:
            continue
        try:
            expected_on = date.fromisoformat(payment_date[:10])
        except ValueError:
            continue
        if not today <= expected_on <= horizon:
            continue
        try:
            amount = float(row.get('valor_total') or 0)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(amount) or amount <= 0:
            continue
        ticker = str(row.get('ticker') or '').strip().upper()
        event_type = _b3_normalize(row.get('tipo_evento') or row.get('tipo') or 'provento')
        fingerprint = (ticker, expected_on.isoformat(), event_type, round(amount, 2))
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        upcoming_total += amount

    return round(received + upcoming_total, 2)


def typesafe_asset_type(ticker):
    return _asset_type_map().get(str(ticker or '').upper(), 'outros')


def received_proventos_by_ticker(active_tickers=None):
    # O resumo considera somente ativos com posição atual; o histórico bruto permanece no banco.
    active = sorted({str(t).upper() for t in active_tickers}) if active_tickers is not None else []
    if active_tickers is None:
        candidates = {str(row['ticker']).upper() for row in db().execute('SELECT DISTINCT ticker FROM operacoes').fetchall()}
        base_date = snapshot_date_for()
        if base_date:
            candidates.update(str(row['ticker']).upper() for row in db().execute(
                'SELECT ticker FROM saldos_importados WHERE data_base=?', (base_date,)
            ).fetchall())
        candidates.update(str(row['ticker']).upper() for row in db().execute(
            "SELECT DISTINCT s.ticker FROM pluggy_position_snapshots s JOIN pluggy_items i ON i.item_id=s.item_id WHERE i.active=1"
        ).fetchall())
        active = sorted(ticker for ticker in candidates if posicao(ticker)[0] > 1e-8 or db().execute(
            "SELECT COALESCE(SUM(s.quantity),0) FROM pluggy_position_snapshots s JOIN pluggy_items i ON i.item_id=s.item_id WHERE i.active=1 AND UPPER(s.ticker)=?",
            (ticker,)
        ).fetchone()[0] > 1e-8)
    totals = {}
    for row in _received_proventos_records(active):
        if not _is_income_event(row.get('tipo_evento')):
            continue
        ticker = row['ticker']
        totals[ticker] = totals.get(ticker, 0.0) + float(row.get('valor_total') or 0)
    return totals


def _historical_points(raw_points):
    """Normaliza fechamentos de mercado sem adjustedClose, que pode incorporar proventos."""
    parsed = []
    for point in raw_points or []:
        try:
            raw_date = point.get('date')
            if isinstance(raw_date, (int, float)):
                price_date = datetime.fromtimestamp(raw_date, TZ).date()
            else:
                price_date = date.fromisoformat(str(raw_date)[:10])
            close = float(point.get('close') or 0)
            # adjustedClose pode descontar/reinvestir dividendos e JCP.
            # A evolução patrimonial solicitada mede somente variação de preço.
            if close > 0:
                parsed.append({'data': price_date, 'close': close})
        except (TypeError, ValueError, OSError):
            continue
    parsed.sort(key=lambda item: item['data'])
    if not parsed:
        return []

    output = []
    for point in parsed:
        if point['close'] > 0:
            output.append({'data': point['data'], 'preco': point['close'], 'fechamento': point['close'], 'ajustado': False})
    return output


def _parse_historical_payload(payload, response_key='results'):
    """Aceita o envelope v2 de ações, o envelope de FIIs e o endpoint legado v1."""
    output = {}
    rows = payload.get(response_key) or []
    for result in rows:
        symbol = str(result.get('requestedSymbol') or result.get('symbol') or '').strip().upper()
        if not symbol:
            continue
        data = result.get('data') or {}
        raw_points = (result.get('historicalDataPrice') or data.get('historicalDataPrice') or [])
        points = _historical_points(raw_points)
        if points:
            output[symbol] = points
            # Em caso de ticker renomeado, preserva a chave que foi pedida pelo usuário.
            returned = str(result.get('symbol') or '').strip().upper()
            if returned and returned not in output:
                output[returned] = points
    return output


def _request_historical_batch(url, symbols, params, response_key='results', headers=None, timeout=15):
    """Consulta lotes respeitando o máximo de tickers do plano e cacheia a série histórica."""
    if not symbols:
        return {}
    output = {}
    batch_size = BRAPI_MAX_TICKERS_PER_REQUEST
    for offset in range(0, len(symbols), batch_size):
        batch = symbols[offset:offset + batch_size]
        try:
            response = _brapi_get(
                url, params={**params, 'symbols': ','.join(batch)},
                headers=headers or {}, timeout=timeout, cache_ttl=24 * 3600, stale_ttl=30 * 86400
            )
            response.raise_for_status()
            output.update(_parse_historical_payload(response.json(), response_key=response_key))
        except (requests.RequestException, ValueError, TypeError):
            continue
    return output


def _request_legacy_history(symbol, headers):
    """Fallback compatível com o endpoint v1, consultado por ticker para isolar erros."""
    for history_range in ('max', '1y'):
        try:
            response = _brapi_get(
                f'https://brapi.dev/api/quote/{symbol}',
                params={'range': history_range, 'interval': '1d'},
                headers=headers, timeout=12, cache_ttl=24 * 3600, stale_ttl=30 * 86400
            )
            response.raise_for_status()
            payload = response.json()
            result = next(iter(payload.get('results') or []), None)
            if not result:
                continue
            raw_points = result.get('historicalDataPrice') or (result.get('data') or {}).get('historicalDataPrice') or []
            points = _historical_points(raw_points)
            if points:
                return points
        except (requests.RequestException, ValueError, TypeError):
            continue
    return []


def fetch_portfolio_price_history(operations, extra_positions=None):
    """Busca preços históricos por classe e mantém séries parciais quando algum ativo não tem cobertura."""
    asset_types = {}
    first_dates = []
    for operation in operations:
        symbol = str(operation.get('ticker') or '').strip().upper()
        if not symbol:
            continue
        asset_types[symbol] = str(operation.get('tipo') or '').strip().lower()
        try:
            first_dates.append(date.fromisoformat(str(operation.get('data') or '')[:10]))
        except (TypeError, ValueError):
            pass
    for position in extra_positions or []:
        symbol = str(position.get('ticker') or '').strip().upper()
        if symbol:
            asset_types.setdefault(symbol, str(position.get('tipo') or '').strip().lower())
            try:
                first_dates.append(date.fromisoformat(str(position.get('data_base') or position.get('pluggy_snapshot_at') or '')[:10]))
            except (TypeError, ValueError):
                pass

    symbols = sorted(asset_types)
    if not symbols:
        return {}
    coverage_start = min(first_dates).isoformat() if first_dates else ''
    # A carteira pode ganhar operações mais antigas após uma importação B3/Pluggy.
    # Incluir a menor data no cache evita reutilizar uma série FII que começou
    # depois da nova primeira operação e parecia completa por engano.
    cache_key = ('price-only-v3', coverage_start) + tuple(sorted((symbol, asset_types[symbol]) for symbol in symbols))
    now = time.time()
    cached = _portfolio_history_cache().get(cache_key)
    if cached:
        ttl = PORTFOLIO_HISTORY_TTL if cached.get('data') else PORTFOLIO_HISTORY_EMPTY_TTL
        if now - cached['time'] < ttl:
            return cached['data']

    headers = {'Authorization': f'Bearer {_brapi_token()}'} if _brapi_token() else {}
    response_data = {}

    # Ações, BDRs e ETFs negociados em bolsa usam o histórico de ações da API v2.
    stock_types = {'acao', 'ações', 'stock', 'stocks', 'bdr', 'etf', 'etfs', 'etf_internacional', 'internacional', 'unit', 'indice'}
    stock_symbols = [symbol for symbol in symbols if asset_types[symbol] in stock_types]
    if stock_symbols:
        stock_url = 'https://brapi.dev/api/v2/stocks/historical'
        for range_value in ('max', '1y'):
            missing_stock_symbols = [symbol for symbol in stock_symbols if symbol not in response_data]
            for offset in range(0, len(missing_stock_symbols), 20):
                batch = missing_stock_symbols[offset:offset + 20]
                found = _request_historical_batch(
                    stock_url, batch,
                    {'range': range_value, 'interval': '1d', 'sortOrder': 'asc'},
                    headers=headers
                )
                response_data.update({symbol: [{**point, 'fonte': 'brapi · histórico de ações'} for point in points] for symbol, points in found.items()})
            # Não transformar uma resposta parcial em dezenas de chamadas
            # individuais no carregamento do dashboard. Os tickers sem série
            # permanecem sinalizados como histórico incompleto e podem ser
            # reconsultados em uma atualização posterior após expirar o cache.
            if all(symbol in response_data for symbol in stock_symbols):
                break

    # FIIs têm endpoint dedicado. A janela é explícita para cobrir desde a primeira compra.
    fii_types = {'fii', 'fiis', 'fundo_imobiliario', 'fundos_imobiliarios'}
    fii_symbols = [symbol for symbol in symbols if asset_types[symbol] in fii_types]
    if fii_symbols:
        start_date = min(first_dates).isoformat() if first_dates else (datetime.now(TZ).date() - timedelta(days=365)).isoformat()
        fii_url = 'https://brapi.dev/api/v2/fii/historical'
        fii_params = {'startDate': start_date, 'endDate': datetime.now(TZ).date().isoformat(), 'sortOrder': 'asc'}
        for offset in range(0, len(fii_symbols), 20):
            batch = fii_symbols[offset:offset + 20]
            fii_found = _request_historical_batch(
                fii_url, batch, fii_params, response_key='fiis', headers=headers
            )
            response_data.update({symbol: [{**point, 'fonte': 'brapi · histórico de FIIs'} for point in points] for symbol, points in fii_found.items()})
        # Tickers ausentes permanecem identificados como histórico incompleto.
        # Evita chamadas individuais em cascata quando a resposta em lote é parcial.

    # Classes sem endpoint histórico específico (ex.: renda fixa cadastrada manualmente)
    # não podem bloquear as séries de ativos negociados em bolsa. Para classes não reconhecidas,
    # tenta-se o endpoint legado individualmente.
    fallback_symbols = [
        symbol for symbol in symbols
        if symbol not in response_data and asset_types[symbol] not in {'renda_fixa', 'tesouro', 'tesouro_direto', 'fundos', 'fundos_de_investimento'}
    ]
    for symbol in fallback_symbols:
        points = _request_legacy_history(symbol, headers)
        if points:
            response_data[symbol] = [{**point, 'fonte':'brapi · histórico legado'} for point in points]

    # Respostas vazias ficam em cache por apenas 2 minutos; séries válidas, por 30 minutos.
    _portfolio_history_cache()[cache_key] = {'time': now, 'data': response_data}
    return response_data

def _market_cost_basis_at_date(executed, snapshot_map, base_day, cutoff, market_tickers, include_details=False):
    """Reconstrói o custo médio de ativos negociados em bolsa sem inventar custos.

    Quando o histórico anterior a uma venda está incompleto, o ticker é marcado
    como custo desconhecido. O preço de venda nunca é usado como substituto do
    preço de aquisição. include_details retorna o custo por ticker e a lista de
    posições cujo custo não pôde ser comprovado.
    """
    market_tickers = set(market_tickers or ())
    if not market_tickers:
        return {'basis': 0.0, 'basis_by_ticker': {}, 'unknown_tickers': []} if include_details else 0.0

    def average_cost_before(target):
        quantity = 0.0
        basis = 0.0
        incomplete = False
        target_key = (target['_date'], int(target.get('id') or 0))
        target_qty = max(0.0, float(target.get('_quantity') or 0))
        for previous in executed:
            if (previous['_date'], int(previous.get('id') or 0)) >= target_key:
                break
            if previous['_ticker'] != target['_ticker']:
                continue
            qty = max(0.0, float(previous.get('_quantity') or 0))
            if previous.get('lado') == 'compra':
                quantity += qty
                basis += qty * max(0.0, float(previous.get('_price') or 0)) + max(0.0, float(previous.get('_costs') or 0))
            elif quantity > 1e-8:
                sold = min(quantity, qty)
                average = basis / quantity if quantity > 1e-8 else 0.0
                quantity -= sold
                basis = max(0.0, basis - average * sold)
                if qty - sold > 1e-8:
                    incomplete = True
            else:
                incomplete = True
        if incomplete or quantity + 1e-8 < target_qty or quantity <= 1e-8 or basis <= 0:
            return None
        return basis / quantity

    positions = {}
    snapshot_map = snapshot_map or {}
    for ticker in market_tickers:
        base = snapshot_map.get(ticker)
        quantity = max(0.0, float(base.get('quantidade') or 0)) if base and base_day else 0.0
        basis = quantity * max(0.0, float(base.get('preco_medio') or 0)) if base and base_day else 0.0
        positions[ticker] = {'quantity': quantity, 'basis': basis, 'unknown_basis': bool(quantity > 1e-8 and basis <= 0)}

    if base_day and cutoff >= base_day:
        for op in executed:
            if not (base_day < op['_date'] <= cutoff) or op['_ticker'] not in market_tickers:
                continue
            position = positions[op['_ticker']]
            qty = max(0.0, float(op.get('_quantity') or 0))
            amount = qty * max(0.0, float(op.get('_price') or 0)) + max(0.0, float(op.get('_costs') or 0))
            if op.get('lado') == 'compra':
                position['quantity'] += qty
                position['basis'] += amount
            else:
                available = position['quantity']
                sold = min(available, qty)
                if sold > 1e-8:
                    average = position['basis'] / available if available > 1e-8 else 0.0
                    position['basis'] = max(0.0, position['basis'] - average * sold)
                    position['quantity'] = max(0.0, available - sold)
                if qty - sold > 1e-8:
                    position['unknown_basis'] = True
    elif base_day:
        for op in reversed(executed):
            if not (cutoff < op['_date'] <= base_day) or op['_ticker'] not in market_tickers:
                continue
            position = positions[op['_ticker']]
            qty = max(0.0, float(op.get('_quantity') or 0))
            amount = qty * max(0.0, float(op.get('_price') or 0)) + max(0.0, float(op.get('_costs') or 0))
            if op.get('lado') == 'compra':
                available = position['quantity']
                if available + 1e-8 < qty:
                    position['unknown_basis'] = True
                removable = min(available, qty)
                # Reverter uma compra significa retirar o custo real daquela
                # aquisição, não o custo médio posterior da carteira. Usar a
                # média atual aqui distorce o custo anterior quando o preço da
                # compra é diferente da média acumulada.
                purchase_unit_cost = (amount / qty) if qty > 1e-8 else 0.0
                removed_basis = purchase_unit_cost * removable
                position['basis'] = max(0.0, position['basis'] - removed_basis)
                position['quantity'] = max(0.0, available - removable)
            else:
                average = (position['basis'] / position['quantity']) if position['quantity'] > 1e-8 and position['basis'] > 0 else average_cost_before(op)
                if average is None:
                    position['unknown_basis'] = True
                    average = 0.0
                position['quantity'] += qty
                position['basis'] += qty * average
    else:
        for op in executed:
            if op['_date'] > cutoff:
                break
            if op['_ticker'] not in market_tickers:
                continue
            position = positions[op['_ticker']]
            qty = max(0.0, float(op.get('_quantity') or 0))
            amount = qty * max(0.0, float(op.get('_price') or 0)) + max(0.0, float(op.get('_costs') or 0))
            if op.get('lado') == 'compra':
                position['quantity'] += qty
                position['basis'] += amount
            else:
                available = position['quantity']
                sold = min(available, qty)
                if sold > 1e-8:
                    average = position['basis'] / available if available > 1e-8 else 0.0
                    position['basis'] = max(0.0, position['basis'] - average * sold)
                    position['quantity'] = max(0.0, available - sold)
                if qty - sold > 1e-8:
                    position['unknown_basis'] = True

    basis_by_ticker = {
        ticker: max(0.0, float(position['basis']))
        for ticker, position in positions.items()
    }
    unknown_tickers = sorted(
        ticker for ticker, position in positions.items()
        if position.get('unknown_basis')
    )
    total = sum(basis_by_ticker.values())
    if include_details:
        return {'basis': total, 'basis_by_ticker': basis_by_ticker, 'unknown_tickers': unknown_tickers}
    return total


def build_portfolio_performance(operations, dividends, history=None, imported_positions=None, snapshot_date=None, current_positions=None):
    """Reconstrói patrimônio e ganho/perda de capital por mês usando fechamentos não ajustados.

    Compras e vendas são fluxos externos (Modified Dietz). Dividendos, JCP e demais
    proventos não entram na rentabilidade nem no ganho de capital desta série.
    Ativos sem histórico são sinalizados e não devem receber retorno inventado.
    """
    imported_positions = [dict(row) for row in (imported_positions or [])]
    snapshot_date = _api_date(snapshot_date) if snapshot_date else ''
    all_types = {
        str(op.get('ticker') or '').upper(): str(op.get('tipo') or '').strip().lower()
        for op in operations if op.get('ticker')
    }
    all_types.update({
        str(row.get('ticker') or '').upper(): str(row.get('tipo') or '').strip().lower()
        for row in imported_positions if row.get('ticker')
    })
    current_positions = [dict(row) for row in (current_positions or [])]
    current_map = {str(row.get('ticker') or '').upper(): row for row in current_positions if row.get('ticker')}
    for row in current_positions:
        ticker = str(row.get('ticker') or '').strip().upper()
        kind = str(row.get('tipo') or '').strip().lower()
        if ticker and kind:
            all_types[ticker] = kind
    pluggy_current_map = {
        ticker: row for ticker, row in current_map.items()
        if row.get('pluggy_snapshot') and row.get('pluggy_snapshot_at')
    }
    non_market_types = set()
    fixed_income_symbols = {symbol for symbol, kind in all_types.items() if kind in {'renda_fixa', 'tesouro', 'tesouro_direto'}}
    all_tickers = sorted(symbol for symbol, kind in all_types.items() if kind not in non_market_types)
    history = history if history is not None else fetch_portfolio_price_history(operations, [*imported_positions, *current_positions])
    normalized = {}
    history_sources = {}
    for ticker, points in (history or {}).items():
        if str(ticker).upper() not in all_types:
            continue
        valid = [
            point for point in points
            if isinstance(point.get('data'), date) and float(point.get('preco') or 0) > 0
        ]
        if valid:
            normalized[str(ticker).upper()] = sorted(valid, key=lambda item: item['data'])
            source_counts = Counter(str(point.get('fonte') or 'Fonte não identificada') for point in valid)
            history_sources[str(ticker).upper()] = {
                'fonte': source_counts.most_common(1)[0][0],
                'pontos': len(valid),
                'inicio': min(point['data'] for point in valid).isoformat(),
                'fim': max(point['data'] for point in valid).isoformat(),
                'ajustado': all(bool(point.get('ajustado')) for point in valid)
            }

    # Ativos sem série histórica também entram na composição patrimonial.
    # Para eles, usamos custo médio como referência nos meses passados e a
    # cotação/valor atual do próprio portfólio no mês corrente.
    historical_tickers = set(normalized) | fixed_income_symbols
    available_tickers = set(all_tickers) | fixed_income_symbols
    # Sinaliza também séries parciais: ter alguma cotação não significa cobrir
    # todo o período desde a primeira compra/saldo-base até a data atual.
    first_date_by_ticker = {}
    for operation in operations:
        ticker = str(operation.get('ticker') or '').strip().upper()
        try:
            operation_date = date.fromisoformat(str(operation.get('data') or '')[:10])
            if ticker:
                first_date_by_ticker[ticker] = min(first_date_by_ticker.get(ticker, operation_date), operation_date)
        except (TypeError, ValueError):
            pass
    for position in [*imported_positions, *pluggy_current_map.values()]:
        ticker = str(position.get('ticker') or '').strip().upper()
        try:
            raw_position_date = position.get('data_base') or position.get('pluggy_snapshot_at') or snapshot_date or ''
            position_date = date.fromisoformat(str(raw_position_date)[:10])
            if ticker:
                first_date_by_ticker[ticker] = min(first_date_by_ticker.get(ticker, position_date), position_date)
        except (TypeError, ValueError):
            pass
    today_for_coverage = datetime.now(TZ).date()
    missing_set = set(all_tickers) - historical_tickers
    for ticker in set(all_tickers) & set(normalized):
        points = normalized[ticker]
        first_required = first_date_by_ticker.get(ticker)
        last_point = points[-1]['data'] if points else None
        if (first_required and points[0]['data'] > first_required) or (last_point and (today_for_coverage - last_point).days > 45):
            missing_set.add(ticker)
    missing_symbols = sorted(missing_set)
    empty = {
        'series_12m': [], 'series_total': [], 'rentabilidade_12m': None,
        'rentabilidade_total': None, 'meses_disponiveis': 0,
        'primeiro_mes': None, 'historico_completo': False,
        'ativos_sem_historico': missing_symbols, 'ativos_custo_desconhecido': [],
        'ativos_com_historico': len(historical_tickers), 'total_ativos': len(all_tickers),
        'fontes_historico': history_sources,
        'historico_parcial': bool(missing_symbols) or bool(snapshot_date)
    }
    snapshot_map = {str(row.get('ticker') or '').upper(): row for row in imported_positions if row.get('ticker')}
    def snapshot_only_result():
        snapshot_cost = sum(float(row.get('quantidade') or 0) * float(row.get('preco_medio') or 0) for row in imported_positions)
        snapshot_value = sum(float(row.get('quantidade') or 0) * float(row.get('preco_base') or 0) for row in imported_positions)
        snapshot_return = (snapshot_value / snapshot_cost - 1) * 100 if snapshot_cost > 0 else None
        if snapshot_return is None or not snapshot_date:
            return empty
        return {
            **empty, 'series_total': [{'mes': snapshot_date[:7], 'valor': round(snapshot_return, 4)}],
            'rentabilidade_total': round(snapshot_return, 2), 'meses_disponiveis': 0,
            'primeiro_mes': snapshot_date[:7], 'resultado_por_saldo_base': True,
            'historico_parcial': True, 'ativos_com_historico': 0, 'total_ativos': len(all_tickers)
        }

    if not normalized and not fixed_income_symbols and not all_tickers:
        return snapshot_only_result()
    if not operations and not snapshot_map and not pluggy_current_map:
        return empty

    def adjusted_operation_values(ticker, trade_date, quantity, price, costs):
        # Compras/vendas permanecem nos preços efetivamente registrados.
        return quantity * price, costs

    executed = []
    for op in operations:
        try:
            op_date = date.fromisoformat(str(op.get('data') or '')[:10])
            ticker = str(op.get('ticker') or '').upper()
            if ticker not in available_tickers:
                continue
            executed.append({
                **op, '_date': op_date, '_ticker': ticker,
                '_quantity': max(0.0, float(op.get('quantidade') or 0)),
                '_price': max(0.0, float(op.get('preco') or 0)),
                '_costs': max(0.0, float(op.get('custos') or 0))
            })
        except (TypeError, ValueError):
            continue
    executed.sort(key=lambda item: (item['_date'], int(item.get('id') or 0)))
    if not executed and not snapshot_map and not pluggy_current_map:
        return snapshot_only_result()
    base_day = date.fromisoformat(snapshot_date) if snapshot_date else None
    if not executed and not base_day and not pluggy_current_map:
        return snapshot_only_result()
    pluggy_anchor_days = []
    for row in pluggy_current_map.values():
        try:
            pluggy_anchor_days.append(date.fromisoformat(str(row.get('pluggy_snapshot_at') or '')[:10]))
        except (TypeError, ValueError):
            pass
    first_operation = min((item['_date'] for item in executed), default=base_day)
    today = datetime.now(TZ).date()
    anchors = [value for value in (first_operation, base_day, *pluggy_anchor_days) if value]
    history_start = min(anchors) if anchors else today
    month_cursor = date(history_start.year, history_start.month, 1)
    month_end = date(today.year, today.month, 1)
    month_keys = []
    while month_cursor <= month_end:
        month_keys.append(month_cursor.strftime('%Y-%m'))
        month_cursor = (month_cursor.replace(day=28) + timedelta(days=4)).replace(day=1)

    def held_quantities(cutoff):
        """Reconstrói posições em torno da fotografia, sem somar o histórico duas vezes."""
        holdings = {}
        if base_day and snapshot_map:
            holdings = {
                ticker: max(0.0, float(row.get('quantidade') or 0))
                for ticker, row in snapshot_map.items()
            }
            if cutoff < base_day:
                # Volta da fotografia para a data consultada, revertendo operações conhecidas.
                for op in executed:
                    if cutoff < op['_date'] <= base_day:
                        current = holdings.get(op['_ticker'], 0.0)
                        if op.get('lado') == 'compra':
                            current -= op['_quantity']
                        else:
                            current += op['_quantity']
                        holdings[op['_ticker']] = current
            else:
                # Avança a partir da fotografia, aplicando somente operações posteriores.
                for op in executed:
                    if base_day < op['_date'] <= cutoff:
                        current = holdings.get(op['_ticker'], 0.0)
                        if op.get('lado') == 'compra':
                            current += op['_quantity']
                        else:
                            current -= op['_quantity']
                        holdings[op['_ticker']] = current
        else:
            for op in executed:
                if op['_date'] > cutoff:
                    break
                current = holdings.get(op['_ticker'], 0.0)
                current += op['_quantity'] if op.get('lado') == 'compra' else -op['_quantity']
                holdings[op['_ticker']] = current
        for ticker, row in pluggy_current_map.items():
            try:
                anchor = date.fromisoformat(str(row.get('pluggy_snapshot_at') or '')[:10])
            except (TypeError, ValueError):
                continue
            if cutoff >= anchor:
                holdings[ticker] = max(0.0, float(row.get('quantidade') or 0))
        return {ticker: max(0.0, qty) for ticker, qty in holdings.items() if qty > 1e-8}

    def fixed_income_value(ticker, cutoff):
        """Reconstrói os lotes de renda fixa e aplica o indexador até o fechamento mensal."""
        pluggy_row = pluggy_current_map.get(ticker)
        if pluggy_row:
            try:
                pluggy_date = date.fromisoformat(str(pluggy_row.get('pluggy_snapshot_at') or '')[:10])
            except (TypeError, ValueError):
                pluggy_date = None
            if pluggy_date and cutoff >= pluggy_date:
                return max(0.0, float(pluggy_row.get('valor_atual') or 0))
        lots = []
        if base_day and snapshot_map and cutoff >= base_day:
            base = snapshot_map.get(ticker)
            if base:
                principal = float(base.get('quantidade') or 0) * float(base.get('preco_medio') or 0)
                if principal > 0:
                    lots.append({'principal': principal, 'date': base_day.isoformat(), 'details': {}, 'legacy_value': float(base.get('quantidade') or 0) * float(base.get('preco_base') or 0)})
            relevant = [op for op in executed if base_day < op['_date'] <= cutoff and op['_ticker'] == ticker]
        else:
            relevant = [op for op in executed if op['_date'] <= cutoff and op['_ticker'] == ticker]
        for op in relevant:
            amount = op['_quantity'] * op['_price']
            if op.get('lado') == 'compra':
                try:
                    details = json.loads(op.get('detalhes') or '{}') if isinstance(op.get('detalhes'), str) else (op.get('detalhes') or {})
                except (TypeError, ValueError):
                    details = {}
                application_date = _fixed_income_application_date(details, op['_date'].isoformat())
                lots.append({'principal': amount + op['_costs'], 'date': application_date.isoformat() if application_date else op['_date'].isoformat(), 'details': details})
            else:
                remaining = amount
                for lot in lots:
                    if remaining <= 0:
                        break
                    reduction = min(lot['principal'], remaining)
                    lot['principal'] -= reduction
                    remaining -= reduction
        total = 0.0
        for lot in lots:
            principal = max(0.0, float(lot['principal']))
            if principal <= 0:
                continue
            factor, _warning = _fixed_income_factor(lot['details'], lot['date'], cutoff.isoformat())
            total += principal * factor if factor is not None else float(lot.get('legacy_value') or principal)
        return total if lots else 0.0

    portfolio_value_cache = {}

    def fallback_cost_value(ticker, cutoff, quantity):
        """Estima apenas o valor patrimonial de ativos sem cotação histórica pelo custo médio.

        Não cria ganho fictício: o resultado desses ativos fica zerado até existir
        uma cotação histórica confiável. O mês corrente usa o valor atual do portfólio.
        """
        if cutoff >= today:
            current = current_map.get(ticker) or {}
            try:
                current_value = float(current.get('valor_atual') or 0)
                if current_value > 0:
                    return current_value
            except (TypeError, ValueError):
                pass

        qty = 0.0
        cost = 0.0
        base = snapshot_map.get(ticker)
        if base and base_day and cutoff >= base_day:
            qty = max(0.0, float(base.get('quantidade') or 0))
            cost = qty * max(0.0, float(base.get('preco_medio') or 0))
            relevant_ops = [op for op in executed if op['_ticker'] == ticker and base_day < op['_date'] <= cutoff]
        else:
            relevant_ops = [op for op in executed if op['_ticker'] == ticker and op['_date'] <= cutoff]

        for op in relevant_ops:
            amount = op['_quantity'] * op['_price']
            if op.get('lado') == 'compra':
                qty += op['_quantity']
                cost += amount + op['_costs']
            elif qty > 1e-8:
                sold = min(qty, op['_quantity'])
                average = cost / qty
                qty -= sold
                cost -= average * sold
        if qty <= 1e-8:
            # Para saldos-base anteriores à primeira operação conhecida, conserva
            # o custo médio do saldo-base em vez de apagar a posição do gráfico.
            if base and quantity > 0:
                return quantity * max(0.0, float(base.get('preco_medio') or 0))
            return 0.0
        return max(0.0, cost)

    def portfolio_value(cutoff):
        cache_key = cutoff.isoformat()
        if cache_key in portfolio_value_cache:
            return portfolio_value_cache[cache_key]
        holdings = held_quantities(cutoff)
        total = 0.0
        priced_positions = 0
        for ticker, qty in holdings.items():
            if ticker in fixed_income_symbols:
                fixed_value = fixed_income_value(ticker, cutoff)
                if fixed_value > 0:
                    total += fixed_value
                    priced_positions += 1
                continue
            points = normalized.get(ticker) or []
            previous = next((point for point in reversed(points) if point['data'] <= cutoff), None)
            price = float(previous['preco']) if previous and (cutoff - previous['data']).days <= 45 else 0.0
            if price > 0:
                total += qty * price
            else:
                # Não excluir a posição inteira por falta de histórico. O custo
                # médio mantém o patrimônio aplicado visível sem inventar retorno.
                total += fallback_cost_value(ticker, cutoff, qty)
            priced_positions += 1
        if holdings and not priced_positions:
            portfolio_value_cache[cache_key] = None
            return None
        portfolio_value_cache[cache_key] = total
        return total

    # O argumento dividends é mantido por compatibilidade da chamada, mas
    # proventos são deliberadamente excluídos da evolução e da rentabilidade.

    monthly_returns = []
    portfolio_series = []
    def net_applied_through(cutoff, after=None, ticker_filter=None):
        """Mantém o critério de fluxo líquido para renda fixa e compatibilidade legada."""
        allowed = set(ticker_filter) if ticker_filter is not None else None
        total = 0.0
        if base_day and after is not None and cutoff >= base_day:
            total = sum(
                float(row.get('quantidade') or 0) * float(row.get('preco_medio') or 0)
                for ticker, row in snapshot_map.items()
                if allowed is None or ticker in allowed
            )
        for op in executed:
            if op['_date'] > cutoff:
                break
            if after is not None and op['_date'] <= after:
                continue
            if allowed is not None and op['_ticker'] not in allowed:
                continue
            trade_notional, adjusted_costs = adjusted_operation_values(
                op['_ticker'], op['_date'], op['_quantity'], op['_price'], op['_costs']
            )
            total += (trade_notional + adjusted_costs) if op.get('lado') == 'compra' else -(trade_notional - adjusted_costs)
        return total

    def market_cost_basis_through(cutoff):
        return _market_cost_basis_at_date(
            executed, snapshot_map, base_day, cutoff,
            set(all_tickers) - fixed_income_symbols, include_details=True
        )

    def _neutral_value_for_unknown_cost(ticker, quantity, cutoff):
        """Use market value as a zero-return reference when acquisition cost is unknowable."""
        if quantity <= 1e-8:
            return 0.0
        points = normalized.get(ticker) or []
        previous = next((point for point in reversed(points) if point['data'] <= cutoff), None)
        if previous and (cutoff - previous['data']).days <= 45:
            return max(0.0, quantity * float(previous['preco']))
        if cutoff >= today:
            row = current_map.get(ticker) or {}
            try:
                current_value = float(row.get('valor_atual') or 0)
                if current_value > 0:
                    return current_value
            except (TypeError, ValueError):
                pass
        # Sem cotação histórica, usa exatamente o mesmo valor de referência
        # empregado em portfolio_value(), evitando ganho fictício por base zero.
        return max(0.0, fallback_cost_value(ticker, cutoff, quantity))

    def applied_capital_through(cutoff):
        """Combina custo médio, âncoras Pluggy e regra preservada de renda fixa."""
        fixed_income_applied = net_applied_through(
            cutoff,
            after=base_day if base_day and cutoff >= base_day else None,
            ticker_filter=fixed_income_symbols
        )
        details = market_cost_basis_through(cutoff)
        basis_by_ticker = dict(details['basis_by_ticker'])
        unknown = set(details['unknown_tickers'])
        holdings = held_quantities(cutoff)
        # A fotografia Pluggy é autoritativa a partir da própria data de captura.
        for ticker, row in pluggy_current_map.items():
            try:
                anchor = date.fromisoformat(str(row.get('pluggy_snapshot_at') or '')[:10])
            except (TypeError, ValueError):
                continue
            if cutoff >= anchor:
                basis_by_ticker[ticker] = max(0.0, float(row.get('investido') or 0))
                unknown.discard(ticker)
        # Sem custo de aquisição comprovável, não se usa preço de venda nem se
        # fabrica ganho: a referência fica neutra pelo valor de mercado e é sinalizada.
        for ticker in sorted(unknown):
            basis_by_ticker[ticker] = _neutral_value_for_unknown_cost(
                ticker, holdings.get(ticker, 0.0), cutoff
            )
        return sum(max(0.0, value) for value in basis_by_ticker.values()) + fixed_income_applied, sorted(unknown)

    first_year, first_month = int(month_keys[0][:4]), int(month_keys[0][5:7])
    previous_end = date(first_year, first_month, 1) - timedelta(days=1)
    for key in month_keys:
        year, month = int(key[:4]), int(key[5:7])
        next_month = (date(year, month, 28) + timedelta(days=4)).replace(day=1)
        last_day = next_month - timedelta(days=1)
        end_date = min(last_day, today)
        start_date = previous_end
        start_value = portfolio_value(start_date)
        end_value = portfolio_value(end_date)
        if end_value is not None:
            applied_value, unknown_cost_tickers = applied_capital_through(end_date)
            portfolio_series.append({
                'mes': key,
                'aplicado': round(applied_value, 2),
                'patrimonio': round(end_value, 2),
                'ganho': round(end_value - applied_value, 2),
                'capital_incompleto': bool(unknown_cost_tickers),
                'ativos_custo_desconhecido': unknown_cost_tickers
            })
        if end_value is None:
            previous_end = end_date
            continue
        if start_value is None:
            if not held_quantities(start_date):
                start_value = 0.0
            else:
                previous_end = end_date
                continue

        period_days = max(1, (end_date - start_date).days)
        signed_flows = 0.0
        weighted_flows = 0.0
        for op in executed:
            if not (start_date < op['_date'] <= end_date):
                continue
            trade_notional, adjusted_costs = adjusted_operation_values(
                op['_ticker'], op['_date'], op['_quantity'], op['_price'], op['_costs']
            )
            flow = (trade_notional + adjusted_costs) if op.get('lado') == 'compra' else -(trade_notional - adjusted_costs)
            weight = max(0.0, min(1.0, (end_date - op['_date']).days / period_days))
            signed_flows += flow
            weighted_flows += flow * weight

        denominator = start_value + weighted_flows
        if denominator > 1e-8:
            # Retorno exclusivamente de preço: proventos ficam fora deste cálculo.
            month_result = end_value - start_value - signed_flows
            month_return = month_result / denominator
            if -0.95 < month_return < 5:
                monthly_returns.append({'mes': key, 'retorno': month_return,
                                'resultado': month_result})
        previous_end = end_date

    roi_total_series = []
    for point in portfolio_series:
        invested = float(point.get('aplicado') or 0)
        gain = float(point.get('ganho') or 0)
        if invested > 1e-8:
            roi_total_series.append({
                'mes': point['mes'],
                'valor': round(gain / invested * 100, 4),
                'ganho_prejuizo_mes': round(gain, 2)
            })
    roi_total = roi_total_series[-1]['valor'] if roi_total_series else None

    if not monthly_returns:
        # Mesmo sem retorno mensal calculável, a série total usa exatamente
        # patrimônio menos capital líquido aplicado em cada fechamento.
        return {
            **snapshot_only_result(),
            'series_patrimonio': portfolio_series,
            'ativos_custo_desconhecido': sorted({ticker for point in portfolio_series for ticker in point.get('ativos_custo_desconhecido', [])}),
            'series_roi_total': roi_total_series,
            'rentabilidade_total': round(roi_total, 2) if roi_total is not None else None,
            'series_12m': [], 'rentabilidade_12m': None,
            'historico_parcial': True
        }

    total_factor = 1.0
    series_total = []
    for row in monthly_returns:
        factor = 1.0 + row['retorno']
        total_factor *= factor
        point = {'mes': row['mes'], 'valor': round((total_factor - 1.0) * 100, 4),
                 'ganho_prejuizo_mes': round(float(row.get('resultado') or 0), 2)}
        series_total.append(point)

    # Regra do card: média aritmética dos percentuais mensais de ganho de capital,
    # usando até 12 meses calculáveis. Meses sem histórico não entram como zero.
    series_12m, return_12m_average, months_in_average = _rolling_monthly_arithmetic_average(monthly_returns, 12)
    return {
        **empty,
        'series_12m': series_12m,
        'series_total': series_total,
        'series_roi_total': roi_total_series,
        'series_patrimonio': portfolio_series,
        'ativos_custo_desconhecido': sorted({ticker for point in portfolio_series for ticker in point.get('ativos_custo_desconhecido', [])}),
        'rentabilidade_12m': return_12m_average,
        'meses_base_12m': months_in_average,
        'rentabilidade_total': round(roi_total, 2) if roi_total is not None else None,
        'meses_disponiveis': len(monthly_returns),
        'primeiro_mes': monthly_returns[0]['mes'],
        'historico_completo': len(monthly_returns) >= 12 and not missing_symbols and not snapshot_date,
        'resultado_por_saldo_base': False,
        'historico_parcial': bool(missing_symbols) or bool(snapshot_date)
    }



def _benchmark_monthly_from_yahoo(symbol, start_date, end_date):
    """Obtém fechamentos mensais do Yahoo Finance; retorna None quando o símbolo não tem cobertura."""
    start = date.fromisoformat(str(start_date)[:10]) - timedelta(days=45)
    end = date.fromisoformat(str(end_date)[:10]) + timedelta(days=2)
    period1 = int(datetime.combine(start, clock_time.min, TZ).timestamp())
    period2 = int(datetime.combine(end, clock_time.min, TZ).timestamp())
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(symbol, safe="")}'
    response = _provider_get(
        'yahoo', url,
        params={'period1': period1, 'period2': period2, 'interval': '1mo', 'events': 'div,splits'},
        headers={'User-Agent': USER_AGENT}, timeout=15, cache_ttl=24 * 3600, stale_ttl=30 * 86400
    )
    response.raise_for_status()
    payload = response.json()
    result = next(iter(payload.get('chart', {}).get('result') or []), None)
    if not result:
        return None
    timestamps = result.get('timestamp') or []
    indicators = result.get('indicators') or {}
    quote_rows = (indicators.get('quote') or [{}])[0]
    adjusted_rows = (indicators.get('adjclose') or [{}])[0]
    closes = adjusted_rows.get('adjclose') or quote_rows.get('close') or []
    points = []
    for stamp, close in zip(timestamps, closes):
        try:
            if close is None or float(close) <= 0:
                continue
            month_key = datetime.fromtimestamp(int(stamp), ZoneInfo('UTC')).strftime('%Y-%m')
            points.append((month_key, float(close)))
        except (TypeError, ValueError, OSError):
            continue
    # Yahoo retorna pontos de fechamento mensal. O primeiro ponto é a base 0%.
    by_month = {}
    for month_key, close in points:
        by_month[month_key] = close
    ordered = sorted(by_month.items())
    if len(ordered) < 2:
        return None
    base = ordered[0][1]
    return [{'mes': key, 'valor': round((value / base - 1) * 100, 4)} for key, value in ordered if base > 0]


def _benchmark_monthly_bcb(code, start_date, end_date):
    """Calcula CDI/IPCA acumulados a partir das séries oficiais SGS do Banco Central."""
    if code == 'CDI':
        points = _sgs_series(12, start_date, end_date)
        monthly_factors = {}
        for point_date, daily_pct in points:
            key = point_date.strftime('%Y-%m')
            monthly_factors[key] = monthly_factors.get(key, 1.0) * (1 + float(daily_pct) / 100.0)
        monthly_returns = {key: (factor - 1) * 100 for key, factor in monthly_factors.items()}
    elif code == 'IPCA':
        points = _sgs_series(433, start_date, end_date)
        monthly_returns = {point_date.strftime('%Y-%m'): float(value) for point_date, value in points}
    else:
        return None
    cumulative = 1.0
    output = []
    for key in sorted(monthly_returns):
        cumulative *= 1 + monthly_returns[key] / 100.0
        output.append({'mes': key, 'valor': round((cumulative - 1) * 100, 4)})
    return output if len(output) >= 1 else None


def _benchmark_monthly_hg(symbol, start_date, end_date, token):
    """Histórico mensal HG Brasil. A API documenta BVSP e IFIX no endpoint histórico."""
    response = _provider_get(
        'hgbrasil', 'https://api.hgbrasil.com/v2/finance/historical',
        params={'key':token,'symbols':symbol,'start_date':date.fromisoformat(str(start_date)[:10]).isoformat(),
                'end_date':date.fromisoformat(str(end_date)[:10]).isoformat(),'sample_by':'1M'},
        timeout=20, cache_ttl=24 * 3600, stale_ttl=30 * 86400
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get('valid_key') is False:
        raise ValueError('Chave HG Brasil inválida.')
    rows = (payload.get('results') or {}).get(symbol.upper()) or (payload.get('results') or {}).get(symbol.lower()) or {}
    by_month = {}
    for timestamp, values in rows.items():
        try:
            month_key = str(timestamp)[:7]
            close = float((values or {}).get('close') or 0)
            if close > 0:
                by_month[month_key] = close
        except (TypeError, ValueError, AttributeError):
            continue
    ordered = sorted(by_month.items())
    if len(ordered) < 2:
        return None
    base = ordered[0][1]
    return [{'mes':key,'valor':round((value/base-1)*100,4)} for key,value in ordered if base>0]


def _benchmark_monthly_brapi(symbol, start_date, end_date, token):
    """Histórico mensal brapi; aceita apenas uma resposta real do endpoint histórico."""
    response = _brapi_get(
        'https://brapi.dev/api/v2/stocks/historical',
        params={'symbols':symbol,'startDate':date.fromisoformat(str(start_date)[:10]).isoformat(),
                'endDate':date.fromisoformat(str(end_date)[:10]).isoformat(),'interval':'1mo','sortOrder':'asc'},
        headers={'Authorization':f'Bearer {token}'}, timeout=20, cache_ttl=24 * 3600, stale_ttl=30 * 86400
    )
    response.raise_for_status()
    found = _parse_historical_payload(response.json())
    points = found.get(symbol.upper()) or []
    by_month = {}
    for point in points:
        price = float(point.get('preco') or 0)
        if price > 0:
            by_month[point['data'].strftime('%Y-%m')] = price
    ordered = sorted(by_month.items())
    if len(ordered) < 2:
        return None
    base = ordered[0][1]
    return [{'mes':key,'valor':round((value/base-1)*100,4)} for key,value in ordered if base>0]



def _benchmark_monthly_ibge_ipca(start_date, end_date):
    """Consulta de conferência do IPCA no SIDRA/IBGE (tabela 1737, variável 63)."""
    start = date.fromisoformat(str(start_date)[:10])
    end = date.fromisoformat(str(end_date)[:10])
    first_period = start.year * 100 + start.month
    last_period = end.year * 100 + end.month
    url = f'https://apisidra.ibge.gov.br/values/t/1737/n1/1/v/63/p/{first_period}-{last_period}'
    headers = {'User-Agent': USER_AGENT, 'Accept': 'application/json'}
    cache_key = _api_response_cache_key('ibge', url, {}, headers)
    rows, response = _provider_json_get(
        'ibge', url, headers=headers, timeout=20,
        cache_ttl=12 * 3600, stale_ttl=7 * 86400,
        expected_type=list, invalid_retries=2
    )
    if response.headers.get('X-LonelyWallet-Cache') == 'stale':
        app.logger.warning('IBGE SIDRA IPCA utilizando resposta antiga em cache.')
    if len(rows) < 2:
        _api_cache_delete(cache_key)
        return None
    monthly = {}
    for row in rows[1:]:
        try:
            period = str(row.get('D3C') or row.get('D1C') or '')
            raw_value = str(row.get('V') or '').strip()
            if len(period) != 6 or not period.isdigit() or raw_value in ('', '-', '...', 'X'):
                continue
            monthly[f'{period[:4]}-{period[4:6]}'] = float(raw_value.replace(',', '.'))
        except (TypeError, ValueError, AttributeError):
            continue
    factor = 1.0
    output = []
    for key in sorted(monthly):
        factor *= 1 + monthly[key] / 100.0
        output.append({'mes': key, 'valor': round((factor - 1) * 100, 4)})
    if not output:
        _api_cache_delete(cache_key)
        return None
    return output


def _benchmark_monthly_prices(points):
    """Converte fechamentos diários em fechamento mensal e retorno acumulado."""
    by_month = {}
    for point_date, close in points:
        try:
            if not isinstance(point_date, date):
                point_date = date.fromisoformat(str(point_date)[:10])
            price = float(close)
            if price > 0:
                by_month[point_date.strftime('%Y-%m')] = price
        except (TypeError, ValueError):
            continue
    ordered = sorted(by_month.items())
    if len(ordered) < 2:
        return None
    base = ordered[0][1]
    if base <= 0:
        return None
    return [{'mes': key, 'valor': round((value / base - 1) * 100, 4)} for key, value in ordered]


def _benchmark_monthly_dadosb3(code, start_date, end_date, token=''):
    """Série de fechamento de índice da API Dados B3; usa a chave no cabeçalho X-API-Key."""
    params = {
        'de': date.fromisoformat(str(start_date)[:10]).isoformat(),
        'ate': date.fromisoformat(str(end_date)[:10]).isoformat()
    }
    headers = {'X-API-Key': token} if token else {}
    response = _provider_get(
        'dadosb3', f'https://dadosb3.com/indices/{code}/precos',
        params=params, headers=headers, timeout=20, cache_ttl=24 * 3600, stale_ttl=30 * 86400
    )
    response.raise_for_status()
    payload = response.json()
    rows = payload.get('serie') or []
    if not isinstance(rows, list) or not rows:
        return None
    points = []
    for row in rows:
        try:
            point_date = date.fromisoformat(str(row.get('data') or '')[:10])
            close = float(row.get('fechamento') or 0)
            if close > 0:
                points.append((point_date, close))
        except (TypeError, ValueError, AttributeError):
            continue
    data = _benchmark_monthly_prices(points)
    if not data:
        return None
    return {
        'data': data,
        'sample': bool(payload.get('amostra')),
        'as_of': payload.get('ate') or data[-1]['mes'],
        'note': payload.get('nota') or '',
        'citation': payload.get('fonte') or 'Dados B3'
    }


def _benchmark_latest_month(points):
    return points[-1].get('mes') if points else None



def _build_benchmarks_snapshot(only_code=None):
    """Build benchmark series from official/market providers; never interpolate."""
    today = datetime.now(TZ).date()
    # A página de Rentabilidade precisa disponibilizar o histórico integral de cada
    # benchmark, independentemente da data da primeira operação da carteira.
    requested_start = date(1990, 1, 1)
    # Busca meses anteriores para calcular o retorno do primeiro mês selecionado.
    start = max(requested_start - timedelta(days=75), date(1990, 1, 1))
    end = today
    cache_key = requested_start.isoformat()
    cached = BENCHMARK_CACHE.get(cache_key)
    single_code = str(only_code or '').strip().upper()
    allowed_codes = {'CDI', 'IPCA', 'IBOV', 'IFIX', 'SMLL', 'IDIV', 'IVVB11'}
    if single_code and single_code not in allowed_codes:
        raise ValueError('Benchmark inválido para atualização sequencial.')

    series = {}
    source_map = {}
    metadata = {}
    validation = {}
    unavailable = []

    # CDI/IPCA oficiais do BCB. O IPCA é mensal e só possui competências já divulgadas.
    if single_code in ('', 'CDI'):
        try:
            cdi_data = _benchmark_monthly_bcb('CDI', start, end)
        except (requests.RequestException, ValueError, TypeError):
            cdi_data = None
        if cdi_data:
            series['CDI'] = cdi_data
            source_map['CDI'] = 'Banco Central do Brasil · SGS 12'
            metadata['CDI'] = {'source': source_map['CDI'], 'last_available': _benchmark_latest_month(cdi_data), 'observations': len(cdi_data)}
        else:
            unavailable.append('CDI')

    if single_code in ('', 'IPCA'):
        try:
            ipca_bcb = _benchmark_monthly_bcb('IPCA', start, end)
        except (requests.RequestException, ValueError, TypeError):
            ipca_bcb = None
        try:
            ipca_ibge = _benchmark_monthly_ibge_ipca(start, end)
        except (requests.RequestException, ValueError, TypeError, KeyError):
            ipca_ibge = None
        if ipca_bcb:
            series['IPCA'] = ipca_bcb
            source_map['IPCA'] = 'Banco Central do Brasil · SGS 433'
        elif ipca_ibge:
            series['IPCA'] = ipca_ibge
            source_map['IPCA'] = 'IBGE · SIDRA tabela 1737, variável 63'
        else:
            unavailable.append('IPCA')
        if series.get('IPCA'):
            metadata['IPCA'] = {
                'source': source_map['IPCA'],
                'last_available': _benchmark_latest_month(series['IPCA']),
                'observations': len(series['IPCA']),
                'note': 'O mês corrente só aparece depois da divulgação oficial do IPCA.'
            }
        if ipca_bcb and ipca_ibge:
            bcb_map = {item['mes']: float(item['valor']) for item in ipca_bcb}
            ibge_map = {item['mes']: float(item['valor']) for item in ipca_ibge}
            overlap = sorted(set(bcb_map).intersection(ibge_map))
            if overlap:
                last_overlap = overlap[-1]
                difference = abs(bcb_map[last_overlap] - ibge_map[last_overlap])
                validation['IPCA'] = {
                    'status': 'conferido' if difference <= 0.02 else 'divergencia',
                    'mes': last_overlap,
                    'diferenca_pontos_percentuais': round(difference, 4),
                    'sources': ['BCB SGS 433', 'IBGE SIDRA 1737/63']
                }

    dadosb3_token = _get_api_token('dadosb3')
    hg_token = _get_api_token('hgbrasil')
    brapi_token = _brapi_token()

    yahoo_symbols = {
        'IBOV': ['^BVSP', 'IBOV.SA'],
        'IFIX': ['IFIX.SA', '^IFIX'],
        'SMLL': ['SMLL.SA', '^SMLL'],
        'IDIV': ['IDIV.SA', '^IDIV'],
        'IVVB11': ['IVVB11.SA']
    }
    brapi_symbols = {
        'IBOV': ['^BVSP', 'IBOV'],
        'IFIX': ['IFIX', '^IFIX'],
        'SMLL': ['SMLL', '^SMLL'],
        'IDIV': ['IDIV', '^IDIV']
    }
    hg_symbols = {'IBOV': 'BVSP', 'IFIX': 'IFIX'}

    market_codes = (
        ('IBOV', 'IFIX', 'SMLL', 'IDIV', 'IVVB11')
        if not single_code else
        ((single_code,) if single_code in ('IBOV', 'IFIX', 'SMLL', 'IDIV', 'IVVB11') else ())
    )
    for code in market_codes:
        candidates = []
        sample_candidate = None

        # Dados B3: índice de retorno total, fonte prioritária para os índices nacionais.
        if code in ('IBOV', 'IFIX', 'SMLL', 'IDIV'):
            try:
                result = _benchmark_monthly_dadosb3(code, start, end, dadosb3_token)
                if result:
                    candidate = {
                        'data': result['data'],
                        'source': 'Dados B3 · fechamento de índice de retorno total (dados públicos da B3)',
                        'sample': result['sample'],
                        'note': result.get('note') or '',
                        'citation': result.get('citation') or 'Dados B3'
                    }
                    if result['sample']:
                        sample_candidate = candidate
                    else:
                        candidates.append(candidate)
            except (requests.RequestException, ValueError, TypeError, KeyError):
                pass

        # HG Brasil oferece histórico para IBOV e IFIX; a cobertura depende do plano.
        if code in hg_symbols and hg_token:
            try:
                data = _benchmark_monthly_hg(hg_symbols[code], start, end, hg_token)
                if data:
                    candidates.append({'data': data, 'source': 'HG Brasil · histórico mensal', 'sample': False})
            except (requests.RequestException, ValueError, TypeError, KeyError):
                pass

        # brapi: tenta os códigos cobertos pelo plano; não se presume cobertura.
        if brapi_token and code in brapi_symbols:
            for symbol in brapi_symbols[code]:
                try:
                    data = _benchmark_monthly_brapi(symbol, start, end, brapi_token)
                    if data:
                        candidates.append({'data': data, 'source': f'brapi · histórico mensal ({symbol})', 'sample': False})
                        break
                except (requests.RequestException, ValueError, TypeError, KeyError):
                    continue

        # Yahoo Finance permanece como contingência não oficial para cobrir períodos maiores.
        for symbol in yahoo_symbols.get(code, []):
            try:
                data = _benchmark_monthly_from_yahoo(symbol, start, end)
                if data:
                    candidates.append({'data': data, 'source': f'Yahoo Finance · {symbol} (complementar)', 'sample': False})
                    break
            except (requests.RequestException, ValueError, TypeError, KeyError):
                continue

        # Amostra pública Dados B3 é último recurso; sua limitação será informada na interface.
        if sample_candidate:
            candidates.append(sample_candidate)

        if candidates:
            chosen = candidates[0]
            series[code] = chosen['data']
            source_map[code] = chosen['source']
            metadata[code] = {
                'source': chosen['source'],
                'last_available': _benchmark_latest_month(chosen['data']),
                'observations': len(chosen['data']),
                'sample': bool(chosen.get('sample')),
                'other_sources_available': [item['source'] for item in candidates[1:]],
                'note': chosen.get('note') or ''
            }
        else:
            unavailable.append(code)

    result = {
        'series': series,
        'unavailable': unavailable,
        'source': source_map,
        'meta': metadata,
        'validation': validation,
        'start': requested_start.isoformat(),
        'end': end.isoformat(),
        'updated_at': datetime.now(TZ).isoformat(timespec='seconds'),
        'notes': {
            'IPCA': 'O IPCA é mensal. A competência só aparece depois da divulgação oficial; não se estima o mês corrente.',
            'indices': 'Para IBOV, IFIX, SMLL e IDIV, Dados B3 é priorizado quando a série completa está disponível. Fontes alternativas são identificadas e não são misturadas por média.',
            'IVVB11': 'IVVB11 é um ETF, não um índice. Usa fechamento ajustado quando o provedor oferece esse campo.'
        }
    }
    # Se uma fonte falhar em uma atualização, mantenha a última série válida
    # em vez de apagar a série ou substituir seu valor por indisponível.
    for benchmark_code, benchmark_series in series.items():
        if benchmark_series:
            _wallet_snapshot_store(
                'benchmark-series:' + benchmark_code,
                {
                    'code': benchmark_code,
                    'series': benchmark_series,
                    'source': source_map.get(benchmark_code) or '',
                    'meta': metadata.get(benchmark_code) or {},
                    'updated_at': datetime.now(TZ).isoformat(timespec='seconds'),
                },
                source='Série persistente de benchmark · ' + benchmark_code
            )
    previous = _wallet_snapshot_get('benchmarks:' + cache_key)
    if previous and isinstance(previous.get('payload'), dict):
        prior_payload = previous['payload']
        previous_unavailable = set(prior_payload.get('unavailable') or [])
        current_unavailable = set(result.get('unavailable') or [])
        result = _snapshot_merge_valid(prior_payload, result)
        series_payload = result.get('series') if isinstance(result.get('series'), dict) else {}
        # A atualização parcial de uma série não deve apagar a indisponibilidade
        # conhecida das outras séries que ainda não chegaram à sua vez na fila.
        result['unavailable'] = sorted(
            (previous_unavailable | current_unavailable) - set(series_payload)
        )
        result['cache_info'] = {'persistido': True, 'atualizado_em': previous.get('updated_at'), 'fonte': previous.get('source') or 'SQLite'}
    else:
        result['cache_info'] = {'persistido': False}
    _wallet_snapshot_store('benchmarks:' + cache_key, result, source='BCB/IBGE/Dados B3/Yahoo Finance')
    BENCHMARK_CACHE[cache_key] = {'time': time.time(), 'data': result}
    return result


@app.route('/api/benchmarks')
def api_benchmarks():
    # A página nunca dispara uma coleta histórica completa durante a navegação.
    # A validade é calculada por série, pois o atualizador as renova em rodízio.
    cache_key = '1990-01-01'
    codes = ['CDI', 'IPCA', 'IBOV', 'IFIX', 'SMLL', 'IDIV', 'IVVB11']
    cached = _wallet_snapshot_get('benchmarks:' + cache_key)
    if cached and isinstance(cached.get('payload'), dict):
        payload = dict(cached['payload'])
        now = time.time()
        series_ages = []
        missing_series = []
        oldest_updated_at = None
        for code in codes:
            series_cache = _wallet_snapshot_get('benchmark-series:' + code)
            if not series_cache or not isinstance(series_cache.get('payload'), dict):
                missing_series.append(code)
                series_ages.append(max(0, now - float(cached.get('updated_at') or 0)))
                continue
            updated_at = float(series_cache.get('updated_at') or 0)
            age = max(0, now - updated_at)
            series_ages.append(age)
            if not oldest_updated_at or updated_at < oldest_updated_at:
                oldest_updated_at = updated_at
            if age >= BENCHMARK_CACHE_TTL:
                missing_series.append(code)
        oldest_age = max(series_ages or [0])
        stale = bool(missing_series or oldest_age >= BENCHMARK_CACHE_TTL)
        payload['cache_info'] = {
            'persistido': True,
            'stale': stale,
            'atualizando': stale,
            'updated_at': datetime.fromtimestamp(
                oldest_updated_at or cached.get('updated_at') or now, TZ
            ).isoformat(timespec='seconds'),
            'age_seconds': int(oldest_age),
            'series_pendentes': missing_series,
            'atualizacao_automatica': True,
        }
        BENCHMARK_CACHE[cache_key] = {'time': now - oldest_age, 'data': payload}
        return jsonify(payload)
    return jsonify(
        series={}, unavailable=codes, source={}, meta={}, validation={},
        start='1990-01-01', end=datetime.now(TZ).date().isoformat(),
        updated_at=None,
        cache_info={'persistido': False, 'stale': True, 'atualizando': True,
                    'series_pendentes': codes, 'atualizacao_automatica': True},
    )

def _performance_history_signature(inputs):
    raw = json.dumps(inputs, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _compute_performance_history(inputs):
    operations = [dict(row) for row in inputs.get('operations') or []]
    dividends = [dict(row) for row in inputs.get('dividends') or []]
    imported_positions = [dict(row) for row in inputs.get('imported_positions') or []]
    current_positions = [dict(row) for row in inputs.get('current_positions') or []]
    snapshot_date = inputs.get('snapshot_date')
    history = fetch_portfolio_price_history(operations, [*imported_positions, *current_positions])
    performance = build_portfolio_performance(
        operations, dividends, history=history,
        imported_positions=imported_positions, snapshot_date=snapshot_date,
        current_positions=current_positions
    )
    return_types = sorted({
        str(row.get('tipo') or '').strip().lower()
        for row in [*operations, *imported_positions, *current_positions]
        if row.get('tipo')
    })
    performance_by_type = {}
    for asset_type in return_types:
        type_ops = [row for row in operations if str(row.get('tipo') or '').strip().lower() == asset_type]
        type_positions = [row for row in imported_positions if str(row.get('tipo') or '').strip().lower() == asset_type]
        type_current = [row for row in current_positions if str(row.get('tipo') or '').strip().lower() == asset_type]
        type_tickers = {str(row.get('ticker') or '').upper() for row in [*type_ops, *type_positions, *type_current]}
        type_dividends = [row for row in dividends if str(row.get('ticker') or '').upper() in type_tickers]
        performance_by_type[asset_type] = build_portfolio_performance(
            type_ops, type_dividends, history=history,
            imported_positions=type_positions, snapshot_date=snapshot_date,
            current_positions=type_current
        )
    return {
        'rentabilidade_historica': performance,
        'rentabilidade_por_tipo': performance_by_type,
    }


def _persist_performance_history_snapshot(signature, result):
    """Persist history separately and merge it into the last wallet snapshot."""
    if not isinstance(result, dict):
        return False
    cache_key = 'performance-history:' + str(signature)
    try:
        if not _wallet_snapshot_store(cache_key, result, source='Histórico patrimonial'):
            return False
    except (FileNotFoundError, NotADirectoryError, WalletDeletionInProgress):
        # A conta/carteira pode estar sendo removida enquanto o worker termina.
        # Não recrie cache nem emita warning para um destino que deixou de existir.
        return False
    except (OSError, ValueError, TypeError, sqlite3.Error, RuntimeError) as exc:
        app.logger.warning('Não foi possível persistir o histórico patrimonial no SQLite: %s', exc)
        return False
    try:
        cached = _wallet_snapshot_get('dashboard')
        if not cached or not isinstance(cached.get('payload'), dict):
            return True
        payload = dict(cached['payload'])
        if payload.get('performance_history_signature') != signature:
            return True
        payload.update(result)
        payload['performance_history_pending'] = False
        integrity = payload.setdefault('integridade_dados', {})
        integrity['historico_precos'] = result.get('rentabilidade_historica', {}).get('fontes_historico', {})
        return _wallet_snapshot_store('dashboard', payload, source='Dashboard + histórico')
    except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error) as exc:
        app.logger.warning('Não foi possível atualizar o cache SQLite com o histórico patrimonial: %s', exc)
        return False


def _performance_history_worker(initial_inputs, initial_signature):
    inputs, signature = initial_inputs, initial_signature
    while inputs is not None:
        result = None
        error = None
        try:
            # O contexto permite que os helpers de cache/log usem app.logger e g.
            with app.app_context():
                result = _compute_performance_history(inputs)
        except Exception as exc:
            error = exc
            app.logger.exception('Falha ao reconstruir histórico patrimonial em segundo plano')

        with PERFORMANCE_HISTORY_LOCK:
            if _performance_history_pending() is not None:
                inputs = _performance_history_pending()
                _set_performance_history_pending(None)
                signature = _performance_history_state().get('pending_signature') or _performance_history_signature(inputs)
                _performance_history_state().update({
                    'status': 'running', 'signature': signature,
                    'pending_signature': '', 'result': None, 'error': '', 'updated_at': ''
                })
                continue
            inputs = None
            if error is not None:
                _performance_history_state().update({
                    'status': 'failed', 'result': None,
                    'error': str(error)[:500], 'updated_at': datetime.now(TZ).isoformat(timespec='seconds')
                })
            else:
                _performance_history_state().update({
                    'status': 'ready', 'result': result,
                    'error': '', 'updated_at': datetime.now(TZ).isoformat(timespec='seconds')
                })
        if error is None and result is not None:
            _persist_performance_history_snapshot(signature, result)


def _queue_performance_history(inputs):
    signature = _performance_history_signature(inputs)
    persisted = _wallet_snapshot_get('performance-history:' + signature)
    if persisted and isinstance(persisted.get('payload'), dict):
        with PERFORMANCE_HISTORY_LOCK:
            _performance_history_state().update({
                'status': 'ready', 'signature': signature, 'pending_signature': '',
                'result': persisted['payload'], 'error': '',
                'updated_at': datetime.fromtimestamp(persisted.get('updated_at') or time.time(), TZ).isoformat(timespec='seconds')
            })
        return signature
    with PERFORMANCE_HISTORY_LOCK:
        status = _performance_history_state().get('status')
        current_signature = _performance_history_state().get('signature')
        pending_signature = _performance_history_state().get('pending_signature')
        if status == 'ready' and current_signature == signature:
            return signature
        if status == 'running':
            if current_signature == signature or pending_signature == signature:
                return signature
            _set_performance_history_pending(inputs)
            _performance_history_state()['pending_signature'] = signature
            return signature
        _performance_history_state().update({
            'status': 'running', 'signature': signature,
            'pending_signature': '', 'result': None, 'error': '', 'updated_at': ''
        })
        _set_performance_history_pending(None)
        context = contextvars.copy_context()
        thread = threading.Thread(
            target=lambda: context.run(_performance_history_worker, inputs, signature),
            name='portfolio-performance-history', daemon=True
        )
        thread.start()
    return signature


@app.route('/api/performance-history')
def performance_history_status():
    requested_signature = str(request.args.get('signature') or '')
    with PERFORMANCE_HISTORY_LOCK:
        state = dict(_performance_history_state())
        pending_signature = state.get('pending_signature')
        if requested_signature and requested_signature not in (state.get('signature'), pending_signature):
            return jsonify(status='superseded')
        if requested_signature and requested_signature == pending_signature:
            return jsonify(status='running')
        response = {'status': state.get('status'), 'updated_at': state.get('updated_at')}
        if state.get('status') == 'ready' and isinstance(state.get('result'), dict):
            response.update(state['result'])
        if state.get('status') == 'failed':
            response['erro'] = state.get('error') or 'Não foi possível reconstruir o histórico patrimonial.'
        return jsonify(response)


@app.route('/api/runtime')
def runtime_status():
    """Expose an opaque process identifier so the browser can distinguish Docker boots from F5 reloads."""
    return jsonify(boot_id=BOOT_ID, version=APP_VERSION)


def _serialize_dashboard_full_refresh(view):
    """Prevent the browser and the server scheduler from rebuilding the same dashboard concurrently."""
    def wrapped(*args, **kwargs):
        if request.args.get('full') != '1':
            return view(*args, **kwargs)
        if not DASHBOARD_FULL_REFRESH_LOCK.acquire(blocking=False):
            cached_snapshot = _read_dashboard_snapshot()
            if cached_snapshot and isinstance(cached_snapshot.get('payload'), dict):
                payload = dict(cached_snapshot['payload'])
                payload['cache_info'] = {
                    'cached': True,
                    'stale': True,
                    'needs_refresh': True,
                    'source': cached_snapshot.get('source') or 'SQLite',
                    'saved_at': cached_snapshot.get('saved_at') or '',
                    'age_seconds': cached_snapshot.get('age_seconds') or 0,
                }
                return jsonify(payload)
            return jsonify(erro='A atualização completa da carteira já está em andamento. A primeira leitura será repetida automaticamente.'), 503
        try:
            return view(*args, **kwargs)
        finally:
            DASHBOARD_FULL_REFRESH_LOCK.release()
    wrapped.__name__ = getattr(view, '__name__', 'dashboard')
    return wrapped


@app.route('/api/dashboard')
@_serialize_dashboard_full_refresh
def dashboard():
    # O último dashboard totalmente processado é reaproveitado no F5 quando
    # os bancos, credenciais e as últimas cotações persistidas continuam iguais.
    full_refresh = request.args.get('full') == '1'
    current_only = request.args.get('current_only') == '1'
    cache_only = request.args.get('cache_only') == '1'
    if not full_refresh:
        cached_snapshot = _read_dashboard_snapshot()
        if cached_snapshot:
            cached_payload = dict(cached_snapshot['payload'])
            cached_payload = _apply_summary_rebalance_cache(cached_payload)
            # Lucro total usa todos os recebimentos confirmados da vida da carteira,
            # inclusive de ativos já vendidos, e nunca previsões ou pagamentos futuros.
            cached_as_of = datetime.now(TZ).date()
            cached_receipts = _confirmed_received_proventos(
                _received_proventos_records(), as_of=cached_as_of
            )
            cached_summary = cached_payload.setdefault('resumo', {})
            cached_summary['proventos'] = round(
                sum(float(row.get('valor_total') or 0) for row in cached_receipts), 2
            )
            # Rebuild the 12-month total from the same canonical lifetime receipt
            # list. Cached dashboard values may predate a Pluggy receipt import.
            cached_prov_dash = cached_payload.setdefault('proventos_dashboard', {})
            cached_upcoming = _filter_current_future_proventos(
                cached_prov_dash.get('a_receber') or [], as_of=cached_as_of
            )
            cached_prov_dash['recebidos'] = sorted(
                cached_receipts,
                key=lambda row: str(row.get('data_pagamento') or ''),
                reverse=True
            )
            cached_prov_dash['a_receber'] = sorted(
                cached_upcoming, key=lambda row: str(row.get('data_pagamento') or '')
            )
            cached_month_keys = []
            cached_month_cursor = date(cached_as_of.year, cached_as_of.month, 1)
            for _ in range(11):
                cached_month_cursor = (
                    cached_month_cursor.replace(day=1) - timedelta(days=1)
                ).replace(day=1)
            for _ in range(12):
                cached_month_keys.append(cached_month_cursor.strftime('%Y-%m'))
                cached_month_cursor = (
                    cached_month_cursor.replace(day=28) + timedelta(days=4)
                ).replace(day=1)
            cached_received_by_month = _confirmed_received_proventos_by_month(
                cached_receipts, cached_month_keys, as_of=cached_as_of
            )
            cached_monthly_average = _received_proventos_monthly_average(
                cached_received_by_month, cached_month_keys
            )
            cached_prov_dash['mensal'] = _build_proventos_monthly_values(
                cached_month_keys, cached_received_by_month,
                upcoming=cached_upcoming, as_of=cached_as_of
            )
            cached_prov_dash['total_12m'] = cached_monthly_average['total']
            cached_prov_dash['media_mensal'] = cached_monthly_average['average']
            cached_prov_dash['media_mensal_meses'] = cached_monthly_average['months']
            cached_prov_dash['total_confirmado_12m'] = _confirmed_proventos_total_12m(
                cached_monthly_average['total'], cached_upcoming, as_of=cached_as_of
            )
            # Enriquecer também snapshots antigos que ainda não carregavam as
            # decisões persistidas evita que o F5 mostre um cálculo transitório.
            _wallet_snapshot_store('dashboard', cached_payload, source='Dashboard + cache de rebalanceamento')
            cached_items = cached_payload.get('itens', [])
            try:
                _queue_proventos_sync(
                    force=False, quote_items=cached_items, active_items=cached_items
                )
            except Exception as sync_exc:
                app.logger.debug('Não foi possível enfileirar atualização de proventos no dashboard cacheado: %s', sync_exc)
            cached_payload['cache_info'] = {
                'cached': True,
                'stale': True,
                'needs_refresh': True,
                'source': cached_snapshot.get('source') or 'SQLite',
                'saved_at': cached_snapshot['saved_at'],
                'age_seconds': cached_snapshot['age_seconds']
            }
            return jsonify(cached_payload)
    if full_refresh:
        # A primeira etapa força cotações recentes e indexadores, mas não espera
        # sincronização de proventos nem histórico de preços para liberar os valores.
        force_quotes = request.args.get('refresh_quotes') != '0'
        quote_source = None
        next_provider_index = None
        quote_providers = []
        if force_quotes:
            quote_source, next_provider_index, quote_providers = _quote_source_for_page_reload()
        portfolio_before_sync = (
            carteira(use_cached_market_quotes=True).json if cache_only
            else carteira(force_refresh_quotes=force_quotes, quote_source=quote_source).json
        )
        if force_quotes and quote_source:
            _wallet_snapshot_store(
                'portfolio-quote-round:v1',
                {
                    'schema_version': 2,
                    'source_provider': quote_source,
                    'next_provider_index': next_provider_index,
                    'last_run_at': datetime.now(TZ).isoformat(timespec='seconds'),
                    'rotation_interval_seconds': _quote_rotation_interval_seconds(providers=quote_providers),
                    'trigger': 'page-reload',
                },
                source='Rodizio de APIs por recarregamento da pagina'
            )
        if current_only:
            sync_status = _proventos_sync_cache().get('result') or {
                'ok': True,
                'mensagem': 'Valores atuais conferidos. Histórico e sincronização complementar seguem em segundo plano.'
            }
        else:
            sync_status = _queue_proventos_sync(
                force=False,
                quote_items=portfolio_before_sync.get('itens', []),
                active_items=portfolio_before_sync.get('itens', [])
            )
        portfolio = portfolio_before_sync if cache_only else carteira().json
    else:
        portfolio = carteira(use_cached_quotes=True).json
        sync_status = _queue_proventos_sync(
            force=False, quote_items=portfolio.get('itens', []),
            active_items=portfolio.get('itens', [])
        )
    portfolio = _apply_summary_rebalance_cache(portfolio)
    ops = [dict(r) for r in db().execute("SELECT * FROM operacoes WHERE status='executada' ORDER BY data,id").fetchall()]
    scheduled = [dict(r) for r in db().execute("SELECT * FROM operacoes WHERE status='agendada' ORDER BY data_execucao,id").fetchall()]
    active_tickers = {str(item.get('ticker') or '').upper() for item in portfolio.get('itens', []) if item.get('ticker')}
    today = datetime.now(TZ).date()
    # Recebimentos realizados pertencem ao histórico do investidor, inclusive
    # ativos que foram vendidos. Apenas previsões e cards por ativo usam posições atuais.
    # A origem é sempre uma transação Pluggy importada; calendário de APIs não comprova crédito.
    received_records = _confirmed_received_proventos(_received_proventos_records(), as_of=today)
    # A legenda Dividendos recebidos do card Lucro total é o acumulado histórico
    # integral, incluindo ativos vendidos. O histórico canônico é confirmado pela
    # Pluggy e não depende da posição atual de cada ativo.
    portfolio.setdefault('resumo', {})['proventos'] = round(
        sum(float(row.get('valor_total') or 0) for row in received_records), 2
    )
    if active_tickers:
        marks = ','.join('?' for _ in active_tickers)
        pending_rows = [dict(r) for r in db().execute("SELECT * FROM proventos_api WHERE status='A receber' AND UPPER(ticker) IN (" + marks + ") ORDER BY data_pagamento,ticker", tuple(sorted(active_tickers))).fetchall()]
        manual_rows = [dict(r) for r in db().execute('SELECT * FROM proventos WHERE UPPER(ticker) IN (' + marks + ') ORDER BY data', tuple(sorted(active_tickers))).fetchall()]
    else:
        pending_rows = []
        manual_rows = []

    monthly = {}
    for op in ops:
        month = op['data'][:7]
        sign = 1 if op['lado'] == 'compra' else -1
        monthly[month] = monthly.get(month, 0) + sign * (op['quantidade'] * op['preco'] + float(op.get('custos') or 0))

    month_keys = []
    cursor = date(today.year, today.month, 1)
    for _ in range(11):
        cursor = (cursor.replace(day=1) - timedelta(days=1)).replace(day=1)
    for _ in range(12):
        month_keys.append(cursor.strftime('%Y-%m'))
        cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)

    detailed = [dict(item) for item in received_records]
    received_by_month = _confirmed_received_proventos_by_month(detailed, month_keys, as_of=today)

    # Pagamentos futuros já declarados. Prioriza lastDatePrior; quando a cotação
    # antiga só informa exDate, a data-com aproximada e a quantidade são sinalizadas.
    upcoming = []
    manual_keys = {(str(row['ticker']).upper(), str(row['data'])[:10], round(float(row['valor_total'] or 0), 2)) for row in manual_rows}
    # Lançamentos manuais no mês atual ou em meses futuros são previsões,
    # não recebimentos confirmados. Preserve-os como A receber até a confirmação Pluggy.
    for row in manual_rows:
        payment_date = _api_date(row.get('data'))
        if payment_date and _pluggy_confirmed_provento_exists(
            row.get('ticker'), payment_date, row.get('valor_total')
        ):
            continue
        if payment_date:
            upcoming.append({
                'ticker':str(row['ticker']).upper(),'tipo':'Provento manual','tipo_ativo':typesafe_asset_type(row['ticker']),
                'status':'A receber','data_com':None,'data_pagamento':payment_date,'quantidade':None,
                'valor_por_ativo':None,'valor_total':float(row['valor_total'] or 0),'origem':'Manual',
                'tipo_evento':'PROVENTO','remarks':'Data e valor informados manualmente; pagamento sem confirmação automática.'
            })
    for row in pending_rows:
        row_payment_date = _api_date(row.get('data_pagamento'))
        if row_payment_date and _pluggy_confirmed_provento_exists(
            row.get('ticker'), row_payment_date, row.get('valor_total'),
            event_type=row.get('tipo_evento'), record_date=row.get('data_com')
        ):
            continue
        key=(str(row['ticker']).upper(),str(row['data_pagamento'])[:10],round(float(row['valor_total'] or 0),2))
        if key in manual_keys:
            continue
        upcoming.append({
            'ticker':row['ticker'],'tipo':row['tipo_evento'],'tipo_ativo':row['tipo_ativo'],
            'status':'A receber','data_com':row['data_com'],'data_pagamento':row['data_pagamento'],
            'quantidade':float(row['quantidade'] or 0),'valor_por_ativo':float(row['valor_por_ativo'] or 0),
            'valor_total':float(row['valor_total'] or 0),'origem':('Fonte histórica' if 'Alpha Vantage' in str(row.get('remarks') or '') else 'brapi'),'tipo_evento':row['tipo_evento'],
            'remarks':row.get('remarks','')
        })

    # Fallback visual da versão estável: eventos anunciados vindos da cotação v1
    # aparecem mesmo se o módulo v2 de dividendos não estiver habilitado no plano.
    # Esses itens são deduplicados com o histórico sincronizado e não substituem
    # os pagamentos confirmados do banco.
    pending_keys = {
        (str(item.get('ticker') or '').upper(), str(item.get('data_pagamento') or '')[:10],
         str(item.get('tipo_evento') or item.get('tipo') or '').upper(), round(float(item.get('valor_por_ativo') or 0), 8))
        for item in upcoming
    }
    pending_amount_keys = {(str(item.get('ticker') or '').upper(), str(item.get('data_pagamento') or '')[:10], round(float(item.get('valor_total') or 0), 2)) for item in upcoming}
    manual_pending_keys = {
        (str(row['ticker']).upper(), str(row['data'])[:10], round(float(row['valor_total'] or 0), 2))
        for row in manual_rows if str(row.get('data') or '')[:7] >= today.strftime('%Y-%m')
    }
    for item in portfolio.get('itens', []):
        ticker = str(item.get('ticker') or '').upper()
        kind = str(item.get('tipo') or '').lower()
        if not ticker or kind == 'renda_fixa':
            continue
        quote = cotacao(ticker) if full_refresh else cotacao_cacheada(ticker)
        events = ((quote.get('dividendsData') or {}).get('cashDividends') or [])
        for event in events:
            payment_date = _api_date(event.get('paymentDate') or event.get('payment_date'))
            if not payment_date:
                continue
            payment_day = date.fromisoformat(payment_date)
            # Payment-date forecasts that have already elapsed are ignored.
            if payment_day < today:
                continue
            try:
                rate = float(event.get('rawRate') or event.get('rate') or event.get('value') or 0)
            except (TypeError, ValueError):
                rate = 0.0
            if rate <= 0:
                continue
            official_date = _api_date(event.get('lastDatePrior'))
            ex_date = _api_date(event.get('exDate'))
            estimated = False
            record_date = official_date
            if not record_date and ex_date:
                try:
                    record_date = previous_b3_session(date.fromisoformat(ex_date)).isoformat()
                    estimated = True
                except ValueError:
                    record_date = ''
            try:
                if record_date:
                    quantity, quantity_method = position_quantity_on_date_details(ticker, record_date)
                else:
                    quantity = float(item.get('quantidade') or 0)
                    quantity_method = 'posição atual (data-com ausente na fonte)'
            except Exception:
                quantity, quantity_method = 0.0, 'quantidade indisponível'
            if quantity <= 1e-8:
                continue
            event_type = str(event.get('label') or event.get('type') or ('RENDIMENTO' if kind == 'fii' else 'PROVENTO')).upper()
            dedupe = (ticker, payment_date, event_type, round(rate, 8))
            if dedupe in pending_keys or (ticker, payment_date, round(quantity * rate, 2)) in manual_pending_keys or (ticker, payment_date, round(quantity * rate, 2)) in pending_amount_keys:
                continue
            remarks = str(event.get('remarks') or '')
            if estimated:
                remarks = (remarks + ' Data-com estimada pela véspera do exDate; confira o informe oficial.').strip()
            if quantity_method.startswith('reconstruída'):
                remarks = (remarks + ' Quantidade reconstruída a partir do saldo-base; depende da completude das operações cadastradas.').strip()
            elif quantity_method.startswith('posição atual'):
                remarks = (remarks + ' Quantidade estimada pela posição atual, pois a fonte não informou data-com.').strip()
            upcoming.append({
                'ticker':ticker,'tipo':event_type,'tipo_ativo':kind,'status':'A receber',
                'data_com':record_date or None,'data_pagamento':payment_date,
                'quantidade':round(quantity,8),'valor_por_ativo':round(rate,8),
                'valor_total':round(quantity*rate,2),'origem':'Cotação v1','tipo_evento':event_type,
                'remarks':remarks
            })
            pending_keys.add(dedupe)
            pending_amount_keys.add((ticker, payment_date, round(quantity * rate, 2)))

    # Only today's and future unpaid forecasts are visible. Expired events
    # remain stored in SQLite but are excluded from tables, charts and totals.
    upcoming = _filter_current_future_proventos(upcoming, as_of=today)

    # Keep the monthly payload aligned with the two visible categories.
    monthly_values = _build_proventos_monthly_values(
        month_keys, received_by_month, upcoming=upcoming, as_of=today
    )
    received_monthly_average = _received_proventos_monthly_average(received_by_month, month_keys)
    total_12m = received_monthly_average['total']
    total_confirmed_12m = _confirmed_proventos_total_12m(total_12m, upcoming, as_of=today)
    portfolio_total = round(sum(float(x.get('valor_atual') or 0) for x in portfolio.get('itens', [])), 2)
    # O card Maiores pagadores considera o histórico integral de recebimentos,
    # inclusive ativos que já não estejam na carteira atual. A fonte canônica
    # exige status Pago e data de pagamento não posterior à data local atual.
    # A mesma lista histórica completa é usada no ranking, sem filtrar ativos vendidos.
    all_confirmed_received = _confirmed_received_proventos(detailed, as_of=today)
    paid_by_ticker = {}
    for receipt in all_confirmed_received:
        if not _is_income_event(receipt.get('tipo_evento')):
            continue
        ticker = str(receipt.get('ticker') or '').strip().upper()
        amount = float(receipt.get('valor_total') or 0)
        if not ticker or not math.isfinite(amount) or amount <= 0:
            continue
        bucket = paid_by_ticker.setdefault(ticker, {
            'ticker': ticker,
            'tipo_ativo': receipt.get('tipo_ativo') or typesafe_asset_type(ticker),
            'status': 'Pago',
            'data_pagamento': receipt.get('data_pagamento'),
            'valor_total': 0.0,
        })
        bucket['valor_total'] += amount
        if str(receipt.get('data_pagamento') or '') > str(bucket.get('data_pagamento') or ''):
            bucket['data_pagamento'] = receipt.get('data_pagamento')
    top_paid_payers = sorted(
        paid_by_ticker.values(),
        key=lambda item: (-round(float(item['valor_total']), 2), item['ticker'])
    )[:2]
    for item in top_paid_payers:
        item['valor_total'] = round(float(item['valor_total']), 2)
    type_totals = {}
    for event in detailed:
        if _is_income_event(event.get('tipo_evento')):
            type_totals[event['ticker']] = type_totals.get(event['ticker'], 0.0) + float(event.get('valor_total') or 0)

    base_date = snapshot_date_for()
    imported_rows = [dict(row) for row in db().execute(
        'SELECT ticker,tipo,quantidade,preco_medio,preco_base,data_base,nome,origem FROM saldos_importados WHERE data_base=? ORDER BY tipo,nome,ticker',
        (base_date,)
    ).fetchall()] if base_date else []
    # Modified Dietz recebe pagamentos efetivos; adjustedClose evita contar o
    # mesmo provento duas vezes. A posição-base também informa a cobertura atual.
    performance_dividends = [
        {'ticker':item['ticker'],'data':item['data_pagamento'],'valor_total':item['valor_total'],'tipo_evento':item.get('tipo_evento')}
        for item in detailed if _is_income_event(item.get('tipo_evento'))
    ]
    performance_pending = False
    performance_signature = ''
    if full_refresh and not current_only:
        performance_inputs = {
            'operations': ops,
            'dividends': performance_dividends,
            'imported_positions': imported_rows,
            'snapshot_date': base_date,
            'current_positions': [dict(row) for row in portfolio.get('itens', [])]
        }
        performance_signature = _queue_performance_history(performance_inputs)
        performance_pending = True
        # Resposta imediata: a consulta histórica (que pode consumir uma chamada
        # por ativo no plano gratuito) é executada em worker e consultada por polling.
        performance = {
            'series_12m': [], 'series_total': [], 'series_roi_total': [],
            'series_patrimonio': [], 'rentabilidade_12m': None,
            'rentabilidade_total': None, 'meses_disponiveis': 0,
            'primeiro_mes': None, 'historico_completo': False,
            'historico_parcial': True, 'ativos_sem_historico': [],
            'ativos_com_historico': 0, 'total_ativos': len(portfolio.get('itens', [])),
            'fontes_historico': {}
        }
        performance_by_type = {}
    else:
        # Estrutura compatível com a interface enquanto o histórico é carregado.
        performance = {
            'series_12m': [], 'series_total': [], 'series_roi_total': [],
            'series_patrimonio': [], 'rentabilidade_12m': None,
            'rentabilidade_total': None, 'meses_disponiveis': 0,
            'primeiro_mes': None, 'historico_completo': False,
            'historico_parcial': True, 'ativos_sem_historico': [],
            'ativos_com_historico': 0, 'total_ativos': len(portfolio.get('itens', [])),
            'fontes_historico': {}
        }
        performance_by_type = {}
    dashboard_response = jsonify(**portfolio, operacoes=ops, agendadas=scheduled, proventos=manual_rows,
        saldos_importados=imported_rows, data_base_snapshot=base_date,
        aportes_mensais=monthly, proventos_mensais=received_by_month,
        rentabilidade_historica=performance, rentabilidade_por_tipo=performance_by_type,
        performance_history_pending=performance_pending, performance_history_signature=performance_signature,
        integridade_dados={
            'cotacoes': {item['ticker']: {'fonte': item.get('cotacao_origem'), 'disponivel': bool(item.get('cotacao_disponivel'))} for item in portfolio.get('itens', [])},
            'historico_precos': performance.get('fontes_historico', {}),
            'proventos': {'fonte_canonica': 'Transações de investimento confirmadas pela Pluggy', 'escopo_recebidos': 'histórico integral, incluindo ativos vendidos', 'escopo_a_receber': 'ativos com posição atual', 'deduplicacao': 'ID externo Pluggy + categoria/data/valor estritos para conciliar previsões', 'sincronizacao': sync_status}
        },
        proventos_dashboard={
            'mensal':monthly_values,'total_12m':total_12m,'total_confirmado_12m':total_confirmed_12m,'media_mensal':received_monthly_average['average'],'media_mensal_meses':received_monthly_average['months'],
            'total_carteira':portfolio_total,'recebidos':sorted(detailed,key=lambda x:x['data_pagamento'],reverse=True),
            'a_receber':sorted(upcoming,key=lambda x:x['data_pagamento']),
            'maiores_pagadores':top_paid_payers,
            'distribuicao':type_totals,'sincronizacao':sync_status
        })
    response_payload = dashboard_response.get_json()
    if full_refresh:
        try:
            saved_at = _write_dashboard_snapshot(response_payload)
            persisted_dashboard = _wallet_snapshot_get('dashboard')
            if persisted_dashboard and isinstance(persisted_dashboard.get('payload'), dict):
                response_payload = dict(persisted_dashboard['payload'])
            response_payload['cache_info'] = {'cached': False, 'saved_at': saved_at, 'age_seconds': 0, 'source': 'SQLite'}
            if performance_signature:
                with PERFORMANCE_HISTORY_LOCK:
                    ready_result = (_performance_history_state().get('result')
                                    if _performance_history_state().get('status') == 'ready'
                                    and _performance_history_state().get('signature') == performance_signature else None)
                if ready_result:
                    _persist_performance_history_snapshot(performance_signature, ready_result)
        except (OSError, TypeError, ValueError, sqlite3.Error) as cache_error:
            app.logger.warning('Não foi possível salvar o cache do dashboard: %s', cache_error)
            response_payload['cache_info'] = {'cached': False, 'saved_at': '', 'cache_error': True}
    else:
        response_payload['cache_info'] = {'cached': False, 'saved_at': ''}
    return jsonify(response_payload)


# Consulta de renda variável: ações, FIIs, ETFs, BDRs, mercado internacional e cripto.
VARIABLE_ASSET_TYPES = {
    'acao': {'label': 'Ações', 'source': 'brapi', 'market_type': 'stock', 'market_subtype': 'stock'},
    'fii': {'label': 'FIIs', 'source': 'brapi_fii', 'market_type': 'fund', 'market_subtype': 'fii'},
    'etf': {'label': 'ETFs', 'source': 'brapi', 'market_type': 'fund', 'market_subtype': 'etf'},
    'internacional': {'label': 'ETFs Internacionais', 'source': 'brapi', 'market_type': 'fund', 'market_subtype': 'etf'},
    'bdr': {'label': 'BDRs', 'source': 'brapi', 'market_type': 'bdr', 'market_subtype': 'bdr'},
    'stocks': {'label': 'Stocks', 'source': 'yahoo'},
    'reit': {'label': 'REITs', 'source': 'yahoo'},
    'cripto': {'label': 'Criptomoedas', 'source': 'brapi_crypto'},
}
VARIABLE_ASSET_RANGES = {'1mo', '3mo', '6mo', '1y', '2y', '5y', '10y', 'ytd', 'max'}


def _variable_asset_symbol(tipo, ticker):
    tipo = str(tipo or '').strip().lower()
    symbol = str(ticker or '').strip().upper()
    if tipo not in VARIABLE_ASSET_TYPES:
        return '', 'Classe de ativo não disponível nesta consulta.'
    if tipo in ('stocks', 'reit'):
        valid = re.fullmatch(r'[A-Z0-9][A-Z0-9.^=_-]{0,19}', symbol)
    elif tipo == 'cripto':
        valid = re.fullmatch(r'[A-Z0-9]{2,12}', symbol)
    else:
        valid = re.fullmatch(r'[A-Z0-9]{4,12}', symbol)
    if not valid:
        return '', 'Informe um ticker válido para a classe selecionada.'
    return symbol, ''


def _variable_period_dates(period):
    today = datetime.now(TZ).date()
    days = {'1mo': 31, '3mo': 93, '6mo': 186, '1y': 366, '2y': 731, '5y': 1827, '10y': 3653}
    if period == 'ytd':
        start = date(today.year, 1, 1)
    elif period == 'max':
        start = date(1990, 1, 1)
    else:
        start = today - timedelta(days=days.get(period, 366))
    return start.isoformat(), today.isoformat()


def _variable_market_response(provider, url, params=None, headers=None, timeout=12,
                              cache_ttl=None, stale_ttl=None):
    """Resposta JSON cacheada de um provedor sem deixar exceções escaparem da rota."""
    try:
        if provider == 'brapi':
            response = _brapi_get(url, params=params, headers=headers, timeout=timeout,
                                  cache_ttl=cache_ttl, stale_ttl=stale_ttl)
        else:
            response = _provider_get(provider, url, params=params, headers=headers or {}, timeout=timeout,
                                     cache_ttl=cache_ttl or 1800, stale_ttl=stale_ttl or 86400, budgeted=True)
        status = int(getattr(response, 'status_code', 0) or 0)
        if status >= 400:
            return {}, False, f'HTTP {status}'
        payload = response.json()
        if isinstance(payload, list):
            payload = {'results': payload}
        if not isinstance(payload, dict):
            return {}, False, 'A fonte retornou uma resposta em formato inesperado.'
        stale = str(response.headers.get('X-LonelyWallet-Cache') or '').lower() == 'stale'
        return payload, stale, ''
    except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
        return {}, False, safe_error_text(exc, 160)


def _variable_brapi_headers():
    token = _brapi_token()
    return {'Authorization': f'Bearer {token}'} if token else {}


def _variable_brapi_url(path):
    return 'https://brapi.dev/api/' + str(path).lstrip('/')


def _variable_yahoo_symbol(tipo, symbol):
    # Assets brasileiros não são transformados silenciosamente em listagens americanas.
    return symbol if tipo in ('stocks', 'reit') else symbol


def _is_international_b3_etf(item):
    ticker = str((item or {}).get('ticker') or '').upper()
    name = str((item or {}).get('nome') or '').casefold()
    known = {'IVVB11', 'NASD11', 'WRLD11', 'ACWI11', 'EURP11', 'USTK11', 'TECK11',
             'BIVB39', 'BIEF39', 'BIEM39', 'BEWJ39', 'BIXU39', 'BIEU39', 'BCHI39',
             'BIVW39', 'BQQQ39', 'BSPX39', 'BGLD39', 'BIAU39', 'BEME39'}
    if ticker in known:
        return True
    markers = ('s&p', 'nasdaq', 'msci', 'world', 'global', 'eua', 'estados unidos',
               'europe', 'europa', 'japan', 'japão', 'china', 'emerging markets',
               'mercados emergentes', 'ftse', 'dow jones', 'sp 500', 'sp500', 'hang seng',
               'us treasury', 'treasury', 'dolar', 'dólar')
    return any(marker in name for marker in markers)


def _variable_quote_list(tipo, query='', limit=10):
    """Pesquisa ativos da B3 por ticker ou nome usando o catálogo público brapi.

    /api/quote/list é o endpoint de mercado que aceita busca parcial por nome
    da empresa e por ticker. /api/v2/tickers é apenas o catálogo de símbolos e
    não deve ser usado para autocomplete por nome.
    """
    if tipo not in ('acao', 'fii', 'etf', 'internacional', 'bdr'):
        return [], False, 'Classe não suportada pelo catálogo da B3.'
    market_type = {'acao': 'stock', 'fii': 'fund', 'etf': 'fund',
                   'internacional': 'fund', 'bdr': 'bdr'}[tipo]
    subtype = {'acao': 'stock', 'fii': 'fii', 'etf': 'etf',
               'internacional': 'etf', 'bdr': 'bdr'}[tipo]
    params = {
        'page': 1,
        'limit': max(1, min(int(limit), 2000)),
        'sortBy': 'volume',
        'sortOrder': 'desc',
        'type': market_type,
        'subType': subtype,
    }
    if query:
        params['search'] = str(query)[:80]
    payload, stale, error = _variable_market_response(
        'brapi', _variable_brapi_url('quote/list'), params=params,
        headers={}, timeout=12, cache_ttl=15 * 60, stale_ttl=24 * 3600)
    # A rota /quote/list entrega os ativos em "stocks". Mantemos aliases
    # defensivos para respostas de versões anteriores do provedor.
    rows = payload.get('stocks') if isinstance(payload.get('stocks'), list) else None
    if rows is None:
        rows = payload.get('results') if isinstance(payload.get('results'), list) else []
    items = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ticker = str(row.get('stock') or row.get('symbol') or row.get('ticker') or '').strip().upper()
        if not ticker:
            continue
        name = row.get('longName') or row.get('companyName') or row.get('name') or row.get('shortName') or ticker
        normalized = {
            'ticker': ticker,
            'nome': str(name),
            'preco': finite_number(row.get('close') if row.get('close') is not None else row.get('price')),
            'variacao': finite_number(row.get('changePercent') if row.get('changePercent') is not None else row.get('change')),
            'volume': finite_number(row.get('volume')),
            'valor_mercado': finite_number(row.get('market_cap') if row.get('market_cap') is not None else row.get('marketCap')),
            'tipo': tipo,
            'provider': 'brapi',
            'logo': row.get('logourl') or row.get('logo') or row.get('logoUrl') or row.get('logoURL') or '',
            'setor': row.get('sector') or '',
            'subsetor': row.get('subsector') or '',
            'moeda': row.get('currency') or 'BRL',
            'exchange': row.get('exchange') or row.get('exchangeName') or 'B3',
            'subtipo': row.get('subType') or subtype,
        }
        if tipo != 'internacional' or _is_international_b3_etf(normalized):
            items.append(normalized)
    return items[:max(1, min(int(limit), 2000))], stale, error


def _variable_fii_list(query='', limit=10, sort_by='totalInvestors'):
    """Consulta o catálogo próprio de FIIs; evita misturar FIIs a ações/fundos genéricos."""
    params = {
        'page': 1,
        'limit': max(1, min(int(limit), 30)),
        'sortBy': sort_by,
        'sortOrder': 'desc',
    }
    if query:
        params['search'] = str(query)[:60]
    payload, stale, error = _variable_market_response(
        'brapi', _variable_brapi_url('v2/fii/list'), params=params,
        headers=_variable_brapi_headers(), timeout=12, cache_ttl=3 * 3600, stale_ttl=7 * 86400)
    return normalize_fii_list(payload or {}), stale, error


def _variable_yahoo_search(tipo, query):
    """Busca complementar por nome/ticker; para ativos B3 só aceita listagens .SA."""
    headers = {'User-Agent': USER_AGENT, 'Accept': 'application/json'}
    payload, stale, error = _variable_market_response(
        'yahoo', 'https://query1.finance.yahoo.com/v1/finance/search',
        params={'q': str(query)[:60], 'quotesCount': 20, 'newsCount': 0, 'enableFuzzyQuery': 'true'},
        headers=headers, timeout=10, cache_ttl=6 * 3600, stale_ttl=2 * 86400)
    items = []
    b3_types = {'acao', 'fii', 'etf', 'internacional', 'bdr'}
    for row in payload.get('quotes', []) if isinstance(payload.get('quotes'), list) else []:
        if not isinstance(row, dict):
            continue
        quote_type = str(row.get('quoteType') or '').upper()
        raw_ticker = str(row.get('symbol') or '').strip().upper()
        ticker = raw_ticker
        exchange = str(row.get('exchDisp') or row.get('exchange') or '')
        if tipo in b3_types:
            # O fallback internacional do Yahoo não pode converter, por exemplo,
            # VALE3 em VALE (NYSE). Somente símbolos B3 .SA são aceitos aqui.
            if not ticker.endswith('.SA') or quote_type not in ('EQUITY', 'ETF'):
                continue
            ticker = ticker[:-3]
            if tipo == 'fii' and not re.fullmatch(r'[A-Z]{4,6}11', ticker):
                continue
            if tipo == 'acao' and not re.fullmatch(r'[A-Z0-9]{4,6}\d{1,2}', ticker):
                continue
            if tipo in ('etf', 'internacional') and not re.fullmatch(r'[A-Z0-9]{4,6}\d{2}', ticker):
                continue
            if tipo == 'bdr' and not re.fullmatch(r'[A-Z]{4,6}(?:34|35|39)', ticker):
                continue
        elif tipo in ('reit', 'stocks'):
            if quote_type not in ('EQUITY', 'ETF'):
                continue
        if not ticker or not re.fullmatch(r'[A-Z0-9.^=_-]{1,20}', ticker):
            continue
        name = str(row.get('longname') or row.get('shortname') or row.get('name') or ticker)
        items.append({
            'ticker': ticker,
            'nome': name,
            'preco': finite_number(row.get('regularMarketPrice') or row.get('price')),
            'tipo': tipo, 'provider': 'Yahoo Finance (complementar)',
            'exchange': exchange,
            'moeda': str(row.get('currency') or ('BRL' if tipo in b3_types else 'USD')),
        })
    # Evita duplicidade e mantém a ordem de relevância fornecida pelo Yahoo.
    seen = set()
    result = []
    for item in items:
        if item['ticker'] in seen:
            continue
        seen.add(item['ticker'])
        result.append(item)
    return result[:10], stale, error


def _variable_yahoo_trending(limit=8):
    payload, stale, error = _variable_market_response(
        'yahoo', 'https://query1.finance.yahoo.com/v1/finance/trending/US',
        params={'count': max(1, min(int(limit) * 2, 30))},
        headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
        timeout=10, cache_ttl=30 * 60, stale_ttl=6 * 3600)
    finance = payload.get('finance') if isinstance(payload.get('finance'), dict) else {}
    result = (finance.get('result') or [{}])
    rows = result[0].get('quotes', []) if result and isinstance(result[0], dict) else []
    items = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        ticker = str(row.get('symbol') or '').strip().upper()
        quote_type = str(row.get('quoteType') or '').upper()
        if not ticker or quote_type not in ('EQUITY', 'ETF'):
            continue
        items.append({'ticker': ticker, 'nome': str(row.get('shortName') or row.get('longName') or ticker),
                      'preco': None, 'tipo': 'stocks', 'provider': 'Yahoo Finance'})
        if len(items) >= limit:
            break
    return items, stale, error


def _variable_crypto_search(query):
    known = [
        ('BTC', 'Bitcoin'), ('ETH', 'Ethereum'), ('USDT', 'Tether'), ('BNB', 'BNB'),
        ('XRP', 'XRP'), ('SOL', 'Solana'), ('USDC', 'USD Coin'), ('ADA', 'Cardano'),
        ('DOGE', 'Dogecoin'), ('TRX', 'TRON'), ('AVAX', 'Avalanche'), ('LINK', 'Chainlink'),
        ('DOT', 'Polkadot'), ('LTC', 'Litecoin'), ('BCH', 'Bitcoin Cash'),
    ]
    q = str(query or '').strip().casefold()
    name_by_ticker = {ticker: name for ticker, name in known}
    # Resolve common names locally first; this also works while a provider is down.
    local = [{'ticker': ticker, 'nome': name, 'preco': None, 'tipo': 'cripto', 'provider': 'brapi'}
             for ticker, name in known if not q or q in ticker.casefold() or q in name.casefold()]
    headers = _variable_brapi_headers()
    payload, stale, error = _variable_market_response(
        'brapi', _variable_brapi_url('v2/crypto/available'),
        params={'search': str(query or '')[:40]} if query else {},
        headers=headers, timeout=10, cache_ttl=12 * 3600, stale_ttl=3 * 86400)
    available = payload.get('coins') if isinstance(payload.get('coins'), list) else []
    if available:
        rows = [str(item).strip().upper() for item in available
                if isinstance(item, str) and re.fullmatch(r'[A-Z0-9]{2,12}', item.strip().upper())]
        remote = [{'ticker': ticker, 'nome': name_by_ticker.get(ticker, ticker), 'preco': None,
                   'tipo': 'cripto', 'provider': 'brapi'} for ticker in rows]
        if q:
            remote = [item for item in remote if q in item['ticker'].casefold() or q in item['nome'].casefold()]
        if remote:
            return remote[:10]
    # CoinGecko expande o catálogo quando a brapi não libera a lista de cripto
    # para o plano configurado. Só é consultado quando há chave Demo cadastrada.
    cg_token = _get_api_token('coingecko')
    if cg_token:
        markets, cg_stale, cg_error = _variable_market_response(
            'coingecko', 'https://api.coingecko.com/api/v3/coins/markets',
            params={'vs_currency': 'brl', 'order': 'market_cap_desc', 'per_page': 100, 'page': 1,
                    'sparkline': 'false'},
            headers={'x-cg-demo-api-key': cg_token, 'Accept': 'application/json'},
            timeout=15, cache_ttl=15 * 60, stale_ttl=6 * 3600)
        rows = markets.get('results') if isinstance(markets, dict) else []
        cg_items = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            ticker = str(row.get('symbol') or '').upper()
            name = str(row.get('name') or ticker)
            if not ticker or not re.fullmatch(r'[A-Z0-9]{2,12}', ticker):
                continue
            if q and q not in ticker.casefold() and q not in name.casefold():
                continue
            cg_items.append({'ticker': ticker, 'nome': name,
                             'preco': finite_number(row.get('current_price')),
                             'moeda': 'BRL', 'tipo': 'cripto', 'provider': 'CoinGecko'})
        if cg_items:
            return cg_items[:10]
    return local[:10]


@app.route('/api/ativos/busca')
@app.route('/api/consulta-ativos/busca')
def busca_ativos():
    termo = str(request.args.get('q', '')).strip()
    tipo = str(request.args.get('tipo', 'acao')).lower()
    if tipo not in VARIABLE_ASSET_TYPES:
        return jsonify(itens=[], mensagem='Selecione uma classe de renda variável válida.'), 400
    if len(termo) < 1:
        return jsonify(itens=[])
    try:
        if tipo in ('acao', 'fii', 'etf', 'internacional', 'bdr'):
            items, stale, error = _variable_quote_list(tipo, termo, 12)
            # Para ETFs internacionais, mantenha somente produtos com exposição
            # internacional identificável pelo ticker/nome ou lista conhecida.
            if tipo == 'internacional':
                items = [item for item in items if _is_international_b3_etf(item)]
            # A lista dedicada de FIIs acrescenta CNPJ e dados cadastrais quando
            # o plano permite. A busca pública quote/list continua sendo o fallback
            # para encontrar ticker/nome mesmo sem FII Pro.
            if tipo == 'fii':
                fii_items, fii_stale, fii_error = _variable_fii_list(termo, 12, 'totalInvestors')
                if fii_items:
                    by_ticker = {item['ticker']: item for item in items}
                    by_ticker.update({item['ticker']: {**by_ticker.get(item['ticker'], {}), **item,
                                                       'tipo': 'fii', 'provider': 'brapi'} for item in fii_items})
                    items = list(by_ticker.values())
                stale = stale or fii_stale
                error = fii_error or error
            if not items:
                yahoo_items, yahoo_stale, yahoo_error = _variable_yahoo_search(tipo, termo)
                if tipo == 'internacional':
                    yahoo_items = [item for item in yahoo_items if _is_international_b3_etf(item)]
                items = yahoo_items
                stale = stale or yahoo_stale
                error = yahoo_error or error
        elif tipo in ('stocks', 'reit'):
            items, stale, error = _variable_yahoo_search(tipo, termo)
        else:
            items, stale, error = _variable_crypto_search(termo), False, ''
        # Deduplica sem perder a ordem de relevância devolvida pelo provedor.
        seen = set()
        items = [item for item in items if item.get('ticker') and not (item['ticker'] in seen or seen.add(item['ticker']))]
    except Exception as exc:
        items, stale, error = [], False, safe_error_text(exc, 160)
    message = ''
    if not items:
        message = error or 'Nenhum ativo correspondente foi retornado pela fonte. Tente o ticker ou confira a classe selecionada.'
    return jsonify(itens=items[:12], tipo=tipo, provider=VARIABLE_ASSET_TYPES[tipo]['source'], stale=stale,
                   mensagem=message)




@app.route('/api/favoritos', methods=['GET', 'POST', 'DELETE'])
def manage_asset_favorites():
    """CRUD da lista de favoritos, isolada no banco da carteira ativa."""
    connection = db()
    if request.method == 'GET':
        rows = connection.execute(
            """SELECT w.ticker,w.tipo,w.nome,w.logo,w.provider,w.created_at,w.updated_at,
                      c.payload_json AS cache_json,c.updated_at AS cache_updated_at
               FROM watchlist_assets w LEFT JOIN favorite_market_cache c
                 ON c.ticker=w.ticker AND c.tipo=w.tipo
               ORDER BY w.tipo COLLATE NOCASE,w.ticker COLLATE NOCASE"""
        ).fetchall()
        items = []
        for row in rows:
            item = {key: row[key] for key in ('ticker','tipo','nome','logo','provider','created_at','updated_at')}
            try:
                item['cache_quote'] = json.loads(row['cache_json']) if row['cache_json'] else None
            except (TypeError, ValueError):
                item['cache_quote'] = None
            item['cache_updated_at'] = row['cache_updated_at']
            items.append(item)
        return jsonify(ok=True, itens=items, total=len(items))

    payload = request.get_json(silent=True) or {}
    tipo = str(payload.get('tipo') or '').strip().lower()
    ticker, error = _variable_asset_symbol(tipo, payload.get('ticker'))
    if error:
        return jsonify(ok=False, erro=error), 400

    if request.method == 'POST':
        nome = str(payload.get('nome') or ticker).strip()[:140] or ticker
        provider = str(payload.get('provider') or '').strip()[:60]
        raw_logo = str(payload.get('logo') or '').strip()
        logo = ''
        if raw_logo.startswith('/static/') and '..' not in raw_logo.split('/'):
            logo = raw_logo[:500]
        elif raw_logo.startswith('https://icons.brapi.dev/'):
            logo = raw_logo[:500]
        now = datetime.now(TZ).isoformat(timespec='seconds')
        try:
            cursor = connection.execute(
                'INSERT OR IGNORE INTO watchlist_assets '
                '(ticker,tipo,nome,logo,provider,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',
                (ticker, tipo, nome, logo, provider, now, now)
            )
            if cursor.rowcount:
                connection.commit()
                search_price = finite_number(payload.get('preco'))
                if search_price is not None and search_price > 0:
                    initial = {
                        'ticker': ticker, 'tipo': tipo, 'cotacao_disponivel': True,
                        'cotacao': round(search_price, 8),
                        'moeda': str(payload.get('moeda') or ('USD' if tipo in ('stocks','reit') else 'BRL')).upper()[:8],
                        'fonte': provider or 'Pesquisa de ativos', 'atualizado_em': now,
                        'desatualizada': False, 'erro': '', 'cache_only': True, 'indicadores': {},
                    }
                    _favorite_market_cache_store(tipo, ticker, initial)
                return jsonify(ok=True, adicionado=True, ticker=ticker, tipo=tipo)
            row = connection.execute(
                'SELECT nome FROM watchlist_assets WHERE ticker=? AND tipo=?', (ticker, tipo)
            ).fetchone()
            if row and (not str(row['nome'] or '').strip() or str(row['nome']) == ticker) and nome != ticker:
                connection.execute(
                    'UPDATE watchlist_assets SET nome=?,logo=?,provider=?,updated_at=? WHERE ticker=? AND tipo=?',
                    (nome, logo, provider, now, ticker, tipo)
                )
                connection.commit()
            return jsonify(ok=True, adicionado=False, ticker=ticker, tipo=tipo,
                           mensagem='Este ativo já está nos seus favoritos.')
        except sqlite3.Error:
            app.logger.exception('Falha ao salvar ativo favorito.')
            return jsonify(ok=False, erro='Não foi possível salvar este favorito. Tente novamente.'), 500

    try:
        # Cache de Favoritos tem ciclo de vida vinculado ao ativo acompanhado:
        # nunca é apagado por idade. Somente a ação explícita de remover o
        # favorito elimina, em conjunto, o registro persistente e o cache em memória.
        connection.execute('SAVEPOINT remove_favorite_with_cache')
        cursor = connection.execute('DELETE FROM watchlist_assets WHERE ticker=? AND tipo=?', (ticker, tipo))
        connection.execute('DELETE FROM favorite_market_cache WHERE ticker=? AND tipo=?', (ticker, tipo))
        connection.execute('RELEASE SAVEPOINT remove_favorite_with_cache')
        connection.commit()
        with FAVORITES_QUOTE_CACHE_LOCK:
            FAVORITES_QUOTE_CACHE.pop(_favorite_memory_cache_key(tipo, ticker), None)
        return jsonify(ok=True, removido=bool(cursor.rowcount), ticker=ticker, tipo=tipo)
    except sqlite3.Error:
        try:
            connection.rollback()
        except sqlite3.Error:
            pass
        app.logger.exception('Falha ao remover ativo favorito.')
        return jsonify(ok=False, erro='Não foi possível remover este favorito. Tente novamente.'), 500


def _favorite_market_cache_get(tipo, ticker):
    # Não há expiração destrutiva por idade nesta tabela. O TTL do snapshot
    # controla apenas quando consultar novamente a fonte; o último valor salvo
    # permanece disponível enquanto o ativo continuar em watchlist_assets.
    try:
        row = db().execute(
            'SELECT payload_json,updated_at FROM favorite_market_cache WHERE tipo=? AND ticker=?',
            (str(tipo).lower(), str(ticker).upper())
        ).fetchone()
        if not row:
            return None
        value = json.loads(row['payload_json'] or '{}')
        if not isinstance(value, dict):
            return None
        value['_cache_updated_at'] = float(row['updated_at'] or 0)
        return value
    except (sqlite3.Error, TypeError, ValueError):
        return None


def _favorite_market_cache_store(tipo, ticker, payload):
    """Persist the last valid snapshot per wallet without replacing good values with blanks."""
    if not isinstance(payload, dict):
        return
    old = _favorite_market_cache_get(tipo, ticker) or {}
    merged = dict(old)
    merged.pop('_cache_updated_at', None)
    for key, value in payload.items():
        if value not in (None, '', [], {}):
            merged[key] = value
    if finite_number(payload.get('cotacao')) in (None, 0) and finite_number(old.get('cotacao')):
        merged['cotacao'] = old.get('cotacao')
        merged['cotacao_disponivel'] = True
        merged['desatualizada'] = True
    now = time.time()
    try:
        # INSERT ... SELECT makes the favorite-membership check atomic with
        # the write. A quote worker that finishes after the user removed an
        # asset cannot recreate its deleted cache row.
        db().execute(
            """INSERT INTO favorite_market_cache(ticker,tipo,payload_json,updated_at)
               SELECT ?,?,?,? WHERE EXISTS (
                   SELECT 1 FROM watchlist_assets WHERE ticker=? AND tipo=?
               )
               ON CONFLICT(tipo,ticker) DO UPDATE SET payload_json=excluded.payload_json,updated_at=excluded.updated_at""",
            (str(ticker).upper(), str(tipo).lower(), json.dumps(merged, ensure_ascii=False, separators=(',', ':'), allow_nan=False), now,
             str(ticker).upper(), str(tipo).lower())
        )
        db().commit()
    except (sqlite3.Error, TypeError, ValueError):
        app.logger.warning('Não foi possível persistir o último snapshot do favorito %s (%s).', ticker, tipo)


def _favorite_number(value):
    if isinstance(value, dict):
        for key in ('raw', 'value', 'fmt', 'longFmt'):
            number = finite_number(value.get(key))
            if number is not None:
                return number
        return None
    return finite_number(value)


def _favorite_pick_number(objects, names):
    # Brapi v2 can wrap indicator rows in results[].data[]/records[].
    # Search nested objects as well as the top-level module so fields are not
    # silently lost when the provider changes its envelope shape.
    for obj in objects:
        if not isinstance(obj, dict):
            continue
        stack = [obj]
        visited = 0
        while stack and visited < 500:
            current = stack.pop(0)
            visited += 1
            if not isinstance(current, dict):
                continue
            for name in names:
                if name in current:
                    number = _favorite_number(current.get(name))
                    if number is not None:
                        return number, name
            # Some provider modules represent metrics as rows such as
            # {"name":"priceToBook","value":{"raw":1.2}}.
            label = str(current.get('key') or current.get('name') or current.get('field')
                        or current.get('indicator') or current.get('metric') or '').strip()
            normalized_label = re.sub(r'[^a-z0-9]+', '', label.lower())
            for name in names:
                if normalized_label == re.sub(r'[^a-z0-9]+', '', str(name).lower()):
                    for value_key in ('raw', 'value', 'number', 'amount', 'current', 'fmt'):
                        if value_key in current:
                            number = _favorite_number(current.get(value_key))
                            if number is not None:
                                return number, name
            for value in current.values():
                if isinstance(value, dict):
                    stack.append(value)
                elif isinstance(value, list):
                    stack.extend(item for item in value[:100] if isinstance(item, dict))
    return None, ''


def _favorite_history_variation(history, days, tolerance_days=None):
    rows = []
    for row in history if isinstance(history, list) else []:
        if not isinstance(row, dict):
            continue
        day = normalize_stock_date(row.get('date') or row.get('datetime') or row.get('timestamp'))
        close = finite_number(row.get('close') or row.get('adjusted_close') or row.get('price'))
        if day and close and close > 0:
            try: rows.append((date.fromisoformat(day), close))
            except ValueError: pass
    rows.sort(key=lambda item: item[0])
    if len(rows) < 2:
        return None
    latest_day, latest_price = rows[-1]
    target = latest_day - timedelta(days=days)
    tolerance = tolerance_days if tolerance_days is not None else (50 if days <= 400 else 180)
    candidates = [item for item in rows[:-1] if abs((item[0] - target).days) <= tolerance]
    if not candidates:
        return None
    _, reference_price = min(candidates, key=lambda item: abs((item[0] - target).days))
    return round(((latest_price / reference_price) - 1) * 100, 4) if reference_price > 0 else None


def _favorite_dy_from_events(dividends, price, currency='BRL'):
    if not price or price <= 0:
        return None
    cutoff = date.today() - timedelta(days=365)
    total = 0.0
    for event in dividends if isinstance(dividends, list) else []:
        if not isinstance(event, dict):
            continue
        day = normalize_stock_date(event.get('date') or event.get('paymentDate') or event.get('ex_date'))
        value = finite_number(event.get('value') or event.get('rate') or event.get('amount'))
        event_currency = str(event.get('currency') or currency).upper()
        if day and value and value > 0 and event_currency == str(currency).upper():
            try:
                if date.fromisoformat(day) >= cutoff: total += value
            except ValueError: pass
    return round(total / price * 100, 4) if total > 0 else None


def _favorite_usd_brl_rate():
    """Return a cached USD/BRL conversion rate, or None when no trustworthy quote exists."""
    try:
        payload, stale, error = _variable_market_response(
            'yahoo', 'https://query1.finance.yahoo.com/v8/finance/chart/BRL=X',
            params={'range': '5d', 'interval': '1d'},
            headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
            timeout=10, cache_ttl=60 * 60, stale_ttl=7 * 86400)
        quote = normalize_yahoo_chart(payload or {}, 'BRL=X').get('quote') or {}
        rate = _first_positive_price(quote.get('regularMarketPrice'), quote.get('price'), quote.get('close'))
        # BRL=X represents the USD price in Brazilian reais. Reject implausible
        # values so an unexpected symbol/response can never corrupt crypto prices.
        if rate <= 0 or rate > 20:
            return None, bool(stale)
        return rate, bool(stale)
    except Exception:
        return None, True


def _favorite_investidor10_metrics(tipo, ticker):
    """Read the public Investidor10 detail page and return only published metrics."""
    routes = {
        'acao': 'acoes', 'fii': 'fiis', 'etf': 'etfs', 'internacional': 'etfs',
        'bdr': 'bdrs', 'stocks': 'stocks', 'reit': 'reits',
    }
    kind = str(tipo or '').strip().lower()
    symbol = str(ticker or '').strip().upper()
    route = routes.get(kind)
    if not route or not re.fullmatch(r'[A-Z0-9.-]{1,20}', symbol):
        return {}, False, ''
    url = f'https://investidor10.com.br/{route}/{symbol.lower()}/'
    headers = {
        'User-Agent': USER_AGENT,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'pt-BR,pt;q=0.9,en-US;q=0.7',
        'Referer': f'https://investidor10.com.br/{route}/',
    }
    try:
        response = _provider_get(
            'investidor10', url, headers=headers, timeout=18,
            cache_ttl=15 * 60, stale_ttl=30 * 86400,
        )
        status = int(getattr(response, 'status_code', 0) or 0)
        if status < 200 or status >= 300:
            return {}, False, f'Investidor10 HTTP {status}'
        html = getattr(response, 'text', '') or ''
        parsed = parse_favorite_asset_metrics(html, kind)
        is_stale = str(getattr(response, 'headers', {}).get('X-LonelyWallet-Cache') or '').lower() == 'stale'
        return parsed, is_stale, '' if parsed else 'A página do Investidor10 não apresentou os indicadores esperados.'
    except Exception as exc:
        return {}, True, 'Investidor10: ' + safe_error_text(exc, 140)


# P/VP das oportunidades de compra: cache persistente por ativo na carteira ativa.
# O último valor válido permanece no SQLite quando o Investidor10 está indisponível
# ou durante uma atualização; respostas vazias nunca apagam um P/VP já conhecido.
OPPORTUNITY_PVP_CACHE_TTL = 12 * 60 * 60
OPPORTUNITY_PVP_INVESTIDOR10_TYPES = {'acao', 'fii', 'bdr', 'stocks', 'reit'}


def _opportunity_pvp_cache_key(tipo, ticker):
    return f"opportunity-pvp:{str(tipo or '').strip().lower()}:{str(ticker or '').strip().upper()}"


def _opportunity_pvp_cache_get(tipo, ticker):
    snapshot = _wallet_snapshot_get(_opportunity_pvp_cache_key(tipo, ticker)) or {}
    payload = snapshot.get('payload') if isinstance(snapshot.get('payload'), dict) else {}
    value = finite_number(payload.get('pvp'))
    if value is None or value <= 0:
        return None
    source_updated_at = finite_number(payload.get('source_updated_at')) or float(snapshot.get('updated_at') or 0)
    age = max(0, time.time() - source_updated_at) if source_updated_at else float('inf')
    return {
        'pvp': round(value, 4),
        'atualizado_em': str(payload.get('atualizado_em') or ''),
        'fonte': str(payload.get('fonte') or 'Investidor10'),
        'desatualizado': bool(payload.get('desatualizado') or age >= OPPORTUNITY_PVP_CACHE_TTL),
        'source_updated_at': source_updated_at,
    }


def _opportunity_pvp_cache_store(tipo, ticker, pvp, source_stale=False):
    value = finite_number(pvp)
    if value is None or value <= 0:
        return False
    now = time.time()
    # Quando o HTML vem do cache stale do provedor, guarda o valor para não
    # deixar a célula vazia, mas mantém o marcador expirado para tentar novamente.
    source_updated_at = now if not source_stale else now - OPPORTUNITY_PVP_CACHE_TTL - 1
    existing = _opportunity_pvp_cache_get(tipo, ticker)
    updated_label = (existing or {}).get('atualizado_em') or datetime.now(TZ).isoformat(timespec='seconds')
    if not source_stale:
        updated_label = datetime.now(TZ).isoformat(timespec='seconds')
    return _wallet_snapshot_store(
        _opportunity_pvp_cache_key(tipo, ticker),
        {
            'pvp': round(value, 4),
            'source_updated_at': source_updated_at,
            'atualizado_em': updated_label,
            'fonte': 'Investidor10',
            'desatualizado': bool(source_stale),
        },
        source='Investidor10 · P/VP de Oportunidades de compra',
    )


@app.route('/api/oportunidades/pvp')
def opportunity_pvp_api():
    """Return persistent P/VP values and refresh expired values from Investidor10."""
    raw_assets = request.args.getlist('asset')
    if len(raw_assets) > 30:
        return jsonify(ok=False, erro='Limite de ativos por consulta excedido.'), 400
    cache_only = str(request.args.get('cache_only') or '').strip().lower() in ('1', 'true', 'sim')
    refresh = str(request.args.get('refresh') or '').strip().lower() in ('1', 'true', 'sim')
    records = {}
    for raw in raw_assets:
        kind, separator, raw_ticker = str(raw or '').partition(':')
        kind = kind.strip().lower()
        ticker, symbol_error = _variable_asset_symbol(kind, raw_ticker if separator else '')
        if symbol_error or kind not in OPPORTUNITY_PVP_INVESTIDOR10_TYPES:
            continue
        key = f'{kind}:{ticker}'
        if key in records:
            continue
        cached = _opportunity_pvp_cache_get(kind, ticker)
        should_refresh = bool(refresh and not cache_only and (not cached or cached.get('desatualizado')))
        if should_refresh:
            try:
                published, provider_stale, _error = _favorite_investidor10_metrics(kind, ticker)
                published_pvp = finite_number((published or {}).get('pvp'))
                if published_pvp is not None and published_pvp > 0:
                    # Uma resposta stale pode preencher o primeiro valor, mas
                    # nunca substitui um P/VP válido mais recente já persistido.
                    if not provider_stale or not cached:
                        _opportunity_pvp_cache_store(kind, ticker, published_pvp, source_stale=provider_stale)
            except Exception as exc:
                app.logger.warning('Falha ao atualizar P/VP de %s (%s) no Investidor10: %s', ticker, kind, safe_error_text(exc, 120))
            cached = _opportunity_pvp_cache_get(kind, ticker) or cached
        if cached:
            cached.pop('source_updated_at', None)
            records[key] = cached
        else:
            records[key] = {'pvp': None, 'atualizado_em': '', 'fonte': 'Investidor10', 'desatualizado': True}
    return jsonify(ok=True, fonte='Investidor10', itens=records)


def _favorite_asset_indicators(tipo, ticker, current_quote):
    """Fetch only the indicator modules needed by the Favorites cards."""
    quote = dict(current_quote or {})
    statistics, financial, profile, history, dividends, indicators = {}, {}, {}, [], [], {}
    investidor10_metrics = {}
    provider = ''
    stale = False
    warnings = []
    try:
        if tipo in ('stocks', 'reit'):
            detail = _yahoo_market_detail(tipo, ticker, '5y')
            quote = _merge_missing_market_fields(quote, detail.get('quote') or {})
            statistics = detail.get('statistics') or {}
            financial = detail.get('financial') or {}
            profile = detail.get('profile') or {}
            history = detail.get('history') or []
            dividends = detail.get('dividends') or []
            provider = detail.get('provider') or 'Yahoo Finance'
            stale = bool(detail.get('stale'))
        elif tipo == 'cripto':
            detail = _crypto_market_detail(ticker, '1y')
            quote = _merge_missing_market_fields(quote, detail.get('quote') or {})
            statistics = detail.get('statistics') or {}
            history = detail.get('history') or []
            provider = detail.get('provider') or 'Fontes de criptomoedas'
            stale = bool(detail.get('stale'))
            warnings = detail.get('warnings') or []
        elif tipo == 'fii':
            indicator_payload, indicator_stale, indicator_error = _variable_market_response(
                'brapi', _variable_brapi_url('v2/fii/indicators'), {'symbols': ticker}, _variable_brapi_headers(),
                14, 12 * 3600, 14 * 86400)
            indicators = normalize_fii_indicators(indicator_payload or {}, ticker)
            if not indicators:
                listing, list_stale, list_error = _variable_fii_list(ticker, 5, 'totalInvestors')
                match = next((item for item in listing if str(item.get('ticker') or '').upper() == ticker), {})
                if match:
                    indicators = {'priceToNav': match.get('pvp'), 'dividendYield12m': match.get('dy12m'), 'price': match.get('preco'), 'symbol': ticker}
                stale = stale or list_stale
                if list_error: warnings.append(list_error)
            history, history_stale, history_error = _fii_period_history(ticker, '5y', _variable_brapi_headers())
            stale = stale or indicator_stale or history_stale
            if indicator_error: warnings.append(indicator_error)
            if history_error: warnings.append(history_error)
            provider = 'brapi'
        else:
            today = datetime.now(TZ).date()
            params = {'range': '5y', 'interval': '1d', 'dividends': 'true', 'sortOrder': 'asc'}
            if tipo == 'acao':
                params.pop('range', None)
                params['startDate'] = date(today.year - 5, 1, 1).isoformat()
                params['endDate'] = today.isoformat()
            payload, history_stale, history_error = _variable_market_response(
                'brapi', _variable_brapi_url(f'quote/{ticker}'), params, _variable_brapi_headers(),
                18, _brapi_market_cache_ttl(), 30 * 86400)
            normalized = normalize_stock_payload(payload or {})
            quote = _merge_missing_market_fields(quote, normalized.get('quote') or {})
            history = normalized.get('history') or []
            dividends = normalized.get('dividends') or []
            profile = normalized.get('profile') or {}
            statistics = normalized.get('statistics') or {}
            financial = normalized.get('financial') or {}
            stale = stale or history_stale
            provider = 'brapi'
            if history_error: warnings.append(history_error)
            v2_profile, v2_stats, v2_financial, _statements, statuses, _raw = _brapi_v2_stock_modules(ticker, False)
            profile = _merge_missing_market_fields(profile, v2_profile)
            statistics = _merge_missing_market_fields(statistics, v2_stats)
            financial = _merge_missing_market_fields(financial, v2_financial)
            stale = stale or any(bool(item.get('stale')) for item in statuses.values() if isinstance(item, dict))

        # When brapi returns a quote but omits fundamental modules, complement
        # B3-listed assets with Yahoo Finance using the correct .SA market symbol.
        # The endpoint is cached by the provider layer and does not replace any
        # value already supplied by brapi.
        if tipo in ('acao', 'bdr', 'etf', 'internacional', 'fii'):
            current_objects = [investidor10_metrics, statistics, financial, profile, indicators, quote]
            missing_history = _favorite_history_variation(history, 365) is None
            if tipo in ('etf', 'internacional') and _favorite_history_variation(history, 365 * 5, tolerance_days=180) is None:
                missing_history = True
            need_fundamentals = False
            if tipo in ('acao', 'bdr'):
                need_fundamentals = any(_favorite_pick_number(current_objects, aliases)[0] is None for aliases in (
                    ('priceEarnings', 'trailingPE', 'forwardPE', 'priceToEarnings', 'priceEarningsRatio', 'peRatio', 'pE', 'pl', 'p_l', 'price_earnings_ratio'),
                    ('priceToBook', 'priceToBookRatio', 'priceToBookValue', 'priceToNav', 'priceToNAV', 'pvp', 'p_vp', 'pb', 'price_book'),
                    ('dividendYield12m', 'dy12m', 'dividendYield', 'trailingAnnualDividendYield', 'yield', 'dividend_yield', 'dividend_yield_12m', 'dy'),
                ))
            elif tipo == 'fii':
                need_fundamentals = any(_favorite_pick_number(current_objects, aliases)[0] is None for aliases in (
                    ('priceToNav', 'priceToNAV', 'pvp', 'p_vp'),
                    ('dividendYield12m', 'dy12m', 'dividendYield', 'trailingAnnualDividendYield', 'yield', 'dividend_yield', 'dividend_yield_12m', 'dy'),
                ))
            else:
                need_fundamentals = any(_favorite_pick_number(current_objects, aliases)[0] is None for aliases in (
                    ('totalAssets', 'netAssets', 'totalNetAssets', 'marketCap', 'market_cap', 'marketCapitalization', 'capitalizacao'),
                    ('dividendYield12m', 'dy12m', 'dividendYield', 'trailingAnnualDividendYield', 'yield', 'dividend_yield', 'dividend_yield_12m', 'dy'),
                ))
            if missing_history or need_fundamentals:
                yahoo_symbol = ticker if ticker.endswith('.SA') else ticker + '.SA'
                yahoo_detail = _yahoo_market_detail(tipo, yahoo_symbol, '5y')
                quote = _merge_missing_market_fields(quote, yahoo_detail.get('quote') or {})
                statistics = _merge_missing_market_fields(statistics, yahoo_detail.get('statistics') or {})
                financial = _merge_missing_market_fields(financial, yahoo_detail.get('financial') or {})
                profile = _merge_missing_market_fields(profile, yahoo_detail.get('profile') or {})
                yahoo_history = yahoo_detail.get('history') or []
                if len(yahoo_history) > len(history):
                    history = yahoo_history
                if not dividends and yahoo_detail.get('dividends'):
                    dividends = yahoo_detail.get('dividends') or []
                provider = 'brapi + Yahoo Finance' if provider else (yahoo_detail.get('provider') or 'Yahoo Finance')
                stale = stale or bool(yahoo_detail.get('stale'))
                for warning in yahoo_detail.get('warnings') or []:
                    if warning and warning not in warnings:
                        warnings.append(str(warning))

        # The B3 catalog often carries market capitalization even when a fund's
        # optional quoteSummary modules do not. Use it as an additional read-only
        # source so ETFs do not keep an empty capitalization card unnecessarily.
        if tipo in ('acao', 'bdr', 'etf', 'internacional'):
            catalog_cap, _ = _favorite_pick_number([quote, statistics, profile, financial],
                ('marketCap', 'market_cap', 'marketCapitalization', 'totalAssets', 'netAssets',
                 'totalNetAssets', 'fundTotalAssets', 'total_assets'))
            if catalog_cap is None or catalog_cap <= 0:
                catalog_items, catalog_stale, catalog_error = _variable_quote_list(tipo, ticker, 1)
                catalog_match = next((candidate for candidate in catalog_items
                    if str(candidate.get('ticker') or '').upper() == ticker), None)
                if catalog_match:
                    catalog_value = finite_number(catalog_match.get('valor_mercado'))
                    if catalog_value and catalog_value > 0:
                        quote = _merge_missing_market_fields(quote, {'marketCap': catalog_value})
                    if catalog_match.get('preco') and not _first_positive_price(
                            quote.get('regularMarketPrice'), quote.get('price'), quote.get('close')):
                        quote = _merge_missing_market_fields(quote, {'regularMarketPrice': catalog_match.get('preco')})
                    provider = 'brapi + catálogo B3' if provider else 'catálogo B3'
                stale = stale or bool(catalog_stale)
                if catalog_error and not catalog_match:
                    warnings.append('Catálogo B3: ' + str(catalog_error))
    except Exception as exc:
        # Each auxiliary market provider is optional. Keep processing with the
        # sources that remain available instead of letting one exception skip
        # every later source for this asset.
        warnings.append(safe_error_text(exc, 160))

    # Query Investidor10 independently from brapi/Yahoo. This must run even if
    # a preceding provider raises (for example, an unavailable fundamentals
    # module), because these are the metrics directly displayed on its public
    # asset pages. A cached/stale page is still useful and never replaces a
    # quote or indicator already present in the persisted wallet snapshot.
    if tipo in ('acao', 'fii', 'etf', 'internacional', 'bdr', 'stocks', 'reit'):
        try:
            investidor10_metrics, i10_stale, i10_error = _favorite_investidor10_metrics(tipo, ticker)
            stale = stale or i10_stale
            if investidor10_metrics:
                provider = (provider + ' + Investidor10') if provider else 'Investidor10'
            elif i10_error:
                warnings.append(i10_error)
        except Exception as exc:
            warnings.append('Investidor10: ' + safe_error_text(exc, 140))

    objects = [investidor10_metrics, statistics, financial, profile, indicators, quote]
    price = _first_positive_price(quote.get('regularMarketPrice'), quote.get('price'), quote.get('close'), quote.get('currentPrice'))
    market_cap, _ = _favorite_pick_number(objects, ('marketCap', 'market_cap', 'marketCapitalization', 'totalAssets', 'netAssets', 'totalNetAssets', 'total_assets', 'fundTotalAssets', 'net_asset_value', 'aum', 'capitalizacao'))
    if tipo in ('etf', 'internacional') and (market_cap is None or market_cap <= 0) and price and price > 0:
        shares_outstanding, _ = _favorite_pick_number(objects, ('sharesOutstanding', 'sharesOutstandingTotal', 'outstandingShares', 'shares_outstanding'))
        if shares_outstanding and shares_outstanding > 0:
            market_cap = shares_outstanding * price
    pe, _ = _favorite_pick_number(objects, ('priceEarnings', 'trailingPE', 'forwardPE', 'priceToEarnings', 'priceEarningsRatio', 'peRatio', 'pE', 'pl', 'p_l', 'price_earnings_ratio'))
    pvp, _ = _favorite_pick_number(objects, ('priceToBook', 'priceToBookRatio', 'priceToBookValue', 'priceToNav', 'priceToNAV', 'pvp', 'p_vp', 'pb', 'price_book'))
    dy, dy_key = _favorite_pick_number(objects, ('dividendYield12m', 'dy12m', 'dividendYield', 'trailingAnnualDividendYield', 'yield', 'dividend_yield', 'dividend_yield_12m', 'dy'))
    if dy is not None:
        if dy_key in ('dividendYield', 'trailingAnnualDividendYield', 'yield') and 0 <= dy <= 1: dy *= 100
        dy = round(dy, 4)
    if tipo == 'fii' and dy is None: dy = _favorite_dy_from_events(dividends, price, 'BRL')
    if tipo in ('acao', 'bdr', 'stocks', 'reit') and dy is None:
        dy = _favorite_dy_from_events(dividends, price, str(quote.get('currency') or 'BRL'))
    variation_12m = _favorite_number(investidor10_metrics.get('variacao_12m'))
    if variation_12m is None: variation_12m = _favorite_history_variation(history, 365)
    variation_60m = _favorite_number(investidor10_metrics.get('variacao_60m'))
    if variation_60m is None: variation_60m = _favorite_history_variation(history, 365 * 5, tolerance_days=180)
    variation_24h = _favorite_number(quote.get('priceChangePercentage24h'))
    if variation_24h is None: variation_24h = _favorite_number(quote.get('regularMarketChangePercent'))
    liquidity = _favorite_number(investidor10_metrics.get('liquidez_diaria'))
    if tipo == 'fii' and liquidity is None:
        recent = [row for row in history if isinstance(row, dict) and finite_number(row.get('close')) and finite_number(row.get('volume'))][-21:]
        if recent: liquidity = round(sum(float(row['close']) * float(row['volume']) for row in recent) / len(recent), 2)
        else:
            volume = _favorite_number(quote.get('regularMarketVolume'))
            if volume and price: liquidity = round(volume * price, 2)
        if pvp is None: pvp = _favorite_number(indicators.get('priceToNav'))
    return {
        'variacao_12m': variation_12m, 'variacao_60m': variation_60m, 'variacao_24h': variation_24h,
        'pl': round(pe, 4) if pe is not None else None, 'pvp': round(pvp, 4) if pvp is not None else None,
        'dy': dy, 'liquidez_diaria': liquidity, 'capitalizacao': market_cap,
        'capitalizacao_moeda': str(quote.get('currency') or ('BRL' if tipo in ('acao','fii','etf','internacional','bdr','cripto') else 'USD')).upper(),
        'indicadores_atualizados_em': datetime.now(TZ).isoformat(timespec='seconds'),
        'indicadores_fonte': provider or str(quote.get('quoteProvider') or ''),
        'indicadores_desatualizados': bool(stale),
        'indicadores_observacao': '; '.join([str(item) for item in warnings if item])[:400],
    }


def _favorite_required_metric_keys(tipo):
    kind = str(tipo or '').lower()
    return {
        'acao': ('variacao_12m', 'pl', 'pvp', 'dy'),
        'stocks': ('variacao_12m', 'pl', 'pvp', 'dy'),
        'bdr': ('variacao_12m', 'pl', 'pvp', 'dy'),
        'reit': ('variacao_12m', 'pl', 'pvp', 'dy'),
        'fii': ('variacao_12m', 'liquidez_diaria', 'pvp', 'dy'),
        'etf': ('capitalizacao', 'variacao_12m', 'variacao_60m', 'dy'),
        'internacional': ('capitalizacao', 'variacao_12m', 'variacao_60m', 'dy'),
        'cripto': ('valor_reais', 'capitalizacao', 'variacao_24h', 'variacao_12m'),
    }.get(kind, ())


def _favorite_metrics_complete(tipo, indicators):
    """True only when each metric requested by the card has a usable value."""
    metrics = indicators if isinstance(indicators, dict) else {}
    required = _favorite_required_metric_keys(tipo)
    if not required:
        return True
    for key in required:
        value = finite_number(metrics.get(key))
        if value is None:
            return False
    return True


def _favorite_snapshot_cache_ttl(tipo, payload):
    snapshot = payload if isinstance(payload, dict) else {}
    metrics = snapshot.get('indicadores') if isinstance(snapshot.get('indicadores'), dict) else {}
    # Search-result quote seeds and pre-v7.0.9 snapshots lack the metric schema
    # version. Bypass them once so legacy prices cannot suppress the first
    # fundamentals request after an application upgrade.
    if snapshot.get('cache_only') and not metrics:
        return 0
    if finite_number(metrics.get('indicadores_versao')) != 2:
        return 0
    return FAVORITES_QUOTE_CACHE_TTL if _favorite_metrics_complete(tipo, metrics) else FAVORITES_INCOMPLETE_CACHE_TTL


def _favorite_asset_quote_snapshot(item, force_refresh=False):
    """Devolve cotação e indicadores com cache persistente do último snapshot válido."""
    row = dict(item or {})
    ticker = str(row.get('ticker') or '').strip().upper()
    tipo = str(row.get('tipo') or '').strip().lower()
    if not ticker or tipo not in VARIABLE_ASSET_TYPES:
        return {**row, 'cotacao_disponivel': False, 'cotacao': None, 'moeda': 'BRL', 'fonte': '', 'atualizado_em': None, 'desatualizada': False, 'erro': 'Ativo ou classe inválidos.'}
    cache_key = _favorite_memory_cache_key(tipo, ticker)
    now = time.time()
    persisted = _favorite_market_cache_get(tipo, ticker) or {}
    if not force_refresh:
        with FAVORITES_QUOTE_CACHE_LOCK:
            cached = FAVORITES_QUOTE_CACHE.get(cache_key)
            if cached:
                cached_ttl = _favorite_snapshot_cache_ttl(tipo, cached[1])
                if now - cached[0] < cached_ttl:
                    return {**row, **persisted, **cached[1]}
        if persisted:
            persisted_ttl = _favorite_snapshot_cache_ttl(tipo, persisted)
            persisted_age = now - float(persisted.get('_cache_updated_at') or 0)
            if persisted_age < persisted_ttl:
                persisted.pop('_cache_updated_at', None)
                with FAVORITES_QUOTE_CACHE_LOCK: FAVORITES_QUOTE_CACHE[cache_key] = (now, persisted)
                return {**row, **persisted}

    quote, provider, stale, currency, error = {}, '', False, 'BRL', ''
    try:
        if tipo in ('stocks', 'reit'):
            payload, stale, error = _variable_market_response(
                'yahoo', f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(ticker, safe="")}',
                params={'range': '5d', 'interval': '1d', 'events': 'div,splits'},
                headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'}, timeout=12,
                cache_ttl=5 * 60, stale_ttl=7 * 86400)
            quote = normalize_yahoo_chart(payload or {}, ticker).get('quote') or {}
            provider = 'Yahoo Finance'; currency = str(quote.get('currency') or 'USD').upper()
        elif tipo == 'cripto':
            detail = _crypto_market_detail(ticker, '1y')
            quote = detail.get('quote') if isinstance(detail.get('quote'), dict) else {}
            provider = str(detail.get('provider') or quote.get('source') or 'Fontes de criptomoedas')
            stale = bool(detail.get('stale')); currency = str(quote.get('currency') or 'BRL').upper()
            if not quote: error = '; '.join(detail.get('warnings') or [])
        else:
            quote = cotacao(ticker, force_refresh=force_refresh)
            provider = str(quote.get('quoteProvider') or 'brapi'); stale = bool(quote.get('quoteIsStale'))
            currency = str(quote.get('currency') or 'BRL').upper()
            if _first_positive_price(quote.get('regularMarketPrice'), quote.get('close'), quote.get('price')) <= 0:
                candidates, list_stale, list_error = _variable_quote_list(tipo, ticker, 1)
                match = next((candidate for candidate in candidates if str(candidate.get('ticker') or '').upper() == ticker), None)
                if match:
                    listed_price = _first_positive_price(match.get('preco'), match.get('close'), match.get('price'))
                    if listed_price > 0:
                        quote = {'regularMarketPrice': listed_price, 'quoteProvider': match.get('provider') or provider,
                                 'currency': match.get('moeda') or currency, 'quoteLastUpdated': match.get('quoteLastUpdated'),
                                 'quoteIsStale': bool(list_stale)}
                        provider = str(quote.get('quoteProvider') or provider); currency = str(quote.get('currency') or currency).upper(); stale = bool(list_stale)
                error = list_error or error
    except Exception as exc:
        app.logger.warning('Não foi possível atualizar o favorito %s (%s): %s', ticker, tipo, safe_error_text(exc, 120))
        error = safe_error_text(exc, 160)

    price = _first_positive_price(quote.get('regularMarketPrice'), quote.get('current_price'), quote.get('close'), quote.get('price'), quote.get('currentPrice'))
    if price <= 0 and finite_number(persisted.get('cotacao')):
        quote = _merge_missing_market_fields(quote, {
            'regularMarketPrice': persisted.get('cotacao'),
            'currency': persisted.get('moeda') or currency,
            'quoteLastUpdated': persisted.get('atualizado_em'),
            'quoteIsStale': True,
        })
        price = _first_positive_price(quote.get('regularMarketPrice'))
        currency = str(quote.get('currency') or currency).upper()
        stale = True
    updated_at = quote.get('quoteLastUpdated') or quote.get('regularMarketTime') or quote.get('last_updated') or quote.get('date')
    if updated_at:
        try:
            parsed = datetime.fromisoformat(str(updated_at).replace('Z', '+00:00'))
            if parsed.tzinfo is None: parsed = parsed.replace(tzinfo=TZ)
            if tipo != 'cripto' and (datetime.now(TZ) - parsed.astimezone(TZ)).total_seconds() > 5 * 86400: stale = True
        except (TypeError, ValueError, OverflowError): pass
    stale = bool(stale or quote.get('quoteIsStale'))
    try: metrics = _favorite_asset_indicators(tipo, ticker, quote)
    except Exception as exc:
        app.logger.warning('Não foi possível consultar indicadores de %s (%s): %s', ticker, tipo, safe_error_text(exc, 120))
        metrics = {}
    metrics = dict(metrics or {})
    # Version the metric payload so cache records created by v7.0.8 are
    # refreshed once instead of being returned as if their empty fields were final.
    metrics['indicadores_versao'] = 2
    if tipo == 'cripto':
        # The Favorites crypto metric is explicitly denominated in BRL. Most
        # configured providers already return BRL; when a USD fallback is used,
        # convert only with a separately validated USD/BRL quote.
        fx_rate = None
        fx_stale = False
        if currency in ('BRL', 'R$'):
            metrics['valor_reais'] = price if price > 0 else None
        elif currency in ('USD', 'US$', '$'):
            fx_rate, fx_stale = _favorite_usd_brl_rate()
            if fx_rate and price > 0:
                price = round(price * fx_rate, 8)
                metrics['valor_reais'] = price
                currency = 'BRL'
                stale = stale or fx_stale
                if provider and 'Yahoo Finance' in provider:
                    provider += ' · conversão USD/BRL'
            else:
                metrics['valor_reais'] = None
        else:
            metrics['valor_reais'] = None
        cap_currency = str(metrics.get('capitalizacao_moeda') or currency or 'BRL').upper()
        cap_value = finite_number(metrics.get('capitalizacao'))
        if cap_value is not None and cap_currency in ('USD', 'US$', '$'):
            if fx_rate is None:
                fx_rate, fx_stale = _favorite_usd_brl_rate()
            if fx_rate:
                metrics['capitalizacao'] = round(cap_value * fx_rate, 2)
                metrics['capitalizacao_moeda'] = 'BRL'
                stale = stale or fx_stale
            else:
                metrics['capitalizacao'] = None
    if price <= 0 and finite_number(persisted.get('cotacao')):
        price = float(persisted['cotacao']); currency = str(persisted.get('moeda') or currency)
        updated_at = persisted.get('atualizado_em') or updated_at; stale = True
        error = error or 'Fonte indisponível; exibindo a última cotação salva.'
    result = {
        'ticker': ticker, 'tipo': tipo, 'cotacao_disponivel': bool(price > 0),
        'cotacao': round(price, 8) if price > 0 else None,
        'moeda': currency or ('USD' if tipo in ('stocks','reit') else 'BRL'),
        'fonte': provider or persisted.get('fonte') or '',
        'atualizado_em': str(updated_at) if updated_at else persisted.get('atualizado_em'),
        'desatualizada': bool(stale or (price > 0 and not updated_at)),
        'erro': error if price <= 0 else '', 'indicadores': metrics or persisted.get('indicadores') or {}, 'cache_only': False,
    }
    old_metrics = persisted.get('indicadores') if isinstance(persisted.get('indicadores'), dict) else {}
    new_metrics = result['indicadores'] if isinstance(result['indicadores'], dict) else {}
    result['indicadores'] = {**old_metrics, **{key:value for key,value in new_metrics.items() if value not in (None,'',[],{})}}
    if result['cotacao'] is None and persisted.get('cotacao'):
        result['cotacao'] = persisted['cotacao']; result['cotacao_disponivel'] = True; result['desatualizada'] = True
    _favorite_market_cache_store(tipo, ticker, result)
    with FAVORITES_QUOTE_CACHE_LOCK: FAVORITES_QUOTE_CACHE[cache_key] = (now, result)
    return {**row, **result}


MARKET_OVERVIEW_CONFIG = {
    'indices': {'url': 'https://investidor10.com.br/indices/', 'seed': 'indices_seed.json', 'ttl': 5 * 60},
    'moedas': {'url': 'https://investidor10.com.br/moedas/', 'seed': 'currencies_seed.json', 'ttl': 5 * 60},
    'commodities': {'url': 'https://investidor10.com.br/commodities/', 'seed': 'commodities_seed.json', 'ttl': 5 * 60},
}


def _market_overview_seed(kind):
    seed_path = Path(app.root_path) / 'data' / MARKET_OVERVIEW_CONFIG[kind]['seed']
    try:
        payload = json.loads(seed_path.read_text(encoding='utf-8'))
        return payload if isinstance(payload, dict) else {'items': []}
    except (OSError, ValueError, TypeError):
        return {'items': [], 'snapshot_at': ''}


def _safe_investidor10_overview_href(value, kind, slug):
    from urllib.parse import urlparse
    candidate = str(value or '').strip() or f'/{kind}/{slug}/'
    parsed = urlparse(candidate)
    if parsed.netloc and parsed.netloc.lower() not in ('investidor10.com.br', 'www.investidor10.com.br'):
        return f'https://investidor10.com.br/{kind}/'
    path = parsed.path if parsed.path.startswith('/') else '/' + parsed.path
    if not path.startswith(f'/{kind}/'): path = f'/{kind}/'
    return 'https://investidor10.com.br' + path


def _currency_yahoo_12m_variations(tickers):
    """Fetch missing FX 12M returns from Yahoo Finance in batches of up to 20 symbols.

    Investidor10 remains the primary source. Yahoo's Spark endpoint is used only
    for currency cards whose current Investidor10 HTML omitted the 12M field.
    No result is synthesized when the market endpoint has insufficient history.
    """
    tickers = [str(value or '').strip().upper() for value in (tickers or [])]
    symbol_to_tickers = {}
    for ticker in tickers:
        if not re.fullmatch(r'[A-Z]{3}', ticker):
            continue
        symbol = 'BRL=X' if ticker in ('USD', 'BRL') else f'{ticker}BRL=X'
        symbol_to_tickers.setdefault(symbol, []).append(ticker)
    if not symbol_to_tickers:
        return {}

    output = {}
    symbols = list(symbol_to_tickers)
    for offset in range(0, len(symbols), 20):
        batch = symbols[offset:offset + 20]
        payload, stale, error = _variable_market_response(
            'yahoo', 'https://query1.finance.yahoo.com/v7/finance/spark',
            params={'symbols': ','.join(batch), 'range': '1y', 'interval': '1d', 'indicators': 'close'},
            headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
            timeout=12, cache_ttl=6 * 3600, stale_ttl=30 * 86400)
        spark = payload.get('spark') if isinstance(payload, dict) else {}
        nodes = spark.get('result') if isinstance(spark, dict) else None
        if not isinstance(nodes, list):
            nodes = payload.get('results') if isinstance(payload, dict) else []
        by_symbol = {str(node.get('symbol') or '').upper(): node for node in nodes if isinstance(node, dict)}
        for symbol in batch:
            node = by_symbol.get(symbol.upper()) or {}
            responses = node.get('response') if isinstance(node, dict) else None
            response = responses[0] if isinstance(responses, list) and responses and isinstance(responses[0], dict) else {}
            timestamps = response.get('timestamp') if isinstance(response.get('timestamp'), list) else []
            indicators = response.get('indicators') if isinstance(response.get('indicators'), dict) else {}
            quotes = indicators.get('quote') if isinstance(indicators.get('quote'), list) else []
            quote = quotes[0] if quotes and isinstance(quotes[0], dict) else {}
            closes = quote.get('close') if isinstance(quote.get('close'), list) else []
            history = []
            for stamp, close in zip(timestamps, closes):
                price = finite_number(close)
                if price is None or price <= 0:
                    continue
                history.append({'timestamp': stamp, 'close': price})
            variation = _favorite_history_variation(history, 365, tolerance_days=60)
            for ticker in symbol_to_tickers.get(symbol, []):
                result = variation
                if ticker == 'BRL' and result is not None:
                    result = round(((1 / (1 + result / 100)) - 1) * 100, 4) if result > -100 else None
                output[ticker] = (result, bool(stale), error if result is None else '')
    for ticker in tickers:
        if ticker not in output:
            output[ticker] = (None, False, 'Yahoo Finance não retornou histórico suficiente para 12 meses.')
    return output


def _currency_yahoo_12m_variation(ticker):
    """Compatibility wrapper for a single FX ticker."""
    return _currency_yahoo_12m_variations([ticker]).get(
        str(ticker or '').strip().upper(), (None, False, 'Símbolo cambial inválido.'))


def _market_overview_snapshot(kind, force_refresh=False, cache_only=False):
    kind = str(kind or '').strip().lower()
    if kind not in MARKET_OVERVIEW_CONFIG: raise ValueError('Página de mercado inválida.')
    config = MARKET_OVERVIEW_CONFIG[kind]; url = config['url']
    headers = {'User-Agent': USER_AGENT, 'Accept': 'text/html,application/xhtml+xml', 'Accept-Language': 'pt-BR,pt;q=0.9'}
    cache_key = _api_response_cache_key('investidor10', url, {}, headers)
    if force_refresh:
        try: db().execute('UPDATE api_response_cache SET expires_at=0 WHERE cache_key=?', (cache_key,)); db().commit()
        except sqlite3.Error: pass
    live_items, is_stale, live_error, fetched_at = [], False, '', None
    if cache_only:
        cached = _api_cache_row(cache_key)
        if cached and cached.get('payload'):
            try:
                live_items = (parse_currency_cards(cached['payload'].decode('utf-8', errors='replace')) if kind == 'moedas' else parse_overview_cards(cached['payload'].decode('utf-8', errors='replace'), kind))
                is_stale = float(cached.get('expires_at') or 0) <= time.time()
                fetched_at = cached.get('fetched_at')
            except Exception:
                live_items = []
    else:
        try:
            response = _provider_get('investidor10', url, headers=headers, timeout=18, cache_ttl=config['ttl'], stale_ttl=30*86400)
            status = int(getattr(response, 'status_code', 0) or 0)
            if status < 400:
                live_items = (parse_currency_cards(response.text) if kind == 'moedas' else parse_overview_cards(response.text, kind))
                is_stale = str(response.headers.get('X-LonelyWallet-Cache') or '').lower() == 'stale'
                cached = _api_cache_row(cache_key); fetched_at = cached.get('fetched_at') if cached else time.time()
            else: live_error = f'Investidor10 respondeu HTTP {status}.'
        except Exception as exc: live_error = safe_error_text(exc, 180)
    if not live_items:
        cached = _api_cache_row(cache_key)
        if cached and cached.get('payload'):
            try:
                live_items = (parse_currency_cards(cached['payload'].decode('utf-8', errors='replace')) if kind == 'moedas' else parse_overview_cards(cached['payload'].decode('utf-8', errors='replace'), kind))
                is_stale = True; fetched_at = cached.get('fetched_at')
            except Exception: live_items = []
    seed = _market_overview_seed(kind)
    seed_rows = seed.get('items') if isinstance(seed.get('items'), list) else []
    seed_map = {str(x.get('id') or '').lower(): x for x in seed_rows if isinstance(x, dict)}
    persisted_snapshot = _wallet_snapshot_get('market-overview:' + kind)
    persisted_payload = persisted_snapshot.get('payload') if persisted_snapshot else {}
    persisted_rows = persisted_payload.get('itens') if isinstance(persisted_payload, dict) else []
    persisted_map = {str(x.get('id') or '').lower(): x for x in (persisted_rows or []) if isinstance(x, dict) and x.get('id')}
    live_map = {str(x.get('id') or '').lower(): x for x in live_items if isinstance(x, dict) and x.get('id')}
    merged, ordered = [], list(live_map) + [key for key in persisted_map if key not in live_map] + [key for key in seed_map if key not in live_map and key not in persisted_map]
    for key in ordered:
        live, persisted_item, fallback = live_map.get(key) or {}, persisted_map.get(key) or {}, seed_map.get(key) or {}
        item = {**fallback, **{k:v for k,v in persisted_item.items() if v not in (None,'',[],{})}, **{k:v for k,v in live.items() if v not in (None,'',[],{})}}
        # Merge nested metrics field-by-field. A fresh HTML response can omit a
        # metric that was present in the previous reference snapshot; replacing
        # the whole nested dictionary would erase that last known value before
        # the alternate provider has a chance to complete it.
        fallback_metrics = fallback.get('metrica') if isinstance(fallback.get('metrica'), dict) else {}
        persisted_metrics = persisted_item.get('metrica') if isinstance(persisted_item.get('metrica'), dict) else {}
        live_metrics_payload = live.get('metrica') if isinstance(live.get('metrica'), dict) else {}
        if fallback_metrics or persisted_metrics or live_metrics_payload:
            item['metrica'] = {**fallback_metrics, **{k: v for k, v in persisted_metrics.items() if v not in (None, '', [], {})}, **{k: v for k, v in live_metrics_payload.items() if v not in (None, '', [], {})}}
        if kind == 'commodities':
            # Prefer the parser's local packaged icon. Never retain an image URL
            # that depends on a relative page path or a temporary external asset.
            from app.market_overview import commodity_icon_path
            local_icon = str(live.get('icone') or '')
            if not local_icon.startswith('/static/market/commodities/'):
                local_icon = commodity_icon_path(item.get('id'))
            icon_name = Path(local_icon).name
            icon_path = Path(app.root_path) / 'static' / 'market' / 'commodities' / icon_name
            if not icon_path.is_file():
                icon_name = 'commodity-default.svg'
            item['icone'] = '/static/market/commodities/' + icon_name
            live_metrics = live.get('metrica') if isinstance(live.get('metrica'), dict) else {}
            missing_live_metrics = not bool(live_metrics.get('cotacao_texto')) or not bool(live_metrics.get('variacao_12m'))
        elif kind == 'moedas':
            item['icone'] = ''
            live_metrics = live.get('metrica') if isinstance(live.get('metrica'), dict) else {}
            missing_live_metrics = not bool(live_metrics.get('cotacao_texto')) or not bool(live_metrics.get('variacao_12m'))
        else:
            item['icone'] = '/static/market/indices.svg'
            live_metrics = live.get('metrica') if isinstance(live.get('metrica'), dict) else {}
            missing_live_metrics = not bool(live_metrics.get('indicadores_texto') or live_metrics.get('variacoes') or live_metrics.get('pontos_texto'))
        item['href'] = _safe_investidor10_overview_href(item.get('href'), kind, item.get('id'))
        fallback_used = not bool(live) or missing_live_metrics
        item['fallback'] = fallback_used
        item['desatualizada'] = bool(is_stale or fallback_used)
        merged.append(item)
    if kind == 'moedas' and merged:
        # A cópia embutida é contingência visual, não substitui a verificação da
        # fonte atual. Consulte Yahoo apenas quando o HTML atual não publicou o 12M.
        current_currency_map = {
            str(row.get('id') or '').lower(): row for row in live_items
            if isinstance(row, dict) and row.get('id')
        }
        missing_currency_rows = []
        for item in merged:
            live = current_currency_map.get(str(item.get('id') or '').lower()) or {}
            live_metrics = live.get('metrica') if isinstance(live.get('metrica'), dict) else {}
            if _favorite_number(live_metrics.get('variacao_12m')) is None:
                missing_currency_rows.append(item)
        if missing_currency_rows:
            fallback_values = _currency_yahoo_12m_variations([item.get('ticker') for item in missing_currency_rows])
            for item in missing_currency_rows:
                variation, yahoo_stale, yahoo_error = fallback_values.get(
                    str(item.get('ticker') or '').upper(),
                    (None, False, 'Yahoo Finance não retornou histórico suficiente para 12 meses.'))
                if variation is not None:
                    item.setdefault('metrica', {})['variacao_12m'] = variation
                    item['variacao_fonte'] = 'Yahoo Finance'
                    item['variacao_desatualizada'] = bool(yahoo_stale)
                    item['fallback'] = bool(yahoo_stale)
                    item['desatualizada'] = bool(is_stale or yahoo_stale)
                else:
                    # Do not overwrite the last published value with an estimate.
                    item['variacao_erro'] = yahoo_error or 'Yahoo Finance não retornou histórico suficiente; mantido apenas o último valor Investidor10, quando disponível.'
                    if (item.get('metrica') or {}).get('variacao_12m'):
                        item['variacao_fonte'] = 'Investidor10'
                        item['variacao_desatualizada'] = True
                        item['fallback'] = True
                        item['desatualizada'] = True
        for item in merged:
            if _favorite_number((item.get('metrica') or {}).get('variacao_12m')) is not None and not item.get('variacao_fonte'):
                item['variacao_fonte'] = 'Investidor10'
    timestamp = None
    if fetched_at:
        try: timestamp = datetime.fromtimestamp(float(fetched_at), TZ).isoformat(timespec='seconds')
        except (TypeError, ValueError, OSError): pass
    if not timestamp and persisted_snapshot and persisted_snapshot.get('updated_at'):
        timestamp = datetime.fromtimestamp(float(persisted_snapshot['updated_at']), TZ).isoformat(timespec='seconds')
    if not timestamp: timestamp = str(seed.get('snapshot_at') or '') or None
    result = {'ok': bool(merged), 'tipo': kind, 'itens': merged, 'total': len(merged),
              'fonte': 'Investidor10' if live_items else (persisted_payload.get('fonte') if persisted_payload else 'Captura de referência do Investidor10'),
              'atualizado_em': timestamp, 'desatualizada': bool(is_stale or not live_items),
              'mensagem': live_error or ('Últimos dados válidos em cache; a fonte ao vivo não respondeu.' if not live_items else ''),
              'cache_info': {'persistido': bool(persisted_snapshot), 'atualizado_em': timestamp},
              'requested_at': datetime.now(TZ).isoformat(timespec='seconds')}
    if result['ok']:
        _wallet_snapshot_store('market-overview:' + kind, result, source='Investidor10/mercado')
    return result


@app.route('/api/mercado/<kind>')
def market_overview_api(kind):
    force = str(request.args.get('atualizar') or '').strip().lower() in ('1','true','sim')
    cache_only = str(request.args.get('fallback') or '').strip().lower() in ('1','true','sim')
    try: return jsonify(_market_overview_snapshot(kind, force_refresh=force, cache_only=cache_only))
    except ValueError as exc: return jsonify(ok=False, erro=str(exc)), 404
    except Exception as exc:
        app.logger.exception('Falha ao montar página de mercado %s.', kind)
        return jsonify(ok=False, erro='Não foi possível atualizar a página de mercado: ' + safe_error_text(exc, 140)), 502

ASSET_RANKING_TYPES = {
    'acao': {'label': 'Ações', 'route': 'acoes'},
    'fii': {'label': 'FIIs', 'route': 'fiis'},
    'stocks': {'label': 'Stocks', 'route': 'stocks'},
    'cripto': {'label': 'Criptomoedas', 'route': 'criptomoedas'},
}


def _attach_bundled_asset_ranking_logos(rankings):
    """Prefer bundled, verified logos over remote placeholders in ranking rows."""
    logo_root = Path(__file__).resolve().parent / 'static' / 'asset-ranking-logos'
    allowed_suffixes = ('.svg', '.png', '.jpg', '.jpeg', '.webp')
    for ranking in rankings or []:
        for item in ranking.get('itens') or []:
            ticker = re.sub(r'[^A-Z0-9_.-]', '', str(item.get('ticker') or '').strip().upper())
            if not ticker:
                continue
            # Homepage HTML sometimes exposes a transparent/lazy-load placeholder
            # before the real logo. A bundled ticker-specific image is deterministic
            # and served by this application, so it takes precedence when available.
            for suffix in allowed_suffixes:
                candidate = logo_root / f'{ticker}{suffix}'
                if candidate.is_file():
                    item['logo'] = f'/static/asset-ranking-logos/{candidate.name}'
                    break
    return rankings


def _investidor10_asset_rankings_snapshot(tipo, force_refresh=False, cache_only=False):
    tipo = str(tipo or '').strip().lower()
    if tipo not in ASSET_RANKING_TYPES:
        raise ValueError('Classe de ranking inválida.')
    url = 'https://investidor10.com.br/'
    headers = {'User-Agent': USER_AGENT, 'Accept': 'text/html,application/xhtml+xml',
               'Accept-Language': 'pt-BR,pt;q=0.9'}
    cache_key = _api_response_cache_key('investidor10', url, {}, headers)
    if force_refresh:
        try:
            db().execute('UPDATE api_response_cache SET expires_at=0 WHERE cache_key=?', (cache_key,))
            db().commit()
        except sqlite3.Error:
            pass

    html = ''
    stale = False
    error = ''
    fetched_at = None
    cached = _api_cache_row(cache_key)
    if cache_only:
        if cached and cached.get('payload'):
            html = cached['payload'].decode('utf-8', errors='replace')
            stale = float(cached.get('expires_at') or 0) <= time.time()
            fetched_at = cached.get('fetched_at')
    else:
        try:
            response = _provider_get('investidor10', url, headers=headers, timeout=20,
                                     cache_ttl=15 * 60, stale_ttl=30 * 86400)
            status = int(getattr(response, 'status_code', 0) or 0)
            if status < 400:
                html = response.text or ''
                stale = str(response.headers.get('X-LonelyWallet-Cache') or '').lower() == 'stale'
                cached = _api_cache_row(cache_key)
                fetched_at = cached.get('fetched_at') if cached else time.time()
            else:
                error = f'Investidor10 respondeu HTTP {status}.'
        except Exception as exc:
            error = safe_error_text(exc, 180)

    rankings = parse_investidor10_asset_rankings(html, tipo) if html else []
    if not rankings and not cache_only:
        cached = _api_cache_row(cache_key)
        if cached and cached.get('payload'):
            cached_html = cached['payload'].decode('utf-8', errors='replace')
            cached_rankings = parse_investidor10_asset_rankings(cached_html, tipo)
            if cached_rankings:
                rankings = cached_rankings
                stale = True
                fetched_at = cached.get('fetched_at')
    if not rankings and not error:
        error = 'A página pública do Investidor10 não apresentou os cards de ranking esperados.'
    rankings = _attach_bundled_asset_ranking_logos(rankings)

    updated_at = None
    if fetched_at:
        try:
            updated_at = datetime.fromtimestamp(float(fetched_at), TZ).isoformat(timespec='seconds')
        except (TypeError, ValueError, OSError):
            updated_at = None
    return {
        'ok': bool(rankings), 'tipo': tipo, 'classe': ASSET_RANKING_TYPES[tipo]['label'],
        'rankings': rankings, 'total': sum(len(item.get('itens') or []) for item in rankings),
        'fonte': 'Investidor10', 'url_fonte': url, 'atualizado_em': updated_at,
        'desatualizada': bool(stale), 'mensagem': error,
        'requested_at': datetime.now(TZ).isoformat(timespec='seconds'),
    }


@app.route('/api/rankings/ativos')
def asset_rankings_api():
    tipo = str(request.args.get('tipo') or 'acao').strip().lower()
    force = str(request.args.get('atualizar') or '').strip().lower() in ('1', 'true', 'sim')
    cache_only = str(request.args.get('fallback') or '').strip().lower() in ('1', 'true', 'sim')
    try:
        result = _investidor10_asset_rankings_snapshot(tipo, force_refresh=force, cache_only=cache_only)
        return jsonify(result), (200 if result.get('ok') else 502)
    except ValueError as exc:
        return jsonify(ok=False, erro=str(exc)), 404
    except Exception as exc:
        app.logger.exception('Falha ao consultar rankings públicos do Investidor10 (%s).', tipo)
        return jsonify(ok=False, erro='Não foi possível consultar os rankings: ' + safe_error_text(exc, 140)), 502

def _favorite_asset_quote_worker(item, force_refresh=False):
    # O worker precisa do contexto Flask para acessar o banco da carteira ativa.
    # Uma falha pontual de ticker/provedor não pode derrubar todo o lote nem
    # impedir que os demais favoritos recebam seus dados.
    row = dict(item or {})
    with app.app_context():
        try:
            return _favorite_asset_quote_snapshot(row, force_refresh=force_refresh)
        except Exception as exc:
            ticker = str(row.get('ticker') or '').strip().upper()
            tipo = str(row.get('tipo') or '').strip().lower()
            app.logger.exception('Falha isolada ao atualizar favorito %s (%s).', ticker, tipo)
            cached = _favorite_market_cache_get(tipo, ticker) or {}
            cached.pop('_cache_updated_at', None)
            cached_metrics = cached.get('indicadores') if isinstance(cached.get('indicadores'), dict) else {}
            cached_price = finite_number(cached.get('cotacao'))
            return {
                **row, **cached,
                'ticker': ticker, 'tipo': tipo,
                'cotacao_disponivel': bool(cached_price is not None and cached_price > 0),
                'cotacao': cached_price if cached_price is not None and cached_price > 0 else None,
                'moeda': str(cached.get('moeda') or 'BRL').upper(),
                'fonte': cached.get('fonte') or '',
                'atualizado_em': cached.get('atualizado_em'),
                'desatualizada': True,
                'erro': safe_error_text(exc, 160),
                'indicadores': cached_metrics,
                'cache_only': True,
            }


def _calculator_investidor10_page_data(tipo, ticker):
    """Return Investor10's published calculator fields before consulting APIs."""
    routes = {
        'acao': 'acoes', 'fii': 'fiis', 'etf': 'etfs', 'internacional': 'etfs',
        'bdr': 'bdrs', 'stocks': 'stocks', 'reit': 'reits',
    }
    route = routes.get(str(tipo or '').lower())
    symbol = str(ticker or '').strip().upper()
    if not route or not re.fullmatch(r'[A-Z0-9.-]{1,20}', symbol):
        return {'metrics': {}, 'dividends': [], 'stale': False, 'error': 'Ativo inválido para consulta no Investidor10.'}
    url = f'https://investidor10.com.br/{route}/{symbol.lower()}/'
    headers = {
        'User-Agent': USER_AGENT,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'pt-BR,pt;q=0.9,en-US;q=0.7',
        'Referer': f'https://investidor10.com.br/{route}/',
    }
    try:
        response = _provider_get('investidor10', url, headers=headers, timeout=18,
                                 cache_ttl=15 * 60, stale_ttl=30 * 86400)
        status = int(getattr(response, 'status_code', 0) or 0)
        if status < 200 or status >= 300:
            return {'metrics': {}, 'dividends': [], 'stale': False,
                    'error': f'Investidor10 respondeu HTTP {status}.'}
        parsed = parse_favorite_asset_calculator_data(getattr(response, 'text', '') or '', tipo)
        stale = str(getattr(response, 'headers', {}).get('X-LonelyWallet-Cache') or '').lower() == 'stale'
        return {'metrics': parsed.get('metrics') or {}, 'dividends': parsed.get('dividends') or [],
                'stale': stale, 'error': ''}
    except Exception as exc:
        return {'metrics': {}, 'dividends': [], 'stale': True,
                'error': 'Investidor10: ' + safe_error_text(exc, 140)}


def _merge_calculator_dividend_events(primary, secondary):
    """Merge provider histories while de-duplicating payments with different record dates."""
    merged = []
    seen = {}

    def event_kind(event):
        label = unicodedata.normalize('NFKD', str(event.get('type') or event.get('label') or ''))
        label = ''.join(char for char in label if not unicodedata.combining(char)).casefold()
        if any(term in label for term in ('jscp', 'jcp', 'juros sobre capital', 'interest on equity')):
            return 'jcp'
        if 'amortiz' in label:
            return 'amortizacao'
        if any(term in label for term in ('divid', 'rend', 'provento', 'income')):
            return 'renda'
        return ''

    for event in list(primary or []) + list(secondary or []):
        if not isinstance(event, dict):
            continue
        day = normalize_stock_date(event.get('date') or event.get('paymentDate') or event.get('record_date') or event.get('ex_date'))
        amount = finite_number(event.get('value'))
        if amount is None:
            amount = finite_number(event.get('adjusted_value'))
        if not day or amount is None:
            merged.append(dict(event))
            continue
        kind = event_kind(event)
        payment_key = (day, round(amount, 8))
        existing_kinds = seen.get(payment_key, set())
        # A provider may omit record/ex-dates or use another date convention.
        # Treat an unknown label as a wildcard, but keep separately identified
        # dividend and JCP payments distinct even when date and amount match.
        if kind in existing_kinds or not kind and existing_kinds or '' in existing_kinds:
            continue
        seen.setdefault(payment_key, set()).add(kind)
        merged.append(dict(event))
    return merged


def _calculator_brapi_fallback(tipo, ticker, need_fundamentals=False, need_dividends=False):
    """Fetch only missing calculator fields from brapi, respecting wallet API credentials/cache."""
    result = {'quote': {}, 'statistics': {}, 'financial': {}, 'dividends': [],
              'stale': False, 'errors': []}
    headers = _variable_brapi_headers()
    today = datetime.now(TZ).date()
    start = date(today.year - 5, 1, 1).isoformat()
    if tipo == 'fii' and need_dividends:
        payload, stale, error = _variable_market_response(
            'brapi', _variable_brapi_url('v2/fii/dividends'),
            params={'symbols': ticker, 'startDate': start, 'endDate': today.isoformat(),
                    'sortBy': 'paymentDate', 'sortOrder': 'asc'},
            headers=headers, timeout=16, cache_ttl=12 * 3600, stale_ttl=30 * 86400)
        result['stale'] = result['stale'] or stale
        if not error:
            result['dividends'] = normalize_fii_dividends(payload, ticker)
        else:
            result['errors'].append('brapi dividendos FIIs: ' + error)

    if tipo == 'acao' and need_dividends:
        raw_events, event_errors = _fetch_brapi_dividend_events('acao', [ticker], start)
        result['dividends'] = normalize_stock_dividends(raw_events)
        result['errors'].extend('brapi dividendos ações: ' + str(item) for item in event_errors if item)

    # The current brapi v2 statistics endpoint exposes LPA and VPA directly
    # for listed Brazilian shares. Prefer it over the legacy quote v1 modules.
    if need_fundamentals and tipo == 'acao':
        payload, stale, error = _variable_market_response(
            'brapi', _variable_brapi_url('v2/stocks/statistics'),
            params={'symbols': ticker, 'mode': 'current'}, headers=headers,
            timeout=18, cache_ttl=12 * 3600, stale_ttl=30 * 86400)
        result['stale'] = result['stale'] or stale
        if not error and payload:
            normalized = normalize_stock_payload(payload)
            result['statistics'] = normalized.get('quote') or normalized.get('statistics') or {}
        elif error:
            result['errors'].append('brapi estatísticas de ações: ' + error)

    if ((need_fundamentals and tipo in ('fii', 'bdr', 'stocks', 'reit', 'etf', 'internacional'))
            or (need_dividends and tipo not in ('fii', 'acao'))):
        params = {'fundamental': 'true', 'dividends': 'true',
                  'startDate': start, 'endDate': today.isoformat()}
        if need_fundamentals:
            params['modules'] = 'defaultKeyStatistics'
        payload, stale, error = _variable_market_response(
            'brapi', _variable_brapi_url(f'quote/{ticker}'), params=params,
            headers=headers, timeout=18, cache_ttl=12 * 3600, stale_ttl=30 * 86400)
        result['stale'] = result['stale'] or stale
        if not error and payload:
            normalized = normalize_stock_payload(payload)
            result['quote'] = normalized.get('quote') or {}
            result['statistics'] = _merge_missing_market_fields(
                result.get('statistics') or {}, normalized.get('statistics') or {})
            result['financial'] = normalized.get('financial') or {}
            if need_dividends:
                result['dividends'] = normalized.get('dividends') or []
        elif error:
            result['errors'].append('brapi: ' + error)
    return result


@app.route('/api/calculadora/automatico')
def calculator_automatic_data():
    """Load automatic Bazin/Graham inputs: Investor10 first, APIs only for gaps."""
    tipo = str(request.args.get('tipo') or '').strip().lower()
    symbol, symbol_error = _variable_asset_symbol(tipo, request.args.get('ticker'))
    method = str(request.args.get('metodo') or '').strip().lower()
    if symbol_error:
        return jsonify(ok=False, erro=symbol_error), 400
    if method not in ('bazin', 'graham'):
        return jsonify(ok=False, erro='Método de cálculo inválido.'), 400
    if method == 'graham' and tipo != 'acao':
        return jsonify(ok=False, erro='A fórmula de Benjamin Graham está disponível somente para Ações.'), 400
    if method == 'bazin' and tipo not in ('acao', 'fii'):
        return jsonify(ok=False, erro='O método Bazin está disponível somente para Ações e FIIs.'), 400
    minimum_yield = finite_number(request.args.get('dy_minimo'))
    if minimum_yield is None:
        minimum_yield = 6.0
    if minimum_yield <= 0 or minimum_yield > 100:
        return jsonify(ok=False, erro='O DY mínimo exigido deve ser maior que zero e não pode exceder 100%.'), 400

    warnings = []
    sources = {}
    stale = False
    investor = _calculator_investidor10_page_data(tipo, symbol)
    i10_metrics = investor.get('metrics') if isinstance(investor.get('metrics'), dict) else {}
    events = investor.get('dividends') if isinstance(investor.get('dividends'), list) else []
    stale = stale or bool(investor.get('stale'))
    if i10_metrics.get('lpa') is not None: sources['lpa'] = 'Investidor10'
    if i10_metrics.get('vpa') is not None: sources['vpa'] = 'Investidor10'
    if events: sources['dividendos'] = 'Investidor10'
    if investor.get('error'):
        warnings.append(investor['error'])

    # Cotação atual é necessária apenas para comparar o resultado calculado.
    quote = {}
    try:
        if tipo in ('stocks', 'reit'):
            detail = _yahoo_market_detail(tipo, symbol, '5d')
            quote = detail.get('quote') or {}
            stale = stale or bool(detail.get('stale'))
            if quote: sources['cotacao'] = 'Yahoo Finance'
        else:
            quote = cotacao(symbol)
            if quote: sources['cotacao'] = str(quote.get('quoteProvider') or 'brapi')
    except Exception as exc:
        warnings.append('Cotação: ' + safe_error_text(exc, 140))

    lpa = finite_number(i10_metrics.get('lpa'))
    vpa = finite_number(i10_metrics.get('vpa'))
    bazin_preview = calculate_bazin(events, minimum_yield, reference_date=datetime.now(TZ).date()) if method == 'bazin' else None
    need_fundamentals = method == 'graham' and (lpa is None or vpa is None)
    need_dividends = method == 'bazin' and (not bazin_preview or not bazin_preview.get('available') or not bazin_preview.get('coverage_complete'))
    api_data = {'quote': {}, 'statistics': {}, 'financial': {}, 'dividends': [], 'stale': False, 'errors': []}
    if need_fundamentals or need_dividends:
        api_data = _calculator_brapi_fallback(tipo, symbol, need_fundamentals, need_dividends)
        stale = stale or bool(api_data.get('stale'))
        if api_data.get('errors'):
            warnings.extend(api_data['errors'])

    brapi_quote = api_data.get('quote') or {}
    quote = _merge_missing_market_fields(quote, brapi_quote)
    if brapi_quote and not sources.get('cotacao') and _first_positive_price(
            brapi_quote.get('regularMarketPrice'), brapi_quote.get('price'),
            brapi_quote.get('close'), brapi_quote.get('currentPrice')) > 0:
        sources['cotacao'] = 'brapi'
    api_objects = [api_data.get('statistics') or {}, api_data.get('financial') or {},
                   brapi_quote, quote]
    if lpa is None and need_fundamentals:
        lpa, _ = _favorite_pick_number(api_objects, (
            'earningsPerShare', 'trailingEps', 'trailingEPS', 'epsTrailingTwelveMonths',
            'eps', 'eps_ttm', 'lpa', 'lucroPorAcao',
        ))
        if lpa is not None: sources['lpa'] = 'brapi'
    if vpa is None and need_fundamentals:
        vpa, _ = _favorite_pick_number(api_objects, (
            'bookValue', 'bookValuePerShare', 'bookValuePerShareTtm',
            'vpa', 'valorPatrimonialPorAcao',
        ))
        if vpa is not None: sources['vpa'] = 'brapi'

    if need_dividends and api_data.get('dividends'):
        before_count = len(events)
        events = _merge_calculator_dividend_events(events, api_data.get('dividends'))
        if len(events) > before_count:
            sources['dividendos'] = 'Investidor10 + brapi' if before_count else 'brapi'

    # Yahoo is a final fallback only for fields still absent after Investidor10/brapi.
    yahoo_detail = {}
    quote_price_missing = _first_positive_price(quote.get('regularMarketPrice'), quote.get('price'),
                                                 quote.get('close'), quote.get('currentPrice')) <= 0
    bazin_after_brapi = calculate_bazin(events, minimum_yield, reference_date=datetime.now(TZ).date()) if method == 'bazin' else None
    yahoo_needed = ((method == 'graham' and (lpa is None or vpa is None)) or
                    (method == 'bazin' and (not bazin_after_brapi or not bazin_after_brapi.get('available') or not bazin_after_brapi.get('coverage_complete'))) or
                    quote_price_missing)
    if yahoo_needed:
        yahoo_symbol = symbol if tipo in ('stocks', 'reit') or symbol.endswith('.SA') else symbol + '.SA'
        try:
            yahoo_detail = _yahoo_market_detail(tipo, yahoo_symbol, '5y')
            stale = stale or bool(yahoo_detail.get('stale'))
            yahoo_objects = [yahoo_detail.get('statistics') or {}, yahoo_detail.get('financial') or {},
                             yahoo_detail.get('quote') or {}]
            if lpa is None and method == 'graham':
                lpa, _ = _favorite_pick_number(yahoo_objects, (
                    'earningsPerShare', 'trailingEps', 'trailingEPS', 'epsTrailingTwelveMonths',
                    'eps', 'eps_ttm', 'lpa', 'lucroPorAcao',
                ))
                if lpa is not None: sources['lpa'] = 'Yahoo Finance'
            if vpa is None and method == 'graham':
                vpa, _ = _favorite_pick_number(yahoo_objects, (
                    'bookValue', 'bookValuePerShare', 'bookValuePerShareTtm',
                    'vpa', 'valorPatrimonialPorAcao',
                ))
                if vpa is not None: sources['vpa'] = 'Yahoo Finance'
            if method == 'bazin' and yahoo_detail.get('dividends'):
                before_count = len(events)
                events = _merge_calculator_dividend_events(events, yahoo_detail.get('dividends') or [])
                if len(events) > before_count:
                    sources['dividendos'] = ('Investidor10 + brapi + Yahoo Finance' if sources.get('dividendos') == 'Investidor10 + brapi'
                                             else 'Investidor10 + Yahoo Finance' if before_count and sources.get('dividendos') == 'Investidor10'
                                             else 'brapi + Yahoo Finance' if before_count and sources.get('dividendos') == 'brapi'
                                             else 'Yahoo Finance')
            yahoo_quote = yahoo_detail.get('quote') or {}
            previous_price = _first_positive_price(quote.get('regularMarketPrice'), quote.get('price'),
                                                   quote.get('close'), quote.get('currentPrice'))
            quote = _merge_missing_market_fields(quote, yahoo_quote)
            merged_price = _first_positive_price(quote.get('regularMarketPrice'), quote.get('price'),
                                                 quote.get('close'), quote.get('currentPrice'))
            if previous_price <= 0 and merged_price > 0:
                sources['cotacao'] = 'Yahoo Finance'
        except Exception as exc:
            warnings.append('Yahoo Finance: ' + safe_error_text(exc, 140))

    # The cached quote call can contain the brapi dividends module even if a
    # dedicated endpoint was unavailable. Use it only as a final missing-data fallback.
    if method == 'bazin':
        try:
            raw_events = normalize_stock_dividends((quote.get('dividendsData') or quote.get('dividends') or {}))
            if raw_events:
                before_count = len(events)
                events = _merge_calculator_dividend_events(events, raw_events)
                if len(events) > before_count:
                    quote_source = str(quote.get('quoteProvider') or 'brapi')
                    sources['dividendos'] = f"{sources['dividendos']} + {quote_source}" if sources.get('dividendos') else quote_source
        except Exception:
            pass

    price = _first_positive_price(quote.get('regularMarketPrice'), quote.get('price'), quote.get('close'), quote.get('currentPrice'))
    bazin = calculate_bazin(events, minimum_yield, reference_date=datetime.now(TZ).date()) if method == 'bazin' else None
    if method == 'bazin' and bazin and bazin.get('available'):
        sources['calculo'] = 'Histórico de proventos por ação'
    if method == 'graham' and lpa is not None and vpa is not None:
        sources['calculo'] = 'LPA e VPA publicados'

    return jsonify(
        ok=True, metodo=method, ticker=symbol, tipo=tipo,
        nome=str(quote.get('longName') or quote.get('shortName') or symbol),
        cotacao=price if price > 0 else None,
        moeda=str(quote.get('currency') or ('USD' if tipo in ('stocks', 'reit') else 'BRL')).upper(),
        lpa=lpa, vpa=vpa,
        bazin=bazin,
        dividendos_eventos=len(events),
        cobertura_bazin=(bazin or {}).get('years_observed') if bazin else None,
        fontes=sources, desatualizado=bool(stale), avisos=list(dict.fromkeys(warnings)),
        requested_at=datetime.now(TZ).isoformat(timespec='seconds'),
    )


@app.route('/api/favoritos/cotacoes')
def favorite_asset_quotes():
    """Atualiza cotações e indicadores em pequenos lotes, sem alterar posições ou operações."""
    try:
        offset = max(0, int(request.args.get('offset', 0)))
    except (TypeError, ValueError):
        offset = 0
    try:
        # Um ativo por lote. Cada favorito pode consultar cotação, histórico e fundamentos.
        limit = min(1, max(1, int(request.args.get('limit', 1))))
    except (TypeError, ValueError):
        limit = 1
    total = int(db().execute('SELECT COUNT(*) FROM watchlist_assets').fetchone()[0] or 0)
    rows = [dict(row) for row in db().execute(
        'SELECT ticker,tipo,nome,logo,provider,created_at,updated_at '
        'FROM watchlist_assets ORDER BY tipo COLLATE NOCASE,ticker COLLATE NOCASE LIMIT ? OFFSET ?',
        (limit, offset)
    ).fetchall()]
    force_refresh = str(request.args.get('atualizar') or '').strip().lower() in ('1', 'true', 'sim')
    if force_refresh:
        with FAVORITES_QUOTE_CACHE_LOCK:
            for row in rows:
                FAVORITES_QUOTE_CACHE.pop(_favorite_memory_cache_key(row.get('tipo'), row.get('ticker')), None)
    if not rows:
        return jsonify(ok=True, itens=[], total=total, offset=offset, limit=limit,
                       has_more=False, next_offset=offset,
                       requested_at=datetime.now(TZ).isoformat(timespec='seconds'))
    try:
        # Lote executado em sequência: um favorito consulta fontes externas por vez.
        results = [
            _favorite_asset_quote_worker(row, force_refresh=force_refresh)
            for row in rows
        ]
    except Exception as exc:
        app.logger.exception('Falha ao atualizar lote de cotações da lista de favoritos.')
        return jsonify(ok=False, erro='Não foi possível consultar este lote de favoritos: '
                       + safe_error_text(exc, 140)), 502
    next_offset = offset + len(results)
    return jsonify(ok=True, itens=results, total=total, offset=offset, limit=limit,
                   has_more=next_offset < total, next_offset=next_offset,
                   requested_at=datetime.now(TZ).isoformat(timespec='seconds'))


@app.route('/api/consulta-ativos/ranking')
def ranking_consulta_ativos():
    tipo = str(request.args.get('tipo') or 'todos').strip().lower()
    if tipo not in ('todos', *VARIABLE_ASSET_TYPES.keys()):
        tipo = 'todos'
    fallback = {
        'acao': [('PETR4','Petrobras'),('VALE3','Vale'),('ITUB4','Itaú Unibanco'),('BBAS3','Banco do Brasil'),('WEGE3','WEG'),('BBDC4','Bradesco'),('B3SA3','B3'),('ABEV3','Ambev')],
        'fii': [('HGLG11','Pátria Log'),('MXRF11','Maxi Renda'),('KNRI11','Kinea Renda Imobiliária'),('XPLG11','XP Log'),('VISC11','Vinci Shopping Centers'),('XPML11','XP Malls'),('CPTS11','Capitânia Securities II'),('BTLG11','BTG Pactual Logística')],
        'etf': [('BOVA11','iShares Ibovespa'),('SMAL11','iShares Small Cap'),('IVVB11','iShares S&P 500'),('B5P211','It Now IMA-B5+'),('DIVO11','It Now IDIV'),('GOLD11','Trend Ouro')],
        'internacional': [('IVVB11','iShares S&P 500'),('NASD11','Trend Nasdaq 100'),('WRLD11','Investo FTSE Global'),('ACWI11','MSCI ACWI'),('BIVB39','iShares S&P 500 BDR'),('BQQQ39','Invesco Nasdaq 100 BDR')],
        'bdr': [('AAPL34','Apple'),('MSFT34','Microsoft'),('GOGL34','Alphabet'),('AMZO34','Amazon'),('NVDC34','NVIDIA'),('TSLA34','Tesla')],
        'stocks': [('AAPL','Apple'),('MSFT','Microsoft'),('NVDA','NVIDIA'),('AMZN','Amazon'),('GOOGL','Alphabet'),('META','Meta Platforms')],
        'reit': [('O','Realty Income'),('PLD','Prologis'),('VICI','VICI Properties'),('WELL','Welltower'),('SPG','Simon Property'),('AVB','AvalonBay Communities')],
        'cripto': [('BTC','Bitcoin'),('ETH','Ethereum'),('USDT','Tether'),('BNB','BNB'),('XRP','XRP'),('SOL','Solana')],
    }
    requested = list(VARIABLE_ASSET_TYPES) if tipo == 'todos' else [tipo]
    b3_types = {'acao', 'fii', 'etf', 'internacional', 'bdr'}
    b3_requested = [key for key in requested if key in b3_types]
    b3_groups = {key: [] for key in b3_requested}
    b3_error = ''
    b3_stale = False
    if b3_requested:
        # Uma única leitura do catálogo de mercado reduz a latência do ranking
        # completo e evita várias chamadas brapi em série pelo limitador global.
        payload, b3_stale, b3_error = _variable_market_response(
            'brapi', _variable_brapi_url('quote/list'),
            params={'page': 1, 'limit': 2000, 'sortBy': 'volume', 'sortOrder': 'desc'},
            headers={}, timeout=14, cache_ttl=15 * 60, stale_ttl=24 * 3600)
        rows = payload.get('stocks') if isinstance(payload.get('stocks'), list) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            ticker = str(row.get('stock') or row.get('symbol') or row.get('ticker') or '').strip().upper()
            subtype = str(row.get('subType') or row.get('subtype') or '').lower()
            asset_type = str(row.get('type') or '').lower()
            if not ticker:
                continue
            key = {'stock': 'acao', 'fii': 'fii', 'etf': 'etf', 'bdr': 'bdr'}.get(subtype)
            if not key and asset_type == 'stock':
                key = 'acao'
            if not key:
                continue
            item = {
                'ticker': ticker,
                'nome': str(row.get('longName') or row.get('companyName') or row.get('name') or row.get('shortName') or ticker),
                'preco': finite_number(row.get('close') if row.get('close') is not None else row.get('price')),
                'variacao': finite_number(row.get('changePercent') if row.get('changePercent') is not None else row.get('change')),
                'volume': finite_number(row.get('volume')),
                'valor_mercado': finite_number(row.get('market_cap') if row.get('market_cap') is not None else row.get('marketCap')),
                'tipo': key, 'provider': 'brapi',
                'logo': row.get('logourl') or row.get('logo') or row.get('logoUrl') or row.get('logoURL') or '',
                'moeda': row.get('currency') or 'BRL',
            }
            if key in b3_groups:
                b3_groups[key].append(item)
            # O recorte internacional é construído a partir dos ETFs com exposição externa.
            if key == 'etf' and 'internacional' in b3_groups and _is_international_b3_etf(item):
                b3_groups['internacional'].append({**item, 'tipo': 'internacional'})
        if 'internacional' in b3_groups and 'etf' in b3_groups:
            b3_groups['internacional'] = [item for item in b3_groups['etf'] if _is_international_b3_etf(item)]

    groups = []
    for key in requested:
        items = []
        ranking_kind = 'destaques'
        error = ''
        stale = False
        if key in b3_types:
            items = b3_groups.get(key, [])
            ranking_kind = 'volume'
            stale = b3_stale
            error = b3_error
            # Quando a conta tem FII Pro, substitui o ranking de volume pelo
            # número atual de cotistas retornado pela listagem dedicada.
            if key == 'fii' and _brapi_token():
                fii_rows, fii_stale, fii_error = _variable_fii_list('', 20, 'totalInvestors')
                if fii_rows:
                    items = fii_rows
                    ranking_kind = 'investors'
                stale = stale or fii_stale
                error = fii_error or error
        elif key == 'stocks':
            items, stale, error = _variable_yahoo_trending(8)
            ranking_kind = 'destaques'
        elif key == 'reit':
            items, stale, error = _variable_yahoo_search('reit', '')
            ranking_kind = 'destaques'
        else:
            items, stale, error = _variable_crypto_search(''), False, ''
            ranking_kind = 'destaques'
        if not items:
            items = [{'ticker': ticker, 'nome': name, 'preco': None, 'tipo': key,
                      'provider': 'Lista de referência'} for ticker, name in fallback[key]]
            ranking_kind = 'destaques'
        else:
            items = [{**item, 'tipo': item.get('tipo') or key} for item in items]
        note = error or ('Seleção de referência para pesquisa; não representa classificação por retorno.'
                         if ranking_kind == 'destaques' and any(item.get('provider') == 'Lista de referência' for item in items)
                         else 'Dados do catálogo da fonte; classificação conforme o critério indicado.')
        groups.append({'tipo': key, 'label': VARIABLE_ASSET_TYPES[key]['label'],
                       'items': items[:8], 'ranking': ranking_kind,
                       'source_note': note, 'stale': stale})
    return jsonify(ok=True, groups=groups, requested_at=datetime.now(TZ).isoformat(timespec='seconds'))


def _fii_history_from_payload(payload, symbol):
    rows = normalize_fii_history(payload, symbol)
    if rows:
        return rows
    return []


def _variable_long_history(tipo, symbol):
    """Recupera até 10 anos de preços ajustados para a tabela de rentabilidade."""
    today = datetime.now(TZ).date()
    start_date = date(today.year - 10, today.month, min(today.day, 28)).isoformat()
    end_date = today.isoformat()
    stale = False
    error = ''
    provider = 'brapi'
    currency = 'BRL' if tipo in ('acao', 'fii', 'etf', 'internacional', 'bdr', 'cripto') else 'USD'
    history = []
    if tipo == 'fii':
        payload, stale, error = _variable_market_response(
            'brapi', _variable_brapi_url('v2/fii/historical'),
            params={'symbols': symbol, 'startDate': start_date, 'endDate': end_date, 'sortOrder': 'asc'},
            headers=_variable_brapi_headers(), timeout=20, cache_ttl=24 * 3600, stale_ttl=30 * 86400)
        history = normalize_fii_history(payload or {}, symbol)
        if not history:
            yahoo_symbol = symbol if symbol.endswith('.SA') else symbol + '.SA'
            yahoo_payload, yahoo_stale, yahoo_error = _variable_market_response(
                'yahoo', f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(yahoo_symbol, safe="")}',
                params={'range': '10y', 'interval': '1d', 'events': 'div,splits'},
                headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
                timeout=18, cache_ttl=24 * 3600, stale_ttl=30 * 86400)
            history = normalize_yahoo_chart(yahoo_payload or {}, yahoo_symbol).get('history') or []
            stale = stale or yahoo_stale
            error = yahoo_error or error
            if history:
                provider = 'Yahoo Finance (complementar)'
    elif tipo in ('stocks', 'reit'):
        yahoo_payload, stale, error = _variable_market_response(
            'yahoo', f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(symbol, safe="")}',
            params={'range': '10y', 'interval': '1d', 'events': 'div,splits'},
            headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
            timeout=18, cache_ttl=24 * 3600, stale_ttl=30 * 86400)
        normalized = normalize_yahoo_chart(yahoo_payload or {}, symbol)
        history = normalized.get('history') or []
        currency = str((normalized.get('quote') or {}).get('currency') or currency).upper()
        provider = 'Yahoo Finance'
    elif tipo == 'cripto':
        payload, stale, error = _variable_market_response(
            'brapi', _variable_brapi_url('v2/crypto'),
            params={'coin': symbol, 'currency': 'BRL', 'range': '10y', 'interval': '1d'},
            headers=_variable_brapi_headers(), timeout=18, cache_ttl=24 * 3600, stale_ttl=30 * 86400)
        normalized = normalize_crypto_payload(payload or {}, symbol)
        history = normalized.get('history') or []
        currency = str((normalized.get('quote') or {}).get('currency') or 'BRL').upper()
    else:
        payload, stale, error = _variable_market_response(
            'brapi', _variable_brapi_url('v2/stocks/historical'),
            params={'symbols': symbol, 'range': '10y', 'interval': '1d', 'sortOrder': 'asc'},
            headers=_variable_brapi_headers(), timeout=20, cache_ttl=24 * 3600, stale_ttl=30 * 86400)
        history = normalize_stock_payload(payload or {}).get('history') or []
        if not history:
            yahoo_symbol = symbol + '.SA'
            yahoo_payload, yahoo_stale, yahoo_error = _variable_market_response(
                'yahoo', f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(yahoo_symbol, safe="")}',
                params={'range': '10y', 'interval': '1d', 'events': 'div,splits'},
                headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
                timeout=18, cache_ttl=24 * 3600, stale_ttl=30 * 86400)
            history = normalize_yahoo_chart(yahoo_payload or {}, yahoo_symbol).get('history') or []
            stale = stale or yahoo_stale
            error = yahoo_error or error
            if history:
                provider = 'Yahoo Finance (complementar)'
    history = sorted([row for row in history if isinstance(row, dict) and row.get('date') and finite_number(row.get('close')) and finite_number(row.get('close')) > 0], key=lambda row: row['date'])
    # For Brazilian shares and FIIs, prefer a complete adjusted-close series
    # when the primary provider only returns raw closes. Yahoo's adjclose
    # accounts for cash distributions and split-like corporate actions.
    needs_total_return_series = tipo in ('acao', 'fii', 'etf', 'internacional', 'bdr') and not (
        history and all(bool(row.get('adjusted_close_available')) for row in history)
    )
    if needs_total_return_series:
        yahoo_symbol = symbol + '.SA'
        yahoo_payload, yahoo_stale, yahoo_error = _variable_market_response(
            'yahoo', f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(yahoo_symbol, safe="")}',
            params={'range': '10y', 'interval': '1d', 'events': 'div,splits'},
            headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
            timeout=18, cache_ttl=24 * 3600, stale_ttl=30 * 86400)
        yahoo_history = normalize_yahoo_chart(yahoo_payload or {}, yahoo_symbol).get('history') or []
        if yahoo_history and all(bool(row.get('adjusted_close_available')) for row in yahoo_history):
            history = yahoo_history
            stale = stale or yahoo_stale
            provider = 'Yahoo Finance · histórico ajustado para retorno total'
        elif yahoo_error and not history:
            error = yahoo_error or error
    return history, currency, provider, stale, error


def _sidra_ipca_monthly():
    """Variação mensal do IPCA (IBGE/SIDRA, tabela 1737, variável 63)."""
    url = 'https://apisidra.ibge.gov.br/values/t/1737/n1/all/v/63/p/last%20140'
    try:
        response = _provider_get('ibge_sidra', url, params={},
                                 headers={'Accept': 'application/json', 'User-Agent': USER_AGENT},
                                 timeout=15, cache_ttl=24 * 3600, stale_ttl=7 * 86400, budgeted=True)
        if int(getattr(response, 'status_code', 0) or 0) >= 400:
            return {}, False, f'IBGE/SIDRA respondeu HTTP {response.status_code}'
        payload = response.json()
        if not isinstance(payload, list):
            return {}, False, 'Resposta do IBGE/SIDRA em formato inesperado'
        rates = {}
        for row in payload[1:]:
            if not isinstance(row, dict):
                continue
            month = str(row.get('D3C') or '').strip()
            rate = finite_number(row.get('V'))
            if re.fullmatch(r'\d{6}', month) and rate is not None:
                rates[month] = rate
        stale = str(response.headers.get('X-LonelyWallet-Cache') or '').lower() == 'stale'
        return rates, stale, '' if rates else 'O IBGE/SIDRA não retornou competências válidas do IPCA'
    except Exception as exc:
        return {}, False, safe_error_text(exc, 160)


def _us_cpi_monthly():
    """Variação mensal do CPI-U dos EUA (BLS, série CUUR0000SA0)."""
    today = datetime.now(TZ).date()
    start_year = today.year - 11
    end_year = today.year
    url = 'https://api.bls.gov/publicAPI/v1/timeseries/data/CUUR0000SA0'
    try:
        response = _provider_get('bls_cpi', url,
                                 params={'startyear': start_year, 'endyear': end_year},
                                 headers={'Accept': 'application/json', 'User-Agent': USER_AGENT},
                                 timeout=18, cache_ttl=24 * 3600, stale_ttl=7 * 86400, budgeted=True)
        if int(getattr(response, 'status_code', 0) or 0) >= 400:
            return {}, False, f'BLS respondeu HTTP {response.status_code}'
        payload = response.json()
        series = (((payload or {}).get('Results') or {}).get('series') or [])
        rows = series[0].get('data', []) if series and isinstance(series[0], dict) else []
        levels = {}
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            period = str(row.get('period') or '')
            if not re.fullmatch(r'M(?:0[1-9]|1[0-2])', period):
                continue
            year = str(row.get('year') or '')
            value = finite_number(row.get('value'))
            if re.fullmatch(r'\d{4}', year) and value is not None and value > 0:
                levels[year + period[1:]] = value
        rates = {}
        for month in sorted(levels):
            year, month_num = int(month[:4]), int(month[4:])
            previous = (f'{year - 1:04d}12' if month_num == 1 else f'{year:04d}{month_num - 1:02d}')
            if previous in levels and levels[previous] > 0:
                rates[month] = (levels[month] / levels[previous] - 1.0) * 100.0
        stale = str(response.headers.get('X-LonelyWallet-Cache') or '').lower() == 'stale'
        return rates, stale, '' if rates else 'O BLS não retornou competências válidas do CPI-U'
    except Exception as exc:
        return {}, False, safe_error_text(exc, 160)


def _calculate_asset_performance(history, inflation_rates, currency='BRL', end_date=None,
                                 inflation_source=None, current_price=None):
    return calculate_asset_performance(history, inflation_rates, currency=currency,
                                       end_date=end_date, inflation_source=inflation_source,
                                       current_price=current_price)


@app.route('/api/consulta-ativos/<tipo>/<ticker>/rentabilidade')
def consulta_ativo_rentabilidade(tipo, ticker):
    tipo = str(tipo or '').strip().lower()
    symbol, error = _variable_asset_symbol(tipo, ticker)
    if error:
        return jsonify(ok=False, error=error), 400
    history, currency, provider, stale, history_error = _variable_long_history(tipo, symbol)
    if not history:
        return jsonify(ok=False, error='Não foi possível obter histórico de preços para calcular a rentabilidade.',
                       detail=history_error or 'Histórico indisponível.'), 502
    inflation_rates, inflation_stale, inflation_error, inflation_source = ({}, False, '', None)
    currency_key = str(currency or '').upper()
    if currency_key in ('BRL', 'R$'):
        inflation_rates, inflation_stale, inflation_error = _sidra_ipca_monthly()
        inflation_source = 'IBGE/SIDRA · IPCA mensal (tabela 1737, variável 63)'
    elif currency_key in ('USD', 'US$'):
        inflation_rates, inflation_stale, inflation_error = _us_cpi_monthly()
        inflation_source = 'U.S. Bureau of Labor Statistics · CPI-U mensal (CUUR0000SA0)'
    current_price = finite_number(request.args.get('current_price'))
    current_quote_date = normalize_stock_date(request.args.get('quote_date') or '')
    performance = _calculate_asset_performance(
        history, inflation_rates, currency=currency, end_date=current_quote_date or None,
        inflation_source=inflation_source, current_price=current_price,
    )
    if tipo == 'cripto':
        performance['return_basis'] = 'crypto_price_return'
        performance['message'] = 'Para criptomoedas, o retorno é calculado pela variação da cotação no período. Não há ajuste de dividendos/JCP ou eventos societários de ações.'
    warnings = []
    if inflation_error and currency_key in ('BRL', 'R$', 'USD', 'US$'):
        warnings.append('Rentabilidade real indisponível: ' + inflation_error + '.')
    if stale or inflation_stale:
        warnings.append('Uma ou mais fontes retornaram dados em cache de contingência.')
    if history_error and len(history) < 2:
        warnings.append(history_error)
    return jsonify(ok=True, ticker=symbol, tipo=tipo, performance=performance,
                   history_points=len(history), history_provider=provider,
                   inflation_provider=performance.get('inflation_source') or None,
                   stale=bool(stale or inflation_stale), warnings=warnings,
                   requested_at=datetime.now(TZ).isoformat(timespec='seconds'))


def _fii_period_history(symbol, period, headers):
    start_date, end_date = _variable_period_dates(period)
    payload, stale, error = _variable_market_response(
        'brapi', _variable_brapi_url('v2/fii/historical'),
        params={'symbols': symbol, 'startDate': start_date, 'endDate': end_date, 'sortOrder': 'asc'},
        headers=headers, timeout=16, cache_ttl=24 * 3600, stale_ttl=30 * 86400)
    return _fii_history_from_payload(payload, symbol), stale, error


def _fii_detail(symbol, period):
    """Consulta a ficha completa de FII, preservando todos os campos retornados.

    Além dos módulos atuais, consulta os históricos mensais/trimestrais, informes
    anuais e demonstrações financeiras. Cada módulo falha de forma independente;
    um 403 de um endpoint não apaga dados que outro endpoint conseguiu entregar.
    """
    headers = _variable_brapi_headers()
    warnings = []
    base = 'https://brapi.dev/api/v2/fii/'
    now = datetime.now(TZ).date()
    start_5y = date(now.year - 5, 1, 1)
    start_5y_iso = start_5y.isoformat()
    end_iso = now.isoformat()

    # A documentação da brapi informa que, sem token, os módulos dedicados de
    # FIIs aceitam HGLG11 e MXRF11. Para outros tickers não disparamos dez
    # requisições que terminariam em 403: preservamos Yahoo para preço/histórico
    # e explicamos a restrição da fonte.
    advanced_allowed = bool(_brapi_token()) or symbol in ('HGLG11', 'MXRF11')
    requests_to_make = {
        'indicators': (base + 'indicators', {'symbols': symbol}, 12 * 3600, 7 * 86400),
        'properties': (base + 'properties', {'symbols': symbol, 'sortBy': 'revenueShare', 'sortOrder': 'desc'}, 12 * 3600, 30 * 86400),
        'reports': (base + 'reports', {'symbols': symbol, 'startDate': '2016-01-01', 'endDate': end_iso, 'limit': 100, 'page': 1, 'sortBy': 'referenceDate', 'sortOrder': 'desc'}, 12 * 3600, 30 * 86400),
        'portfolio': (base + 'portfolio', {'symbols': symbol}, 24 * 3600, 30 * 86400),
        'dividends': (base + 'dividends', {'symbols': symbol, 'startDate': '2000-01-01', 'endDate': end_iso, 'sortBy': 'paymentDate', 'sortOrder': 'desc'}, 12 * 3600, 30 * 86400),
        'historical': (base + 'historical', {'symbols': symbol, 'startDate': _variable_period_dates('5y')[0], 'endDate': end_iso, 'sortOrder': 'asc'}, 24 * 3600, 30 * 86400),
        'indicators_history': (base + 'indicators/history', {'symbols': symbol, 'startDate': '2016-01-01', 'endDate': end_iso, 'sortBy': 'referenceDate', 'sortOrder': 'asc'}, 24 * 3600, 60 * 86400),
        'properties_history': (base + 'properties/history', {'symbols': symbol, 'startDate': '2016-01-01', 'endDate': end_iso, 'sortBy': 'referenceDate', 'sortOrder': 'asc'}, 24 * 3600, 60 * 86400),
        'portfolio_history': (base + 'portfolio/history', {'symbols': symbol, 'startDate': '2016-01-01', 'endDate': end_iso, 'sortBy': 'referenceDate', 'sortOrder': 'asc'}, 24 * 3600, 60 * 86400),
        'annual_reports': (base + 'annual-reports', {'symbols': symbol, 'startDate': '2016-01-01', 'endDate': end_iso, 'sortOrder': 'desc', 'page': 1, 'limit': 100}, 24 * 3600, 90 * 86400),
        'financials': (base + 'financials', {'symbols': symbol, 'startDate': '2016-01-01', 'endDate': end_iso, 'sortOrder': 'desc', 'page': 1, 'limit': 100}, 24 * 3600, 90 * 86400),
    }
    results = {}
    module_status = {}
    stale = False
    if advanced_allowed:
        # Cada módulo usa a mesma fila HTTP e o mesmo intervalo persistente da brapi.
        for key, (url, params, ttl, stale_ttl) in requests_to_make.items():
            try:
                payload, is_stale, error = _variable_market_response(
                    'brapi', url, params, headers, 16, ttl, stale_ttl
                )
            except Exception as exc:
                payload, is_stale, error = {}, False, safe_error_text(exc, 140)
            results[key] = payload if isinstance(payload, dict) else {}
            stale = stale or is_stale
            module_status[key] = {
                'available': bool(payload), 'stale': bool(is_stale), 'error': error or '',
                'source': 'brapi',
            }
            if error:
                if error in ('HTTP 401', 'HTTP 403'):
                    warnings.append(f'O módulo {key} não foi liberado pela credencial/plano brapi (HTTP {error.split()[-1]}).')
                else:
                    warnings.append(f'Não foi possível consultar o módulo {key}: {error}.')

        # Se um token configurado não tiver permissão FII Pro, tenta a rota
        # pública sem autenticação para os dois FIIs que a brapi documenta como
        # disponíveis nesse modo. Isso evita que um token de plano básico bloqueie
        # a cobertura pública de HGLG11/MXRF11.
        if symbol in ('HGLG11', 'MXRF11') and headers:
            for key, (url, params, ttl, stale_ttl) in requests_to_make.items():
                status = module_status.get(key) or {}
                if status.get('error') not in ('HTTP 401', 'HTTP 403'):
                    continue
                public_payload, public_stale, public_error = _variable_market_response(
                    'brapi', url, params, {}, 16, ttl, stale_ttl)
                if isinstance(public_payload, dict) and public_payload:
                    results[key] = public_payload
                    module_status[key] = {
                        'available': True, 'stale': bool(public_stale), 'error': '',
                        'source': 'brapi', 'authFallback': 'Sem token · cobertura pública',
                    }
                    stale = stale or public_stale
                    warnings.append(f'O módulo {key} foi consultado sem token após a credencial configurada não liberar FII Pro.')
                else:
                    status['publicFallbackError'] = public_error or 'sem dados na rota pública'
                    module_status[key] = status

        # Relatórios mensais, anuais e demonstrações financeiras são paginados.
        # Percorremos todas as páginas anunciadas pela própria API, preservando
        # os payloads originais por página e sem cortar os registros retornados.
        paginated_keys = {'reports': 'reports', 'annual_reports': 'reports', 'financials': 'financials'}
        for key, collection_key in paginated_keys.items():
            first_payload = results.get(key) or {}
            if not isinstance(first_payload, dict) or not first_payload:
                continue
            def _page_container(payload):
                if isinstance(payload.get(collection_key), list):
                    return payload
                nested = payload.get('data') if isinstance(payload.get('data'), dict) else None
                if nested and isinstance(nested.get(collection_key), list):
                    return nested
                return payload
            first_container = _page_container(first_payload)
            first_pagination = first_payload.get('pagination')
            if not isinstance(first_pagination, dict):
                first_pagination = first_container.get('pagination') if isinstance(first_container, dict) else {}
            if not isinstance(first_pagination, dict):
                first_pagination = {}
            try:
                total_pages = max(1, int(first_pagination.get('totalPages') or first_pagination.get('total_pages') or 1))
            except (TypeError, ValueError):
                total_pages = 1
            has_next = bool(first_pagination.get('hasNextPage') or first_pagination.get('has_next_page'))
            if total_pages <= 1 and not has_next:
                module_status.setdefault(key, {})['pagesFetched'] = 1
                module_status.setdefault(key, {})['recordsReturned'] = len(first_container.get(collection_key) or [])
                continue
            all_pages = [first_payload]
            all_rows = list(first_container.get(collection_key) or [])
            page_number = 2
            max_pages = min(max(total_pages, 2), 100)
            while page_number <= max_pages:
                page_params = dict(requests_to_make[key][1])
                page_params['page'] = page_number
                page_headers = {} if module_status.get(key, {}).get('authFallback') else headers
                page_payload, page_stale, page_error = _variable_market_response(
                    'brapi', requests_to_make[key][0], page_params, page_headers, 16,
                    requests_to_make[key][2], requests_to_make[key][3])
                if page_error or not isinstance(page_payload, dict) or not page_payload:
                    warnings.append(f'Não foi possível completar a paginação do módulo {key}, página {page_number}: {page_error or "resposta vazia"}.')
                    module_status.setdefault(key, {})['paginationIncomplete'] = True
                    break
                page_container = _page_container(page_payload)
                page_rows = page_container.get(collection_key) if isinstance(page_container, dict) else None
                if not isinstance(page_rows, list) or not page_rows:
                    break
                all_rows.extend(page_rows)
                all_pages.append(page_payload)
                stale = stale or page_stale
                page_pagination = page_payload.get('pagination')
                if not isinstance(page_pagination, dict):
                    page_pagination = page_container.get('pagination') if isinstance(page_container, dict) else {}
                page_pagination = page_pagination if isinstance(page_pagination, dict) else {}
                try:
                    page_total = int(page_pagination.get('totalPages') or page_pagination.get('total_pages') or total_pages)
                except (TypeError, ValueError):
                    page_total = total_pages
                if not (page_pagination.get('hasNextPage') or page_pagination.get('has_next_page') or page_number < page_total):
                    break
                page_number += 1
            combined = dict(first_payload)
            combined_container = dict(first_container)
            combined_container[collection_key] = all_rows
            if first_container is first_payload:
                combined.update(combined_container)
            else:
                combined['data'] = combined_container
            combined['pagination_pages'] = all_pages
            results[key] = combined
            status = module_status.setdefault(key, {})
            status['pagesFetched'] = len(all_pages)
            status['recordsReturned'] = len(all_rows)
            if total_pages > 100:
                status['paginationIncomplete'] = True
                warnings.append(f'O módulo {key} possui mais de 100 páginas; a consulta foi interrompida por segurança. Confira o payload integral e o status do módulo.')
    else:
        reason = 'A documentação da brapi limita, sem token, os módulos detalhados de FIIs a HGLG11 e MXRF11. Configure um token com cobertura FII Pro para consultar este fundo.'
        warnings.append(reason)
        for key in requests_to_make:
            module_status[key] = {'available': False, 'stale': False, 'error': reason, 'source': 'brapi', 'skipped': True}

    indicators = normalize_fii_indicators(results.get('indicators') or {}, symbol)
    # A listagem também traz um subconjunto de indicadores; completa apenas
    # lacunas e nunca sobrescreve um valor direto do endpoint de indicadores.
    listing, list_stale, list_error = ([], False, '')
    if advanced_allowed:
        listing, list_stale, list_error = _variable_fii_list(symbol, 5, 'totalInvestors')
    listing_row = next((item for item in listing if item.get('ticker') == symbol), {})
    if listing_row:
        listing_fallback = {
            'symbol': listing_row.get('ticker'), 'name': listing_row.get('nome'),
            'price': listing_row.get('preco'), 'priceToNav': listing_row.get('pvp'),
            'dividendYield12m': listing_row.get('dy12m'), 'navPerShare': listing_row.get('nav_per_share'),
            'totalInvestors': listing_row.get('cotistas'), 'segmentType': listing_row.get('segmento'),
            'administratorName': listing_row.get('administrador'), 'cnpj': listing_row.get('cnpj'),
        }
        for key, value in listing_fallback.items():
            if indicators.get(key) in (None, '') and value not in (None, ''):
                indicators[key] = value
    module_status['listing'] = {'available': bool(listing_row), 'stale': bool(list_stale),
                                'error': list_error or '', 'source': 'brapi'}
    stale = stale or list_stale
    public_catalog, public_catalog_stale, public_catalog_error = _variable_quote_list('fii', symbol, 1)
    public_catalog_row = next((item for item in public_catalog if item.get('ticker') == symbol), {})
    module_status['public_quote_catalog'] = {
        'available': bool(public_catalog_row), 'stale': bool(public_catalog_stale),
        'error': public_catalog_error or '', 'source': 'brapi · catálogo público',
    }
    stale = stale or public_catalog_stale
    if list_error and not listing_row and not indicators:
        warnings.append(f'Não foi possível obter indicadores resumidos pela listagem de FIIs: {list_error}.')

    properties = normalize_fii_properties(results.get('properties') or {}, symbol)
    reports = normalize_fii_reports(results.get('reports') or {}, symbol)
    dividends = normalize_fii_dividends(results.get('dividends') or {}, symbol)
    portfolio = normalize_fii_portfolio(results.get('portfolio') or {}, symbol)
    if not properties.get('properties') and portfolio.get('properties'):
        properties = {
            'symbol': symbol, 'referenceDate': portfolio.get('referenceDate'),
            'summary': portfolio.get('summary', {}).get('properties', {}) if isinstance(portfolio.get('summary'), dict) else {},
            'properties': portfolio.get('properties') or [], 'raw': portfolio.get('raw') or {},
        }
    history = _fii_history_from_payload(results.get('historical') or {}, symbol)
    report = reports[0] if reports else {}
    report_fields = report.get('fields') if isinstance(report.get('fields'), dict) else {}
    for key, value in report_fields.items():
        if indicators.get(key) in (None, '') and value not in (None, ''):
            indicators[key] = value
    # O informe mensal complementa indicadores, sem substituir os valores diretos.
    report_fallback = {
        'symbol': report.get('symbol') or symbol,
        'name': report.get('name') or report.get('fundName'),
        'equity': report.get('equity'), 'totalAssets': report.get('totalAssets'),
        'sharesOutstanding': report.get('sharesOutstanding'),
        'totalInvestors': report.get('totalInvestors') or report.get('investors'),
        'navPerShare': report.get('navPerShare'), 'segmentType': report.get('segmentType'),
        'administratorName': report.get('administratorName'), 'cnpj': report.get('cnpj'),
    }
    for key, value in report_fallback.items():
        if indicators.get(key) in (None, '') and value not in (None, ''):
            indicators[key] = value
    if indicators.get('navPerShare') in (None, '') and finite_number(indicators.get('equity')) is not None and finite_number(indicators.get('sharesOutstanding')):
        shares = finite_number(indicators.get('sharesOutstanding'))
        if shares > 0:
            indicators['navPerShare'] = finite_number(indicators.get('equity')) / shares

    quote_url = _variable_brapi_url(f'quote/{symbol}')
    quote_params = {'range': '1d', 'interval': '1d'}
    quote_payload, quote_stale, quote_error = _variable_market_response(
        'brapi', quote_url, params=quote_params, headers=headers,
        timeout=12, cache_ttl=_brapi_market_cache_ttl(), stale_ttl=7 * 86400)
    quote_auth_fallback = ''
    if symbol in ('HGLG11', 'MXRF11') and headers and quote_error in ('HTTP 401', 'HTTP 403'):
        public_quote, public_quote_stale, public_quote_error = _variable_market_response(
            'brapi', quote_url, params=quote_params, headers={}, timeout=12,
            cache_ttl=_brapi_market_cache_ttl(), stale_ttl=7 * 86400)
        if isinstance(public_quote, dict) and public_quote:
            quote_payload, quote_stale, quote_error = public_quote, public_quote_stale, ''
            quote_auth_fallback = 'Sem token · cobertura pública'
            stale = stale or public_quote_stale
    module_status['quote'] = {'available': bool(quote_payload), 'stale': bool(quote_stale),
                              'error': quote_error or '', 'source': 'brapi',
                              'authFallback': quote_auth_fallback}
    normalized_quote = normalize_stock_payload(quote_payload or {})
    quote = normalized_quote.get('quote') or {}
    price = _first_positive_price(indicators.get('price'), quote.get('regularMarketPrice'), quote.get('close'), quote.get('price'))
    if not quote.get('longName') and indicators.get('name'):
        quote['longName'] = indicators.get('name')
    if price <= 0:
        fallback = cotacao_cacheada(symbol) or {}
        price = _first_positive_price(fallback.get('regularMarketPrice'), fallback.get('close'), fallback.get('price'))
        for key, value in fallback.items():
            quote.setdefault(key, value)
    if price <= 0 and public_catalog_row:
        price = _first_positive_price(public_catalog_row.get('preco'))
    if price > 0:
        quote['regularMarketPrice'] = price
    if public_catalog_row:
        quote = _merge_missing_market_fields(quote, {
            'longName': public_catalog_row.get('nome'),
            'logourl': public_catalog_row.get('logo'),
            'currency': public_catalog_row.get('moeda') or 'BRL',
            'volume': public_catalog_row.get('volume'),
            'marketCap': public_catalog_row.get('valor_mercado'),
            'sector': public_catalog_row.get('setor'),
            'industry': public_catalog_row.get('subsetor'),
        })
        if not indicators.get('name'):
            indicators['name'] = public_catalog_row.get('nome')
    if indicators.get('priceToNav') in (None, ''):
        nav_per_share = finite_number(indicators.get('navPerShare'))
        if price > 0 and nav_per_share is not None and nav_per_share > 0:
            indicators['priceToNav'] = price / nav_per_share
            indicators['priceToNavCalculated'] = True
    if indicators:
        quote.setdefault('longName', indicators.get('name') or indicators.get('fundName') or symbol)
        if indicators.get('monthlyReturn') is not None:
            quote['monthlyReturn'] = indicators.get('monthlyReturn')

    yahoo_fallback_used = False
    yahoo_raw = {}
    if price <= 0 or not history or not dividends:
        yahoo_symbol = symbol if symbol.endswith('.SA') else symbol + '.SA'
        yahoo_payload, yahoo_stale, yahoo_error = _variable_market_response(
            'yahoo', f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(yahoo_symbol, safe="")}',
            params={'range': period, 'interval': '1d', 'events': 'div,splits'},
            headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'}, timeout=14,
            cache_ttl=30 * 60, stale_ttl=3 * 86400)
        yahoo_normalized = normalize_yahoo_chart(yahoo_payload or {}, yahoo_symbol)
        yahoo_raw = yahoo_normalized.get('raw') or {}
        yahoo_quote = yahoo_normalized.get('quote') or {}
        yahoo_history = yahoo_normalized.get('history') or []
        yahoo_dividends = yahoo_normalized.get('dividends') or []
        if price <= 0 and _first_positive_price(yahoo_quote.get('regularMarketPrice')) > 0:
            price = _first_positive_price(yahoo_quote.get('regularMarketPrice'))
            quote.update({key: value for key, value in yahoo_quote.items() if value not in (None, '')})
            quote['regularMarketPrice'] = price
            yahoo_fallback_used = True
        if not history and yahoo_history:
            history = yahoo_history
            yahoo_fallback_used = True
        if not dividends and yahoo_dividends:
            dividends = yahoo_dividends
            yahoo_fallback_used = True
        stale = stale or yahoo_stale
        module_status['yahoo_fallback'] = {
            'available': bool(yahoo_quote or yahoo_history or yahoo_dividends),
            'stale': bool(yahoo_stale), 'error': yahoo_error or '', 'source': 'Yahoo Finance',
        }
        if yahoo_error and not (price > 0 or history or dividends):
            warnings.append(f'Fallback de cotação/histórico FII no Yahoo Finance indisponível: {yahoo_error}.')

    indicators_history = normalize_fii_records(
        results.get('indicators_history') or {}, symbol, 'history', 'indicatorsHistory', 'fiis', 'data', 'items')
    properties_history = normalize_fii_records(
        results.get('properties_history') or {}, symbol, 'history', 'propertiesHistory', 'fiis', 'data', 'items')
    portfolio_history = normalize_fii_records(
        results.get('portfolio_history') or {}, symbol, 'history', 'portfolioHistory', 'fiis', 'data', 'items')
    annual_reports = normalize_fii_records(
        results.get('annual_reports') or {}, symbol, 'annualReports', 'reports', 'fiis', 'data', 'items')
    financials = normalize_fii_records(
        results.get('financials') or {}, symbol, 'financials', 'statements', 'fiis', 'data', 'items')

    normalized_module_data = {
        'indicators': bool(indicators), 'properties': bool(properties.get('properties') or properties.get('summary')),
        'reports': bool(reports), 'portfolio': bool(portfolio.get('positions') or portfolio.get('allocations') or portfolio.get('properties') or portfolio.get('financialAssets') or portfolio.get('fundHoldings')),
        'dividends': bool(dividends), 'historical': bool(history),
        'indicators_history': bool(indicators_history), 'properties_history': bool(properties_history),
        'portfolio_history': bool(portfolio_history), 'annual_reports': bool(annual_reports),
        'financials': bool(financials),
    }
    for module_name, available in normalized_module_data.items():
        status = module_status.setdefault(module_name, {'source': 'brapi', 'stale': False, 'error': ''})
        status['available'] = bool(available)
        if not available and not status.get('error'):
            status['detail'] = 'A resposta não continha registros normalizáveis para este módulo.'

    # Mantém o P/VP calculado separado do valor publicado e identifica a operação.
    if indicators.get('priceToNav') in (None, ''):
        nav_per_share = finite_number(indicators.get('navPerShare'))
        if price > 0 and nav_per_share is not None and nav_per_share > 0:
            indicators['priceToNav'] = price / nav_per_share
            indicators['priceToNavCalculated'] = True

    if not indicators:
        warnings.append('A fonte não retornou os indicadores atuais deste FII. Confira o token e a cobertura do plano; preço/histórico podem continuar disponíveis por fontes complementares.')
    elif not any(indicators.get(key) not in (None, '') for key in ('priceToNav', 'dividendYield12m', 'navPerShare', 'totalInvestors')):
        warnings.append('A fonte retornou cadastro parcial, mas não retornou P/VP, DY, valor patrimonial por cota ou cotistas.')
    if not history:
        warnings.append('Histórico de preços do FII não retornado para o período selecionado.')
    if not dividends:
        warnings.append('Histórico de rendimentos/amortizações não retornado para este fundo ou período.')
    if not properties.get('properties'):
        warnings.append('A fonte não retornou lista de imóveis para o último informe. Fundos de papel podem não possuir imóveis físicos; confira também a composição financeira.')
    if not portfolio.get('positions'):
        warnings.append('A composição detalhada da carteira não foi retornada para o informe trimestral disponível.')
    if not reports:
        warnings.append('Nenhum informe mensal foi retornado para este FII.')
    if not indicators_history:
        warnings.append('Histórico mensal de indicadores não retornado para este FII.')
    if not properties_history:
        warnings.append('Histórico trimestral de vacância/imóveis não retornado para este FII.')
    if not portfolio_history:
        warnings.append('Histórico trimestral de composição da carteira não retornado para este FII.')
    if not annual_reports:
        warnings.append('Informes anuais não retornados para este FII.')
    if not financials:
        warnings.append('Demonstrações financeiras auditadas não retornadas para este FII.')
    if properties and properties.get('referenceDate'):
        warnings.append(f'Imóveis e vacância referem-se ao informe de {normalize_stock_date(properties.get("referenceDate")) or properties.get("referenceDate")}.')
    if yahoo_fallback_used:
        warnings.append('Cotação, histórico ou rendimentos foram complementados pelo Yahoo Finance (.SA). Fonte complementar, não oficial; não substitui os informes da CVM.')
    if indicators.get('priceToNavCalculated'):
        warnings.append('P/VP calculado pelo Lonely Wallet: cotação ÷ valor patrimonial por cota; o valor não foi retornado diretamente pela fonte.')
    if stale or quote_stale:
        warnings.append('Uma ou mais fontes retornaram dados de cache de contingência; consulte as datas de referência antes de comparar informações.')
    if quote_error and price <= 0:
        warnings.append(f'Cotação indisponível: {quote_error}.')

    # Estrutura bruta disponível para auditoria/expansão da interface. Não se
    # limita ao conjunto de campos que já possui cartão formatado no frontend.
    raw_data = {key: value for key, value in results.items() if isinstance(value, dict)}
    raw_data['quote'] = quote_payload if isinstance(quote_payload, dict) else {}
    raw_data['public_quote_catalog'] = public_catalog_row
    raw_data['module_status'] = module_status
    if yahoo_raw:
        raw_data['yahoo_fallback'] = yahoo_raw
    has_usable_data = bool(
        price > 0 or any(value not in (None, '') for value in indicators.values())
        or history or dividends or report or properties.get('properties')
        or portfolio.get('positions') or indicators_history or annual_reports or financials
    )
    if not has_usable_data:
        warnings.append('Nenhuma informação de mercado ou informe foi retornada. Verifique o ticker e a cobertura das fontes.')
    return {
        'ok': has_usable_data, 'tipo': 'fii', 'ticker': symbol,
        'quote': quote, 'profile': {}, 'statistics': {}, 'financial': {},
        'history': history, 'dividends': dividends,
        'fii': {
            'indicators': indicators, 'properties': properties, 'report': report,
            'reports': reports, 'portfolio': portfolio,
            'indicators_history': indicators_history,
            'properties_history': properties_history,
            'portfolio_history': portfolio_history,
            'annual_reports': annual_reports,
            'financials': financials,
            'raw_data': raw_data,
            'module_status': module_status,
        },
        'updated_at': _quote_updated_at(quote), 'requested_at': datetime.now(TZ).isoformat(timespec='seconds'),
        'provider': 'brapi + Yahoo Finance' if yahoo_fallback_used else 'brapi',
        'stale': bool(stale or quote_stale), 'warnings': list(dict.fromkeys(warnings)),
    }


def _merge_missing_market_fields(primary, secondary):
    """Merge two provider modules without replacing values already supplied by the primary source."""
    result = dict(primary) if isinstance(primary, dict) else {}
    if not isinstance(secondary, dict):
        return result
    for key, value in secondary.items():
        if value in (None, '', [], {}):
            continue
        current = result.get(key)
        if current in (None, '', [], {}):
            result[key] = value
        elif isinstance(current, dict) and isinstance(value, dict):
            result[key] = _merge_missing_market_fields(current, value)
    return result


def _brapi_v2_result_data(payload, symbol):
    """Extract the requested symbol from a brapi v2 response without discarding extra fields."""
    if not isinstance(payload, dict):
        return {}
    rows = payload.get('results')
    if isinstance(rows, list):
        selected = next((row for row in rows if isinstance(row, dict) and
                         str(row.get('symbol') or row.get('requestedSymbol') or '').upper() == str(symbol).upper()), None)
        if selected is None:
            selected = next((row for row in rows if isinstance(row, dict)), {})
        data = selected.get('data') if isinstance(selected, dict) else None
        if isinstance(data, dict):
            return data
        if isinstance(data, list):
            return {'records': data}
        return {key: value for key, value in selected.items() if key not in ('symbol', 'requestedSymbol', 'changed')}
    data = payload.get('data')
    if isinstance(data, dict):
        for key in ('profile', 'statistics', 'financialData', 'financial', 'balanceSheet', 'incomeStatement', 'cashFlow', 'valueAdded'):
            if isinstance(data.get(key), (dict, list)):
                return data[key] if isinstance(data[key], dict) else {'records': data[key]}
        return data
    if isinstance(data, list):
        return {'records': data}
    return {key: value for key, value in payload.items() if key not in ('requestedAt', 'took', 'pagination')}


def _brapi_v2_stock_modules(symbol, include_statements=True):
    """Request profile, multiples and financial statements independently.

    A plan restriction in one endpoint must not erase the other successful modules.
    """
    specifications = {
        'profile': ('stocks/profile', {}),
        'statistics': ('stocks/statistics', {'mode': 'current'}),
        'financial': ('stocks/financial-data', {'mode': 'current'}),
    }
    if include_statements:
        specifications.update({
            'balanceSheetHistory': ('stocks/balance-sheet', {}),
            'incomeStatementHistory': ('stocks/income-statement', {}),
            'cashflowHistory': ('stocks/cash-flow', {}),
            'valueAddedHistory': ('stocks/value-added', {}),
        })
    results, statuses, raw = {}, {}, {}
    # token_db() usa Flask g e deve ser acessado somente na thread da requisição.
    headers = _variable_brapi_headers()
    def fetch(item):
        key, (path, extra) = item
        params = {'symbols': symbol, **extra}
        payload, stale, error = _variable_market_response(
            'brapi', _variable_brapi_url('v2/' + path), params=params,
            headers=headers, timeout=16,
            cache_ttl=12 * 3600, stale_ttl=30 * 86400)
        return key, payload, stale, error
    for item in specifications.items():
        key = item[0]
        try:
            _key, payload, stale, error = fetch(item)
        except Exception as exc:
            payload, stale, error = {}, False, safe_error_text(exc, 140)
        data = _brapi_v2_result_data(payload or {}, symbol)
        raw[key] = payload if isinstance(payload, dict) else {}
        results[key] = data
        statuses[key] = {
            'available': bool(data), 'stale': bool(stale), 'error': error or '', 'source': 'brapi v2'
        }
    profile = results.pop('profile', {})
    statistics = results.pop('statistics', {})
    financial = results.pop('financial', {})
    statements = {key: value for key, value in results.items() if value}
    return profile, statistics, financial, statements, statuses, raw


def _yahoo_quote_summary(symbol):
    """Optional Yahoo quoteSummary enrichment, fetched module-by-module.

    Yahoo quoteSummary is not a documented public API. Splitting module families
    prevents an unsupported fund module from suppressing an otherwise available
    profile/statistics/financial response. Raw responses and per-module errors
    are retained for diagnostics and the detailed-fields view.
    """
    headers = {
        'User-Agent': USER_AGENT,
        'Accept': 'application/json',
        'Accept-Language': 'en-US,en;q=0.9',
    }
    try:
        bootstrap = _provider_get(
            'yahoo', 'https://fc.yahoo.com', headers=headers,
            timeout=8, cache_ttl=0, stale_ttl=0, budgeted=True)
        cookies = bootstrap.cookies.get_dict() if hasattr(bootstrap, 'cookies') else {}
        if not cookies:
            set_cookie = getattr(bootstrap, 'headers', {}).get('Set-Cookie', '')
            matches = re.findall(r'([A-Za-z0-9_]+=[^;,]+)', set_cookie)
            if matches:
                cookie_header = '; '.join(matches)
            else:
                return {}, False, 'Yahoo Finance não forneceu cookie de sessão.'
        else:
            cookie_header = '; '.join(f'{key}={value}' for key, value in cookies.items())
        session_headers = {**headers, 'Cookie': cookie_header}
        crumb_response = _provider_get(
            'yahoo', 'https://query1.finance.yahoo.com/v1/test/getcrumb',
            headers=session_headers, timeout=8, cache_ttl=0, stale_ttl=0, budgeted=True)
        crumb_status = int(getattr(crumb_response, 'status_code', 0) or 0)
        if crumb_status >= 400:
            return {}, False, f'Yahoo Finance não liberou o token de sessão (HTTP {crumb_status}).'
        crumb = str(crumb_response.text or '').strip()
        if not crumb or len(crumb) > 200:
            return {}, False, 'Yahoo Finance retornou um token de sessão inválido.'

        endpoint = f'https://query1.finance.yahoo.com/v10/finance/quoteSummary/{requests.utils.quote(symbol, safe="")}'
        specifications = {
            'profile': 'assetProfile,summaryProfile',
            'statistics': 'defaultKeyStatistics,summaryDetail',
            'financial': 'financialData',
            'statements': 'incomeStatementHistory,balanceSheetHistory,cashflowStatementHistory',
            'fund_profile': 'fundProfile',
            'fund_performance': 'fundPerformance',
            'fund_holdings': 'topHoldings',
            'price': 'price',
        }

        def request_group(item):
            key, modules = item
            payload, stale, error = _variable_market_response(
                'yahoo', endpoint,
                params={'modules': modules, 'crumb': crumb},
                headers=session_headers, timeout=13,
                cache_ttl=6 * 3600, stale_ttl=3 * 86400)
            root = payload.get('quoteSummary') if isinstance(payload.get('quoteSummary'), dict) else {}
            rows = root.get('result') if isinstance(root.get('result'), list) else []
            result = rows[0] if rows and isinstance(rows[0], dict) else {}
            return key, result, payload, stale, error

        responses, raw, status = {}, {}, {}
        stale_any = False
        for item in specifications.items():
            key = item[0]
            try:
                _key, result, payload, is_stale, error = request_group(item)
            except Exception as exc:
                result, payload, is_stale, error = {}, {}, False, safe_error_text(exc, 140)
            responses[key] = result if isinstance(result, dict) else {}
            raw[key] = payload if isinstance(payload, dict) else {}
            status[key] = {
                'available': bool(result), 'stale': bool(is_stale),
                'error': error or '', 'source': 'Yahoo Finance · quoteSummary',
                'modules': specifications[key],
            }
            stale_any = stale_any or bool(is_stale)

        profile = _merge_missing_market_fields(
            responses.get('profile', {}).get('assetProfile') or {},
            responses.get('profile', {}).get('summaryProfile') or {})
        profile = _merge_missing_market_fields(profile, responses.get('fund_profile', {}).get('fundProfile') or {})
        statistics = _merge_missing_market_fields(
            responses.get('statistics', {}).get('defaultKeyStatistics') or {},
            responses.get('statistics', {}).get('summaryDetail') or {})
        statistics = _merge_missing_market_fields(statistics, responses.get('fund_performance', {}).get('fundPerformance') or {})
        financial = responses.get('financial', {}).get('financialData') or {}
        price = responses.get('price', {}).get('price') or {}
        statement_result = responses.get('statements', {})
        statements = {
            'incomeStatementHistory': statement_result.get('incomeStatementHistory'),
            'balanceSheetHistory': statement_result.get('balanceSheetHistory'),
            'cashflowHistory': statement_result.get('cashflowStatementHistory'),
        }
        statements = {key: value for key, value in statements.items() if value not in (None, '', [], {})}
        fund_holdings = responses.get('fund_holdings', {}).get('topHoldings') or {}
        normalized = {
            'profile': profile if isinstance(profile, dict) else {},
            'statistics': statistics if isinstance(statistics, dict) else {},
            'financial': financial if isinstance(financial, dict) else {},
            'quote': price if isinstance(price, dict) else {},
            'statements': statements,
            'fund_holdings': fund_holdings,
            'raw': raw,
            'module_status': status,
        }
        normalized['available'] = bool(
            normalized['profile'] or normalized['statistics'] or normalized['financial']
            or normalized['quote'] or statements or fund_holdings)
        errors = [f'{key}: {value["error"]}' for key, value in status.items() if value.get('error')]
        return normalized, stale_any, '; '.join(errors[:4])
    except (requests.RequestException, ValueError, TypeError, AttributeError) as exc:
        return {}, False, safe_error_text(exc, 160)


def _stock_market_detail(tipo, symbol, period):
    """Consulta ativos listados, isolando falhas de perfil, estatísticas e finanças.

    A cotação/histórico é carregada sem módulos opcionais. Cada módulo brapi é
    consultado separadamente; Yahoo quoteSummary pode complementar campos ausentes.
    """
    headers = _variable_brapi_headers()
    endpoint = _variable_brapi_url(f'quote/{symbol}')
    cache_ttl = _brapi_market_cache_ttl()
    today = datetime.now(TZ).date()
    params = {'range': '5y', 'interval': '1d', 'dividends': 'true', 'sortOrder': 'asc'}
    if tipo == 'acao':
        params.pop('range', None)
        params['startDate'] = date(today.year - 5, 1, 1).isoformat()
        params['endDate'] = today.isoformat()

    payload, stale, error = _variable_market_response(
        'brapi', endpoint, params=params, headers=headers,
        timeout=20, cache_ttl=cache_ttl, stale_ttl=30 * 86400)
    normalized = normalize_stock_payload(payload or {})
    quote = normalized.get('quote') or {}
    profile = normalized.get('profile') or {}
    statistics = normalized.get('statistics') or {}
    financial = normalized.get('financial') or {}
    history = normalized.get('history') or []
    dividends = normalized.get('dividends') or []
    statements = normalized.get('statements') or {}
    module_status = {}
    module_raw = {}

    # B3: módulos opcionais independentes. Um 403 de financialData, por exemplo,
    # não remove summaryProfile ou defaultKeyStatistics que tenham sido liberados.
    v1_specs = [
        ('profile', 'summaryProfile'),
        ('statistics', 'defaultKeyStatistics'),
        ('financial', 'financialData'),
    ]
    if tipo != 'acao':
        for key, module_name in v1_specs:
            try:
                module_payload, module_stale, module_error = _variable_market_response(
                    'brapi', endpoint, {'modules': module_name}, headers, 14, 12 * 3600, 30 * 86400
                )
            except Exception as exc:
                module_payload, module_stale, module_error = {}, False, safe_error_text(exc, 140)
            module_data = normalize_stock_payload(module_payload or {})
            target = {'profile': module_data.get('profile'), 'statistics': module_data.get('statistics'),
                      'financial': module_data.get('financial')}[key]
            if key == 'profile':
                profile = _merge_missing_market_fields(profile, target or {})
            elif key == 'statistics':
                statistics = _merge_missing_market_fields(statistics, target or {})
            else:
                financial = _merge_missing_market_fields(financial, target or {})
            module_raw[key] = module_payload if isinstance(module_payload, dict) else {}
            module_status[key] = {'available': bool(target), 'stale': bool(module_stale),
                                  'error': module_error or '', 'source': 'brapi v1'}
    else:
        # Ações: os endpoints v2 retornam cada família de dados isoladamente.
        v2_profile, v2_statistics, v2_financial, v2_statements, v2_status, v2_raw = _brapi_v2_stock_modules(symbol, True)
        profile = _merge_missing_market_fields(profile, v2_profile)
        statistics = _merge_missing_market_fields(statistics, v2_statistics)
        financial = _merge_missing_market_fields(financial, v2_financial)
        for key, value in v2_statements.items():
            statements.setdefault(key, value)
        module_status.update(v2_status)
        module_raw['brapi_v2'] = v2_raw
        # Compatibilidade/fallback v1 para módulos v2 que não vieram no plano ou ticker.
        fallback_specs = [('profile', 'summaryProfile'), ('statistics', 'defaultKeyStatistics'), ('financial', 'financialData')]
        missing = [item for item in fallback_specs if not {'profile': profile, 'statistics': statistics, 'financial': financial}[item[0]]]
        if missing:
            for key, module_name in missing:
                try:
                    module_payload, module_stale, module_error = _variable_market_response(
                        'brapi', endpoint, {'modules': module_name}, headers, 14, 12 * 3600, 30 * 86400
                    )
                except Exception as exc:
                    module_payload, module_stale, module_error = {}, False, safe_error_text(exc, 140)
                module_data = normalize_stock_payload(module_payload or {})
                target = {'profile': module_data.get('profile'), 'statistics': module_data.get('statistics'),
                          'financial': module_data.get('financial')}[key]
                if key == 'profile':
                    profile = _merge_missing_market_fields(profile, target or {})
                elif key == 'statistics':
                    statistics = _merge_missing_market_fields(statistics, target or {})
                else:
                    financial = _merge_missing_market_fields(financial, target or {})
                module_raw[key + '_v1_fallback'] = module_payload if isinstance(module_payload, dict) else {}
                module_status[key + '_v1_fallback'] = {'available': bool(target), 'stale': bool(module_stale),
                                                       'error': module_error or '', 'source': 'brapi v1'}
                stale = stale or module_stale

    # Para ações, tenta também a API v1 de demonstrativos de forma independente
    # por família. Não permite que um demonstrativo bloqueado apague os outros.
    if tipo == 'acao' and not statements:
        statement_modules = {
            'balanceSheetHistory': 'balanceSheetHistory',
            'incomeStatementHistory': 'incomeStatementHistory',
            'cashflowHistory': 'cashflowHistory',
            'valueAddedHistory': 'valueAddedHistory',
        }
        for key, module_name in statement_modules.items():
            try:
                statement_payload, statement_stale, statement_error = _variable_market_response(
                    'brapi', endpoint, {'modules': module_name}, headers, 16, 12 * 3600, 30 * 86400
                )
            except Exception as exc:
                statement_payload, statement_stale, statement_error = {}, False, safe_error_text(exc, 140)
            statement_data = normalize_stock_payload(statement_payload or {}).get('statements') or {}
            if statement_data:
                statements = _merge_missing_market_fields(statements, statement_data)
            module_raw['statement_' + key] = statement_payload if isinstance(statement_payload, dict) else {}
            module_status[key] = {'available': bool(statement_data), 'stale': bool(statement_stale),
                                  'error': statement_error or '', 'source': 'brapi v1'}
            stale = stale or statement_stale

    # Complemento Yahoo quoteSummary: acrescenta perfil, indicadores e finanças
    # ausentes para ativos B3 e também para Stocks/REITs, sem substituir a brapi.
    yahoo_symbol = symbol
    if tipo in ('acao', 'fii', 'etf', 'internacional', 'bdr') and not yahoo_symbol.endswith('.SA'):
        yahoo_symbol += '.SA'
    # ETFs precisam dos módulos de fundo; para outras classes o fallback é
    # acionado quando algum dos módulos principais não veio da fonte primária.
    need_yahoo_summary = (
        tipo in ('etf', 'internacional', 'stocks', 'reit')
        or not profile or not statistics or not financial
    )
    if need_yahoo_summary:
        yahoo_summary, yahoo_summary_stale, yahoo_summary_error = _yahoo_quote_summary(yahoo_symbol)
    else:
        yahoo_summary, yahoo_summary_stale, yahoo_summary_error = {}, False, ''
    if yahoo_summary:
        profile = _merge_missing_market_fields(profile, yahoo_summary.get('profile') or {})
        statistics = _merge_missing_market_fields(statistics, yahoo_summary.get('statistics') or {})
        financial = _merge_missing_market_fields(financial, yahoo_summary.get('financial') or {})
        statements = _merge_missing_market_fields(statements, yahoo_summary.get('statements') or {})
        if yahoo_summary.get('fund_holdings'):
            financial = _merge_missing_market_fields(financial, {'fundHoldings': yahoo_summary.get('fund_holdings')})
        for key, value in (yahoo_summary.get('module_status') or {}).items():
            module_status['yahoo_' + key] = value
        summary_quote = yahoo_summary.get('quote') or {}
        quote = _merge_missing_market_fields(quote, summary_quote)
        module_status['yahoo_quote_summary'] = {'available': bool(yahoo_summary.get('available')), 'stale': bool(yahoo_summary_stale),
                                                'error': yahoo_summary_error or '', 'source': 'Yahoo Finance · complementar'}
        stale = stale or yahoo_summary_stale

    catalog_raw = {}
    catalog_stale = False
    catalog_error = ''
    if tipo in ('acao', 'fii', 'etf', 'internacional', 'bdr'):
        catalog_items, catalog_stale, catalog_error = _variable_quote_list(tipo, symbol, 1)
        catalog = next((item for item in catalog_items if str(item.get('ticker') or '').upper() == symbol), {})
        if catalog:
            catalog_raw = dict(catalog)
            quote = _merge_missing_market_fields(quote, {
                'longName': catalog.get('nome'), 'logourl': catalog.get('logo'),
                'currency': catalog.get('moeda'), 'volume': catalog.get('volume'),
                'marketCap': catalog.get('valor_mercado'), 'exchange': catalog.get('exchange'),
            })
            profile = _merge_missing_market_fields(profile, {
                'longName': catalog.get('nome'), 'name': catalog.get('nome'),
                'sector': catalog.get('setor'), 'industry': catalog.get('subsetor'),
                'exchange': catalog.get('exchange'),
            })
        stale = stale or catalog_stale

    yahoo_raw = {}
    yahoo_stale = False
    yahoo_error = ''
    # Yahoo Chart complementa preço, histórico e eventos quando a brapi não entrega.
    if tipo in ('acao', 'etf', 'internacional', 'bdr') and (
        not _first_positive_price(quote.get('regularMarketPrice'), quote.get('close'), quote.get('price'))
        or not history or not dividends
    ):
        yahoo_payload, yahoo_stale, yahoo_error = _variable_market_response(
            'yahoo', f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(yahoo_symbol, safe="")}',
            params={'range': period, 'interval': '1d', 'events': 'div,splits'},
            headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
            timeout=16, cache_ttl=30 * 60, stale_ttl=3 * 86400)
        yahoo_raw = normalize_yahoo_chart(yahoo_payload or {}, yahoo_symbol)
        if not _first_positive_price(quote.get('regularMarketPrice'), quote.get('close'), quote.get('price')) and yahoo_raw.get('quote'):
            quote = _merge_missing_market_fields(quote, yahoo_raw['quote'])
        if not history and yahoo_raw.get('history'):
            history = yahoo_raw['history']
        if not dividends and yahoo_raw.get('dividends'):
            dividends = yahoo_raw['dividends']

    if not _first_positive_price(quote.get('regularMarketPrice'), quote.get('close'), quote.get('price')):
        fallback_quote = cotacao_cacheada(symbol) or cotacao(symbol) or {}
        quote = _merge_missing_market_fields(quote, fallback_quote)
    price = _first_positive_price(quote.get('regularMarketPrice'), quote.get('close'), quote.get('price'))
    if price > 0:
        quote['regularMarketPrice'] = price

    logo = (quote.get('logourl') or quote.get('logoUrl') or quote.get('logo') or
            profile.get('companyLogoUrl') or profile.get('logoUrl') or '')
    if not logo:
        logo = f'https://icons.brapi.dev/icons/{requests.utils.quote(symbol, safe="")}.svg'
    quote['logo'] = logo

    warnings = []
    if not payload:
        warnings.append(f'A brapi não retornou a cotação principal deste ativo{": " + error if error else "."}')
    for key, label in (('profile', 'perfil cadastral'), ('statistics', 'indicadores fundamentalistas'), ('financial', 'dados financeiros')):
        if not {'profile': profile, 'statistics': statistics, 'financial': financial}[key]:
            warnings.append(f'Nenhum provedor retornou {label} para este ativo; confira a cobertura do ticker e dos planos configurados.')
    if tipo == 'acao' and not statements:
        warnings.append('Balanço, DRE, fluxo de caixa e DVA não foram retornados pelos módulos disponíveis.')
    if not history:
        warnings.append('Histórico de preços não retornado pela fonte para o período selecionado.')
    if not dividends:
        warnings.append('Histórico de dividendos/JCP não retornado pela fonte para este ativo ou período.')
    errors = [f'{key}: {item["error"]}' for key, item in module_status.items() if item.get('error')]
    if errors:
        warnings.append('Alguns módulos foram bloqueados ou ficaram indisponíveis: ' + '; '.join(errors[:8]) + '.')
    if stale or yahoo_stale or yahoo_summary_stale:
        warnings.append('Uma ou mais fontes retornaram dados em cache de contingência; confira as datas de referência.')
    if yahoo_error:
        warnings.append('Yahoo Finance · histórico: ' + str(yahoo_error))
    if yahoo_summary_error:
        warnings.append('Yahoo Finance · módulos complementares: ' + str(yahoo_summary_error))
    if catalog_error and not catalog_raw:
        warnings.append('Catálogo público da B3 indisponível: ' + str(catalog_error))

    bazin = calculate_bazin(dividends or [], 6.0, datetime.now(TZ).date()) if tipo == 'acao' else {
        'available': False, 'reason': 'O método Bazin é apresentado apenas para ações.'}
    raw = dict(normalized.get('raw') or {})
    raw['provider_payload'] = dict(payload or {})
    raw['module_status'] = module_status
    raw['module_payloads'] = module_raw
    raw['catalog_quote_list'] = catalog_raw
    raw['module_status'] = module_status
    if yahoo_summary:
        raw['yahoo_quote_summary'] = yahoo_summary.get('raw') or {}
        raw['yahoo_module_status'] = yahoo_summary.get('module_status') or {}
        if yahoo_summary.get('fund_holdings'):
            raw['yahoo_fund_holdings'] = yahoo_summary.get('fund_holdings')
    if yahoo_raw:
        raw['yahoo_fallback'] = yahoo_raw.get('raw') or yahoo_raw
    return {
        'ok': bool(price > 0 or history or dividends or profile or statistics or financial or statements),
        'tipo': tipo, 'ticker': symbol, 'quote': quote,
        'profile': profile, 'statistics': statistics, 'financial': financial,
        'statements': statements, 'history': history, 'dividends': dividends,
        'bazin': bazin, 'raw': raw,
        'updated_at': _quote_updated_at(quote), 'requested_at': datetime.now(TZ).isoformat(timespec='seconds'),
        'provider': 'brapi + Yahoo Finance' if yahoo_summary or yahoo_raw else 'brapi',
        'stale': bool(stale or yahoo_stale or yahoo_summary_stale), 'warnings': list(dict.fromkeys(warnings)),
        'source_status': {
            'brapi': {'available': bool(payload), 'stale': bool(stale), 'error': error or ''},
            'brapi_modules': module_status,
            'catalog': {'available': bool(catalog_raw), 'stale': bool(catalog_stale), 'error': catalog_error or ''},
            'yahoo': {'available': bool(yahoo_summary or yahoo_raw), 'stale': bool(yahoo_stale or yahoo_summary_stale),
                      'error': yahoo_error or yahoo_summary_error or ''},
        },
    }


def _yahoo_market_detail(tipo, symbol, period):
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(symbol, safe="")}'
    payload, stale, error = _variable_market_response(
        'yahoo', url, params={'range': '5y', 'interval': '1d', 'events': 'div,splits'},
        headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'}, timeout=15,
        cache_ttl=30 * 60, stale_ttl=3 * 86400)
    normalized = normalize_yahoo_chart(payload or {}, symbol)
    summary, summary_stale, summary_error = _yahoo_quote_summary(symbol)
    summary = summary or {}
    quote = _merge_missing_market_fields(normalized.get('quote') or {}, summary.get('quote') or {})
    profile = summary.get('profile') or {}
    statistics = summary.get('statistics') or {}
    financial = summary.get('financial') or {}
    if summary.get('fund_holdings'):
        financial = _merge_missing_market_fields(financial, {'fundHoldings': summary.get('fund_holdings')})
    statements = summary.get('statements') or {}
    history = normalized.get('history') or []
    dividends = normalized.get('dividends') or []
    warnings = ['Fonte complementar: Yahoo Finance. Os endpoints de fundamentos não são uma API pública oficial e podem sofrer alterações ou limitações.']
    if not history:
        warnings.append('A fonte não retornou série histórica para este símbolo.')
    if not profile:
        warnings.append('Perfil cadastral não retornado pelo Yahoo Finance para este ativo.')
    if not statistics:
        warnings.append('Indicadores fundamentalistas não retornados pelo Yahoo Finance para este ativo.')
    if not financial:
        warnings.append('Dados financeiros não retornados pelo Yahoo Finance para este ativo.')
    if summary_error:
        warnings.append(f'Consulta de fundamentos do Yahoo Finance indisponível: {summary_error}.')
    if error:
        warnings.append(f'Consulta de histórico ao Yahoo Finance indisponível: {error}.')
    if not dividends:
        warnings.append('Eventos de dividendos não retornados pelo Yahoo Finance para este símbolo/período.')
    if stale or summary_stale:
        warnings.append('A fonte retornou dados em cache de contingência.')
    logo = quote.get('logo') or profile.get('companyLogoUrl') or profile.get('logoUrl')
    if logo:
        quote['logo'] = logo
    return {
        'ok': bool(quote.get('regularMarketPrice') or history or profile or statistics or financial),
        'tipo': tipo, 'ticker': symbol, 'quote': quote, 'profile': profile, 'statistics': statistics,
        'financial': financial, 'statements': statements, 'history': history, 'dividends': dividends,
        'raw': {'chart': normalized.get('raw') or {}, 'quote_summary': summary.get('raw') or {},
                'module_status': summary.get('module_status') or {}, 'fund_holdings': summary.get('fund_holdings') or {}},
        'source_status': {'yahoo_modules': summary.get('module_status') or {},
                          'yahoo': {'available': bool(summary.get('available')), 'stale': bool(summary_stale), 'error': summary_error or ''}},
        'updated_at': quote.get('quoteLastUpdated') or quote.get('regularMarketTime'),
        'requested_at': datetime.now(TZ).isoformat(timespec='seconds'),
        'provider': 'Yahoo Finance', 'stale': bool(stale or summary_stale), 'warnings': warnings,
    }

CRYPTO_COINGECKO_IDS = {
    'BTC': 'bitcoin', 'ETH': 'ethereum', 'USDT': 'tether', 'BNB': 'binancecoin',
    'XRP': 'ripple', 'SOL': 'solana', 'USDC': 'usd-coin', 'ADA': 'cardano',
    'DOGE': 'dogecoin', 'TRX': 'tron', 'AVAX': 'avalanche-2', 'LINK': 'chainlink',
    'DOT': 'polkadot', 'LTC': 'litecoin', 'BCH': 'bitcoin-cash', 'TON': 'the-open-network',
    'SHIB': 'shiba-inu', 'SUI': 'sui', 'XLM': 'stellar', 'ETC': 'ethereum-classic',
}


def _coingecko_crypto_detail(symbol, period):
    """Optional CoinGecko Demo enrichment: price, market cap, supply and history."""
    token = _get_api_token('coingecko')
    if not token:
        return {}, [], False, 'Chave CoinGecko não configurada.'
    headers = {'x-cg-demo-api-key': token, 'Accept': 'application/json', 'User-Agent': USER_AGENT}
    coin_id = CRYPTO_COINGECKO_IDS.get(str(symbol or '').upper())
    stale_any = False
    errors = []
    if not coin_id:
        listing, listing_stale, listing_error = _variable_market_response(
            'coingecko', 'https://api.coingecko.com/api/v3/coins/list',
            params={'include_platform': 'false'}, headers=headers, timeout=15,
            cache_ttl=24 * 3600, stale_ttl=7 * 86400)
        stale_any = stale_any or listing_stale
        if listing_error:
            errors.append('catálogo: ' + listing_error)
        candidates = [row for row in (listing.get('results') or []) if isinstance(row, dict)
                      and str(row.get('symbol') or '').upper() == str(symbol or '').upper()]
        # Resolve only an unambiguous symbol. Never silently choose among duplicates.
        if len(candidates) == 1:
            coin_id = candidates[0].get('id')
        elif len(candidates) > 1:
            return {}, [], stale_any, 'A sigla possui mais de um ativo no CoinGecko; use uma sigla/ticker inequívoco.'
    if not coin_id:
        return {}, [], stale_any, '; '.join(errors) or 'Ativo não localizado no catálogo CoinGecko.'

    markets, market_stale, market_error = _variable_market_response(
        'coingecko', 'https://api.coingecko.com/api/v3/coins/markets',
        params={'vs_currency': 'brl', 'ids': coin_id,
                'price_change_percentage': '1h,24h,7d,30d,1y', 'sparkline': 'false'},
        headers=headers, timeout=15, cache_ttl=5 * 60, stale_ttl=6 * 3600)
    stale_any = stale_any or market_stale
    if market_error:
        errors.append('mercado: ' + market_error)
    market_rows = markets.get('results') if isinstance(markets, dict) else []
    market = market_rows[0] if isinstance(market_rows, list) and market_rows and isinstance(market_rows[0], dict) else {}
    quote = {}
    if market:
        quote = {
            'coin': str(symbol).upper(), 'coinName': market.get('name'),
            'currency': 'BRL', 'regularMarketPrice': finite_number(market.get('current_price')),
            'regularMarketChangePercent': finite_number(market.get('price_change_percentage_24h')),
            'regularMarketDayHigh': finite_number(market.get('high_24h')),
            'regularMarketDayLow': finite_number(market.get('low_24h')),
            'regularMarketVolume': finite_number(market.get('total_volume')),
            'marketCap': finite_number(market.get('market_cap')),
            'circulatingSupply': finite_number(market.get('circulating_supply')),
            'totalSupply': finite_number(market.get('total_supply')),
            'maxSupply': finite_number(market.get('max_supply')),
            'marketCapRank': finite_number(market.get('market_cap_rank')),
            'coinImageUrl': market.get('image'), 'regularMarketTime': market.get('last_updated'),
            'priceChangePercentage1h': finite_number(market.get('price_change_percentage_1h_in_currency')),
            'priceChangePercentage7d': finite_number(market.get('price_change_percentage_7d_in_currency')),
            'priceChangePercentage30d': finite_number(market.get('price_change_percentage_30d_in_currency')),
            'priceChangePercentage1y': finite_number(market.get('price_change_percentage_1y_in_currency')),
            'fullyDilutedValuation': finite_number(market.get('fully_diluted_valuation')),
            'source': 'CoinGecko',
        }

    day_map = {'1mo': '30', '3mo': '90', '6mo': '180', '1y': '365',
               '2y': '365', '5y': '365', '10y': '365', 'max': '365', 'ytd': '365'}
    days = day_map.get(period, '365')
    history_range_limited = period in ('2y', '5y', '10y', 'max')
    chart, chart_stale, chart_error = _variable_market_response(
        'coingecko', f'https://api.coingecko.com/api/v3/coins/{requests.utils.quote(str(coin_id), safe="")}/market_chart',
        params={'vs_currency': 'brl', 'days': days}, headers=headers, timeout=18,
        cache_ttl=30 * 60, stale_ttl=3 * 86400)
    stale_any = stale_any or chart_stale
    if chart_error:
        errors.append('histórico: ' + chart_error)
    prices = chart.get('prices') if isinstance(chart, dict) else []
    volumes = chart.get('total_volumes') if isinstance(chart, dict) else []
    volume_by_date = {}
    for item in volumes if isinstance(volumes, list) else []:
        if isinstance(item, list) and len(item) >= 2:
            day = normalize_stock_date(item[0])
            if day:
                volume_by_date[day] = finite_number(item[1])
    by_date = {}
    for item in prices if isinstance(prices, list) else []:
        if not isinstance(item, list) or len(item) < 2:
            continue
        day = normalize_stock_date(item[0])
        close = finite_number(item[1])
        if day and close is not None and close > 0:
            by_date[day] = {'date': day, 'close': close, 'volume': volume_by_date.get(day)}
    history = [by_date[key] for key in sorted(by_date)]
    if history_range_limited and history:
        errors.append('CoinGecko Demo disponibiliza até 1 ano neste endpoint; o histórico complementar foi limitado a 365 dias. A brapi ou outro plano pode oferecer uma janela diferente.')
    return quote, history, stale_any, '; '.join(errors)


def _crypto_market_detail(symbol, period):
    headers = _variable_brapi_headers()
    payload, stale, brapi_error = _variable_market_response(
        'brapi', _variable_brapi_url('v2/crypto'),
        params={'coin': symbol, 'currency': 'BRL', 'range': period, 'interval': '1d'},
        headers=headers, timeout=15, cache_ttl=20 * 60, stale_ttl=3 * 86400)
    normalized = normalize_crypto_payload(payload or {}, symbol)
    quote = normalized.get('quote') or {}
    history = normalized.get('history') or []
    warnings = []
    source_status = {'brapi': {'available': bool(quote or history), 'stale': bool(stale),
                               'error': brapi_error or '', 'source': 'brapi v2 crypto'}}
    provider_names = ['brapi'] if quote or history else []

    # CoinGecko is optional but supplies market cap, supply, rank, image and
    # wider metadata not returned by brapi's crypto endpoint (marketCap=0).
    cg_quote, cg_history, cg_stale, cg_error = _coingecko_crypto_detail(symbol, period)
    source_status['coingecko'] = {
        'available': bool(cg_quote or cg_history), 'stale': bool(cg_stale),
        'error': cg_error or '', 'source': 'CoinGecko Demo',
        'configured': bool(_get_api_token('coingecko')),
    }
    if cg_quote:
        quote = _merge_missing_market_fields(quote, cg_quote)
        # A brapi marketCap of zero is a documented placeholder, not real data.
        if finite_number(quote.get('marketCap')) in (None, 0) and finite_number(cg_quote.get('marketCap')) not in (None, 0):
            quote['marketCap'] = cg_quote.get('marketCap')
        for field in ('coinImageUrl', 'circulatingSupply', 'totalSupply', 'maxSupply', 'marketCapRank',
                      'fullyDilutedValuation', 'priceChangePercentage1h', 'priceChangePercentage7d',
                      'priceChangePercentage30d', 'priceChangePercentage1y'):
            if cg_quote.get(field) not in (None, ''):
                quote[field] = cg_quote[field]
        provider_names.append('CoinGecko')
    if not history and cg_history:
        history = cg_history
    stale = stale or cg_stale

    # No-key fallback for price and historical candles when the brapi crypto
    # module is outside the configured plan. Yahoo symbols are tried in BRL
    # first and USD second; currency is carried through to the page.
    yahoo_status = {'available': False, 'stale': False, 'error': '', 'source': 'Yahoo Finance · complementar'}
    if not quote.get('regularMarketPrice') or not history:
        for suffix in ('BRL', 'USD'):
            yahoo_symbol = f'{symbol}-{suffix}'
            yahoo_payload, yahoo_stale, yahoo_error = _variable_market_response(
                'yahoo', f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(yahoo_symbol, safe="")}',
                params={'range': period, 'interval': '1d', 'events': 'div,splits'},
                headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
                timeout=15, cache_ttl=20 * 60, stale_ttl=3 * 86400)
            yahoo_data = normalize_yahoo_chart(yahoo_payload or {}, yahoo_symbol)
            yahoo_quote = yahoo_data.get('quote') or {}
            yahoo_history = yahoo_data.get('history') or []
            if yahoo_quote.get('regularMarketPrice') or yahoo_history:
                quote = _merge_missing_market_fields(quote, yahoo_quote)
                history = history or yahoo_history
                yahoo_status = {'available': True, 'stale': bool(yahoo_stale), 'error': '',
                                'source': 'Yahoo Finance · complementar', 'symbol': yahoo_symbol}
                stale = stale or yahoo_stale
                provider_names.append('Yahoo Finance')
                break
            if yahoo_error:
                yahoo_status['error'] = yahoo_error
        if not yahoo_status['available'] and yahoo_status['error']:
            warnings.append('Yahoo Finance não conseguiu complementar cotação/histórico: ' + yahoo_status['error'] + '.')
    source_status['yahoo'] = yahoo_status

    if not quote.get('regularMarketPrice'):
        warnings.append('Nenhuma fonte retornou cotação atual para esta criptomoeda.')
    if not history:
        warnings.append('Histórico de preços não disponível para este período nas fontes consultadas.')
    if brapi_error:
        warnings.append(f'Consulta brapi indisponível: {brapi_error}.')
    if not _get_api_token('coingecko'):
        warnings.append('Para capitalização de mercado, oferta circulante, ranking e cobertura ampliada de criptomoedas, configure uma chave gratuita CoinGecko Demo na página APIs.')
    if stale:
        warnings.append('Uma ou mais fontes retornaram dados em cache de contingência.')
    return {
        'ok': bool(quote.get('regularMarketPrice') or history), 'tipo': 'cripto', 'ticker': symbol,
        'quote': quote, 'profile': {'longName': quote.get('coinName') or symbol,
                                     'logoUrl': quote.get('coinImageUrl') or ''},
        'statistics': {key: quote.get(key) for key in ('marketCap', 'circulatingSupply', 'totalSupply',
                                                       'maxSupply', 'marketCapRank', 'fullyDilutedValuation')
                       if quote.get(key) is not None},
        'financial': {}, 'history': history, 'dividends': [],
        'raw': {'brapi': normalized.get('raw') or {}, 'coingecko': {'quote': cg_quote, 'history_points': len(cg_history)},
                'source_status': source_status},
        'source_status': source_status,
        'updated_at': quote.get('regularMarketTime'), 'requested_at': datetime.now(TZ).isoformat(timespec='seconds'),
        'provider': ' + '.join(dict.fromkeys(provider_names)) if provider_names else 'Fontes não disponíveis',
        'stale': stale, 'warnings': warnings,
    }


def _variable_history_span_days(history):
    dates = []
    for row in history if isinstance(history, list) else []:
        if not isinstance(row, dict):
            continue
        value = row.get('date') or row.get('datetime') or row.get('timestamp')
        normalized = normalize_stock_date(value)
        if normalized:
            try:
                dates.append(date.fromisoformat(normalized))
            except ValueError:
                pass
    return (max(dates) - min(dates)).days if len(dates) >= 2 else 0


def _variable_history_needs_long_fallback(history, period):
    if not history:
        return True
    span = _variable_history_span_days(history)
    expected = {'1mo': 31, '3mo': 93, '6mo': 186, '1y': 366, '2y': 731, '5y': 1827, '10y': 3653}
    if period == 'max':
        # If the provider's "max" only returned a recent slice, try Yahoo's wider chart history.
        return span < 1827
    return period in expected and span < expected[period] * 0.65


@app.route('/api/consulta-ativos/<tipo>/<ticker>/historico')
def consulta_ativo_historico(tipo, ticker):
    tipo = str(tipo or '').strip().lower()
    symbol, error = _variable_asset_symbol(tipo, ticker)
    if error:
        return jsonify(ok=False, error=error), 400
    period = str(request.args.get('range') or '1y').strip().lower()
    if period not in VARIABLE_ASSET_RANGES:
        return jsonify(ok=False, error='Período histórico inválido.'), 400
    if tipo == 'fii':
        history, stale, provider_error = _fii_period_history(symbol, period, _variable_brapi_headers())
        provider = 'brapi'
        if _variable_history_needs_long_fallback(history, period):
            yahoo_symbol = symbol if symbol.endswith('.SA') else symbol + '.SA'
            yahoo_payload, yahoo_stale, yahoo_error = _variable_market_response(
                'yahoo', f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(yahoo_symbol, safe="")}',
                params={'range': period, 'interval': '1d', 'events': 'div,splits'},
                headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
                timeout=18, cache_ttl=30 * 60, stale_ttl=3 * 86400)
            yahoo_history = normalize_yahoo_chart(yahoo_payload or {}, yahoo_symbol).get('history') or []
            if yahoo_history and (not history or _variable_history_span_days(yahoo_history) > _variable_history_span_days(history)):
                history = yahoo_history
                provider = 'Yahoo Finance (complementar)'
            stale = stale or yahoo_stale
            provider_error = yahoo_error or provider_error
    elif tipo in ('stocks', 'reit'):
        payload, stale, provider_error = _variable_market_response(
            'yahoo', f'https://query1.finance.yahoo.com/v8/finance/chart/{symbol}',
            params={'range': period, 'interval': '1d'},
            headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
            timeout=15, cache_ttl=30 * 60, stale_ttl=3 * 86400)
        history = normalize_yahoo_chart(payload or {}, symbol).get('history') or []
        provider = 'Yahoo Finance'
    elif tipo == 'cripto':
        crypto_data = _crypto_market_detail(symbol, period)
        history = crypto_data.get('history') or []
        stale = bool(crypto_data.get('stale'))
        provider_error = '; '.join(crypto_data.get('warnings') or [])
        provider = crypto_data.get('provider') or 'Fontes de criptomoedas'
        if _variable_history_needs_long_fallback(history, period):
            yahoo_symbol = symbol if symbol.endswith('-USD') else symbol + '-USD'
            yahoo_payload, yahoo_stale, yahoo_error = _variable_market_response(
                'yahoo', f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(yahoo_symbol, safe="")}',
                params={'range': period, 'interval': '1d'},
                headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
                timeout=18, cache_ttl=30 * 60, stale_ttl=3 * 86400)
            yahoo_history = normalize_yahoo_chart(yahoo_payload or {}, yahoo_symbol).get('history') or []
            if yahoo_history and (not history or _variable_history_span_days(yahoo_history) > _variable_history_span_days(history)):
                history = yahoo_history
                provider = 'Yahoo Finance (complementar)'
            stale = stale or yahoo_stale
            provider_error = yahoo_error or provider_error
    else:
        payload, stale, provider_error = _variable_market_response(
            'brapi', _variable_brapi_url(f'quote/{symbol}'),
            params={'range': period, 'interval': '1d', 'sortOrder': 'asc'}, headers=_variable_brapi_headers(),
            timeout=18, cache_ttl=_brapi_market_cache_ttl(), stale_ttl=30 * 86400)
        history = normalize_stock_payload(payload or {}).get('history') or []
        provider = 'brapi'
        if _variable_history_needs_long_fallback(history, period):
            yahoo_symbol = symbol if symbol.endswith('.SA') else symbol + '.SA'
            yahoo_payload, yahoo_stale, yahoo_error = _variable_market_response(
                'yahoo', f'https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(yahoo_symbol, safe="")}',
                params={'range': period, 'interval': '1d', 'events': 'div,splits'},
                headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'},
                timeout=18, cache_ttl=30 * 60, stale_ttl=3 * 86400)
            yahoo_history = normalize_yahoo_chart(yahoo_payload or {}, yahoo_symbol).get('history') or []
            if yahoo_history and (not history or _variable_history_span_days(yahoo_history) > _variable_history_span_days(history)):
                history = yahoo_history
                provider = 'Yahoo Finance (complementar)'
            stale = stale or yahoo_stale
            provider_error = yahoo_error or provider_error
    if not history and provider_error:
        return jsonify(ok=False, ticker=symbol, tipo=tipo, error='Não foi possível atualizar o histórico: ' + provider_error), 502
    return jsonify(ok=True, ticker=symbol, tipo=tipo, range=period, history=history,
                   provider=provider, stale=stale, requested_at=datetime.now(TZ).isoformat(timespec='seconds'))


@app.route('/api/consulta-ativos/<tipo>/<ticker>')
def consulta_ativo_variavel(tipo, ticker):
    tipo = str(tipo or '').strip().lower()
    symbol, error = _variable_asset_symbol(tipo, ticker)
    if error:
        return jsonify(ok=False, error=error), 400
    period = str(request.args.get('range') or '1y').strip().lower()
    if period not in VARIABLE_ASSET_RANGES:
        period = '1y'
    try:
        if tipo == 'fii':
            result = _fii_detail(symbol, '5y')
        elif tipo in ('stocks', 'reit'):
            result = _yahoo_market_detail(tipo, symbol, '5y')
        elif tipo == 'cripto':
            result = _crypto_market_detail(symbol, period)
        else:
            result = _stock_market_detail(tipo, symbol, '5y')
    except Exception as exc:
        app.logger.exception('Falha na consulta do ativo %s (%s).', symbol, tipo)
        return jsonify(ok=False, ticker=symbol, tipo=tipo,
                       error='Falha interna ao consultar os módulos deste ativo: ' + safe_error_text(exc, 120),
                       warnings=['A falha foi registrada no log do servidor. Os dados da carteira não foram alterados.']), 500
    if not result.get('ok'):
        warning_list = result.get('warnings') or []
        module_status = (result.get('fii') or {}).get('module_status') or result.get('source_status') or {}
        blocked = [f'{key}: {item.get("error")}' for key, item in module_status.items()
                   if isinstance(item, dict) and item.get('error')]
        message = blocked[0] if blocked else (warning_list[0] if warning_list else
                   'Nenhuma fonte retornou cotação, histórico ou dados cadastrais para este ativo.')
        return jsonify(ok=False, ticker=symbol, tipo=tipo, error=message,
                       warnings=warning_list, source_status=result.get('source_status') or {},
                       module_status=module_status), 502
    return jsonify(result)


@app.route('/api/acoes/<ticker>')
def consulta_dados_acao(ticker):
    """Compatibilidade: endpoint legado redireciona a consulta para a classe Ações."""
    return consulta_ativo_variavel('acao', ticker)

@app.route('/api/distribuicao', methods=['GET', 'PUT'])
def distribuicao():
    if request.method == 'GET':
        rows = db().execute('SELECT id,nome,percentual,ordem FROM distribuicao_alvo ORDER BY ordem,id').fetchall()
        return jsonify(itens=[dict(r) for r in rows])
    payload = request.get_json(silent=True) or {}
    itens = payload.get('itens', [])
    if not isinstance(itens, list) or not itens:
        return json_error('Adicione pelo menos uma classe de ativo.')
    cleaned = []
    names = set()
    total = 0.0
    try:
        for item in itens:
            nome = str(item.get('nome', '')).strip()
            percentual = float(item.get('percentual', 0))
            key = nome.casefold()
            if not nome or len(nome) > 50 or key in names or percentual < 0 or percentual > 100:
                raise ValueError()
            names.add(key)
            total += percentual
            cleaned.append((nome, percentual))
        if abs(total - 100.0) > 0.001:
            return json_error('A soma dos percentuais precisa ser exatamente 100%.')
    except (TypeError, ValueError):
        return json_error('Confira os nomes e percentuais informados.')
    con = db()
    con.execute('DELETE FROM distribuicao_alvo')
    con.executemany('INSERT INTO distribuicao_alvo(nome,percentual,ordem) VALUES(?,?,?)',
                    [(nome, percentual, idx) for idx, (nome, percentual) in enumerate(cleaned, 1)])
    con.commit()
    rows = con.execute('SELECT id,nome,percentual,ordem FROM distribuicao_alvo ORDER BY ordem,id').fetchall()
    return jsonify(ok=True, itens=[dict(r) for r in rows])


def _tax_year():
    try:
        year = int(request.args.get('ano', datetime.now(TZ).year))
        if year < 2000 or year > 2100:
            raise ValueError()
        return year
    except (TypeError, ValueError):
        raise ValueError('Informe um ano-base válido.')


def build_irpf_summary(year):
    """Resumo fiscal anual com saldos-base e operações posteriores.

    Saldos importados são fotografias completas: inicializam ou redefinem as
    posições na data-base, evitando zerar vendas de ativos sem compras locais.
    O custo fiscal inclui custos informados nas compras e é reduzido
    proporcionalmente nas vendas.
    """
    year_start = date(year, 1, 1).isoformat()
    year_end = date(year, 12, 31).isoformat()
    snapshots = db().execute(
        'SELECT DISTINCT data_base FROM saldos_importados WHERE data_base<=? ORDER BY data_base',
        (year_end,)
    ).fetchall()
    snapshot_dates = [str(r['data_base']) for r in snapshots]
    opening_snapshot = max((d for d in snapshot_dates if d < year_start), default=None)
    in_year_snapshots = [d for d in snapshot_dates if year_start <= d <= year_end]

    holdings = {}
    def reset_from_snapshot(snapshot_date):
        holdings.clear()
        rows = db().execute('SELECT * FROM saldos_importados WHERE data_base=?', (snapshot_date,)).fetchall()
        for row in rows:
            ticker = str(row['ticker']).upper()
            qty = max(0.0, float(row['quantidade'] or 0))
            avg = max(0.0, float(row['preco_medio'] or 0))
            holdings[ticker] = {'ticker': ticker, 'tipo': str(row['tipo'] or 'outros'),
                                'quantidade': qty, 'custo_total': qty * avg}

    if opening_snapshot:
        reset_from_snapshot(opening_snapshot)
        ops_start = opening_snapshot
    else:
        ops_start = '0001-01-01'

    ops = db().execute(
        "SELECT * FROM operacoes WHERE status='executada' AND data>? AND data<=? ORDER BY data,id",
        (ops_start, year_end)
    ).fetchall()
    sales = {}
    snapshot_set = set(in_year_snapshots)
    # Agrupa por data para aplicar a fotografia somente após todas as operações do dia.
    by_date = {}
    for op in ops:
        by_date.setdefault(str(op['data'])[:10], []).append(op)
    for op_date in sorted(set(by_date) | snapshot_set):
        for op in by_date.get(op_date, []):
            ticker = str(op['ticker']).upper()
            kind = str(op['tipo'] or 'outros')
            qty = max(0.0, float(op['quantidade'] or 0))
            price = max(0.0, float(op['preco'] or 0))
            costs = max(0.0, float(op['custos'] or 0))
            item = holdings.setdefault(ticker, {'ticker': ticker, 'tipo': kind, 'quantidade': 0.0, 'custo_total': 0.0})
            item['tipo'] = kind or item['tipo']
            if op['lado'] == 'compra':
                item['quantidade'] += qty
                item['custo_total'] += qty * price + costs
            else:
                available = item['quantidade']
                sold = min(qty, available)
                if sold > 0:
                    average = item['custo_total'] / available if available > 0 else 0.0
                    basis = average * sold
                    proceeds = max(0.0, sold * price - costs)
                    profit = proceeds - basis
                    if year_start <= op_date <= year_end:
                        month = op_date[:7]
                        group = 'fiis' if kind in ('fii', 'reit') else 'comuns'
                        bucket = sales.setdefault((group, month), {'grupo': group, 'mes': month, 'vendas': 0.0,
                            'custo': 0.0, 'resultado': 0.0, 'operacoes': 0})
                        bucket['vendas'] += proceeds
                        bucket['custo'] += basis
                        bucket['resultado'] += profit
                        bucket['operacoes'] += 1
                    item['quantidade'] -= sold
                    item['custo_total'] = max(0.0, item['custo_total'] - basis)
        if op_date in snapshot_set:
            reset_from_snapshot(op_date)
            snapshot_set.remove(op_date)

    positions = []
    # Usa a posição fiscal reconstruída acima (inclui custos de compra), em vez
    # de posicao(), cuja regra operacional de preço médio exclui custos.
    for item in holdings.values():
        if item['quantidade'] <= 1e-8:
            continue
        positions.append({'ticker':item['ticker'],'tipo':item['tipo'],
            'quantidade':round(item['quantidade'],8),
            'preco_medio':round(item['custo_total']/item['quantidade'],4),
            'custo_total':round(item['custo_total'],2)})

    positions.sort(key=lambda x: (x['tipo'], x['ticker']))

    incomes = [dict(row) for row in db().execute(
        "SELECT * FROM irpf_lancamentos WHERE substr(data,1,4)=? ORDER BY data DESC,id DESC", (str(year),)).fetchall()]
    exempt = sum(float(x['valor']) for x in incomes if x['grupo'] == 'isento')
    exclusive = sum(float(x['valor']) for x in incomes if x['grupo'] == 'exclusiva')
    monthly_sales = [dict(v, vendas=round(v['vendas'], 2), custo=round(v['custo'], 2), resultado=round(v['resultado'], 2))
                     for _, v in sorted(sales.items(), key=lambda pair: pair[0][1])]
    return {'ano': year, 'posicoes': positions, 'rendimentos': incomes, 'operacoes': monthly_sales,
        'resumo': {'bens': round(sum(x['custo_total'] for x in positions), 2), 'isentos': round(exempt, 2),
                   'exclusivos': round(exclusive, 2), 'resultado_vendas': round(sum(x['resultado'] for x in monthly_sales), 2)}}


@app.route('/api/irpf/resumo')
def irpf_resumo():
    try:
        return jsonify(build_irpf_summary(_tax_year()))
    except ValueError as exc:
        return json_error(str(exc))


@app.route('/api/irpf/lancamentos', methods=['GET', 'POST'])
def irpf_lancamentos():
    if request.method == 'GET':
        try:
            year = _tax_year()
        except ValueError as exc:
            return json_error(str(exc))
        rows = db().execute(
            "SELECT * FROM irpf_lancamentos WHERE substr(data,1,4)=? ORDER BY data DESC,id DESC",
            (str(year),)
        ).fetchall()
        return jsonify(itens=[dict(row) for row in rows])
    payload = request.get_json(silent=True) or {}
    try:
        grupo = str(payload.get('grupo', '')).strip().lower()
        natureza = str(payload.get('natureza', '')).strip()
        fonte = str(payload.get('fonte_pagadora', '')).strip()
        documento = str(payload.get('documento', '')).strip()
        valor = float(payload.get('valor', 0))
        data_registro = str(payload.get('data', ''))
        observacoes = str(payload.get('observacoes', '')).strip()
        date.fromisoformat(data_registro)
        if not math.isfinite(valor) or grupo not in ('isento', 'exclusiva') or not natureza or not fonte or valor <= 0:
            raise ValueError()
        if len(natureza) > 100 or len(fonte) > 160 or len(documento) > 40 or len(observacoes) > 1000:
            raise ValueError()
    except (TypeError, ValueError):
        return json_error('Confira o grupo, natureza, fonte pagadora, valor e data.')
    cur = db().execute(
        'INSERT INTO irpf_lancamentos(grupo,natureza,fonte_pagadora,documento,valor,data,observacoes) VALUES(?,?,?,?,?,?,?)',
        (grupo, natureza, fonte, documento, valor, data_registro, observacoes)
    )
    db().commit()
    return jsonify(ok=True, id=cur.lastrowid)


@app.route('/api/irpf/lancamentos/<int:item_id>', methods=['PUT', 'DELETE'])
def irpf_lancamento_item(item_id):
    current = db().execute('SELECT * FROM irpf_lancamentos WHERE id=?', (item_id,)).fetchone()
    if not current:
        return json_error('Rendimento não encontrado.', 404)
    if request.method == 'DELETE':
        db().execute('DELETE FROM irpf_lancamentos WHERE id=?', (item_id,))
        db().commit()
        return jsonify(ok=True)
    payload = request.get_json(silent=True) or {}
    try:
        grupo = str(payload.get('grupo', current['grupo'])).strip().lower()
        natureza = str(payload.get('natureza', current['natureza'])).strip()
        fonte = str(payload.get('fonte_pagadora', current['fonte_pagadora'])).strip()
        documento = str(payload.get('documento', current['documento'] or '')).strip()
        valor = float(payload.get('valor', current['valor']))
        data_registro = str(payload.get('data', current['data']))
        observacoes = str(payload.get('observacoes', current['observacoes'] or '')).strip()
        date.fromisoformat(data_registro)
        if not math.isfinite(valor) or grupo not in ('isento', 'exclusiva') or not natureza or not fonte or valor <= 0:
            raise ValueError()
        if len(natureza) > 100 or len(fonte) > 160 or len(documento) > 40 or len(observacoes) > 1000:
            raise ValueError()
    except (TypeError, ValueError):
        return json_error('Confira os dados do rendimento.')
    db().execute(
        'UPDATE irpf_lancamentos SET grupo=?,natureza=?,fonte_pagadora=?,documento=?,valor=?,data=?,observacoes=? WHERE id=?',
        (grupo, natureza, fonte, documento, valor, data_registro, observacoes, item_id)
    )
    db().commit()
    return jsonify(ok=True)


@app.route('/api/darfs', methods=['GET', 'POST'])
def darfs():
    if request.method == 'GET':
        year = str(request.args.get('ano', datetime.now(TZ).year))
        if not year.isdigit() or not 2000 <= int(year) <= 2100:
            return json_error('Informe um ano válido.')
        rows = db().execute(
            "SELECT * FROM darfs WHERE substr(competencia,1,4)=? ORDER BY competencia DESC,vencimento DESC,id DESC",
            (year,)
        ).fetchall()
        return jsonify(itens=[dict(row) for row in rows])
    payload = request.get_json(silent=True) or {}
    try:
        competencia = str(payload.get('competencia', '')).strip()
        if len(competencia) != 7 or competencia[4] != '-':
            raise ValueError()
        date.fromisoformat(competencia + '-01')
        codigo = str(payload.get('codigo', '')).strip()
        valor = float(payload.get('valor', 0))
        vencimento = str(payload.get('vencimento', '')).strip()
        pago_em = str(payload.get('pago_em', '')).strip()
        status = str(payload.get('status', 'pendente')).strip().lower()
        observacoes = str(payload.get('observacoes', '')).strip()
        date.fromisoformat(vencimento)
        if pago_em:
            date.fromisoformat(pago_em)
        if not math.isfinite(valor) or not codigo or len(codigo) > 20 or valor <= 0 or status not in ('pendente', 'pago'):
            raise ValueError()
        if status == 'pago' and not pago_em:
            raise ValueError()
        if len(observacoes) > 1000:
            raise ValueError()
    except (TypeError, ValueError):
        return json_error('Confira competência, código, valor, vencimento e situação. Para DARF pago, informe a data do pagamento.')
    cur = db().execute(
        'INSERT INTO darfs(competencia,codigo,valor,vencimento,pago_em,status,observacoes) VALUES(?,?,?,?,?,?,?)',
        (competencia, codigo, valor, vencimento, pago_em, status, observacoes)
    )
    db().commit()
    return jsonify(ok=True, id=cur.lastrowid)


@app.route('/api/darfs/<int:darf_id>', methods=['PUT', 'DELETE'])
def darf_item(darf_id):
    current = db().execute('SELECT * FROM darfs WHERE id=?', (darf_id,)).fetchone()
    if not current:
        return json_error('DARF não encontrado.', 404)
    if request.method == 'DELETE':
        db().execute('DELETE FROM darfs WHERE id=?', (darf_id,))
        db().commit()
        return jsonify(ok=True)
    payload = request.get_json(silent=True) or {}
    merged = {key: payload.get(key, current[key]) for key in ('competencia', 'codigo', 'valor', 'vencimento', 'pago_em', 'status', 'observacoes')}
    try:
        competencia = str(merged['competencia']).strip()
        if len(competencia) != 7 or competencia[4] != '-':
            raise ValueError()
        date.fromisoformat(competencia + '-01')
        codigo = str(merged['codigo']).strip()
        valor = float(merged['valor'])
        vencimento = str(merged['vencimento']).strip()
        pago_em = str(merged['pago_em'] or '').strip()
        status = str(merged['status']).strip().lower()
        observacoes = str(merged['observacoes'] or '').strip()
        date.fromisoformat(vencimento)
        if pago_em:
            date.fromisoformat(pago_em)
        if not math.isfinite(valor) or not codigo or len(codigo) > 20 or valor <= 0 or status not in ('pendente', 'pago'):
            raise ValueError()
        if status == 'pago' and not pago_em:
            raise ValueError()
        if len(observacoes) > 1000:
            raise ValueError()
    except (TypeError, ValueError):
        return json_error('Confira os dados do DARF. Para DARF pago, informe a data do pagamento.')
    db().execute(
        'UPDATE darfs SET competencia=?,codigo=?,valor=?,vencimento=?,pago_em=?,status=?,observacoes=? WHERE id=?',
        (competencia, codigo, valor, vencimento, pago_em, status, observacoes, darf_id)
    )
    db().commit()
    return jsonify(ok=True)


@app.route('/api/cotacoes/poll')
def poll_cotacoes():
    """Fast polling endpoint: only reads current quotes and the persisted dashboard snapshot."""
    rows = db().execute(
        'SELECT ticker,price,currency,source,quoted_at,fetched_at,status,change_percent '
        'FROM quotes ORDER BY ticker'
    ).fetchall()
    dashboard_row = db().execute(
        "SELECT payload_json,updated_at FROM wallet_snapshot_cache WHERE cache_key='dashboard'"
    ).fetchone()
    dashboard_payload = None
    dashboard_updated_at = 0
    if dashboard_row:
        try:
            parsed = json.loads(dashboard_row[0] or '{}')
            dashboard_payload = parsed if isinstance(parsed, dict) else None
        except (TypeError, ValueError, json.JSONDecodeError):
            dashboard_payload = None
        dashboard_updated_at = float(dashboard_row[1] or 0)
    quotes = [{
        'ticker': row['ticker'],
        'price': float(row['price']),
        'currency': row['currency'],
        'source': row['source'],
        'quoted_at': row['quoted_at'],
        'fetched_at': row['fetched_at'],
        'status': row['status'],
        'change_percent': row['change_percent'],
    } for row in rows]
    latest_quote = max((str(row['fetched_at'] or '') for row in rows), default='')
    return jsonify(
        ok=True,
        updated_at=latest_quote,
        dashboard_updated_at=dashboard_updated_at,
        dashboard=dashboard_payload,
        quotes=quotes,
    )


@app.route('/api/ativo/<ticker>')
def ativo(ticker):
    # This is an explicit user-initiated lookup when selecting a new asset.
    # Dashboard and portfolio reads remain SQLite-only and are refreshed by the worker.
    return jsonify(_refresh_quote_from_existing_providers(
        ticker.upper(), force_refresh=True
    ))



def _quote_worker_portfolio_assets():
    """Return current variable-income holdings from the existing portfolio calculator."""
    with app.test_request_context('/api/carteira?cache_only=1&refresh_quotes=0', method='GET'):
        response = carteira(use_cached_quotes=True)
    if isinstance(response, tuple):
        response = response[0]
    status = int(getattr(response, 'status_code', 200) or 200)
    payload = response.get_json(silent=True) if hasattr(response, 'get_json') else None
    if status >= 400 or not isinstance(payload, dict):
        raise RuntimeError('Não foi possível ler as posições atuais para o worker de cotações.')
    assets = []
    seen = set()
    excluded_types = {'renda_fixa', 'tesouro', 'fundo', 'outros'}
    for item in payload.get('itens') or []:
        if not isinstance(item, dict):
            continue
        ticker = str(item.get('ticker') or '').strip().upper()
        tipo = str(item.get('tipo') or '').strip().lower()
        if not ticker or tipo in excluded_types or ticker.startswith(('FND', 'ISIN', 'PLG')):
            continue
        if (ticker, tipo) in seen:
            continue
        seen.add((ticker, tipo))
        assets.append({'ticker': ticker, 'tipo': tipo, 'nome': item.get('nome') or ticker})
    return assets


def _quote_worker_download_yahoo_batch(assets):
    """Download all stock/ETF/BDR portfolio tickers in one Yahoo Finance request."""
    symbols = {}
    currencies = {}
    for asset in assets:
        ticker = str(asset.get('ticker') or '').strip().upper()
        asset_type = str(asset.get('tipo') or '').strip().lower()
        if not ticker or asset_type == 'cripto':
            continue
        if asset_type in ('stocks', 'reit'):
            yahoo_symbol = ticker
            currencies[ticker] = 'USD'
        else:
            yahoo_symbol = ticker if ticker.endswith('.SA') else ticker + '.SA'
            currencies[ticker] = 'BRL'
        symbols[ticker] = yahoo_symbol
    if not symbols:
        return {}
    try:
        import yfinance as yf
    except ImportError as exc:
        app.logger.error('yfinance não está instalado; a atualização principal em lote não pode executar: %s', exc)
        return {}
    tickers = list(dict.fromkeys(symbols.values()))
    try:
        # yfinance uses its own HTTP client; join the application's global
        # outbound-request lock so it cannot overlap Pluggy/indicator traffic.
        with EXTERNAL_HTTP_REQUEST_LOCK:
            frame = yf.download(
                tickers=tickers,
                period='5d',
                interval='1m',
                group_by='column',
                auto_adjust=False,
                actions=False,
                threads=False,
                progress=False,
                timeout=15,
            )
        if frame is None or getattr(frame, 'empty', True):
            return {}
        return yfinance_batch_candidates(
            frame,
            symbols,
            currency=currencies,
            source='Yahoo Finance (yfinance)',
            fetched_at=datetime.now(TZ),
            now=datetime.now(TZ),
        )
    except Exception as exc:
        app.logger.warning('Falha na consulta em lote do Yahoo Finance via yfinance: %s', safe_error_text(exc, 180))
        return {}


def _quote_worker_fetch_coingecko_batch(assets):
    """Use the already configured CoinGecko token for a single batch of crypto prices."""
    token = _get_api_token('coingecko')
    if not token:
        return {}
    coin_ids = {}
    for asset in assets:
        ticker = str(asset.get('ticker') or '').strip().upper()
        if str(asset.get('tipo') or '').strip().lower() != 'cripto':
            continue
        coin_id = CRYPTO_COINGECKO_IDS.get(ticker)
        if coin_id:
            coin_ids[coin_id] = ticker
    if not coin_ids:
        return {}
    try:
        response = _provider_get(
            'coingecko',
            'https://api.coingecko.com/api/v3/simple/price',
            params={
                'ids': ','.join(sorted(coin_ids)),
                'vs_currencies': 'brl',
                'include_last_updated_at': 'true',
            },
            headers={'x-cg-demo-api-key': token, 'Accept': 'application/json', 'User-Agent': USER_AGENT},
            timeout=15,
            cache_ttl=60,
            stale_ttl=10 * 60,
        )
        response.raise_for_status()
        candidates = coingecko_batch_candidates(
            response.json() or {},
            coin_ids,
            fetched_at=datetime.now(TZ),
            now=datetime.now(TZ),
        )
        if response.headers.get('X-LonelyWallet-Cache') == 'stale':
            candidates = {
                ticker: type(candidate)(
                    candidate.ticker, candidate.price, candidate.currency, candidate.source,
                    candidate.quoted_at, candidate.fetched_at, 'stale', candidate.change_percent
                )
                for ticker, candidate in candidates.items()
            }
        return candidates
    except Exception as exc:
        app.logger.warning('Falha na consulta em lote do CoinGecko: %s', safe_error_text(exc, 180))
        return {}


def _quote_worker_store_candidate(candidate, cache_provider):
    """Merge a valid candidate into the canonical table without replacing a newer market tick."""
    record = candidate.as_dict()
    ticker = str(record.get('ticker') or '').strip().upper()
    if not ticker:
        return False
    current = _load_canonical_quote(ticker)
    current_epoch = _quote_timestamp_epoch(current) if current else None
    candidate_time = parse_market_datetime(record.get('quoted_at'))
    candidate_epoch = candidate_time.timestamp() if candidate_time else None
    if current_epoch is not None and candidate_epoch is not None and candidate_epoch <= current_epoch:
        return False

    payload = dict(current or _load_market_quote_candidate(ticker, 'brapi') or {})
    age = (datetime.now(TZ) - candidate_time).total_seconds() if candidate_time else float('inf')
    status = 'fresh' if age <= QUOTE_FRESHNESS_MAX_AGE_SECONDS else 'stale'
    if record.get('status') == 'stale':
        status = 'stale'
    payload.update({
        'regularMarketPrice': float(record['price']),
        'regularMarketChangePercent': record.get('change_percent'),
        'currency': str(record.get('currency') or 'BRL').upper(),
        'quoteProvider': str(record.get('source') or 'Provedor de cotação'),
        'quoteLastUpdated': str(record.get('quoted_at') or ''),
        'quoteTimestampUnavailable': False,
        'quoteFetchedAt': str(record.get('fetched_at') or datetime.now(TZ).isoformat(timespec='seconds')),
        'quoteFetchedProvider': str(record.get('source') or ''),
        'quoteIsStale': status != 'fresh',
        'quoteDailyClose': False,
    })
    _store_market_quote_candidate(ticker, cache_provider, payload)
    _save_last_valid_quote(ticker, payload)
    CACHE[ticker] = (time.time(), payload)
    return True


def _quote_worker_process_active_wallet():
    """Run one market-session quote round for the active wallet, preserving old values on failure."""
    session_window = b3_session_window()
    if not session_window.get('is_open'):
        return False
    if time.monotonic() - BACKGROUND_CACHE_REFRESH_STARTED_AT < BACKGROUND_CACHE_REFRESH_STARTUP_GRACE_SECONDS:
        return False

    providers = _quote_rotation_providers()
    if not providers:
        providers = ['brapi']
    interval_seconds = _quote_rotation_interval_seconds(providers=providers)
    previous_round = _wallet_snapshot_get('portfolio-quote-round:v1') or {}
    last_round_at = float(previous_round.get('updated_at') or 0)
    if last_round_at and time.time() - last_round_at < interval_seconds:
        return False

    state_payload = previous_round.get('payload') if isinstance(previous_round, dict) else {}
    state_payload = state_payload if isinstance(state_payload, dict) else {}
    try:
        provider_index = max(0, int(state_payload.get('next_provider_index') or 0))
    except (TypeError, ValueError, OverflowError):
        provider_index = 0
    fallback_provider = _quote_rotation_source_for_index(provider_index, providers)
    next_provider_index = (provider_index + 1) % max(1, len(providers))

    assets = _quote_worker_portfolio_assets()
    if not assets:
        return False
    tickers = sorted({str(item['ticker']).upper() for item in assets})
    candidates = {}
    candidates.update(_quote_worker_download_yahoo_batch(assets))
    candidates.update(_quote_worker_fetch_coingecko_batch(assets))

    updated = 0
    stale = 0
    for ticker, candidate in candidates.items():
        try:
            if _quote_worker_store_candidate(candidate, 'coingecko' if candidate.source == 'CoinGecko' else 'yahoo'):
                updated += 1
                stale += int(candidate.status == 'stale')
        except Exception:
            app.logger.exception('Não foi possível gravar a cotação em lote de %s.', ticker)

    failed = [ticker for ticker in tickers if ticker not in candidates]
    fallback_attempted = 0
    fallback_updated = 0
    # The current application rotates one configured provider per round and has
    # provider-wide request throttles. Keep that serialized policy rather than
    # fanning out provider calls and changing the existing rate-limit behavior.
    for ticker in failed:
        asset_type = next((str(item.get('tipo') or '').lower() for item in assets if item['ticker'] == ticker), '')
        if asset_type == 'cripto':
            continue
        # Yahoo was already queried in one yfinance batch above. Do not make a
        # second request to the same source through the legacy chart endpoint.
        if fallback_provider == 'yahoo':
            continue
        if not _b3_market_session_open():
            break
        fallback_attempted += 1
        try:
            quote = _refresh_quote_from_existing_providers(
                ticker, force_refresh=True, quote_source=fallback_provider
            )
            price = _first_positive_price(
                quote.get('regularMarketPrice'), quote.get('close'), quote.get('price')
            )
            source_candidate = _load_market_quote_candidate(ticker, fallback_provider) or {}
            if price > 0:
                fallback_updated += 1
                stale += int(bool(quote.get('quoteIsStale')))
            elif not source_candidate:
                app.logger.warning(
                    'Nenhuma fonte entregou cotação nova para %s; o último preço válido foi mantido.',
                    ticker
                )
        except Exception as exc:
            app.logger.warning(
                'Fallback %s falhou para %s; o último preço válido foi mantido: %s',
                fallback_provider, ticker, safe_error_text(exc, 140)
            )

    still_failed = []
    for ticker in failed:
        quote = _load_canonical_quote(ticker)
        if not quote:
            continue
        age = _quote_source_age_seconds(quote)
        if age is None or age >= QUOTE_FRESHNESS_MAX_AGE_SECONDS:
            still_failed.append(ticker)
    if still_failed:
        mark_quotes_stale(db(), still_failed)

    round_payload = {
        'schema_version': 3,
        'tickers': len(tickers),
        'updated': updated + fallback_updated,
        'stale': stale,
        'failed': max(0, len(failed) - fallback_updated),
        'fallback_attempted': fallback_attempted,
        'fallback_updated': fallback_updated,
        'fallback_provider': fallback_provider,
        'next_provider_index': next_provider_index,
        'rotation_interval_seconds': interval_seconds,
        'last_run_at': datetime.now(TZ).isoformat(timespec='seconds'),
    }
    _wallet_snapshot_store(
        'portfolio-quote-round:v1',
        round_payload,
        source='Worker em lote · yfinance + provedores já configurados',
    )

    dashboard_result = {}
    try:
        if not DASHBOARD_FULL_REFRESH_LOCK.locked():
            dashboard_result = _run_background_cache_refresh_task(('dashboard', None))
    except Exception as exc:
        app.logger.warning(
            'Cotações gravadas, mas o snapshot do Resumo será reconstruído depois: %s',
            safe_error_text(exc, 160),
        )
    app.logger.info(
        'Rodada de cotações concluída: %s ativos; %s atualizados; %s fallback(s) positivos; fonte de fallback %s.',
        len(tickers), updated, fallback_updated, fallback_provider,
    )
    return True


def _quote_worker_tick():
    """Process each registered wallet under its own context and SQLite snapshot."""
    for wallet_context in _all_wallet_contexts():
        context_token = ACTIVE_WALLET_CONTEXT.set(wallet_context)
        try:
            with app.app_context():
                _quote_worker_process_active_wallet()
        except WalletDeletionInProgress:
            continue
        except Exception:
            app.logger.exception(
                'Worker de cotações não conseguiu processar a carteira %s.',
                (wallet_context or {}).get('wallet_id', 'legacy'),
            )
        finally:
            ACTIVE_WALLET_CONTEXT.reset(context_token)


QUOTE_WORKER = None


def _start_quote_worker():
    """Start the elected background worker only in the deployed container."""
    global QUOTE_WORKER
    enabled = str(os.environ.get('LONELY_WALLET_ENABLE_QUOTE_WORKER', '0')).strip().lower()
    if enabled not in ('1', 'true', 'yes', 'on'):
        return False
    if app.debug and os.environ.get('WERKZEUG_RUN_MAIN') != 'true':
        return False
    if QUOTE_WORKER is None:
        QUOTE_WORKER = QuoteWorker(
            USER_DB_PATH,
            _quote_worker_tick,
            poll_interval_seconds=15,
            retry_interval_seconds=10,
            lease_seconds=90,
            heartbeat_interval_seconds=20,
            logger=app.logger,
        )
    return QUOTE_WORKER.start()




# Recover durable proventos queues independently for each wallet after startup.
# The supported Docker command uses one Gunicorn worker; the queue state itself
# remains persisted in each wallet's SQLite database.
for _wallet_context in _all_wallet_contexts():
    _context_token = ACTIVE_WALLET_CONTEXT.set(_wallet_context)
    try:
        _restore_proventos_sync_queue()
    except Exception:
        app.logger.exception('Não foi possível recuperar a fila persistente de proventos de uma carteira na inicialização.')
    finally:
        ACTIVE_WALLET_CONTEXT.reset(_context_token)


# Start local polling only after all routes, helpers and startup recovery are registered.
_start_pluggy_local_scheduler()
_start_quote_worker()


if __name__ == '__main__': app.run(host='0.0.0.0',port=8080)
