# Local Testing Guide - Kalshi Demo V3

## Quick Start

Both servers are now running:

### Backend API Server
- **URL**: http://localhost:8000
- **Status**: Running on port 8000
- **API Docs**: http://localhost:8000/docs (FastAPI Swagger UI)

### Frontend Development Server
- **URL**: http://localhost:3000
- **Status**: Running on port 3000
- **Note**: Currently using V2 frontend (needs update to use V3 API)

---

## Access URLs

### Frontend (Browser)
```
http://localhost:3000
```

### Backend API
```
http://localhost:8000
```

### API Documentation (Swagger)
```
http://localhost:8000/docs
```

### API Root
```
http://localhost:8000/api
```

---

## Testing Strike Range Improvements

### 1. Test API Endpoint Directly

**Position Check**:
```bash
curl "http://localhost:8000/kalshi/position-check?market_id=test&yes_stake_usd=100&no_stake_usd=0"
```

**Protection Tiers** (with improved strikes):
```bash
curl "http://localhost:8000/kalshi/protection-tiers?market_id=test&event_ticker=KXBTC2025100&threshold_price=100000&expiry_date=2026-01-13&yes_stake_usd=100&no_stake_usd=0"
```

### 2. Test in Browser

1. **Open Frontend**: http://localhost:3000
2. **Select an Event**: Click on a BTC price event
3. **Choose Position**: Select YES or NO
4. **View Protection Tiers**: Should see 3 tiers (Light/Standard/Max)
5. **Check Strike Ranges**: Each tier should show different strike ranges:
   - Light: BTC $93,000 – $94,000
   - Standard: BTC $94,000 – $95,000 (closer)
   - Max: BTC $95,000 – $96,000 (closest)

### 3. Verify Strike Improvement

In browser DevTools (F12):
- **Network Tab**: Check API responses
- **Console Tab**: Check for any errors
- **Look for**: Different `strikes` arrays per tier

---

## Frontend Update Needed

**Current Status**: Frontend is using V2 API endpoint (`/kalshi/hedge-quote`)

**Required Update**: Frontend needs to use V3 API endpoint (`/kalshi/protection-tiers`)

**File to Update**: `kalshi_demo_v2/frontend/src/components/HedgeModal.jsx`

**Change Required**:
```jsx
// OLD (V2)
const response = await fetch(
  `${API_BASE}/kalshi/hedge-quote?event_id=${eventTicker}&direction=${selectedPosition}&stake=100`
)

// NEW (V3)
const response = await fetch(
  `${API_BASE}/kalshi/protection-tiers?` +
  `market_id=${marketId}&` +
  `event_ticker=${eventTicker}&` +
  `threshold_price=${threshold}&` +
  `expiry_date=${expiry}&` +
  `yes_stake_usd=${yesStake}&` +
  `no_stake_usd=${noStake}`
)
```

---

## API Endpoints

### V3 Endpoints

**Position Check**:
```
GET /kalshi/position-check
Params:
  - market_id: string
  - yes_stake_usd: float (optional)
  - no_stake_usd: float (optional)
```

**Protection Tiers**:
```
GET /kalshi/protection-tiers
Params:
  - market_id: string
  - event_ticker: string
  - threshold_price: float
  - expiry_date: string (YYYY-MM-DD)
  - yes_stake_usd: float (optional)
  - no_stake_usd: float (optional)
  - spot_price: float (optional)
```

---

## Troubleshooting

### Backend Not Starting

**Check Python Environment**:
```bash
cd kalshi_demo_v3
python --version  # Should be 3.11+
pip install -r requirements.txt  # If needed
```

**Check Port 8000**:
```bash
lsof -i :8000  # Check if port is in use
```

### Frontend Not Starting

**Check Node.js**:
```bash
node --version  # Should be 18+
npm --version
```

**Install Dependencies**:
```bash
cd kalshi_demo_v2/frontend
npm install
```

**Check Port 3000**:
```bash
lsof -i :3000  # Check if port is in use
```

### CORS Issues

Backend should allow `localhost:3000`. Check `api/main.py` for CORS configuration.

### API Connection Issues

**Check API Base URL**:
- Frontend uses: `http://localhost:8000` (development)
- Verify in browser console: `console.log(API_BASE)`

**Test API Directly**:
```bash
curl http://localhost:8000/api
```

---

## Expected Behavior

### Strike Range Display

Each tier should show **different strike ranges**:

```
Light Protection:
  Premium: $10
  Max Payout: $12
  Strike Range: BTC $93,000 – $94,000

Standard Protection:
  Premium: $20
  Max Payout: $24
  Strike Range: BTC $94,000 – $95,000  ← Closer to threshold

Max Protection:
  Premium: $30
  Max Payout: $36
  Strike Range: BTC $95,000 – $96,000  ← Closest to threshold
```

### Verification Checklist

- [ ] Backend running on port 8000
- [ ] Frontend running on port 3000
- [ ] Can access http://localhost:3000
- [ ] Can access http://localhost:8000/docs
- [ ] API returns different strikes per tier
- [ ] Frontend displays different strike ranges per tier
- [ ] Strike ranges improve (closer to threshold) for higher tiers

---

## Stopping Servers

**Backend**:
```bash
# Find process
ps aux | grep uvicorn

# Kill process
kill <PID>
# OR
pkill -f "uvicorn api.main:app"
```

**Frontend**:
```bash
# Find process
ps aux | grep vite

# Kill process
kill <PID>
# OR
pkill -f "vite"
```

---

## Next Steps

1. ✅ Backend running with improved strike selection
2. ✅ Frontend running (V2, needs update)
3. ⚠️ Update frontend to use V3 API endpoint
4. ⚠️ Test strike range display in browser
5. ⚠️ Verify strike improvement visually









