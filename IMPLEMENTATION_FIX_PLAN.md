# V3 Tier Calculation Fix Plan

## Problem Summary

The current V3 implementation produces **economically invalid** tiers where Premium ≥ MaxPayout, violating the core requirement that protection must be economically sensible.

**Example Output (WRONG)**:
- Light: Premium $15, MaxPayout $12.12 ❌
- Standard: Premium $30, MaxPayout $24.24 ❌
- Max: Premium $45, MaxPayout $45.45 ⚠️ (too close)

---

## Root Cause Analysis

### Issue 1: Backwards Scaling Logic
**File**: `services/hedging/premium_calculator_v3.py` lines 79-86

**Current Code**:
```python
# Step 5: Scale payouts proportionally
scales = []
for i in range(3):
    if premiums_raw[i] > 0:
        scales.append(premiums_final[i] / premiums_raw[i])
    else:
        scales.append(Decimal('1'))

scaled_max_payouts = [max_payouts[i] * scales[i] for i in range(3)]
```

**Problem**: 
- If `premiums_raw[0] = $0.68` and `premiums_final[0] = $15` (due to min premium), scale = 22x
- This scales max_payout UP by 22x, which is wrong
- If `premiums_raw[0] = $13.50` and `premiums_final[0] = $15` (due to rounding), scale = 1.11x
- This scales max_payout by 1.11x, but $12 * 1.11 = $13.32 < $15 ❌

**Fix**: Scale max_payout UP to ensure `MaxPayout >= Premium * 1.1` (10% margin), not by premium ratio.

### Issue 2: Sanity Check Too Late
**File**: `services/hedging/premium_calculator_v3.py` lines 89-92

**Current Code**:
```python
# Step 6: Sanity check - ensure Premium < MaxPayout for each tier
for i in range(3):
    if premiums_final[i] >= scaled_max_payouts[i]:
        # Reduce payout slightly to ensure premium < payout
        scaled_max_payouts[i] = premiums_final[i] * Decimal('1.01')  # 1% margin
```

**Problem**: 
- Only applies 1% margin (too small, spec requires 10%+)
- Happens AFTER scaling, so scaling might have already made things worse
- "Reduce payout" comment is wrong - should be "increase payout"

**Fix**: Ensure `MaxPayout >= Premium * 1.1` BEFORE returning, with proper validation.

### Issue 3: Coverage Not Enforced
**File**: `services/hedging/tier_calculator.py` line 97

**Problem**: Coverage percentages are used to calculate initial max_payouts, but after scaling, final payouts might be less than coverage percentage of stake.

**Fix**: Ensure final max_payouts are at least `coverage_pct * stake_usd`, scaled up if needed.

---

## Correct Implementation Flow

### Per V3 Specification:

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
   Example: Required MaxPayout = Premium * 1.1 = $10 * 1.1 = $11
            Current MaxPayout = $12 (sufficient)
            Final MaxPayout = $12 ✅
   
   Example: If Premium = $15 and M_light = $12:
            Required MaxPayout = $15 * 1.1 = $16.50
            Current MaxPayout = $12 (insufficient)
            Scale factor = $16.50 / $12 = 1.375
            Final MaxPayout = $12 * 1.375 = $16.50 ✅

9. Ensure coverage minimums
   Example: Coverage minimum = 0.12 * $100 = $12
            Final MaxPayout = $16.50 >= $12 ✅
```

---

## Implementation Changes

### Change 1: Fix Premium Calculator Scaling

**File**: `services/hedging/premium_calculator_v3.py`

**Replace lines 78-92**:
```python
# Step 5: Scale payouts proportionally
scales = []
for i in range(3):
    if premiums_raw[i] > 0:
        scales.append(premiums_final[i] / premiums_raw[i])
    else:
        scales.append(Decimal('1'))

scaled_max_payouts = [max_payouts[i] * scales[i] for i in range(3)]

# Step 6: Sanity check - ensure Premium < MaxPayout for each tier
for i in range(3):
    if premiums_final[i] >= scaled_max_payouts[i]:
        # Reduce payout slightly to ensure premium < payout
        scaled_max_payouts[i] = premiums_final[i] * Decimal('1.01')  # 1% margin
```

**With**:
```python
# Step 5: Scale payouts UP to ensure Premium < MaxPayout with 10% margin
MIN_VALUE_RATIO = Decimal('1.1')  # MaxPayout must be at least 10% more than Premium

scaled_max_payouts = []
for i in range(3):
    # Calculate required max payout (Premium * 1.1)
    required_max_payout = premiums_final[i] * MIN_VALUE_RATIO
    
    # Use the larger of: required max payout OR original max payout
    # This ensures we meet both requirements:
    # 1. Premium < MaxPayout (with 10% margin)
    # 2. MaxPayout >= coverage percentage of stake
    scaled_max_payouts.append(max(required_max_payout, max_payouts[i]))
    
    # Validate: Premium must be strictly less than MaxPayout
    if premiums_final[i] >= scaled_max_payouts[i]:
        # This should never happen, but add safety margin
        scaled_max_payouts[i] = premiums_final[i] * Decimal('1.11')  # 11% margin
        logger.warning(
            "Had to increase max payout beyond requirement",
            tier_idx=i,
            premium=float(premiums_final[i]),
            max_payout=float(scaled_max_payouts[i])
        )
```

### Change 2: Add Coverage Enforcement in Tier Calculator

**File**: `services/hedging/tier_calculator.py`

**Add after line 169** (after premium calculation):
```python
# Step 8: Ensure coverage minimums are met
# Final max_payouts must be at least coverage percentage of stake
for i in range(3):
    coverage_minimum = stake_usd * self.coverage_pcts[i]
    if scaled_max_payouts[i] < coverage_minimum:
        logger.debug(
            "Scaling up max payout to meet coverage minimum",
            tier_idx=i,
            current_max_payout=float(scaled_max_payouts[i]),
            coverage_minimum=float(coverage_minimum)
        )
        scaled_max_payouts[i] = coverage_minimum
```

### Change 3: Add Validation Tests

**File**: `test_backend.py` (or create `test_tier_calculator.py`)

**Add tests**:
```python
def test_premium_less_than_max_payout():
    """Ensure Premium < MaxPayout for all tiers."""
    tiers = await tier_calculator.calculate_tiers(...)
    for tier in tiers:
        assert tier.premium_usd < tier.max_payout_usd, \
            f"{tier.tier_name}: Premium ${tier.premium_usd} >= MaxPayout ${tier.max_payout_usd}"

def test_coverage_percentages():
    """Ensure max payouts are at least coverage percentage of stake."""
    stake_usd = Decimal('100')
    tiers = await tier_calculator.calculate_tiers(stake_usd=stake_usd, ...)
    assert tiers[0].max_payout_usd >= stake_usd * Decimal('0.12'), \
        f"Light tier max payout ${tiers[0].max_payout_usd} < 12% of stake ${stake_usd * Decimal('0.12')}"
    assert tiers[1].max_payout_usd >= stake_usd * Decimal('0.24'), \
        f"Standard tier max payout ${tiers[1].max_payout_usd} < 24% of stake ${stake_usd * Decimal('0.24')}"
    assert tiers[2].max_payout_usd >= stake_usd * Decimal('0.36'), \
        f"Max tier max payout ${tiers[2].max_payout_usd} < 36% of stake ${stake_usd * Decimal('0.36')}"

def test_value_ratio():
    """Ensure max payout is at least 10% more than premium."""
    tiers = await tier_calculator.calculate_tiers(...)
    for tier in tiers:
        ratio = tier.max_payout_usd / tier.premium_usd
        assert ratio >= Decimal('1.1'), \
            f"{tier.tier_name}: Ratio {ratio} < 1.1 (Premium ${tier.premium_usd}, MaxPayout ${tier.max_payout_usd})"

def test_monotonicity():
    """Ensure premiums and payouts are strictly increasing."""
    tiers = await tier_calculator.calculate_tiers(...)
    assert tiers[0].premium_usd < tiers[1].premium_usd < tiers[2].premium_usd, \
        "Premiums must be strictly increasing"
    assert tiers[0].max_payout_usd < tiers[1].max_payout_usd < tiers[2].max_payout_usd, \
        "Max payouts must be strictly increasing"
```

---

## Expected Output After Fix

### Test Case: $100 Stake, YES Position

**Input**:
- Stake: $100
- Side: YES
- Threshold: $100,000
- Coverage: [12%, 24%, 36%]

**Expected Output**:
```
Light Protection:
  Premium: $15.00
  Max Payout: $16.50+    ✅ Premium < MaxPayout (10%+ margin)
  Coverage: 12%          ✅ At least $12, scaled up to $16.50+
  Strike Range: BTC $93,000 – $94,000

Standard Protection:
  Premium: $30.00
  Max Payout: $33.00+    ✅ Premium < MaxPayout (10%+ margin)
  Coverage: 24%          ✅ At least $24, scaled up to $33.00+
  Strike Range: BTC $93,000 – $94,000

Max Protection:
  Premium: $45.00
  Max Payout: $49.50+    ✅ Premium < MaxPayout (10%+ margin)
  Coverage: 36%          ✅ At least $36, scaled up to $49.50+
  Strike Range: BTC $93,000 – $94,000
```

**Validation**:
- ✅ Premium < MaxPayout for all tiers
- ✅ MaxPayout >= Premium * 1.1 (10% margin)
- ✅ MaxPayout >= Coverage * Stake (coverage minimum)
- ✅ Premiums strictly increasing: $15 < $30 < $45
- ✅ MaxPayouts strictly increasing: $16.50 < $33.00 < $49.50

---

## Implementation Checklist

- [ ] **Fix premium calculator scaling logic** (Change 1)
  - Replace ratio-based scaling with requirement-based scaling
  - Ensure MaxPayout >= Premium * 1.1
  
- [ ] **Add coverage enforcement** (Change 2)
  - Ensure final max_payouts meet coverage minimums
  
- [ ] **Add validation tests** (Change 3)
  - Test Premium < MaxPayout
  - Test coverage percentages
  - Test value ratio (>= 1.1)
  - Test monotonicity
  
- [ ] **Run tests and verify**
  - All tests should pass
  - Output should show Premium < MaxPayout for all tiers
  - Coverage percentages should be maintained
  
- [ ] **Update documentation**
  - Update spec to clarify scaling logic
  - Document that strikes are same for all tiers (per updated spec)

---

## Risk Assessment

**Low Risk**: These are isolated changes to the premium calculator logic. The core tier calculation flow remains the same.

**Testing Required**: 
- Unit tests for premium calculator
- Integration tests for tier calculator
- End-to-end tests with real Deribit data

**Rollback Plan**: Changes are contained to `premium_calculator_v3.py` and `tier_calculator.py`. Can revert if issues arise.

---

## Summary

**Problem**: Scaling logic is backwards - scales max_payouts by premium ratio instead of scaling UP to ensure Premium < MaxPayout.

**Solution**: Scale max_payouts UP to meet `MaxPayout >= Premium * 1.1` requirement, while maintaining coverage percentage minimums.

**Impact**: Will produce economically valid tiers that meet V3 specification requirements.









