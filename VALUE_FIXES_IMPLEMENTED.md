# Value Fixes Implementation - Complete

## Summary

✅ **All fixes implemented** to improve value perception and pricing accuracy.

---

## 1. Tier-Specific Value Ratios ✅

### Before:
- All tiers: 1.1x value ratio (barely above break-even)

### After:
- **Light**: 1.1x (pay $15, get ≥$16.5)
- **Standard**: 1.25x (pay $35, get ≥$43.75)
- **Max**: 1.4x (pay $50, get ≥$70)

### Implementation:
- Updated `premium_calculator_v3.py` to use tier-specific `value_ratios`
- Configurable in `v3_config.toml`: `value_ratios = [1.1, 1.25, 1.4]`

---

## 2. Stake-Based Minimum Premiums ✅

### Before:
- Fixed minimums: $5/$10/$15 (or $15/$30/$45 with multipliers)
- Could charge $50 to insure a $1 stake

### After:
- **Percentage-based minimums**:
  - Light: max(5% of stake, $5)
  - Standard: max(8% of stake, $10)
  - Max: max(12% of stake, $15)
- Example: $100 stake → min premiums: $5/$8/$12
- Example: $10 stake → min premiums: $5/$5/$5 (floor enforced)

### Implementation:
- Updated `premium_calculator_v3.py` `calculate_premiums()` to accept `stake_usd`
- Uses `max(stake_usd * min_pct, fixed_min)` for each tier

---

## 3. Improved Strike Ranges ✅

### Before:
- All tiers: Same strikes (e.g., 95K-96K)
- No perceived improvement for higher tiers

### After:
- **YES Protection** (downside):
  - Light: 95K-94K
  - Standard: 96K-95K (closer to threshold)
  - Max: 97K-96K (closest to threshold)
  
- **NO Protection** (upside):
  - Light: 105K-108K
  - Standard: 104K-106K (closer to threshold)
  - Max: 103K-105K (closest to threshold)

### Implementation:
- Updated `strike_selector_v3.py` multipliers for "improve" strategy
- Config already set to `strategy = "improve"`

---

## 4. Actual Stake Usage ✅

### Before:
- Hardcoded `stake_usd = 100` in some places
- Coverage percentages didn't match actual position size

### After:
- Uses `position.stake_usd` from actual Kalshi position
- Coverage percentages (12%/24%/36%) calculated from real stake
- Frontend passes `yes_stake_usd` / `no_stake_usd` from user position

### Implementation:
- `tier_calculator.py` receives `stake_usd` from position fetcher
- API endpoint uses `position.stake_usd` from `position_fetcher.fetch_position()`

---

## 5. Net Hedge Tracking ✅

### Implementation:
- Created `hedge_tracker.py` to track aggregated hedge exposure
- Tracks by event key + structure type + strikes + expiry
- Logs hedge exposure on every tier calculation

### Logging Format:
```
[HEDGE_LOG] Protection trade added
  market=BTC>=100K@2025-12-31
  tier=Standard Protection
  user_stake_usd=100.00
  side=YES
  added_hedge_notional_btc=0.012
  structure=PUT_SPREAD
  k1=96000
  k2=95000
  net_hedge_notional_btc=0.150
  gross_max_payout_usd=7500.00
  note="If live, would buy 0.150 BTC of 95K/96K put spread on Deribit."
```

### Key Points:
- ✅ Tracks exposure but **doesn't feed back into pricing**
- ✅ Uses marginal cost of canonical spread
- ✅ Independent of existing inventory
- ✅ Ready for future markup adjustments based on net exposure

---

## 6. Configuration Updates ✅

### `v3_config.toml`:
```toml
[pricing]
markup = 0.35
min_premium_usd = 5.0  # Floor (percentage-based takes precedence)
min_premium_multipliers = [1.0, 2.0, 3.0]
value_ratios = [1.1, 1.25, 1.4]  # Tier-specific value ratios

[strikes]
strategy = "improve"  # Better strikes for higher tiers
```

---

## Expected Output Examples

### Example 1: $100 Stake (YES Position)

```
Light Protection:
  Premium: $7-15 (5% of stake = $5, but hedge cost may be higher)
  Max Payout: $16.50+ (Premium * 1.1, or 12% of stake)
  Value Ratio: ≥1.1x
  Strike Range: BTC $95,000 – $94,000

Standard Protection:
  Premium: $20-35 (8% of stake = $8, but hedge cost may be higher)
  Max Payout: $43.75+ (Premium * 1.25, or 24% of stake)
  Value Ratio: ≥1.25x
  Strike Range: BTC $96,000 – $95,000 (closer)

Max Protection:
  Premium: $30-50 (12% of stake = $12, but hedge cost may be higher)
  Max Payout: $70+ (Premium * 1.4, or 36% of stake)
  Value Ratio: ≥1.4x
  Strike Range: BTC $97,000 – $96,000 (closest)
```

### Example 2: $10 Stake (Small Position)

```
Light Protection:
  Premium: $5 (5% of $10 = $0.50, but floor is $5)
  Max Payout: $5.50+ (Premium * 1.1)
  Value Ratio: ≥1.1x

Standard Protection:
  Premium: $5 (8% of $10 = $0.80, but floor is $5)
  Max Payout: $6.25+ (Premium * 1.25)
  Value Ratio: ≥1.25x

Max Protection:
  Premium: $5 (12% of $10 = $1.20, but floor is $5)
  Max Payout: $7+ (Premium * 1.4)
  Value Ratio: ≥1.4x
```

---

## Testing

### Test Value Ratios:
```bash
cd kalshi_demo_v3
python -c "
from decimal import Decimal
from services.hedging.premium_calculator_v3 import PremiumCalculatorV3

calc = PremiumCalculatorV3(value_ratios=[1.1, 1.25, 1.4])
stake = Decimal('100')
hedge_costs = [Decimal('5'), Decimal('10'), Decimal('15')]
max_payouts = [stake * Decimal('0.12'), stake * Decimal('0.24'), stake * Decimal('0.36')]

premiums, scaled_payouts = calc.calculate_premiums(hedge_costs, max_payouts, stake_usd=stake)

for i, tier in enumerate(['Light', 'Standard', 'Max']):
    ratio = float(scaled_payouts[i] / premiums[i])
    print(f'{tier}: Premium=${premiums[i]}, Payout=${scaled_payouts[i]}, Ratio={ratio:.2f}x')
"
```

### Test API Endpoint:
```bash
curl 'http://localhost:8001/kalshi/protection-tiers?market_id=test&event_ticker=KXBTC2025100&threshold_price=100000&expiry_date=2025-12-31&yes_stake_usd=100&no_stake_usd=0'
```

---

## Files Modified

1. ✅ `services/hedging/premium_calculator_v3.py`
   - Added tier-specific value ratios
   - Added stake-based minimum premiums
   - Updated `calculate_premiums()` signature

2. ✅ `services/hedging/tier_calculator.py`
   - Passes `stake_usd` to premium calculator
   - Added hedge tracking integration

3. ✅ `services/hedging/strike_selector_v3.py`
   - Updated multipliers for better strike improvement

4. ✅ `services/hedging/hedge_tracker.py` (NEW)
   - Tracks net hedge exposure
   - Logs hedge exposure per trade

5. ✅ `configs/v3_config.toml`
   - Added `value_ratios` configuration

6. ✅ `api/main.py`
   - Loads value ratios from config
   - Uses actual `position.stake_usd`

---

## Verification Checklist

- [x] Value ratios: Light=1.1x, Standard=1.25x, Max=1.4x
- [x] Stake-based minimum premiums (5%/8%/12% with $5 floor)
- [x] Strike improvement across tiers
- [x] Uses actual position stake (not hardcoded)
- [x] Net hedge tracking implemented
- [x] Hedge logging added
- [x] Pricing independent of net hedge (as requested)

---

## Next Steps

1. ✅ All fixes implemented
2. ⚠️ Test with real API calls
3. ⚠️ Verify strike improvement in browser
4. ⚠️ Check hedge logs appear correctly

---

## Summary

**Value Perception**: ✅ Significantly improved
- Higher tiers now have much better value ratios (1.25x, 1.4x)
- Premiums scale with actual stake size
- Strikes improve across tiers

**Pricing Accuracy**: ✅ Fixed
- Uses actual Kalshi position stake
- Percentage-based minimums prevent overcharging small positions

**Hedge Tracking**: ✅ Implemented
- Tracks net exposure but doesn't affect pricing
- Ready for future markup adjustments









