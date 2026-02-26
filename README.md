# Kalshi Demo V3

Position-based protection tiers for Kalshi BTC events using Deribit-only pricing.

## Features

- **Position-Based**: Only shows protection for pure YES or pure NO positions
- **Three Tiers**: Light (12%), Standard (24%), Max (36%) coverage
- **Flexible Strike Selection**: Same strikes (scale notional) or improved strikes per tier
- **Monotonicity**: Premiums, payouts, and strikes are at least as favorable for higher tiers
- **Deribit-Only**: Faster performance, institutional-grade options

## Architecture

- `services/kalshi/`: Position fetching and event parsing
- `services/hedging/`: Tier calculation, strike selection, premium calculation
- `services/option_chains/`: Deribit option chain service
- `api/main.py`: FastAPI server with endpoints

## API Endpoints

### `GET /kalshi/position-check`
Check user position for a market.

**Parameters**:
- `market_id`: Kalshi market ID
- `yes_stake_usd` (optional): YES stake for demo/testing
- `no_stake_usd` (optional): NO stake for demo/testing

**Response**:
```json
{
  "eligible": true,
  "side": "YES",
  "stake_usd": 100.0,
  "yes_stake_usd": 100.0,
  "no_stake_usd": 0.0
}
```

### `GET /kalshi/protection-tiers`
Get protection tiers for a market.

**Parameters**:
- `market_id`: Kalshi market ID
- `event_ticker`: Event ticker
- `threshold_price`: Threshold price X
- `expiry_date`: Expiry date (YYYY-MM-DD)
- `yes_stake_usd` (optional): YES stake
- `no_stake_usd` (optional): NO stake
- `spot_price` (optional): BTC spot price

**Response**:
```json
{
  "status": "available",
  "tiers": [
    {
      "tier": "Light Protection",
      "premium_usd": 10.0,
      "max_payout_usd": 12.0,
      "strike_range": "BTC $94,000 – $93,000",
      "coverage_pct": 12.0,
      "strikes": [94000, 93000]
    },
    ...
  ]
}
```

## Configuration

See `configs/v3_config.toml` for:
- Coverage percentages (12%, 24%, 36%)
- Markup (35%)
- Minimum premiums
- Strike selection strategy

## Running

```bash
cd kalshi_demo_v3
python -m api.main
```

Or:
```bash
uvicorn api.main:app --host 0.0.0.0 --port 8000
```

## Differences from V2

1. **Position Model**: Checks actual user positions (YES/NO stakes)
2. **Coverage-Based**: Uses 12%/24%/36% of stake instead of budget multipliers
3. **Flexible Strikes**: Can use same strikes (scale notional) or improve per tier
4. **Deribit-Only**: Removed OKX for faster performance
5. **Monotonicity**: Ensures higher tiers are at least as favorable









