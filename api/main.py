"""
FastAPI server for Kalshi Demo V3
Position-based protection with Deribit-only pricing
"""
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
from decimal import Decimal
from datetime import date
from contextlib import asynccontextmanager
import tomli

from services.kalshi.position_fetcher import PositionFetcher, UserPosition
from services.kalshi.event_parser import EventParser, CanonicalEvent
from services.hedging.tier_calculator import TierCalculator, ProtectionTier
from services.hedging.hedge_tracker import get_hedge_tracker
from services.option_chains.chain_service import OptionChainService
from services.option_chains.chain_cache import get_chain_cache
from connectors import get_exchange_registry
from utils.logging import get_logger, setup_logging

# Setup logging
setup_logging(log_level="INFO", json_output=False)
logger = get_logger(__name__)

# Load config
try:
    with open("configs/v3_config.toml", "rb") as f:
        config = tomli.load(f)
except Exception as e:
    logger.warning(f"Could not load config: {e}, using defaults")
    config = {
        "coverage": {"light": 0.12, "standard": 0.24, "max": 0.36},
        "pricing": {"markup": 0.35, "min_premium_usd": 5.0, "min_premium_multipliers": [1.0, 2.0, 3.0]},
        "strikes": {"strategy": "improve"},
        "deribit": {"cache_ttl_seconds": 180},
        "kalshi": {"simulate_positions": False, "default_stake_usd": 100.0, "demo_stake_multiplier": 1.0}
    }

# Initialize services
position_fetcher = PositionFetcher(
    simulate_positions=config.get("kalshi", {}).get("simulate_positions", False),
    default_stake_usd=Decimal(str(config.get("kalshi", {}).get("default_stake_usd", 100.0)))
)
event_parser = EventParser()
coverage_config = config.get("coverage", {})
pricing_config = config.get("pricing", {})
tier_calculator = TierCalculator(
    coverage_pcts=[
        coverage_config.get("light", 0.12),
        coverage_config.get("standard", 0.24),
        coverage_config.get("max", 0.36)
    ],
    markup=Decimal(str(pricing_config.get("markup", 0.35))),
    min_premium_usd=Decimal(str(pricing_config.get("min_premium_usd", 5.0))),
    strike_strategy=config.get("strikes", {}).get("strategy", "same")
)
# Update premium calculator with value ratios
value_ratios = pricing_config.get("value_ratios", [1.1, 1.25, 1.4])
tier_calculator.premium_calculator.value_ratios = [Decimal(str(r)) for r in value_ratios]
option_chain_service = OptionChainService()
chain_cache = get_chain_cache()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI lifespan context manager."""
    # Startup
    logger.info("Starting Kalshi Demo V3 API")
    
    # Initialize exchange registry
    registry = get_exchange_registry()
    
    # Initialize Deribit connector only
    try:
        await registry.initialize_exchange('deribit')
        logger.info("Deribit connector initialized")
    except Exception as e:
        logger.warning("Failed to initialize Deribit", error=str(e))
    
    yield
    
    # Shutdown
    logger.info("Shutting down Kalshi Demo V3 API")


app = FastAPI(
    title="Kalshi Demo V3 API",
    description="Position-based protection tiers for Kalshi BTC events",
    version="3.0.0",
    lifespan=lifespan
)

# Lightweight cache for top-volume BTC events to reduce upstream latency/load.
app.state.btc_top_volume_cache = {
    "timestamp": None,
    "events": []
}

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Request/Response models
class PositionCheckResponse(BaseModel):
    """Position check response."""
    eligible: bool
    side: Optional[str]  # "YES", "NO", or None
    stake_usd: Decimal
    yes_stake_usd: Decimal
    no_stake_usd: Decimal


class ProtectionTierResponse(BaseModel):
    """Protection tier response."""
    tier: str
    premium_usd: Decimal
    max_payout_usd: Decimal
    strike_range: str
    coverage_pct: Decimal
    strikes: List[Decimal]


class ProtectionTiersResponse(BaseModel):
    """Protection tiers response."""
    status: str  # "available" or "unavailable"
    tiers: List[ProtectionTierResponse]
    message: Optional[str] = None
    actual_stake_usd: Optional[Decimal] = None  # Actual position stake (before multiplier)
    displayed_stake_usd: Optional[Decimal] = None  # Stake used for calculation (after multiplier)
    # Note: Coverage %, value ratios, and tier ordering are computed from displayed_stake_usd
    # User messaging should clearly label demo scaling when multiplier ≠ 1.0
    stake_multiplier: float = 1.0  # Multiplier applied (always 1.0 or higher, never null)


class ExecuteProtectionRequest(BaseModel):
    """Request to execute protection trade."""
    market_id: str
    event_ticker: str
    threshold_price: float
    expiry_date: str  # YYYY-MM-DD
    tier_name: str  # "Light Protection", "Standard Protection", or "Max Protection"
    yes_stake_usd: Optional[float] = None
    no_stake_usd: Optional[float] = None


class ExecuteProtectionResponse(BaseModel):
    """Response for execute protection endpoint."""
    status: str  # "success" or "error"
    message: str
    tier_name: Optional[str] = None
    premium_usd: Optional[str] = None
    max_payout_usd: Optional[str] = None
    strike_range: Optional[str] = None


@app.get("/api")
async def api_root():
    """API root endpoint."""
    return {"message": "Kalshi Demo V3 API", "version": "3.0.0"}


@app.get("/health")
async def health_check():
    """Health check endpoint for Render."""
    return {"status": "healthy", "version": "3.0.0"}


@app.get("/events/btc/top-volume")
async def get_btc_top_volume_events(limit: int = 10):
    """
    Get top BTC events by volume (frontend-compatible endpoint).
    
    Fetches real events from Kalshi API and formats them for the frontend.
    
    Args:
        limit: Maximum number of events to return (default: 10)
    
    Returns:
        Response matching frontend expected format
    """
    from datetime import datetime, timedelta, timezone
    from collections import defaultdict
    import asyncio
    import re

    cache_ttl_seconds = 20
    now = datetime.now(timezone.utc)
    cache = getattr(app.state, "btc_top_volume_cache", None)
    if cache and cache.get("timestamp") and cache.get("events"):
        age_seconds = (now - cache["timestamp"]).total_seconds()
        if age_seconds < cache_ttl_seconds:
            cached_events = cache["events"][:limit]
            return {
                "status": "success",
                "count": len(cached_events),
                "events": cached_events
            }

    # Helper function to get sample events (fallback)
    def get_sample_events():
        return [
            {
                "event_ticker": "KXBTC2025100",
                "market_id": "KXBTC2025100",
                "title": "Will Bitcoin be above $100,000 by Dec 31, 2025?",
                "series_ticker": "KXBTC2025100",
                "category": "Crypto",
                "yes_probability": 65.0,
                "no_probability": 35.0,
                "yes_percentage": "65.0%",
                "no_percentage": "35.0%",
                "volume_24h_usd": "$1,250,000",
                "volume_millions": "$1.3M",
                "settlement_date": "2025-12-31T23:59:59Z",
                "days_until_settlement": None,
                "threshold_price": 100000.0,
                "choices": [],
                "is_how_event": False,
                "is_when_event": False
            },
            {
                "event_ticker": "KXBTCMAXY",
                "market_id": "KXBTCMAXY-25-DEC31-120000",
                "title": "How high will Bitcoin get this year?",
                "series_ticker": "KXBTCMAXY",
                "category": "Crypto",
                "yes_probability": 35.0,
                "no_probability": 65.0,
                "yes_percentage": "35.0%",
                "no_percentage": "65.0%",
                "volume_24h_usd": "$950,000",
                "volume_millions": "$950.0K",
                "settlement_date": "2025-12-31T23:59:59Z",
                "days_until_settlement": None,
                "threshold_price": 120000.0,
                "choices": [
                    {
                        "label": "$120,000 or above",
                        "market_ticker": "KXBTCMAXY-25-DEC31-120000",
                        "event_ticker": "KXBTCMAXY",
                        "price_threshold": 120000.0,
                        "yes_percentage": "35.0%",
                        "no_percentage": "65.0%",
                        "yes_probability": 35.0,
                        "no_probability": 65.0,
                        "volume": 950000
                    },
                    {
                        "label": "$110,000 or above",
                        "market_ticker": "KXBTCMAXY-25-DEC31-110000",
                        "event_ticker": "KXBTCMAXY",
                        "price_threshold": 110000.0,
                        "yes_percentage": "55.0%",
                        "no_percentage": "45.0%",
                        "yes_probability": 55.0,
                        "no_probability": 45.0,
                        "volume": 800000
                    }
                ],
                "is_how_event": True,
                "is_when_event": False
            },
            {
                "event_ticker": "KXBTCMINY",
                "market_id": "KXBTCMINY-25-DEC31-90000",
                "title": "How low will Bitcoin get this year?",
                "series_ticker": "KXBTCMINY",
                "category": "Crypto",
                "yes_probability": 40.0,
                "no_probability": 60.0,
                "yes_percentage": "40.0%",
                "no_percentage": "60.0%",
                "volume_24h_usd": "$750,000",
                "volume_millions": "$750.0K",
                "settlement_date": "2025-12-31T23:59:59Z",
                "days_until_settlement": None,
                "threshold_price": 90000.0,
                "choices": [
                    {
                        "label": "Below $90,000",
                        "market_ticker": "KXBTCMINY-25-DEC31-90000",
                        "event_ticker": "KXBTCMINY",
                        "price_threshold": 90000.0,
                        "yes_percentage": "40.0%",
                        "no_percentage": "60.0%",
                        "yes_probability": 40.0,
                        "no_probability": 60.0,
                        "volume": 750000
                    },
                    {
                        "label": "Below $85,000",
                        "market_ticker": "KXBTCMINY-25-DEC31-85000",
                        "event_ticker": "KXBTCMINY",
                        "price_threshold": 85000.0,
                        "yes_percentage": "30.0%",
                        "no_percentage": "70.0%",
                        "yes_probability": 30.0,
                        "no_probability": 70.0,
                        "volume": 600000
                    }
                ],
                "is_how_event": True,
                "is_when_event": False
            }
        ]

    try:
        # Get Kalshi connector
        registry = get_exchange_registry()
        kalshi = registry.connectors.get('kalshi')
        if not kalshi:
            logger.info("Initializing Kalshi connector...")
            try:
                kalshi = await registry.initialize_exchange('kalshi')
                logger.info("Kalshi connector initialized successfully")
            except Exception as e:
                logger.error(f"Failed to initialize Kalshi connector: {e}", exc_info=True)
                kalshi = None

        if not kalshi:
            sample_events = get_sample_events()[:limit]
            app.state.btc_top_volume_cache = {
                "timestamp": now,
                "events": sample_events
            }
            return {
                "status": "success",
                "count": len(sample_events),
                "events": sample_events
            }

        if not kalshi.is_connected():
            try:
                await kalshi.connect()
            except Exception as e:
                logger.error(f"Failed to connect to Kalshi: {e}", exc_info=True)
                sample_events = get_sample_events()[:limit]
                app.state.btc_top_volume_cache = {
                    "timestamp": now,
                    "events": sample_events
                }
                return {
                    "status": "success",
                    "count": len(sample_events),
                    "events": sample_events
                }

        # Fetch target BTC series in parallel for lower latency.
        series_tickers_to_fetch = ['KXBTC2025100', 'KXBTCMAXY', 'KXBTCMINY', 'KXBTC']

        async def fetch_series(series_ticker: str):
            try:
                markets = await kalshi.fetch_markets(
                    category=None,
                    ticker_prefix=series_ticker,
                    limit=100,
                    max_pages=1
                )
                if markets:
                    logger.info(
                        "Fetched markets for series",
                        series_ticker=series_ticker,
                        count=len(markets)
                    )
                return markets or []
            except Exception as e:
                logger.warning(f"Failed to fetch markets for series {series_ticker}: {e}")
                return []

        series_results = await asyncio.gather(*[fetch_series(s) for s in series_tickers_to_fetch])
        raw_markets = [market for markets in series_results for market in markets]

        if not raw_markets:
            sample_events = get_sample_events()[:limit]
            app.state.btc_top_volume_cache = {
                "timestamp": now,
                "events": sample_events
            }
            return {
                "status": "success",
                "count": len(sample_events),
                "events": sample_events
            }

        # Filter out "price range" markets only when other event types are present.
        price_range_markets = [m for m in raw_markets if 'price range' in (m.get('title', '') or '').lower()]
        has_diverse_markets = len(price_range_markets) < len(raw_markets)

        def get_volume(market):
            volume = (
                market.get('liquidity_dollars') or
                market.get('liquidity') or
                market.get('volume') or
                market.get('volume_24h') or
                market.get('volume_24h_usd') or
                market.get('total_volume') or
                market.get('volume_usd') or
                0
            )
            if isinstance(volume, str):
                volume = float(volume.replace('$', '').replace(',', '')) if volume else 0
            elif volume is None:
                volume = 0
            return float(volume) if volume else 0.0

        def to_probability(raw_value):
            if raw_value is None:
                return None
            try:
                val = float(raw_value)
            except (TypeError, ValueError):
                return None

            if val > 1:
                val = val / 100.0

            if val < 0 or val > 1:
                return None
            return val

        def mid_or_single(a, b):
            if a is not None and b is not None:
                return (a + b) / 2.0
            return a if a is not None else b

        def get_prices(market):
            yes_direct = to_probability(market.get('last_price'))
            if yes_direct is None:
                yes_direct = to_probability(market.get('last_price_dollars'))
            yes_book = mid_or_single(
                to_probability(market.get('yes_bid')),
                to_probability(market.get('yes_ask'))
            )
            yes_prob = yes_direct if yes_direct is not None else yes_book

            no_direct = to_probability(market.get('no_ask'))
            if no_direct is None:
                no_direct = to_probability(market.get('no_bid'))
            no_book = mid_or_single(
                to_probability(market.get('no_bid')),
                to_probability(market.get('no_ask'))
            )
            no_prob = no_direct if no_direct is not None else no_book

            if no_prob is None:
                no_prob = mid_or_single(
                    to_probability(market.get('no_bid_dollars')),
                    to_probability(market.get('no_ask_dollars'))
                )

            if yes_prob is None and no_prob is None:
                return None, None
            if yes_prob is None:
                yes_prob = 1.0 - no_prob
            if no_prob is None:
                no_prob = 1.0 - yes_prob

            total = yes_prob + no_prob
            if total <= 0:
                return None, None

            yes_prob = max(0.0, min(1.0, yes_prob / total))
            no_prob = max(0.0, min(1.0, no_prob / total))
            return yes_prob * 100.0, no_prob * 100.0

        def format_volume(vol):
            if vol >= 1_000_000:
                return f"${vol/1_000_000:.1f}M"
            if vol >= 1_000:
                return f"${vol/1_000:.1f}K"
            return f"${vol:.0f}"

        how_events_by_series = defaultdict(list)
        regular_events_by_series = defaultdict(list)

        for market in raw_markets:
            ticker = market.get('ticker') or market.get('event_ticker') or market.get('market_id', '')
            title = market.get('title') or market.get('event_title', '')
            title_lower = title.lower()

            if not ticker:
                continue

            if 'price range' in title_lower and has_diverse_markets:
                continue

            # Explicitly drop "when will hit" events from this demo path.
            if 'when will' in title_lower or ('when' in title_lower and 'hit' in title_lower):
                continue

            volume = get_volume(market)
            yes_pct, no_pct = get_prices(market)
            if yes_pct is None or no_pct is None:
                continue

            series_ticker = ticker.split('-')[0] if '-' in ticker else ticker
            is_how_event = 'how high' in title_lower or 'how low' in title_lower

            threshold_price = None
            title_match = re.search(r'\$([\d,]+(?:\.\d+)?)', title)
            if title_match:
                threshold_price = float(title_match.group(1).replace(',', ''))
            else:
                for part in reversed(ticker.split('-')):
                    try:
                        candidate = float(part.replace(',', ''))
                        if candidate > 1000:
                            threshold_price = candidate
                            break
                    except (TypeError, ValueError):
                        continue

            settlement_date = (
                market.get('expected_expiration_time') or
                market.get('settlement_date') or
                market.get('expiration_time')
            )

            if settlement_date:
                try:
                    dt = datetime.fromisoformat(str(settlement_date).replace('Z', '+00:00'))
                    if dt > now + timedelta(days=365):
                        continue
                except Exception:
                    pass

            market_data = {
                'ticker': ticker,
                'market_id': market.get('market_id') or ticker,
                'title': title,
                'series_ticker': series_ticker,
                'volume': volume,
                'yes_probability': round(yes_pct, 1),
                'no_probability': round(no_pct, 1),
                'yes_percentage': f"{round(yes_pct, 1)}%",
                'no_percentage': f"{round(no_pct, 1)}%",
                'settlement_date': settlement_date,
                'threshold_price': threshold_price
            }

            if is_how_event:
                how_events_by_series[series_ticker].append(market_data)
            else:
                regular_events_by_series[series_ticker].append(market_data)

        how_events = []
        for series_ticker, markets in how_events_by_series.items():
            if not markets:
                continue

            markets_sorted = sorted(markets, key=lambda x: x['volume'], reverse=True)
            primary = markets_sorted[0]
            secondary = None
            for candidate in markets_sorted[1:]:
                if (
                    candidate.get('threshold_price') is not None and
                    primary.get('threshold_price') is not None and
                    abs(candidate['threshold_price'] - primary['threshold_price']) >= 1000
                ):
                    secondary = candidate
                    break

            if secondary is None and len(markets_sorted) > 1:
                secondary = markets_sorted[1]

            selected = [primary] + ([secondary] if secondary else [])
            selected = sorted(
                selected,
                key=lambda x: x.get('threshold_price') if x.get('threshold_price') is not None else float('inf')
            )

            choices = []
            for mkt in selected:
                threshold = mkt.get('threshold_price')
                price_str = f"${threshold:,.0f}" if threshold is not None else "Unknown"
                if 'how high' in primary['title'].lower():
                    label = f"{price_str} or above"
                else:
                    label = f"Below {price_str}"
                choices.append({
                    'label': label,
                    'market_ticker': mkt['ticker'],
                    'event_ticker': series_ticker,
                    'price_threshold': threshold,
                    'yes_percentage': mkt['yes_percentage'],
                    'no_percentage': mkt['no_percentage'],
                    'yes_probability': mkt['yes_probability'],
                    'no_probability': mkt['no_probability'],
                    'volume': mkt['volume']
                })

            total_volume = sum(m['volume'] for m in markets)
            how_events.append({
                'event_ticker': series_ticker,
                'market_id': primary['market_id'],
                'title': primary['title'],
                'series_ticker': series_ticker,
                'category': 'Crypto',
                'yes_probability': primary['yes_probability'],
                'no_probability': primary['no_probability'],
                'yes_percentage': primary['yes_percentage'],
                'no_percentage': primary['no_percentage'],
                'volume_24h_usd': f"${total_volume:,.0f}",
                'volume_millions': format_volume(total_volume),
                'settlement_date': primary['settlement_date'],
                'days_until_settlement': None,
                'threshold_price': primary['threshold_price'],
                'choices': choices,
                'is_how_event': True,
                'is_when_event': False,
                '_sort_volume': total_volume
            })

        simple_events = []
        for _, markets in regular_events_by_series.items():
            if not markets:
                continue
            top = max(markets, key=lambda x: x['volume'])
            simple_events.append({
                'event_ticker': top['ticker'],
                'market_id': top['market_id'],
                'title': top['title'],
                'series_ticker': top['series_ticker'],
                'category': 'Crypto',
                'yes_probability': top['yes_probability'],
                'no_probability': top['no_probability'],
                'yes_percentage': top['yes_percentage'],
                'no_percentage': top['no_percentage'],
                'volume_24h_usd': f"${top['volume']:,.0f}",
                'volume_millions': format_volume(top['volume']),
                'settlement_date': top['settlement_date'],
                'days_until_settlement': None,
                'threshold_price': top['threshold_price'],
                'choices': [],
                'is_how_event': False,
                'is_when_event': False,
                '_sort_volume': top['volume']
            })

        all_events = simple_events + how_events
        all_events.sort(key=lambda e: e.get('_sort_volume', 0), reverse=True)
        events = all_events[:limit]
        for event in events:
            event.pop('_sort_volume', None)

        if not events:
            events = get_sample_events()[:limit]

        app.state.btc_top_volume_cache = {
            "timestamp": now,
            "events": events
        }

        return {
            "status": "success",
            "count": len(events),
            "events": events
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to fetch events from Kalshi: {e}", exc_info=True)
        sample_events = get_sample_events()[:limit]
        app.state.btc_top_volume_cache = {
            "timestamp": now,
            "events": sample_events
        }
        return {
            "status": "success",
            "count": len(sample_events),
            "events": sample_events
        }


@app.get("/kalshi/position-check", response_model=PositionCheckResponse)
async def check_position(
    market_id: str = Query(..., description="Kalshi market ID"),
    yes_stake_usd: Optional[float] = Query(None, description="YES stake (for demo/testing)"),
    no_stake_usd: Optional[float] = Query(None, description="NO stake (for demo/testing)")
):
    """
    Check user position for a market.
    
    Returns position information and eligibility for protection.
    """
    try:
        yes_stake = Decimal(str(yes_stake_usd)) if yes_stake_usd is not None else None
        no_stake = Decimal(str(no_stake_usd)) if no_stake_usd is not None else None
        
        position = await position_fetcher.fetch_position(
            market_id=market_id,
            yes_stake_usd=yes_stake,
            no_stake_usd=no_stake
        )
        
        return PositionCheckResponse(
            eligible=position.eligible,
            side=position.side,
            stake_usd=position.stake_usd,
            yes_stake_usd=position.yes_stake_usd,
            no_stake_usd=position.no_stake_usd
        )
    except Exception as e:
        logger.error("Failed to check position", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to check position: {str(e)}")


@app.get("/kalshi/protection-tiers", response_model=ProtectionTiersResponse)
async def get_protection_tiers(
    market_id: str = Query(..., description="Kalshi market ID"),
    event_ticker: str = Query(..., description="Event ticker"),
    choice_ticker: Optional[str] = Query(None, description="Specific selected market ticker"),
    threshold_price: float = Query(..., description="Threshold price X"),
    expiry_date: str = Query(..., description="Expiry date (YYYY-MM-DD)"),
    yes_stake_usd: Optional[float] = Query(None, description="YES stake"),
    no_stake_usd: Optional[float] = Query(None, description="NO stake"),
    spot_price: Optional[float] = Query(None, description="BTC spot price (optional)")
):
    """
    Get protection tiers for a market.
    
    Requires pure YES or pure NO position.
    Returns 3 tiers: Light, Standard, Max.
    """
    try:
        # Check position
        yes_stake = Decimal(str(yes_stake_usd)) if yes_stake_usd is not None else None
        no_stake = Decimal(str(no_stake_usd)) if no_stake_usd is not None else None
        
        position = await position_fetcher.fetch_position(
            market_id=market_id,
            yes_stake_usd=yes_stake,
            no_stake_usd=no_stake
        )
        
        if not position.eligible or position.side is None:
            return ProtectionTiersResponse(
                status="unavailable",
                tiers=[],
                message="Protection only available for pure YES or pure NO positions"
            )
        
        # Parse event
        resolved_ticker = (choice_ticker or event_ticker or market_id).strip()
        event_dict = {
            "ticker": resolved_ticker,
            "market_id": market_id,
            "threshold_price": threshold_price,
            "expected_expiration_time": expiry_date
        }
        canonical_event = event_parser.parse(event_dict)
        
        # Override threshold if provided
        canonical_event.threshold_price = Decimal(str(threshold_price))
        canonical_event.expiry_date = date.fromisoformat(expiry_date)
        
        # Get spot price
        if spot_price is None:
            # Fetch from Deribit
            registry = get_exchange_registry()
            try:
                deribit = registry.connectors.get('deribit')
                if not deribit:
                    # Initialize if not already initialized
                    deribit = await registry.initialize_exchange('deribit')
                if deribit:
                    ticker = await deribit.fetch_ticker('BTC-USD')
                    spot_price = float(ticker.get('last', 100000))
                else:
                    spot_price = 100000  # Default fallback
            except Exception as e:
                logger.warning("Failed to fetch spot price from Deribit", error=str(e))
                spot_price = 100000  # Default fallback
        
        spot_price_decimal = Decimal(str(spot_price))
        
        # Fetch Deribit option chains
        cache_key = f"expiry-{canonical_event.expiry_date.isoformat()}"
        
        async def fetch_chains():
            chains = await option_chain_service.get_option_chains(
                underlying='BTC',
                expiry_date=canonical_event.expiry_date,
                min_days_to_expiry=None,
                max_days_to_expiry=None
            )
            return chains
        
        chains = await chain_cache.get(
            cache_key,
            fetch_chains,
            ttl_seconds=config.get("deribit", {}).get("cache_ttl_seconds", 180)
        )
        
        if not chains:
            return ProtectionTiersResponse(
                status="unavailable",
                tiers=[],
                message=f"No option chains available for expiry {canonical_event.expiry_date}"
            )
        
        # Determine displayed stake for tier calculations
        # If user explicitly provided stake amounts, use them directly (ignore config multiplier)
        # Config multiplier only applies when positions are simulated or fetched from API
        actual_stake_usd = position.stake_usd
        
        # Check if user provided explicit stake amounts (frontend user input)
        if yes_stake_usd is not None or no_stake_usd is not None:
            # User entered amount explicitly - use it directly for tier calculations
            displayed_stake_usd = actual_stake_usd
            demo_multiplier = 1.0  # No multiplier when user provides explicit amount
            logger.info(
                "Using user-provided stake amount directly",
                user_provided_stake=float(actual_stake_usd),
                displayed_stake=float(displayed_stake_usd)
            )
        else:
            # No explicit amount provided - apply config multiplier (for simulated/demo positions)
            demo_multiplier = config.get("kalshi", {}).get("demo_stake_multiplier", 1.0)
            displayed_stake_usd = actual_stake_usd * Decimal(str(demo_multiplier))
            logger.info(
                "Applying config multiplier to position stake",
                actual_stake=float(actual_stake_usd),
                multiplier=demo_multiplier,
                displayed_stake=float(displayed_stake_usd)
            )
        
        # IMPORTANT: Coverage %, value ratios, and tier ordering are computed from displayed_stake_usd
        # User messaging should clearly label demo scaling when multiplier ≠ 1.0
        logger.info(
            "Calculating tiers with position stake",
            market_id=market_id,
            side=position.side,
            actual_stake_usd=float(actual_stake_usd),
            displayed_stake_usd=float(displayed_stake_usd),
            multiplier=demo_multiplier,
            yes_stake_usd=float(position.yes_stake_usd),
            no_stake_usd=float(position.no_stake_usd),
            user_provided_yes=float(yes_stake_usd) if yes_stake_usd is not None else None,
            user_provided_no=float(no_stake_usd) if no_stake_usd is not None else None
        )
        
        # Calculate tiers using displayed stake (actual stake * multiplier)
        # All tier calculations (coverage %, premiums, payouts, value ratios) use displayed_stake_usd
        tiers = await tier_calculator.calculate_tiers(
            stake_usd=displayed_stake_usd,  # Use displayed stake (actual * multiplier)
            side=position.side,
            event_threshold=canonical_event.threshold_price,
            event_expiry=canonical_event.expiry_date,
            chains=chains,
            spot_price=spot_price_decimal
        )
        
        if not tiers:
            return ProtectionTiersResponse(
                status="unavailable",
                tiers=[],
                message="Could not calculate protection tiers"
            )
        
        # Format response
        tier_responses = [
            ProtectionTierResponse(
                tier=tier.tier_name,
                premium_usd=tier.premium_usd,
                max_payout_usd=tier.max_payout_usd,
                strike_range=tier.strike_range,
                coverage_pct=tier.coverage_pct,
                strikes=[tier.strikes[0], tier.strikes[1]]
            )
            for tier in tiers
        ]
        
        return ProtectionTiersResponse(
            status="available",
            tiers=tier_responses,
            actual_stake_usd=actual_stake_usd,
            displayed_stake_usd=displayed_stake_usd,
            stake_multiplier=demo_multiplier  # Always return multiplier (1.0 when no scaling)
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to get protection tiers", error=str(e), exc_info=True)
        return ProtectionTiersResponse(
            status="unavailable",
            tiers=[],
            message=f"Error: {str(e)}"
        )


@app.post("/kalshi/execute-protection", response_model=ExecuteProtectionResponse)
async def execute_protection(request: ExecuteProtectionRequest):
    """
    Execute a protection trade.
    
    Records hedge exposure and logs net hedging.
    This is the ONLY place where hedge tracking happens.
    """
    try:
        # Check position
        yes_stake = Decimal(str(request.yes_stake_usd)) if request.yes_stake_usd is not None else None
        no_stake = Decimal(str(request.no_stake_usd)) if request.no_stake_usd is not None else None
        
        position = await position_fetcher.fetch_position(
            market_id=request.market_id,
            yes_stake_usd=yes_stake,
            no_stake_usd=no_stake
        )
        
        if not position.eligible or position.side is None:
            return ExecuteProtectionResponse(
                status="error",
                message="Protection only available for pure YES or pure NO positions"
            )
        
        # Parse event
        event_dict = {
            "ticker": request.event_ticker,
            "market_id": request.market_id,
            "threshold_price": request.threshold_price,
            "expected_expiration_time": request.expiry_date
        }
        canonical_event = event_parser.parse(event_dict)
        canonical_event.threshold_price = Decimal(str(request.threshold_price))
        canonical_event.expiry_date = date.fromisoformat(request.expiry_date)
        
        # Get spot price
        try:
            registry = get_exchange_registry()
            deribit = registry.connectors.get('deribit')
            if deribit:
                ticker = await deribit.fetch_ticker('BTC-USD')
                spot_price = float(ticker.get('last', 100000))
            else:
                spot_price = 100000
        except Exception as e:
            logger.warning("Failed to fetch spot price", error=str(e))
            spot_price = 100000
        
        spot_price_decimal = Decimal(str(spot_price))
        
        # Fetch option chains
        cache_key = f"expiry-{canonical_event.expiry_date.isoformat()}"
        async def fetch_chains():
            return await option_chain_service.get_option_chains(
                underlying='BTC',
                expiry_date=canonical_event.expiry_date,
                min_days_to_expiry=None,
                max_days_to_expiry=None
            )
        
        chains = await chain_cache.get(
            cache_key,
            fetch_chains,
            ttl_seconds=config.get("deribit", {}).get("cache_ttl_seconds", 180)
        )
        
        if not chains:
            return ExecuteProtectionResponse(
                status="error",
                message=f"No option chains available for expiry {canonical_event.expiry_date}"
            )
        
        # Calculate tiers to get the selected tier details
        tiers = await tier_calculator.calculate_tiers(
            stake_usd=position.stake_usd,
            side=position.side,
            event_threshold=canonical_event.threshold_price,
            event_expiry=canonical_event.expiry_date,
            chains=chains,
            spot_price=spot_price_decimal
        )
        
        if not tiers:
            return ExecuteProtectionResponse(
                status="error",
                message="Failed to calculate protection tiers"
            )
        
        # Find the selected tier
        selected_tier = None
        for tier in tiers:
            if tier.tier_name == request.tier_name:
                selected_tier = tier
                break
        
        if not selected_tier:
            return ExecuteProtectionResponse(
                status="error",
                message=f"Tier '{request.tier_name}' not found"
            )
        
        # Record hedge exposure (this is the ONLY place hedge tracking happens)
        hedge_tracker = get_hedge_tracker()
        event_key = f"BTC>={canonical_event.threshold_price}@{canonical_event.expiry_date.isoformat()}"
        structure_type = "PUT_SPREAD" if position.side == "YES" else "CALL_SPREAD"
        
        k1, k2 = selected_tier.strikes
        
        hedge_tracker.add_protection(
            event_key=event_key,
            structure_type=structure_type,
            k1=k1,
            k2=k2,
            expiry_date=canonical_event.expiry_date,
            hedge_notional_btc=selected_tier.hedge_notional_btc,
            max_payout_usd=selected_tier.max_payout_usd,
            tier_name=selected_tier.tier_name,
            user_stake_usd=position.stake_usd,
            side=position.side
        )
        
        logger.info(
            "Protection trade executed",
            market_id=request.market_id,
            tier=request.tier_name,
            user_stake_usd=float(position.stake_usd),
            side=position.side
        )
        
        return ExecuteProtectionResponse(
            status="success",
            message=f"Protection trade executed successfully",
            tier_name=selected_tier.tier_name,
            premium_usd=str(selected_tier.premium_usd),
            max_payout_usd=str(selected_tier.max_payout_usd),
            strike_range=selected_tier.strike_range
        )
        
    except Exception as e:
        logger.error("Failed to execute protection trade", error=str(e), exc_info=True)
        return ExecuteProtectionResponse(
            status="error",
            message=f"Failed to execute protection trade: {str(e)}"
        )


# Serve static frontend files AFTER all API routes are registered
# This allows the frontend to be served from the same domain as the API
import os
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

# Get frontend dist directory from environment or use default
frontend_root = os.getenv("KALSHI_DEMO_FRONTEND_ROOT", None)
logger.info(f"KALSHI_DEMO_FRONTEND_ROOT from env: {frontend_root}")

# Try multiple paths in order of preference
candidate_paths = []

if frontend_root:
    # First try: Use environment variable if set
    candidate_paths.append(Path(frontend_root))

# Second try: Absolute path (for Render)
candidate_paths.append(Path("/opt/render/project/src/kalshi_demo_v3/frontend/dist"))

# Third try: Relative to this file (api/main.py -> ../frontend/dist)
current_dir = Path(__file__).parent
candidate_paths.append(current_dir.parent / "frontend" / "dist")

# Fourth try: Relative to current working directory
candidate_paths.append(Path("frontend/dist").resolve())

# Fifth try: Relative to kalshi_demo_v3 directory from cwd
candidate_paths.append(Path("kalshi_demo_v3/frontend/dist").resolve())

frontend_path = None
for candidate in candidate_paths:
    resolved = candidate.resolve() if not candidate.is_absolute() else candidate
    logger.info(f"Trying frontend path: {resolved}, exists: {resolved.exists()}")
    if resolved.exists() and resolved.is_dir():
        frontend_path = resolved
        logger.info(f"✅ Found frontend at: {frontend_path}")
        break

if not frontend_path:
    # None of the paths worked
    frontend_path = Path("/opt/render/project/src/kalshi_demo_v3/frontend/dist")
    logger.warning(f"⚠️ Frontend not found in any candidate path, using default: {frontend_path}")

logger.info(f"Checking frontend at: {frontend_path}, exists: {frontend_path.exists()}, cwd: {os.getcwd()}")
logger.info(f"KALSHI_DEMO_FRONTEND_ROOT env var: {os.getenv('KALSHI_DEMO_FRONTEND_ROOT', 'NOT SET')}")

if frontend_path.exists() and frontend_path.is_dir():
    logger.info(f"Frontend found - setting up static file serving from {frontend_path}")
    
    # Serve static assets (JS, CSS, images, etc.)
    assets_dir = frontend_path / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
        logger.info(f"Mounted assets directory: {assets_dir}")
    
    # CRITICAL: Define root route FIRST, before catch-all route
    # FastAPI matches routes in order, so specific routes must come before catch-all
    @app.get("/", include_in_schema=False)
    async def serve_frontend_root():
        """Serve frontend for root route."""
        index_path = frontend_path / "index.html"
        logger.info(f"🔵 Root route handler called - checking index.html at {index_path}, exists: {index_path.exists()}")
        if index_path.exists():
            logger.info(f"✅ Serving frontend index.html from {index_path}")
            try:
                response = FileResponse(
                    str(index_path),
                    media_type="text/html",
                    headers={"Cache-Control": "no-cache"}
                )
                logger.info(f"✅ FileResponse created successfully")
                return response
            except Exception as e:
                logger.error(f"❌ Error serving index.html: {e}", exc_info=True)
                return {"message": "Kalshi Demo V3 API", "version": "3.0.0", "frontend": "error", "error": str(e)}
        logger.warning(f"❌ Frontend index.html not found at {index_path}")
        return {"message": "Kalshi Demo V3 API", "version": "3.0.0", "frontend": "index_not_found", "frontend_path": str(frontend_path)}
    
    # Serve index.html for all other non-API routes (SPA routing)
    # This must be LAST to avoid catching API routes or root route
    @app.get("/{full_path:path}")
    async def serve_frontend(full_path: str):
        """
        Serve frontend files. If path doesn't exist, serve index.html (for SPA routing).
        """
        # Don't serve root route - that's handled by serve_frontend_root() above
        if full_path == "" or full_path == "/":
            logger.warning("⚠️ Catch-all route intercepted root - this shouldn't happen!")
            index_file = frontend_path / "index.html"
            if index_file.exists():
                return FileResponse(str(index_file), media_type="text/html")
            raise HTTPException(status_code=404, detail="Root route should be handled by serve_frontend_root")
        
        # Don't serve API routes through this handler
        if full_path.startswith(("api/", "events", "hedge", "kalshi", "cache", "health")):
            raise HTTPException(status_code=404, detail="Not found")
        
        # Don't serve assets here - they're handled by the mount above
        if full_path.startswith("assets/"):
            raise HTTPException(status_code=404, detail="Asset not found")
        
        # Try to serve the requested file
        file_path = frontend_path / full_path
        if file_path.exists() and file_path.is_file():
            return FileResponse(str(file_path))
        
        # For SPA routing, serve index.html for all other routes
        index_file = frontend_path / "index.html"
        if index_file.exists():
            return FileResponse(
                str(index_file),
                media_type="text/html",
                headers={"Cache-Control": "no-cache"}
            )
        
        raise HTTPException(status_code=404, detail="Frontend not found")
else:
    logger.warning(f"Frontend directory not found at {frontend_path} - static file serving disabled")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

