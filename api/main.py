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
                },
                {
                    "event_ticker": "KXBTCMAX150",
                    "market_id": "KXBTCMAX150-25-DEC31",
                    "title": "When will Bitcoin hit $150,000?",
                    "series_ticker": "KXBTCMAX150",
                    "category": "Crypto",
                    "yes_probability": 45.0,
                    "no_probability": 55.0,
                    "yes_percentage": "45.0%",
                    "no_percentage": "55.0%",
                    "volume_24h_usd": "$600,000",
                    "volume_millions": "$600.0K",
                    "settlement_date": "2025-12-31T23:59:59Z",
                    "days_until_settlement": None,
                    "threshold_price": 150000.0,
                    "choices": [
                        {
                            "label": "By Dec 31, 2025",
                            "market_ticker": "KXBTCMAX150-25-DEC31",
                            "event_ticker": "KXBTCMAX150",
                            "price_threshold": 150000.0,
                            "yes_percentage": "45.0%",
                            "no_percentage": "55.0%",
                            "yes_probability": 45.0,
                            "no_probability": 55.0,
                            "volume": 600000,
                            "settlement_date": "2025-12-31T23:59:59Z"
                        },
                        {
                            "label": "By Jan 15, 2026",
                            "market_ticker": "KXBTCMAX150-26-JAN15",
                            "event_ticker": "KXBTCMAX150",
                            "price_threshold": 150000.0,
                            "yes_percentage": "50.0%",
                            "no_percentage": "50.0%",
                            "yes_probability": 50.0,
                            "no_probability": 50.0,
                            "volume": 450000,
                            "settlement_date": "2026-01-15T23:59:59Z"
                        }
                    ],
                    "is_how_event": False,
                    "is_when_event": True
                }
            ]
    
    try:
        # Get Kalshi connector
        registry = get_exchange_registry()
        
        # Initialize Kalshi connector if not already initialized
        kalshi = registry.connectors.get('kalshi')
        if not kalshi:
            logger.info("Initializing Kalshi connector...")
            try:
                kalshi = await registry.initialize_exchange('kalshi')
                logger.info("Kalshi connector initialized successfully")
                
                # Ensure connector is connected
                if not kalshi.is_connected():
                    logger.info("Connecting to Kalshi...")
                    connected = await kalshi.connect()
                    if not connected:
                        logger.error("Failed to connect to Kalshi")
                        kalshi = None
                    else:
                        logger.info("Connected to Kalshi successfully")
            except Exception as e:
                logger.error(f"Failed to initialize Kalshi connector: {e}", exc_info=True)
                kalshi = None
        
        if not kalshi:
            # Fallback to sample data if Kalshi connector unavailable
            logger.error("Kalshi connector not available, using sample data")
            sample_events = get_sample_events()
            return {
                "status": "success",
                "count": len(sample_events[:limit]),
                "events": sample_events[:limit]
            }
        
        # Verify connector is connected
        if not kalshi.is_connected():
            logger.warning("Kalshi connector not connected, attempting to connect...")
            try:
                await kalshi.connect()
            except Exception as e:
                logger.error(f"Failed to connect to Kalshi: {e}", exc_info=True)
                sample_events = get_sample_events()
                return {
                    "status": "success",
                    "count": len(sample_events[:limit]),
                    "events": sample_events[:limit]
                }
        
        # Fetch BTC events from Kalshi
        logger.info("Fetching BTC events from Kalshi API...")
        try:
            # Fetch multiple series tickers to get diverse event types
            # Known series tickers for different BTC event types:
            # - KXBTC2025100: "Will Bitcoin be above $100,000"
            # - KXBTCMAXY: "How high will Bitcoin get this year"
            # - KXBTCMINY: "How low will Bitcoin get this year"
            # - KXBTCMAX150: "When will Bitcoin hit $150,000"
            # - KXBTC: "Bitcoin price range" (less interesting, but we'll filter these out)
            
            all_markets = []
            series_tickers_to_fetch = ['KXBTC2025100', 'KXBTCMAXY', 'KXBTCMINY', 'KXBTCMAX150', 'KXBTC']
            
            for series_ticker in series_tickers_to_fetch:
                try:
                    markets = await kalshi.fetch_markets(
                        category=None,
                        ticker_prefix=series_ticker,
                        limit=100,
                        max_pages=2  # Fetch 2 pages per series
                    )
                    if markets:
                        all_markets.extend(markets)
                        logger.info(f"Fetched {len(markets)} markets for series {series_ticker}")
                except Exception as e:
                    logger.warning(f"Failed to fetch markets for series {series_ticker}: {e}")
            
            raw_markets = all_markets
            
            # Filter out "price range" markets - prioritize other event types
            if raw_markets:
                # First, separate price range from other markets
                price_range_markets = [m for m in raw_markets if 'price range' in (m.get('title', '') or '').lower()]
                other_markets = [m for m in raw_markets if 'price range' not in (m.get('title', '') or '').lower()]
                
                logger.info(f"Found {len(other_markets)} non-price-range markets and {len(price_range_markets)} price range markets")
                
                # Use other markets if available, otherwise fall back to price range
                if other_markets:
                    raw_markets = other_markets
                    logger.info(f"Using {len(raw_markets)} non-price-range markets")
                else:
                    raw_markets = price_range_markets
                    logger.info(f"Only price range markets available, using {len(raw_markets)} markets")
            
            logger.info(f"Successfully fetched {len(raw_markets) if raw_markets else 0} markets from Kalshi")
            
            # Log sample market data for debugging
            if raw_markets and len(raw_markets) > 0:
                sample = raw_markets[0]
                logger.info(f"Sample market from Kalshi: ticker={sample.get('ticker')}, title={sample.get('title', 'N/A')[:50]}, category={sample.get('category', 'N/A')}")
        except Exception as e:
            logger.error(f"Failed to fetch markets from Kalshi: {e}", exc_info=True)
            sample_events = get_sample_events()
            return {
                "status": "success",
                "count": len(sample_events[:limit]),
                "events": sample_events[:limit]
            }
        
        if not raw_markets:
            logger.warning("No markets returned from Kalshi, using sample data")
            sample_events = get_sample_events()
            return {
                "status": "success",
                "count": len(sample_events[:limit]),
                "events": sample_events[:limit]
            }
        
        # Helper function to extract volume from market data
        def get_volume(market):
            """Extract volume from market data, handling different field names."""
            # Try multiple field names - Kalshi API might use different names
            # Check liquidity_dollars first (common Kalshi field)
            volume = (market.get('liquidity_dollars') or
                     market.get('liquidity') or
                     market.get('volume') or 
                     market.get('volume_24h') or 
                     market.get('volume_24h_usd') or 
                     market.get('total_volume') or
                     market.get('volume_usd') or
                     0)
            
            if isinstance(volume, str):
                # Remove $ and commas, then parse
                volume = float(volume.replace('$', '').replace(',', '')) if volume else 0
            elif volume is None:
                volume = 0
            
            return float(volume) if volume else 0
        
        # Helper function to extract yes/no prices and convert to percentages
        def get_prices(market):
            """Extract yes/no prices and convert to percentages."""
            # Kalshi API fields: 
            # - last_price (YES in cents 0-100), last_price_dollars (YES in dollars 0-1)
            # - no_ask/no_bid (NO in cents 0-100), no_ask_dollars/no_bid_dollars (NO in dollars 0-1)
            # - yes_ask/yes_bid (YES in cents 0-100)
            
            # Try last_price first (most recent trade)
            yes_price_raw = market.get('last_price')
            if yes_price_raw is None or float(yes_price_raw) == 0:
                # If last_price is 0 or missing, try last_price_dollars
                yes_price_dollars = market.get('last_price_dollars')
                if yes_price_dollars and float(yes_price_dollars) > 0:
                    # Convert dollars to cents: $0.65 = 65 cents
                    yes_price_raw = float(yes_price_dollars) * 100
                else:
                    # Try yes_ask/yes_bid as fallback
                    yes_ask = market.get('yes_ask')
                    yes_bid = market.get('yes_bid')
                    if yes_ask and float(yes_ask) > 0:
                        yes_price_raw = yes_ask
                    elif yes_bid and float(yes_bid) > 0:
                        yes_price_raw = yes_bid
            
            # Try no_ask/no_bid (NO prices)
            no_price_raw = market.get('no_ask')
            if no_price_raw is None or float(no_price_raw) == 0:
                no_bid = market.get('no_bid')
                if no_bid and float(no_bid) > 0:
                    no_price_raw = no_bid
                else:
                    # Try no_ask_dollars/no_bid_dollars
                    no_ask_dollars = market.get('no_ask_dollars')
                    if no_ask_dollars and float(no_ask_dollars) > 0:
                        no_price_raw = float(no_ask_dollars) * 100
                    else:
                        no_bid_dollars = market.get('no_bid_dollars')
                        if no_bid_dollars and float(no_bid_dollars) > 0:
                            no_price_raw = float(no_bid_dollars) * 100
            
            yes_pct = None
            no_pct = None
            
            # Extract YES price
            if yes_price_raw is not None:
                try:
                    yes_val = float(yes_price_raw)
                    # Kalshi API returns prices in cents (0-100)
                    # If value > 1, it's in cents format, divide by 100 to get probability
                    # If value <= 1, it's already a probability (0-1)
                    if yes_val > 1:
                        yes_pct = yes_val / 100.0
                    else:
                        yes_pct = yes_val
                except (ValueError, TypeError):
                    pass
            
            # Extract NO price
            if no_price_raw is not None:
                try:
                    no_val = float(no_price_raw)
                    # Kalshi API returns prices in cents (0-100)
                    if no_val > 1:
                        no_pct = no_val / 100.0
                    else:
                        no_pct = no_val
                except (ValueError, TypeError):
                    pass
            
            # If we have YES but not NO, calculate NO from YES
            if yes_pct is not None and no_pct is None:
                no_pct = 1.0 - yes_pct
            # If we have NO but not YES, calculate YES from NO
            elif no_pct is not None and yes_pct is None:
                yes_pct = 1.0 - no_pct
            # If we have both, they should sum to 1.0 (but normalize just in case)
            elif yes_pct is not None and no_pct is not None:
                # Normalize to ensure they sum to 1.0
                total = yes_pct + no_pct
                if total > 0:
                    yes_pct = yes_pct / total
                    no_pct = no_pct / total
            # If we have neither, default to 50/50
            elif yes_pct is None and no_pct is None:
                yes_pct = 0.5
                no_pct = 0.5
            
            # Normalize to ensure they sum to 1.0
            total = yes_pct + no_pct
            if total > 0:
                yes_pct = yes_pct / total
                no_pct = no_pct / total
            else:
                yes_pct = 0.5
                no_pct = 0.5
            
            return yes_pct * 100, no_pct * 100
        
        # Helper function to format volume
        def format_volume(vol):
            """Format volume as currency string."""
            if vol >= 1000000:
                return f"${vol/1000000:.1f}M"
            elif vol >= 1000:
                return f"${vol/1000:.1f}K"
            else:
                return f"${vol:.0f}"
        
        # Process markets and group by series for "when will" and "how" events
        when_events_by_series = defaultdict(list)
        how_events_by_series = defaultdict(list)
        regular_events = []
        
        # First pass: categorize markets and check if we have diverse types
        price_range_markets = []
        for market in raw_markets:
            ticker = market.get('ticker') or market.get('event_ticker') or market.get('market_id', '')
            title = market.get('title') or market.get('event_title', '')
            
            if 'price range' in title.lower():
                price_range_markets.append(market)
        
        # Check if we have non-price-range markets
        has_diverse_markets = len(price_range_markets) < len(raw_markets)
        logger.info(f"Market analysis: {len(raw_markets)} total, {len(price_range_markets)} price range, has_diverse={has_diverse_markets}")
        
        # Process markets
        for market in raw_markets:
            ticker = market.get('ticker') or market.get('event_ticker') or market.get('market_id', '')
            series_ticker = ticker.split('-')[0] if '-' in ticker else ticker
            title = market.get('title') or market.get('event_title', '')
            
            # Skip "price range" markets only if we have other types available
            # If all markets are "price range", we'll use them (they're still real Kalshi data)
            if 'price range' in title.lower() and has_diverse_markets:
                continue
            
            # Check if this is a "when will" event
            is_when_event = 'when will' in title.lower() or ('when' in title.lower() and 'hit' in title.lower())
            
            # Check if this is a "how high/low" event
            is_how_event = 'how high' in title.lower() or 'how low' in title.lower()
            
            volume = get_volume(market)
            yes_pct, no_pct = get_prices(market)
            
            # If prices are invalid (0/100 or 100/0), try to fetch ticker data for this market
            # This handles cases where last_price=0 but market is still active
            if (yes_pct == 0.0 and no_pct == 100.0) or (yes_pct == 100.0 and no_pct == 0.0) or (yes_pct == 50.0 and no_pct == 50.0):
                try:
                    ticker_data = await kalshi.fetch_ticker(ticker)
                    if ticker_data:
                        # Update volume from ticker if available
                        ticker_volume = float(ticker_data.get('volume_24h', 0))
                        if ticker_volume > volume:
                            volume = ticker_volume
                        
                        # Update prices from ticker if available
                        ticker_yes = float(ticker_data.get('yes_price', 0))
                        ticker_no = float(ticker_data.get('no_price', 0))
                        if ticker_yes > 0 and ticker_no > 0:
                            yes_pct = ticker_yes * 100
                            no_pct = ticker_no * 100
                        elif ticker_yes > 0:
                            yes_pct = ticker_yes * 100
                            no_pct = (1.0 - ticker_yes) * 100
                        elif ticker_no > 0:
                            no_pct = ticker_no * 100
                            yes_pct = (1.0 - ticker_no) * 100
                except Exception as e:
                    logger.debug(f"Could not fetch ticker for {ticker}: {e}")
            
            # Skip markets with invalid prices (0/100 or 100/0) - likely closed/settled markets
            # But allow them if they're the only markets we have (real data is better than sample)
            if (yes_pct == 0.0 and no_pct == 100.0) or (yes_pct == 100.0 and no_pct == 0.0):
                # Only skip if we have other valid markets
                if len(regular_events) + len(when_events_by_series) + len(how_events_by_series) > 0:
                    logger.debug(f"Skipping market {ticker} - invalid prices (likely closed/settled)")
                    continue
                else:
                    # Use default 50/50 if this is the only market type available
                    logger.info(f"Using market {ticker} with invalid prices (only type available) - defaulting to 50/50")
                    yes_pct = 50.0
                    no_pct = 50.0
            
            # Log first market for debugging
            if len(regular_events) == 0 and len(when_events_by_series) == 0 and len(how_events_by_series) == 0:
                logger.info(f"Sample market data fields: {list(market.keys())[:20]}")
                logger.info(f"Sample market volume: {volume}, yes_pct: {yes_pct}, no_pct: {no_pct}")
                logger.info(f"Sample market ticker: {ticker}, title: {title}")
                logger.info(f"Sample market raw values: last_price={market.get('last_price')}, last_price_dollars={market.get('last_price_dollars')}, liquidity_dollars={market.get('liquidity_dollars')}, no_ask={market.get('no_ask')}, no_ask_dollars={market.get('no_ask_dollars')}")
            
            # Extract threshold price from title or ticker
            threshold_price = None
            import re
            # First try title (for "Will Bitcoin be above $100,000" type events)
            price_match = re.search(r'\$([\d,]+(?:\.\d+)?)', title)
            if price_match:
                threshold_price = float(price_match.group(1).replace(',', ''))
            else:
                # For "how high/low" events, price is in ticker format: KXBTCMAXY-25-DEC31-249999.99
                # Extract the last number after the last dash
                ticker_parts = ticker.split('-')
                if len(ticker_parts) > 0:
                    try:
                        # Last part should be the threshold price
                        threshold_price = float(ticker_parts[-1])
                    except (ValueError, IndexError):
                        pass
            
            # Extract settlement date
            settlement_date = market.get('expected_expiration_time') or market.get('settlement_date') or market.get('expiration_time')
            
            # Filter out events with settlement dates too far in the future (> 1 year from now)
            if settlement_date:
                try:
                    if isinstance(settlement_date, str):
                        dt = datetime.fromisoformat(settlement_date.replace('Z', '+00:00'))
                    else:
                        dt = settlement_date
                    # Check if settlement is more than 1 year from now
                    one_year_from_now = datetime.now(timezone.utc) + timedelta(days=365)
                    if dt > one_year_from_now:
                        logger.debug(f"Skipping market {ticker} - settlement date {settlement_date} is too far in the future")
                        continue
                except Exception as e:
                    logger.debug(f"Could not parse settlement date {settlement_date}: {e}")
            
            market_data = {
                'ticker': ticker,
                'market_id': market.get('market_id') or ticker,
                'title': title,
                'series_ticker': series_ticker,
                'volume': volume,
                'yes_probability': yes_pct,
                'no_probability': no_pct,
                'yes_percentage': f"{yes_pct:.1f}%",
                'no_percentage': f"{no_pct:.1f}%",
                'settlement_date': settlement_date,
                'threshold_price': threshold_price,
                'raw_market': market
            }
            
            if is_when_event:
                when_events_by_series[series_ticker].append(market_data)
            elif is_how_event:
                how_events_by_series[series_ticker].append(market_data)
            else:
                regular_events.append(market_data)
        
        # Process "when will" events - group by series and show top 2 by volume
        when_events = []
        for series_ticker, markets in when_events_by_series.items():
            # Calculate total volume across ALL markets in series (not just displayed ones)
            total_volume_all = sum(m['volume'] for m in markets)
            
            # Sort by date first (earliest first), then by volume descending
            # This ensures we show dates in chronological order
            def get_sort_date(mkt):
                """Extract date for sorting."""
                if not mkt['settlement_date']:
                    return datetime.max
                try:
                    return datetime.fromisoformat(mkt['settlement_date'].replace('Z', '+00:00'))
                except:
                    return datetime.max
            
            # Sort by date, then take top 2 by volume
            sorted_by_date = sorted(markets, key=get_sort_date)
            # From date-sorted list, take top 2 by volume
            sorted_markets = sorted(sorted_by_date, key=lambda x: x['volume'], reverse=True)[:2]
            
            # Check if all markets have the same date
            unique_dates = set(get_sort_date(m) for m in markets)
            
            # Ensure we have markets with different dates - if top 2 have same date, get next one
            if len(sorted_markets) >= 2:
                date1 = get_sort_date(sorted_markets[0])
                date2 = get_sort_date(sorted_markets[1])
                if date1 == date2:
                    # Check if ANY markets have different dates
                    if len(unique_dates) == 1:
                        # All markets have same date - show only top 1 to avoid duplicate labels
                        sorted_markets = sorted_markets[:1]
                        logger.info(f"All markets for {series_ticker} have same date ({date1}), showing single choice")
                    else:
                        # Find next market with different date
                        for mkt in sorted_by_date:
                            mkt_date = get_sort_date(mkt)
                            if mkt_date != date1 and mkt not in sorted_markets:
                                sorted_markets[1] = mkt
                                break
            
            # Re-sort the selected markets by date to show in chronological order
            sorted_markets = sorted(sorted_markets, key=get_sort_date)
            
            if sorted_markets:
                # Use first market (earliest date) as base event
                base_market = sorted_markets[0]
                
                # Create choices from selected markets (top 2 by volume, sorted by date)
                choices = []
                for mkt in sorted_markets:
                    # Extract date from settlement_date for label - match Kalshi format "Before [Month Year]"
                    date_label = None
                    if mkt['settlement_date']:
                        try:
                            if isinstance(mkt['settlement_date'], str):
                                dt = datetime.fromisoformat(mkt['settlement_date'].replace('Z', '+00:00'))
                            else:
                                dt = mkt['settlement_date']
                            # Match Kalshi format: "Before June 2026" or "Before May 2026"
                            date_label = dt.strftime("%B %Y")  # "June 2026" format
                        except Exception as e:
                            # Fallback: try to extract month/year from string
                            date_str = mkt['settlement_date'][:10] if len(mkt['settlement_date']) >= 10 else mkt['settlement_date']
                            try:
                                dt = datetime.strptime(date_str, '%Y-%m-%d')
                                date_label = dt.strftime("%B %Y")
                            except:
                                # Last resort: try to extract from title or ticker
                                logger.warning(f"Could not parse settlement date {mkt['settlement_date']}: {e}")
                                date_label = date_str[:7] if len(date_str) >= 7 else date_str
                    
                    if not date_label:
                        # Skip this choice if we can't determine the date
                        logger.warning(f"Skipping choice for market {mkt['ticker']} - no valid date")
                        continue
                    
                    choices.append({
                        'label': f"Before {date_label}",
                        'market_ticker': mkt['ticker'],
                        'event_ticker': series_ticker,
                        'price_threshold': mkt['threshold_price'],
                        'yes_percentage': mkt['yes_percentage'],
                        'no_percentage': mkt['no_percentage'],
                        'yes_probability': mkt['yes_probability'],
                        'no_probability': mkt['no_probability'],
                        'volume': mkt['volume'],
                        'settlement_date': mkt['settlement_date']
                    })
                
                # Use total volume across ALL markets in series (not just displayed ones)
                # This represents the total trading volume for the entire "when will" event
                total_volume = total_volume_all
                
                # Log for debugging probability issues
                if len(choices) >= 2:
                    logger.info(
                        f"When will event probabilities - {series_ticker}",
                        choice1_date=choices[0]['settlement_date'],
                        choice1_prob=choices[0]['yes_probability'],
                        choice2_date=choices[1]['settlement_date'],
                        choice2_prob=choices[1]['yes_probability'],
                        total_markets=len(markets),
                        displayed_markets=len(sorted_markets),
                        total_volume=total_volume
                    )
                
                when_events.append({
                    'event_ticker': series_ticker,
                    'market_id': base_market['market_id'],
                    'title': base_market['title'],
                    'series_ticker': series_ticker,
                    'category': 'Crypto',
                    'yes_probability': base_market['yes_probability'],
                    'no_probability': base_market['no_probability'],
                    'yes_percentage': base_market['yes_percentage'],
                    'no_percentage': base_market['no_percentage'],
                    'volume_24h_usd': f"${total_volume:,.0f}",
                    'volume_millions': format_volume(total_volume),
                    'settlement_date': base_market['settlement_date'],
                    'threshold_price': base_market['threshold_price'],
                    'choices': choices,
                    'is_how_event': False,
                    'is_when_event': True
                })
        
        # Process "how" events (how high/how low) - group by series and show top 2 with price diversity
        how_events = []
        for series_ticker, markets in how_events_by_series.items():
            # Calculate total volume across ALL markets in series (not just displayed ones)
            total_volume_all = sum(m['volume'] for m in markets)
            
            # Helper function to select markets with balanced price diversity
            def select_diverse_markets(markets_list, min_price_diff_pct=0.25, max_price_diff_pct=0.75, ideal_price_diff_pct=0.50):
                """
                Select 2 markets with balanced price difference while maintaining good volume.
                
                Strategy:
                1. Filter to markets with volume above 10% of total volume (or top 50% if many markets)
                2. From filtered set, find pair with price difference in optimal range (50-100%)
                3. Prefer pairs closer to ideal difference (default 75%)
                4. Ensure minimum price difference (default 25% of lower threshold)
                5. Fallback to top 2 by volume if no balanced pair found
                """
                if len(markets_list) < 2:
                    return markets_list
                
                # Filter markets with valid threshold prices
                valid_markets = [m for m in markets_list if m.get('threshold_price') is not None]
                if len(valid_markets) < 2:
                    # Fallback: use all markets if not enough have thresholds
                    valid_markets = markets_list
                
                # Calculate volume threshold (top 50% or markets with >10% of total volume)
                total_vol = sum(m['volume'] for m in valid_markets)
                if len(valid_markets) > 4:
                    # For many markets, use top 50% by volume
                    vol_sorted = sorted(valid_markets, key=lambda x: x['volume'], reverse=True)
                    vol_threshold = vol_sorted[len(vol_sorted) // 2]['volume']
                    filtered = [m for m in valid_markets if m['volume'] >= vol_threshold]
                else:
                    # For few markets, use markets with >10% of total volume
                    min_vol = total_vol * 0.1
                    filtered = [m for m in valid_markets if m['volume'] >= min_vol]
                
                # If filtering removed too many, use top markets by volume
                if len(filtered) < 2:
                    filtered = sorted(valid_markets, key=lambda x: x['volume'], reverse=True)[:min(8, len(valid_markets))]
                
                # Find pair with balanced price difference (prefer 50-100% range)
                best_pair = None
                best_score = 0
                
                for i, m1 in enumerate(filtered):
                    for m2 in filtered[i+1:]:
                        thresh1 = m1.get('threshold_price', 0)
                        thresh2 = m2.get('threshold_price', 0)
                        if thresh1 == 0 or thresh2 == 0:
                            continue
                        
                        low_thresh = min(thresh1, thresh2)
                        high_thresh = max(thresh1, thresh2)
                        diff_pct = (high_thresh - low_thresh) / low_thresh
                        
                        # Check if difference is in acceptable range
                        if diff_pct >= min_price_diff_pct and diff_pct <= max_price_diff_pct:
                            # Score: combine volume with preference for ideal difference
                            combined_vol = m1['volume'] + m2['volume']
                            # Prefer pairs closer to ideal difference (e.g., 75%)
                            diff_score = 1.0 - abs(diff_pct - ideal_price_diff_pct) / ideal_price_diff_pct
                            # Weight: 70% volume, 30% difference quality
                            score = (combined_vol * 0.7) + (diff_score * combined_vol * 0.3)
                            
                            if score > best_score:
                                best_score = score
                                best_pair = (m1, m2)
                
                # If found balanced pair, return it
                if best_pair:
                    return list(best_pair)
                
                # Fallback: if no balanced pair, try to find any pair with minimum difference
                best_pair = None
                max_diff = 0
                for i, m1 in enumerate(filtered):
                    for m2 in filtered[i+1:]:
                        thresh1 = m1.get('threshold_price', 0)
                        thresh2 = m2.get('threshold_price', 0)
                        if thresh1 == 0 or thresh2 == 0:
                            continue
                        
                        diff = abs(thresh1 - thresh2)
                        min_thresh = min(thresh1, thresh2)
                        
                        if min_thresh > 0 and diff >= min_thresh * min_price_diff_pct:
                            if diff > max_diff:
                                max_diff = diff
                                best_pair = (m1, m2)
                
                if best_pair:
                    return list(best_pair)
                
                # Final fallback: return top 2 by volume
                return sorted(valid_markets, key=lambda x: x['volume'], reverse=True)[:2]
            
            # Select markets with price diversity
            sorted_markets = select_diverse_markets(markets)
            
            # Sort selected markets by threshold price (ascending) to ensure consistent order
            if sorted_markets:
                sorted_markets = sorted(sorted_markets, key=lambda x: x.get('threshold_price', 0))
            
            if sorted_markets:
                base_market = sorted_markets[0]
                choices = []
                for mkt in sorted_markets:
                    # Extract price threshold for label
                    price_str = f"${mkt['threshold_price']:,.0f}" if mkt['threshold_price'] else "Unknown"
                    if 'how high' in base_market['title'].lower():
                        label = f"{price_str} or above"
                    else:
                        label = f"Below {price_str}"
                    
                    choices.append({
                        'label': label,
                        'market_ticker': mkt['ticker'],
                        'event_ticker': series_ticker,
                        'price_threshold': mkt['threshold_price'],
                        'yes_percentage': mkt['yes_percentage'],
                        'no_percentage': mkt['no_percentage'],
                        'yes_probability': mkt['yes_probability'],
                        'no_probability': mkt['no_probability'],
                        'volume': mkt['volume']
                    })
                
                # Use total volume across all markets in series
                total_volume = total_volume_all
                
                how_events.append({
                    'event_ticker': series_ticker,
                    'market_id': base_market['market_id'],
                    'title': base_market['title'],
                    'series_ticker': series_ticker,
                    'category': 'Crypto',
                    'yes_probability': base_market['yes_probability'],
                    'no_probability': base_market['no_probability'],
                    'yes_percentage': base_market['yes_percentage'],
                    'no_percentage': base_market['no_percentage'],
                    'volume_24h_usd': f"${total_volume:,.0f}",
                    'volume_millions': format_volume(total_volume),
                    'settlement_date': base_market['settlement_date'],
                    'threshold_price': base_market['threshold_price'],
                    'choices': choices,
                    'is_how_event': True,
                    'is_when_event': False
                })
        
        # Process regular events (not "how" or "when")
        simple_events = []
        for event in regular_events:
            title_lower = event['title'].lower()
            if 'how high' not in title_lower and 'how low' not in title_lower and 'when will' not in title_lower:
                simple_events.append({
                    'event_ticker': event['ticker'],
                    'market_id': event['market_id'],
                    'title': event['title'],
                    'series_ticker': event['series_ticker'],
                    'category': 'Crypto',
                    'yes_probability': event['yes_probability'],
                    'no_probability': event['no_probability'],
                    'yes_percentage': event['yes_percentage'],
                    'no_percentage': event['no_percentage'],
                    'volume_24h_usd': f"${event['volume']:,.0f}",
                    'volume_millions': format_volume(event['volume']),
                    'settlement_date': event['settlement_date'],
                    'threshold_price': event['threshold_price'],
                    'choices': [],
                    'is_how_event': False,
                    'is_when_event': False
                })
        
        # Combine all events and sort by total volume
        all_events = simple_events + how_events + when_events
        
        logger.info(f"Event counts - simple: {len(simple_events)}, how: {len(how_events)}, when: {len(when_events)}, total: {len(all_events)}")
        
        # If we filtered out all events, log but don't fall back to sample data
        # Instead, we should have included "price range" markets if they were the only type
        if len(all_events) == 0:
            logger.warning("No events after filtering - this shouldn't happen if filtering logic is correct")
            logger.warning(f"regular_events count: {len(regular_events)}, when_events_by_series count: {sum(len(v) for v in when_events_by_series.values())}, how_events_by_series count: {sum(len(v) for v in how_events_by_series.values())}")
        
        # Sort by volume (extract from volume_24h_usd string)
        def get_sort_volume(event):
            vol_str = event.get('volume_24h_usd', '$0').replace('$', '').replace(',', '')
            try:
                return float(vol_str)
            except:
                return 0
        
        all_events.sort(key=get_sort_volume, reverse=True)
        
        # Limit results
        events = all_events[:limit]
        
        logger.info(f"Returning {len(events)} events from Kalshi")
        
        return {
            "status": "success",
            "count": len(events),
            "events": events
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to fetch events from Kalshi: {e}", exc_info=True)
        # Fallback to sample data on any error
        logger.warning("Falling back to sample data due to error")
        try:
            sample_events = get_sample_events()
            return {
                "status": "success",
                "count": len(sample_events[:limit]),
                "events": sample_events[:limit]
            }
        except:
            # If even sample data fails, return empty list
            return {
                "status": "success",
                "count": 0,
                "events": []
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
        event_dict = {
            "ticker": event_ticker,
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

