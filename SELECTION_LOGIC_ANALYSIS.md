# Selection Logic Analysis - Kalshi Demo V3

## Issues Identified

### 1. "How High" Event Selection Logic

**Current Behavior:**
- Shows top 2 markets by volume: **$250K** and **$300K**
- Selection is purely volume-based (line 850: `sorted(markets, key=lambda x: x['volume'], reverse=True)[:2]`)
- Total volume displayed: $23.6M

**Problems:**
1. **Price Proximity**: $250K and $300K are only $50K apart (20% difference), which may not provide meaningful choice diversity
2. **Volume Bias**: Highest volume markets might not represent the most interesting or relevant price points
3. **Missing Lower Thresholds**: Current selection doesn't show lower thresholds (e.g., $200K, $150K) that might have significant volume
4. **User Expectation**: Users might expect to see more diverse price points (e.g., $200K vs $300K, or $150K vs $250K)

**Code Location:**
```python
# Line 843-850 in api/main.py
# Process "how" events (how high/how low) - group by series and show top 2 by volume
how_events = []
for series_ticker, markets in how_events_by_series.items():
    # Calculate total volume across ALL markets in series (not just displayed ones)
    total_volume_all = sum(m['volume'] for m in markets)
    
    # Sort by volume descending and take top 2
    sorted_markets = sorted(markets, key=lambda x: x['volume'], reverse=True)[:2]
```

**Recommendations:**
1. **Price Diversity Strategy**: Instead of pure volume-based selection, prioritize markets with meaningful price differences
   - Option A: Select markets with largest price gap (e.g., lowest threshold with good volume + highest threshold with good volume)
   - Option B: Select markets at different percentiles (e.g., 25th percentile threshold + 75th percentile threshold)
   - Option C: Ensure minimum price difference (e.g., at least $50K or 30% difference)

2. **Hybrid Approach**: Combine volume and price diversity
   - Filter markets with volume above a threshold (e.g., top 50% by volume)
   - From filtered set, select 2 markets with maximum price difference
   - Fallback to pure volume-based if no diverse options available

3. **User Preference**: Consider showing lower thresholds if they exist
   - For "how high" events, users might want to see both conservative ($150K-$200K) and optimistic ($250K-$300K) options

---

### 2. "When Will" Event Selection Logic

**Current Behavior:**
- Shows 2 choices, both labeled **"Before January 2025"**
- All markets have the same settlement date: `2025-01-02T15:00:00Z`
- Code attempts to find different dates but fails when all dates are identical

**Problems:**
1. **Duplicate Labels**: Both choices show identical date labels, confusing users
2. **Date Diversity Logic**: The logic (lines 746-756) tries to find markets with different dates, but if none exist, it still shows 2 choices
3. **No Fallback Strategy**: When all markets share the same date, there's no alternative differentiation strategy

**Code Location:**
```python
# Line 724-759 in api/main.py
# Process "when will" events - group by series and show top 2 by volume
when_events = []
for series_ticker, markets in when_events_by_series.items():
    # ... date sorting logic ...
    
    # Ensure we have markets with different dates - if top 2 have same date, get next one
    if len(sorted_markets) >= 2:
        date1 = get_sort_date(sorted_markets[0])
        date2 = get_sort_date(sorted_markets[1])
        if date1 == date2:
            # Find next market with different date
            for mkt in sorted_by_date:
                mkt_date = get_sort_date(mkt)
                if mkt_date != date1 and mkt not in sorted_markets:
                    sorted_markets[1] = mkt
                    break
```

**Recommendations:**
1. **Single Choice Fallback**: If all markets have the same date, show only 1 choice instead of 2 duplicates
   ```python
   if date1 == date2 and len(markets) > 0:
       # All markets have same date - show only top 1 by volume
       sorted_markets = sorted_markets[:1]
   ```

2. **Alternative Differentiation**: When dates are identical, differentiate by:
   - Different thresholds (if available in ticker)
   - Different volumes (show highest and lowest volume options)
   - Market ticker identifiers

3. **Date Range Expansion**: Fetch more markets or different series to find date diversity
   - Check if other series tickers have different settlement dates
   - Expand date range search beyond current markets

4. **User Communication**: If only 1 choice is available, clearly communicate this to users
   - Show message: "Only one date option available for this event"
   - Or: "All markets settle on [date]"

---

## Data Analysis Needed

To make informed recommendations, we should check:

1. **Available Markets for "How High"**:
   - What thresholds are available? (e.g., $150K, $200K, $250K, $300K, $350K)
   - What are their volumes?
   - Are there markets with lower thresholds that have significant volume?

2. **Available Markets for "When Will"**:
   - Are there markets with different settlement dates?
   - If not, are there other series tickers with different dates?
   - What's the date range of available markets?

3. **Volume Distribution**:
   - Is volume evenly distributed across thresholds?
   - Are there clear "popular" price points?
   - Should we prioritize volume or diversity?

---

## Proposed Solutions

### Solution 1: Price Diversity for "How High" Events
```python
# Instead of: sorted(markets, key=lambda x: x['volume'], reverse=True)[:2]
# Use: Select markets with maximum price diversity while maintaining minimum volume

def select_diverse_markets(markets, min_volume_pct=0.1):
    """Select 2 markets with maximum price difference and good volume."""
    if len(markets) < 2:
        return markets
    
    # Filter markets with volume above threshold
    total_vol = sum(m['volume'] for m in markets)
    min_vol = total_vol * min_volume_pct
    filtered = [m for m in markets if m['volume'] >= min_vol]
    
    if len(filtered) < 2:
        filtered = sorted(markets, key=lambda x: x['volume'], reverse=True)[:2]
    
    # Find pair with maximum price difference
    max_diff = 0
    best_pair = None
    for i, m1 in enumerate(filtered):
        for m2 in filtered[i+1:]:
            diff = abs(m1['threshold_price'] - m2['threshold_price'])
            if diff > max_diff:
                max_diff = diff
                best_pair = (m1, m2)
    
    return list(best_pair) if best_pair else filtered[:2]
```

### Solution 2: Single Choice for "When Will" with Same Dates
```python
# After date sorting logic:
if len(sorted_markets) >= 2:
    date1 = get_sort_date(sorted_markets[0])
    date2 = get_sort_date(sorted_markets[1])
    if date1 == date2:
        # Check if ANY markets have different dates
        unique_dates = set(get_sort_date(m) for m in markets)
        if len(unique_dates) == 1:
            # All markets have same date - show only top 1
            sorted_markets = sorted_markets[:1]
            logger.info(f"All markets for {series_ticker} have same date, showing single choice")
        else:
            # Find market with different date
            for mkt in sorted_by_date:
                mkt_date = get_sort_date(mkt)
                if mkt_date != date1 and mkt not in sorted_markets:
                    sorted_markets[1] = mkt
                    break
```

---

## Next Steps

1. **Investigate Available Markets**: Query Kalshi API to see all available thresholds and dates
2. **Test Selection Strategies**: Implement and test different selection algorithms
3. **User Testing**: Get feedback on which selection approach feels most intuitive
4. **Performance Impact**: Ensure selection logic doesn't significantly slow down API responses

