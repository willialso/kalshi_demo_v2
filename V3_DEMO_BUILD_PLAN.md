# V3 Demo Build Plan - Complete Implementation Guide

## Overview

Build a production-ready demo where Kalshi users can buy 3 tiers of protection (Light/Standard/Max) for their YES/NO positions. Pricing is tied to live Deribit BTC options, and higher premiums always buy better protection.

---

## Core Requirements

### ✅ What's Already Implemented

1. **Tier-Specific Value Ratios**: Light=1.1x, Standard=1.25x, Max=1.4x
2. **Stake-Based Minimum Premiums**: 5%/8%/12% of stake (with $5 floor)
3. **Strike Improvement Logic**: Framework exists but needs fixing
4. **Net Hedge Tracking**: Implemented but tracking at wrong time
5. **Pricing Independent of Net Hedge**: ✅ Correct

### ⚠️ What Needs Fixing

1. **Strike Ranges**: Verify they're at least as favorable (same strikes OK for MVP)
2. **Net Hedging Tracked Too Early**: Currently tracks on tier calculation, should only track on "Execute Trade"
3. **Missing "Execute Trade" Endpoint**: Need endpoint to record actual protection purchase
4. **Payout Scaling**: Ensure matches fix plan (scale UP to meet requirements, not proportional)

---

## Implementation Plan

### Phase 1: Fix Strike Range Improvement ✅ CRITICAL

**Problem**: Strikes may not be improving correctly, or implementation needs clarification.

**Clarification**:
- **MVP Requirement**: Strikes must be at least as favorable for higher tiers
- **MVP Implementation**: Using the same (K1, K2) across tiers is **allowed and satisfies** the favorability constraint
- **Higher tiers still give more protection** via:
  - Larger max payouts (scaled notional)
  - Better value ratios (1.1x → 1.25x → 1.4x)
- **Optional Enhancement**: Different strikes per tier (closer to threshold) can be added later

**Current Behavior**: 
- If strikes are identical across tiers → **This is acceptable for MVP**
- If strikes should improve → Ensure logic works with limited Deribit strikes

**Solution**:
1. Verify strike selection works correctly:
   - **Same strikes OK**: If all tiers use same (K1, K2), this satisfies monotonicity
   - **Different strikes OK**: If higher tiers get strikes closer to threshold, ensure logic works with real Deribit data
2. Ensure strike formatting displays correctly (higher strike first for YES, lower first for NO)
3. Test with real Deribit data

**Files to Modify**:
- `services/hedging/strike_selector_v3.py` - Fix improve strategy logic
- `services/hedging/tier_calculator.py` - Verify strike selection per tier

**Test**:
```bash
# Test strike ranges (same strikes OK for MVP)
curl 'http://localhost:8001/kalshi/protection-tiers?market_id=test&event_ticker=KXBTC2025100&threshold_price=100000&expiry_date=2025-12-31&yes_stake_usd=100&no_stake_usd=0' | jq '.tiers[].strike_range'
# Should show strikes (same or improving - both acceptable)
# Higher tiers should have better value ratios and max payouts regardless
```

---

### Phase 2: Fix Net Hedge Tracking Timing ✅ CRITICAL

**Problem**: Net hedging is tracked on tier calculation, but should only be tracked when user executes trade.

**Current Behavior**: 
- `tier_calculator.py` calls `hedge_tracker.add_protection()` during tier calculation
- This tracks hedges even when user just views tiers

**Correct Behavior**:
- Remove hedge tracking from `tier_calculator.py`
- Add hedge tracking only when user executes trade via new endpoint

**Solution**:
1. **Remove hedge tracking from tier calculation**:
   - Remove `hedge_tracker.add_protection()` call from `tier_calculator.py`
   - Keep tier calculation pure (no side effects)

2. **Add "Execute Trade" endpoint**:
   - Create `/kalshi/execute-protection` endpoint
   - Accepts: `market_id`, `tier_name`, `user_stake_usd`, `side`
   - Records hedge exposure via `hedge_tracker.add_protection()`
   - Returns confirmation

3. **Update frontend**:
   - Call `/kalshi/execute-protection` when user clicks "Buy Protection"
   - Show confirmation message

**Files to Modify**:
- `services/hedging/tier_calculator.py` - Remove hedge tracking
- `api/main.py` - Add `/kalshi/execute-protection` endpoint
- `kalshi_demo_v2/frontend/src/components/HedgeModal.jsx` - Add execute trade call

**Test**:
```bash
# Execute protection trade
curl -X POST 'http://localhost:8001/kalshi/execute-protection' \
  -H 'Content-Type: application/json' \
  -d '{
    "market_id": "KXBTC2025100",
    "event_ticker": "KXBTC2025100",
    "threshold_price": 100000,
    "expiry_date": "2025-12-31",
    "tier_name": "Standard Protection",
    "yes_stake_usd": 100,
    "no_stake_usd": 0
  }'
# Should log hedge exposure
```

---

### Phase 3: Verify Net Hedge Logging ✅

**Requirement**: Log net hedging clearly per the spec format.

**Current Implementation**: ✅ Already correct format in `hedge_tracker.py`

**Verify**:
- Log format matches spec exactly
- Logs appear when trade is executed
- Net hedge notional accumulates correctly

**Log Format** (from spec):
```
[HEDGE_LOG] Market=BTC>=120K@2025-12-31 Tier=Standard
  UserStakeUSD=100.00 Side=YES
  AddedHedgeNotionalBTC=0.012
  Structure=PUT_SPREAD K1=95000 K2=96000
  NetHedgeNotionalBTC=0.150  # after this trade
  GrossMaxPayoutUSD=7500.00
  Note="If live, would buy 0.150 BTC of 95K/96K put spread on Deribit."
```

**Files to Verify**:
- `services/hedging/hedge_tracker.py` - Logging format

---

### Phase 4: Frontend Integration ✅

**Requirements**:
1. Display 3 tiers with correct strike ranges (improving per tier)
2. Show premiums, max payouts, strike ranges
3. "Buy Protection" button calls execute endpoint
4. Show confirmation after purchase

**Current State**: Frontend already displays tiers, needs execute endpoint integration

**Files to Modify**:
- `kalshi_demo_v2/frontend/src/components/HedgeModal.jsx` - Add execute trade handler

---

### Phase 5: End-to-End Testing ✅

**Test Scenarios**:

1. **YES Position - Tier Display**:
   - User has $100 YES stake
   - View tiers → Strikes should be at least as favorable (same strikes OK)
   - Higher tiers show better value ratios (1.1x → 1.25x → 1.4x) and larger max payouts
   - Execute Standard tier → Hedge logged

2. **NO Position - Tier Display**:
   - User has $100 NO stake
   - View tiers → Strikes should be at least as favorable (same strikes OK)
   - Higher tiers show better value ratios and larger max payouts
   - Execute Max tier → Hedge logged

3. **Net Hedge Accumulation**:
   - User 1 executes Light tier → Net hedge = X
   - User 2 executes Standard tier → Net hedge = X + Y
   - Verify logs show correct accumulation

4. **Pricing Independence**:
   - Execute multiple trades
   - Verify tier prices don't change based on net hedge
   - Prices only depend on Deribit prices + markup

---

## File Changes Summary

### Files to Modify

1. **`services/hedging/strike_selector_v3.py`**
   - Fix improve strategy to ensure strikes get closer to threshold for higher tiers
   - Handle limited Deribit strikes gracefully

2. **`services/hedging/tier_calculator.py`**
   - Remove `hedge_tracker.add_protection()` call
   - Keep tier calculation pure (no side effects)

3. **`api/main.py`**
   - Add `/kalshi/execute-protection` POST endpoint
   - Accept tier selection and execute hedge tracking

4. **`kalshi_demo_v2/frontend/src/components/HedgeModal.jsx`**
   - Add execute trade handler
   - Call `/kalshi/execute-protection` on "Buy Protection" click
   - Show confirmation message

### Files Already Correct ✅

1. **`services/hedging/premium_calculator_v3.py`** - Value ratios, stake-based mins ✅
2. **`services/hedging/hedge_tracker.py`** - Net hedge tracking ✅
3. **`configs/v3_config.toml`** - Configuration ✅

---

## Implementation Checklist

### Critical Fixes

- [ ] **Fix strike improvement logic** - Ensure strikes get closer to threshold for higher tiers
- [ ] **Remove hedge tracking from tier calculation** - Only track on execute
- [ ] **Add execute-protection endpoint** - Record trades properly
- [ ] **Update frontend** - Call execute endpoint on purchase

### Verification

- [ ] **Test strike improvement** - YES and NO positions show improving strikes
- [ ] **Test net hedge logging** - Logs appear only on execute, not on tier view
- [ ] **Test net hedge accumulation** - Multiple trades accumulate correctly
- [ ] **Test pricing independence** - Prices don't change with net hedge

### Documentation

- [ ] **Update API docs** - Document execute-protection endpoint
- [ ] **Update README** - Document demo flow

---

## Expected Behavior After Fixes

### User Flow

1. **User views tiers**:
   - Sees 3 tiers with different strike ranges (improving per tier)
   - Premiums and payouts shown
   - **No hedge tracking** (just viewing)

2. **User clicks "Buy Protection"**:
   - Frontend calls `/kalshi/execute-protection`
   - Backend records hedge exposure
   - **Hedge logged** with net exposure
   - User sees confirmation

3. **Multiple users**:
   - Each trade accumulates net hedge
   - Logs show total exposure per market/structure
   - Pricing remains independent (doesn't change)

### Example Log Output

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

---

## Key Principles

1. **Pricing is Independent**: Premium/payout per tier does NOT depend on net hedge
2. **Strike Monotonicity**: Higher tiers must have at least as favorable strikes (same strikes OK for MVP)
3. **Higher Tiers = More Protection**: Via larger max payouts and better value ratios (1.1x → 1.25x → 1.4x)
4. **Net Hedge is Logged Only**: Tracked on execute, not on tier view; does NOT affect pricing
5. **Demo-Ready**: Per-user pricing is acceptable; net hedging stays in logs

## Payout Scaling Logic (Corrected)

**Step 5**: Compute premiums (markup, min, rounding, monotonicity)

**Step 6**: For each tier, set:
```
required = Premium_tier * MIN_VALUE_RATIO (e.g., 1.1 for Light, 1.25 for Standard, 1.4 for Max)
MaxPayout_tier = max(required, coverage_pct * stake_usd)
```

This ensures:
- Premium < MaxPayout (with tier-specific margin)
- MaxPayout >= coverage percentage minimum
- No proportional scaling that could cause Premium ≥ MaxPayout

---

## Next Steps

1. Fix strike improvement logic (Phase 1)
2. Fix net hedge tracking timing (Phase 2)
3. Add execute-protection endpoint (Phase 2)
4. Update frontend (Phase 4)
5. End-to-end testing (Phase 5)

---

## Status

- ✅ **Pricing Logic**: Complete (value ratios, stake-based mins)
- ✅ **Net Hedge Tracking**: Implemented (needs timing fix)
- ⚠️ **Strike Improvement**: Needs fixing
- ⚠️ **Execute Endpoint**: Needs implementation
- ⚠️ **Frontend Integration**: Needs execute handler

