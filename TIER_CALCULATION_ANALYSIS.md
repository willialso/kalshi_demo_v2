# Tier Calculation Analysis - V2 vs V3 Implementation Issues

## Executive Summary

**Critical Issue**: V3 tier calculation is producing **economically invalid** results where Premium > MaxPayout, violating the core requirement that protection must be economically sensible.

**Root Cause**: The scaling logic in `premium_calculator_v3.py` is **backwards** - it scales max_payouts DOWN when premiums are rounded up, instead of scaling max_payouts UP to ensure Premium < MaxPayout.

---

## Test Output Analysis

### Actual Output (WRONG):
```
Light Protection:
  Premium: $15.00
  Max Payout: $12.12    ❌ Premium > MaxPayout (violates economics)
  Coverage: 12%

Standard Protection:
  Premium: $30.00
  Max Payout: $24.24    ❌ Premium > MaxPayout (violates economics)
  Coverage: 24%

Max Protection:
  Premium: $45.00
  Max Payout: $45.45    ⚠️  Premium ≈ MaxPayout (too close, should be >10% margin)
  Coverage: 36%
```

### Expected Output (CORRECT):
```
Light Protection:
  Premium: $15.00
  Max Payout: $16.50+    ✅ Premium < MaxPayout (with 10%+ margin)
  Coverage: 12%          ✅ Actually 12% of $100 stake = $12 base, scaled up

Standard Protection:
  Premium: $30.00
  Max Payout: $33.00+    ✅ Premium < MaxPayout (with 10%+ margin)
  Coverage: 24%          ✅ Actually 24% of $100 stake = $24 base, scaled up

Max Protection:
  Premium: $45.00
  Max Payout: $49.50+    ✅ Premium < MaxPayout (with 10%+ margin)
  Coverage: 36%          ✅ Actually 36% of $100 stake = $36 base, scaled up
```

---

## V2 Implementation Review

### V2 Flow (Budget-Based):
```python
# venue_optimizer.py lines 108-170

# 1. Start with base candidate (best venue)
base_notional = base_candidate['notional_btc']
premium_per_btc = spot_price * (long_ask - short_bid)

# 2. Scale notional by multipliers
tier_multipliers = [
    ('Light protection', 0.5),   # 50% of budget
    ('Standard protection', 1.0), # 100% of budget
    ('Max protection', 1.5)      # 150% of budget
]

for label, multiplier in tier_multipliers:
    tier_notional = base_notional * multiplier
    tier_raw_premium = tier_notional * premium_per_btc
    tier_max_payout = tier_notional * spread_width
    
    # Cap premium at max_payout
    if tier_raw_premium > tier_max_payout:
        scale_factor = tier_max_payout / tier_raw_premium
        tier_notional = tier_notional * scale_factor
        tier_raw_premium = tier_notional * premium_per_btc
        tier_max_payout = tier_notional * spread_width
    
    # Apply markup
    tier_charged_premium = max(tier_raw_premium, MIN_CHARGED_PREMIUM_USD)
    
    # Check validity: charged_premium <= max_payout AND ratio >= 1.1
    if not _check_economic_validity(tier_charged_premium, tier_max_payout):
        continue  # Skip invalid tier
```

**V2 Characteristics**:
- ✅ Budget-based (0.5x, 1.0x, 1.5x multipliers)
- ✅ Caps premium at max_payout (scales down notional if needed)
- ✅ Enforces economic validity (premium <= payout, ratio >= 1.1)
- ✅ Same strikes for all tiers (just scales notional)

**V2 Issues**:
- ❌ Not coverage-based (doesn't use 12%/24%/36% of stake)
- ❌ Scales DOWN when premium too high (reduces protection)
- ❌ Budget-driven, not stake-driven

---

## V3 Implementation Review

### V3 Flow (Coverage-Based - CURRENT - WRONG):
```python
# tier_calculator.py lines 96-169

# Step 1: Calculate max payouts from coverage
max_payouts = [stake_usd * coverage for coverage in self.coverage_pcts]
# Example: $100 stake → [$12, $24, $36]

# Step 2-4: Select strikes, build spreads, calculate hedge costs
# ... (correct so far)

# Step 5: Calculate hedge notional per tier
hedge_notionals = [
    max_payouts[i] / spread_widths[i]
    for i in range(3)
]
# Example: $12 / $1000 = 0.012 BTC

# Step 6: Calculate raw hedge costs
raw_hedge_costs = [
    hedge_notionals[i] * hedge_costs[i]
    for i in range(3)
]
# Example: 0.012 BTC * $500/BTC = $6

# Step 7: Calculate premiums (PROBLEM STARTS HERE)
premiums, scaled_max_payouts = self.premium_calculator.calculate_premiums(
    hedge_costs=raw_hedge_costs,  # [$6, $12, $18]
    max_payouts=max_payouts        # [$12, $24, $36]
)
```

### Premium Calculator V3 (WRONG LOGIC):
```python
# premium_calculator_v3.py lines 63-101

# Step 1: Add markup
premiums_raw = [cost * 1.35 for cost in hedge_costs]
# Example: [$6 * 1.35 = $8.10, $12 * 1.35 = $16.20, $18 * 1.35 = $24.30]

# Step 2: Enforce minimum
premiums_min = [max(p, min_premium_tier) for p in premiums_raw]
# Example: [max($8.10, $5) = $8.10, max($16.20, $10) = $16.20, max($24.30, $15) = $24.30]

# Step 3: Round to nice values
premiums_rounded = [round_to_nice(p) for p in premiums_min]
# Example: [$10, $20, $25]  (rounded to nearest 5)

# Step 4: Enforce monotonicity
premiums_final = enforce_monotonicity(premiums_rounded)
# Example: [$10, $20, $25]  (already monotonic)

# Step 5: Scale payouts proportionally (THIS IS WRONG!)
scales = [premiums_final[i] / premiums_raw[i] for i in range(3)]
# Example: [$10/$8.10 = 1.23, $20/$16.20 = 1.23, $25/$24.30 = 1.03]

scaled_max_payouts = [max_payouts[i] * scales[i] for i in range(3)]
# Example: [$12 * 1.23 = $14.76, $24 * 1.23 = $29.52, $36 * 1.03 = $37.08]

# Step 6: Sanity check (TOO LATE, ALREADY WRONG)
for i in range(3):
    if premiums_final[i] >= scaled_max_payouts[i]:
        scaled_max_payouts[i] = premiums_final[i] * 1.01  # 1% margin
# Example: Light: $10 >= $14.76? No, skip
#          But wait, if rounding made premium $15 instead of $10...
#          $15 >= $14.76? Yes → set to $15.15 (STILL TOO CLOSE!)
```

### The Problem:

**Scenario**: Raw hedge cost is very small (e.g., $0.50), but min premium is $5.

1. `premiums_raw[0] = $0.50 * 1.35 = $0.68`
2. `premiums_min[0] = max($0.68, $5) = $5`  (min premium enforced)
3. `premiums_rounded[0] = $5` (rounds to $5)
4. `premiums_final[0] = $5` (monotonicity might bump to $15 if others are higher)
5. `scales[0] = $15 / $0.68 = 22.06`  (HUGE scale factor!)
6. `scaled_max_payouts[0] = $12 * 22.06 = $264.72`  (WRONG - way too high!)

**OR** if rounding makes premium $15:
1. `premiums_raw[0] = $0.68`
2. `premiums_min[0] = $5`
3. `premiums_rounded[0] = $5` → but monotonicity bumps to $15
4. `scales[0] = $15 / $0.68 = 22.06`
5. `scaled_max_payouts[0] = $12 * 22.06 = $264.72`  (still wrong)

**BUT** if the raw hedge cost is higher (e.g., $10):
1. `premiums_raw[0] = $10 * 1.35 = $13.50`
2. `premiums_min[0] = max($13.50, $5) = $13.50`
3. `premiums_rounded[0] = $15` (rounds to nearest 5)
4. `scales[0] = $15 / $13.50 = 1.11`
5. `scaled_max_payouts[0] = $12 * 1.11 = $13.32`  (STILL < $15 premium!)

**The real issue**: The scaling is backwards. When premium is rounded UP (e.g., $13.50 → $15), the max_payout should be scaled UP MORE to ensure Premium < MaxPayout, not scaled by the same factor.

---

## Correct V3 Flow (Per Specification)

### Specification Flow:
```
1. M_tier = coverage_tier * stake_usd
   Example: M_light = 0.12 * $100 = $12

2. H_tier = M_tier / spread_payoff_per_btc
   Example: H_light = $12 / $1000 = 0.012 BTC

3. HedgeCost_tier = H_tier * C_spread
   Example: HedgeCost_light = 0.012 BTC * $500/BTC = $6

4. Premium_raw_tier = HedgeCost_tier * (1 + markup)
   Example: Premium_raw_light = $6 * 1.35 = $8.10

5. Premium_tier = max(Premium_raw_tier, min_premium_tier)
   Example: Premium_light = max($8.10, $5) = $8.10

6. Premium_tier = round_to_nice(Premium_tier)
   Example: Premium_light = round_to_nice($8.10) = $10

7. Enforce monotonicity
   Example: If Standard < Light, bump Standard = Light + 1

8. Scale payouts UP to ensure Premium_tier < MaxPayout_tier
   Example: If Premium_light = $10 and M_light = $12:
            - $10 < $12? Yes, but need 10% margin
            - Required: MaxPayout >= $10 * 1.1 = $11
            - Current: M_light = $12 (already sufficient)
            - Final: MaxPayout_light = $12 (no change needed)
   
   Example: If Premium_light = $15 and M_light = $12:
            - $15 > $12? Yes, need to scale UP
            - Required: MaxPayout >= $15 * 1.1 = $16.50
            - Scale factor: $16.50 / $12 = 1.375
            - Final: MaxPayout_light = $12 * 1.375 = $16.50
```

---

## Issues Identified

### Issue 1: Backwards Scaling Logic ❌
**Location**: `premium_calculator_v3.py` lines 79-86

**Problem**: Scales max_payouts by `premiums_final / premiums_raw`, which:
- Scales DOWN when premium is rounded DOWN
- Scales UP when premium is rounded UP, but by the WRONG factor
- Doesn't ensure Premium < MaxPayout with proper margin

**Fix**: Scale max_payouts UP to ensure `MaxPayout >= Premium * 1.1` (10% margin minimum)

### Issue 2: Minimum Premium Enforcement Too Early ❌
**Location**: `premium_calculator_v3.py` lines 66-70

**Problem**: Enforces minimum premium BEFORE rounding, which can create huge scale factors when raw premium is very small.

**Fix**: Enforce minimum AFTER calculating what the premium should be, or handle minimum premium as a separate constraint that scales up both premium AND max_payout.

### Issue 3: Sanity Check Too Late ❌
**Location**: `premium_calculator_v3.py` lines 89-92

**Problem**: Only applies 1% margin if premium >= payout, but this happens AFTER scaling, so the scaling might have already made things worse.

**Fix**: Ensure Premium < MaxPayout BEFORE returning, with proper margin (10%+).

### Issue 4: Coverage Not Actually Used ❌
**Location**: `tier_calculator.py` line 97

**Problem**: Coverage percentages are used to calculate initial max_payouts, but then these are scaled arbitrarily, so the final payouts don't actually represent 12%/24%/36% coverage.

**Fix**: Ensure final max_payouts are at least the coverage percentage of stake, scaled up if needed to ensure Premium < MaxPayout.

### Issue 5: Strike Selection Strategy ✅ (Actually OK)
**Location**: `strike_selector_v3.py`

**Status**: Using "same" strategy is correct per updated spec. All tiers use same strikes, only notional varies. This is fine.

---

## Corrected Implementation Plan

### Step 1: Fix Premium Calculator Scaling Logic

**Current (WRONG)**:
```python
# Scale payouts by premium change ratio
scales = [premiums_final[i] / premiums_raw[i] for i in range(3)]
scaled_max_payouts = [max_payouts[i] * scales[i] for i in range(3)]
```

**Correct (RIGHT)**:
```python
# Scale payouts UP to ensure Premium < MaxPayout with 10% margin
MIN_VALUE_RATIO = Decimal('1.1')  # MaxPayout must be at least 10% more than Premium

scaled_max_payouts = []
for i in range(3):
    required_max_payout = premiums_final[i] * MIN_VALUE_RATIO
    if max_payouts[i] >= required_max_payout:
        # Current max_payout is sufficient
        scaled_max_payouts.append(max_payouts[i])
    else:
        # Scale UP to meet requirement
        scaled_max_payouts.append(required_max_payout)
```

### Step 2: Ensure Coverage Percentages Are Maintained

**Requirement**: Final max_payouts should be at least `coverage_pct * stake_usd`, scaled up if needed.

**Implementation**:
```python
# After scaling for Premium < MaxPayout, ensure coverage minimum
for i in range(3):
    coverage_minimum = stake_usd * self.coverage_pcts[i]
    if scaled_max_payouts[i] < coverage_minimum:
        scaled_max_payouts[i] = coverage_minimum
```

### Step 3: Add Validation Tests

**Unit Tests Needed**:
```python
def test_premium_less_than_max_payout():
    """Ensure Premium < MaxPayout for all tiers."""
    tiers = calculate_tiers(...)
    for tier in tiers:
        assert tier.premium_usd < tier.max_payout_usd, \
            f"{tier.tier_name}: Premium ${tier.premium_usd} >= MaxPayout ${tier.max_payout_usd}"

def test_coverage_percentages():
    """Ensure max payouts are at least coverage percentage of stake."""
    tiers = calculate_tiers(stake_usd=100, ...)
    assert tiers[0].max_payout_usd >= 12, "Light tier should have at least 12% coverage"
    assert tiers[1].max_payout_usd >= 24, "Standard tier should have at least 24% coverage"
    assert tiers[2].max_payout_usd >= 36, "Max tier should have at least 36% coverage"

def test_monotonicity():
    """Ensure premiums and payouts are strictly increasing."""
    tiers = calculate_tiers(...)
    assert tiers[0].premium_usd < tiers[1].premium_usd < tiers[2].premium_usd
    assert tiers[0].max_payout_usd < tiers[1].max_payout_usd < tiers[2].max_payout_usd
```

---

## Comparison: V2 vs V3 (Corrected)

| Aspect | V2 (Current) | V3 (Current - WRONG) | V3 (Corrected) |
|--------|--------------|---------------------|----------------|
| **Basis** | Budget multipliers (0.5x, 1.0x, 1.5x) | Coverage % (12%, 24%, 36%) | Coverage % (12%, 24%, 36%) |
| **Max Payout** | Derived from notional scaling | Coverage * stake (then scaled) | Coverage * stake (scaled UP if needed) |
| **Premium** | Notional * premium_per_btc | HedgeCost * (1 + markup) | HedgeCost * (1 + markup) |
| **Scaling** | Scales DOWN notional if premium > payout | Scales payout by premium ratio | Scales payout UP to ensure Premium < MaxPayout |
| **Validation** | Premium <= MaxPayout, Ratio >= 1.1 | Premium >= MaxPayout ❌ | Premium < MaxPayout, Ratio >= 1.1 ✅ |
| **Strikes** | Same for all tiers | Same for all tiers | Same for all tiers ✅ |

---

## Action Items

### High Priority (Critical Bugs):
1. ✅ **Fix scaling logic** in `premium_calculator_v3.py` - Scale UP, not by ratio
2. ✅ **Add validation** - Ensure Premium < MaxPayout with 10% margin
3. ✅ **Fix coverage enforcement** - Ensure final payouts meet coverage minimums

### Medium Priority (Code Quality):
4. ✅ **Add unit tests** - Test Premium < MaxPayout, coverage percentages, monotonicity
5. ✅ **Update documentation** - Clarify that strikes are same for all tiers (per updated spec)

### Low Priority (Optimization):
6. ⚠️ **Consider minimum premium handling** - Handle cases where raw premium is very small more gracefully

---

## Expected Output After Fix

### With $100 Stake:
```
Light Protection:
  Premium: $15.00
  Max Payout: $16.50+    ✅ Premium < MaxPayout (10%+ margin)
  Coverage: 12%          ✅ At least $12 base, scaled up to $16.50+
  Strike Range: BTC $93,000 – $94,000

Standard Protection:
  Premium: $30.00
  Max Payout: $33.00+    ✅ Premium < MaxPayout (10%+ margin)
  Coverage: 24%          ✅ At least $24 base, scaled up to $33.00+
  Strike Range: BTC $93,000 – $94,000

Max Protection:
  Premium: $45.00
  Max Payout: $49.50+    ✅ Premium < MaxPayout (10%+ margin)
  Coverage: 36%          ✅ At least $36 base, scaled up to $49.50+
  Strike Range: BTC $93,000 – $94,000
```

---

## Summary

**Root Cause**: The scaling logic in `premium_calculator_v3.py` is fundamentally backwards. It scales max_payouts by the ratio of final premium to raw premium, which doesn't ensure Premium < MaxPayout.

**Fix**: Scale max_payouts UP to ensure `MaxPayout >= Premium * 1.1` (10% margin), while maintaining coverage percentage minimums.

**Impact**: Currently producing economically invalid tiers. After fix, will produce valid tiers that meet V3 specification requirements.









