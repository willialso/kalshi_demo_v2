# Strike Range Protection Review - V3 Implementation

## Executive Summary

✅ **Current Implementation**: Strike ranges satisfy the spec requirement "higher tier must be at least as favorable"

⚠️ **Current Behavior**: All tiers use **identical strikes** (equal favorability), which is acceptable per spec but doesn't improve

✅ **Available Enhancement**: "improve" strategy exists and **does make strikes more favorable** for higher tiers

---

## Current Configuration

**Strategy**: `"same"` (configured in `v3_config.toml` line 16)

**Behavior**: All three tiers (Light/Standard/Max) use the **same strike range**, only hedge notional scales up.

**Example Output** (from test):
```
Light Protection:    Strike Range: BTC $88,000 – $93,000
Standard Protection: Strike Range: BTC $88,000 – $93,000
Max Protection:      Strike Range: BTC $88,000 – $93,000
```

**Spec Compliance**: ✅ **COMPLIANT** - Spec states "higher tier must be at least as favorable; you can keep the same strikes and scale notional"

---

## Strike Selection Logic

### Current Implementation (`strike_strategy = "same"`)

**Location**: `services/hedging/strike_selector_v3.py` lines 59-61

```python
if self.strategy == "same":
    # Use same strikes for all tiers (simplest, guarantees monotonicity)
    return self._select_base_strikes(side, threshold, available_strikes, option_type)
```

**Behavior**:
- Selects strikes once using base multipliers (0.94/0.93 for YES, 1.06/1.10 for NO)
- Returns **identical strikes** for all tiers
- Only hedge notional varies (scales with coverage: 12%/24%/36%)

**Monotonicity**: ✅ **SATISFIED** - Equal strikes = "at least as favorable" (equal is acceptable)

---

### Available Enhancement (`strike_strategy = "improve"`)

**Location**: `services/hedging/strike_selector_v3.py` lines 142-220

**Behavior**: Higher tiers get strikes **closer to threshold** (more favorable)

#### For YES Protection (Downside Put Spread):
- **Light**: K1 = 0.94×X, K2 = 0.93×X (e.g., $94K/$93K for X=$100K)
- **Standard**: K1 = 0.95×X, K2 = 0.94×X (e.g., $95K/$94K) ← **Closer to threshold**
- **Max**: K1 = 0.96×X, K2 = 0.95×X (e.g., $96K/$95K) ← **Closest to threshold**

**Test Results** (threshold = $100K):
```
Same Strategy:
  All tiers: K1=$93,000, K2=$94,000 (equal favorability)

Improve Strategy:
  Light:    K1=$93,000 (distance: $7,000 from threshold)
  Standard: K1=$94,000 (distance: $6,000 from threshold) ← Closer
  Max:      K1=$95,000 (distance: $5,000 from threshold) ← Closest
```

✅ **Strikes improve**: 93,000 < 94,000 < 95,000 (closer to threshold = more favorable)

#### For NO Protection (Upside Call Spread):
- **Light**: K1 = 1.06×X, K2 = 1.10×X (e.g., $106K/$110K for X=$100K)
- **Standard**: K1 = 1.05×X, K2 = 1.08×X (e.g., $105K/$108K) ← **Closer to threshold**
- **Max**: K1 = 1.04×X, K2 = 1.06×X (e.g., $104K/$106K) ← **Closest to threshold**

**Why This Is More Favorable**:
- **YES protection**: Strikes closer to threshold = protection triggers sooner (less downside needed)
- **NO protection**: Strikes closer to threshold = protection triggers sooner (less upside needed)
- **Both**: Narrower spreads (for higher tiers) = more efficient hedging

---

## Monotonicity Verification

### Requirement
> "Strike must be **at least as favorable** when moving up tiers"

### Current Behavior (`"same"` strategy)
✅ **SATISFIED** - All tiers have identical strikes (equal = "at least as favorable")

### Enhanced Behavior (`"improve"` strategy)
✅ **SATISFIED** - Higher tiers have strikes closer to threshold (better = "at least as favorable")

**Verification**:
- Light → Standard: Strikes move closer to threshold ✅
- Standard → Max: Strikes move closer to threshold ✅
- Strictly increasing favorability ✅

---

## Code Flow

### Strike Selection in Tier Calculator

**Location**: `services/hedging/tier_calculator.py` lines 109-122

```python
# Step 3: Select strikes for each tier
strikes_per_tier = []
for tier_idx in range(3):
    strikes = self.strike_selector.select_strikes(
        tier_idx=tier_idx,
        side=side,
        threshold=event_threshold,
        available_strikes=available_strikes,
        option_type=option_type
    )
    strikes_per_tier.append(strikes)
```

**Key Point**: `tier_idx` is passed to `select_strikes()`, allowing different strikes per tier when `strategy="improve"`.

### Strike Range Formatting

**Location**: `services/hedging/tier_calculator.py` lines 189-193

```python
# Format strike range label
if side == "YES":
    strike_range = f"BTC ${k1:,.0f} – ${k2:,.0f}"
else:
    strike_range = f"BTC ${k1:,.0f} – ${k2:,.0f}"
```

**Note**: Format is identical for YES/NO (both show K1–K2), but interpretation differs:
- **YES**: Lower strikes = downside protection (e.g., $88K–$93K)
- **NO**: Higher strikes = upside protection (e.g., $106K–$110K)

---

## Test Results Summary

### Test: Strike Comparison (`"same"` vs `"improve"`)

**Setup**:
- Threshold: $100,000
- Available strikes: $85K–$115K (1K increments)
- Protection type: YES (downside)

**Results**:

| Strategy | Tier | K1 | K2 | Distance from Threshold | Favorability |
|----------|------|----|----|------------------------|-------------|
| **same** | Light | $93K | $94K | $7K | Equal |
| **same** | Standard | $93K | $94K | $7K | Equal |
| **same** | Max | $93K | $94K | $7K | Equal |
| **improve** | Light | $93K | $94K | $7K | Base |
| **improve** | Standard | $94K | $95K | $6K | **Better** ✅ |
| **improve** | Max | $95K | $96K | $5K | **Best** ✅ |

**Conclusion**: `"improve"` strategy **does make strikes more favorable** for higher tiers.

---

## Recommendations

### Option 1: Keep Current Behavior (Recommended for MVP)
✅ **Pros**:
- Simpler implementation
- Guaranteed monotonicity (equal strikes)
- Easier to explain to users
- Matches spec requirement ("at least as favorable")

⚠️ **Cons**:
- Doesn't provide additional value for higher premiums (only notional scales)
- May not feel like "better protection" to users

**Action**: No changes needed. Current behavior is spec-compliant.

---

### Option 2: Enable "improve" Strategy (Recommended for Production)
✅ **Pros**:
- Higher premiums buy **actually better strikes** (closer to threshold)
- More intuitive value proposition ("better protection" = better strikes)
- Still maintains monotonicity (strictly improving)
- Matches user expectation that higher premium = better protection

⚠️ **Cons**:
- Slightly more complex (different strikes per tier)
- Requires more Deribit option chain data (more strikes needed)

**Action**: Change `v3_config.toml` line 16:
```toml
strategy = "improve"  # Changed from "same"
```

---

## Verification Checklist

- [x] **Current behavior documented**: All tiers use same strikes (equal favorability)
- [x] **Spec compliance verified**: "At least as favorable" requirement satisfied
- [x] **Improve strategy tested**: Confirmed strikes get closer to threshold for higher tiers
- [x] **Monotonicity verified**: Both strategies satisfy monotonicity requirement
- [x] **Code flow reviewed**: Strike selection logic correctly implements both strategies

---

## Conclusion

✅ **Current Implementation**: Strike ranges satisfy spec requirement ("at least as favorable")

✅ **Available Enhancement**: "improve" strategy exists and **does make strikes more favorable** for higher tiers

**Recommendation**: 
- **For MVP/Demo**: Keep `strategy = "same"` (current) - simpler and spec-compliant
- **For Production**: Consider `strategy = "improve"` - provides actual strike improvement for higher premiums

Both options are valid and spec-compliant. The choice depends on whether you want to emphasize "same strikes, more notional" vs. "better strikes, more notional" for higher tiers.









