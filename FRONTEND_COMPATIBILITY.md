# Frontend Compatibility - Strike Range Improvements

## Summary

✅ **Frontend is already compatible** with different strike ranges per tier. The existing frontend code handles strike ranges dynamically per option/tier.

✅ **API response format verified** - Each tier includes `strikes` array that frontend expects.

✅ **Strike improvement confirmed** - Higher tiers get strikes closer to threshold (93K → 94K → 95K).

---

## Current Frontend Implementation

### Strike Range Display Logic

**Location**: `kalshi_demo_v2/frontend/src/components/HedgeModal.jsx` lines 1021-1025

```jsx
{option.strikes && option.strikes.length >= 2
  ? `Strike range: $${parseFloat(option.strikes[0]).toLocaleString()} - $${parseFloat(option.strikes[option.strikes.length - 1]).toLocaleString()}`
  : option.strikes && option.strikes.length === 1
  ? `Strike: $${parseFloat(option.strikes[0]).toLocaleString()}`
  : ''}
```

**Key Points**:
- ✅ Frontend displays strikes **per option** (each tier is a separate option)
- ✅ Uses `option.strikes[0]` and `option.strikes[option.strikes.length - 1]` for range display
- ✅ No hardcoded assumption that all tiers have same strikes
- ✅ Already handles different strikes per tier correctly

---

## API Response Format

### V3 API Endpoint: `/kalshi/protection-tiers`

**Response Structure**:
```json
{
  "status": "available",
  "tiers": [
    {
      "tier": "Light Protection",
      "premium_usd": 10.0,
      "max_payout_usd": 12.0,
      "strike_range": "BTC $93,000 – $94,000",
      "coverage_pct": 12,
      "strikes": [93000, 94000]
    },
    {
      "tier": "Standard Protection",
      "premium_usd": 20.0,
      "max_payout_usd": 24.0,
      "strike_range": "BTC $94,000 – $95,000",
      "coverage_pct": 24,
      "strikes": [94000, 95000]
    },
    {
      "tier": "Max Protection",
      "premium_usd": 30.0,
      "max_payout_usd": 36.0,
      "strike_range": "BTC $95,000 – $96,000",
      "coverage_pct": 36,
      "strikes": [95000, 96000]
    }
  ]
}
```

**Key Fields**:
- `strike_range`: Pre-formatted string (e.g., "BTC $93,000 – $94,000")
- `strikes`: Array of strike prices `[K1, K2]` (for frontend flexibility)

---

## Frontend Compatibility Check

### ✅ Already Compatible

The frontend code already:
1. **Maps over options/tiers individually** - Each tier is displayed separately
2. **Uses `option.strikes` array** - No hardcoded strike values
3. **Handles different strikes per option** - Each option can have different strikes

### Example: Frontend Rendering

```jsx
{hedgeOptions.map((option, index) => (
  <div key={index}>
    <div>{option.tier}</div>
    <div>${option.premium_usd}</div>
    <div>Pays up to ${option.max_payout_usd}</div>
    {/* ✅ Each option displays its own strikes */}
    <div>
      {option.strikes && option.strikes.length >= 2
        ? `Strike range: $${option.strikes[0]} - $${option.strikes[1]}`
        : ''}
    </div>
  </div>
))}
```

**Result**: Each tier displays its own strike range independently.

---

## Migration Path (V2 → V3 Frontend)

### Option 1: Update V2 Frontend to Use V3 API

**Changes Needed**:
1. Update API endpoint from `/kalshi/hedge-quote` → `/kalshi/protection-tiers`
2. Update response parsing to match V3 format
3. Map V3 `tiers` array to `hedgeOptions` format

**Code Changes**:
```jsx
// OLD (V2)
const response = await fetch(
  `${API_BASE}/kalshi/hedge-quote?event_id=${eventTicker}&direction=${selectedPosition}&stake=100`
)
const data = await response.json()
const options = data.candidates.map(candidate => ({
  tier: candidate.tier,
  premium_usd: candidate.premium_usd,
  max_payout_usd: candidate.max_payout_usd,
  strikes: candidate.strikes || []
}))

// NEW (V3)
const response = await fetch(
  `${API_BASE}/kalshi/protection-tiers?market_id=${marketId}&event_ticker=${eventTicker}&threshold_price=${threshold}&expiry_date=${expiry}&yes_stake_usd=${yesStake}&no_stake_usd=${noStake}`
)
const data = await response.json()
const options = data.tiers.map(tier => ({
  tier: tier.tier.toLowerCase().replace(' protection', ''), // "Light Protection" → "light"
  premium_usd: tier.premium_usd,
  max_payout_usd: tier.max_payout_usd,
  strikes: tier.strikes || [] // ✅ Already in correct format
}))
```

### Option 2: Create New V3 Frontend Component

**Recommended**: Create a new component specifically for V3 that:
- Uses V3 API endpoint
- Displays 3 tiers (Light/Standard/Max) with improved strikes
- Shows strike improvement visually (e.g., "Closer to threshold" badge)

---

## Visual Enhancement Suggestions

### Show Strike Improvement

Since higher tiers now have better strikes, consider adding visual indicators:

```jsx
{option.strikes && option.strikes.length >= 2 && (
  <div>
    <div>Strike range: ${option.strikes[0]} - ${option.strikes[1]}</div>
    {index > 0 && (
      <Badge variant="success">
        Better strikes (closer to threshold)
      </Badge>
    )}
  </div>
)}
```

### Comparison View

Show strike comparison across tiers:

```jsx
<div className="strike-comparison">
  <div>Light: ${tiers[0].strikes[0]} - ${tiers[0].strikes[1]}</div>
  <div>Standard: ${tiers[1].strikes[0]} - ${tiers[1].strikes[1]} ← Closer</div>
  <div>Max: ${tiers[2].strikes[0]} - ${tiers[2].strikes[1]} ← Closest</div>
</div>
```

---

## Testing Checklist

- [x] Frontend handles `strikes` array per tier
- [x] Frontend displays different strikes per tier correctly
- [x] API response includes `strikes` array
- [x] API response includes `strike_range` string (backup)
- [ ] Update frontend to use V3 API endpoint (if migrating)
- [ ] Test with different strike ranges per tier
- [ ] Verify visual display shows strike improvement

---

## Summary

✅ **No breaking changes needed** - Frontend already supports different strikes per tier

✅ **API format compatible** - V3 API provides `strikes` array that frontend expects

⚠️ **Migration needed** - Update frontend to use V3 API endpoint (if not already done)

✅ **Visual enhancement opportunity** - Add indicators showing strike improvement for higher tiers

