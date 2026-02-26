# ✅ Servers Running - Ready for Testing

## Current Status

### ✅ Backend API (V3) - Port 8001
- **Status**: Running
- **URL**: http://localhost:8001
- **API Docs**: http://localhost:8001/docs
- **API Root**: http://localhost:8001/api

### ✅ Frontend (V2) - Port 3000
- **Status**: Running  
- **URL**: http://localhost:3000

---

## 🌐 Access URLs

### Frontend (Browser)
```
http://localhost:3000
```

### Backend API
```
http://localhost:8001
```

### API Documentation (Swagger UI)
```
http://localhost:8001/docs
```

---

## ⚠️ Important: Frontend API Configuration

**Current Issue**: Frontend is configured to use `http://localhost:8000`, but V3 backend is on port **8001**.

### Option 1: Update Frontend Environment Variable (Recommended)

Set environment variable before starting frontend:
```bash
export VITE_API_URL=http://localhost:8001
cd kalshi_demo_v2/frontend
npm run dev
```

### Option 2: Update Frontend Code

Edit `kalshi_demo_v2/frontend/src/components/HedgeModal.jsx`:
```jsx
const API_BASE = import.meta.env.VITE_API_URL || (import.meta.env.MODE === 'production' ? '' : 'http://localhost:8001')
```

### Option 3: Use Port 8000 (If Available)

If port 8000 is free, restart backend on port 8000:
```bash
# Stop current backend
pkill -f "uvicorn.*api.main:app"

# Start on port 8000
cd kalshi_demo_v3
python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
```

---

## 🧪 Test API Endpoints

### Test API Root
```bash
curl http://localhost:8001/api
```

### Test Position Check
```bash
curl 'http://localhost:8001/kalshi/position-check?market_id=test&yes_stake_usd=100&no_stake_usd=0'
```

### Test Protection Tiers (with improved strikes)
```bash
curl 'http://localhost:8001/kalshi/protection-tiers?market_id=test&event_ticker=KXBTC2025100&threshold_price=100000&expiry_date=2026-01-13&yes_stake_usd=100&no_stake_usd=0'
```

---

## 📋 Expected Response Format

### Protection Tiers Response
```json
{
  "status": "available",
  "tiers": [
    {
      "tier": "Light Protection",
      "premium_usd": 10.0,
      "max_payout_usd": 12.0,
      "strike_range": "BTC $93,000 – $94,000",
      "coverage_pct": 12.0,
      "strikes": [93000.0, 94000.0]
    },
    {
      "tier": "Standard Protection",
      "premium_usd": 20.0,
      "max_payout_usd": 24.0,
      "strike_range": "BTC $94,000 – $95,000",
      "coverage_pct": 24.0,
      "strikes": [94000.0, 95000.0]
    },
    {
      "tier": "Max Protection",
      "premium_usd": 30.0,
      "max_payout_usd": 36.0,
      "strike_range": "BTC $95,000 – $96,000",
      "coverage_pct": 36.0,
      "strikes": [95000.0, 96000.0]
    }
  ]
}
```

**Key Feature**: Notice strikes improve across tiers (93K → 94K → 95K)

---

## 🔍 Testing in Browser

1. **Open Frontend**: http://localhost:3000
2. **Update API URL** (if needed):
   - Open browser DevTools (F12)
   - Console tab: Check `API_BASE` value
   - If wrong, set environment variable and restart frontend
3. **Select Event**: Click on a BTC price event
4. **Choose Position**: Select YES or NO
5. **View Protection Tiers**: Should see 3 tiers
6. **Verify Strike Ranges**: Each tier should show different strikes:
   - Light: BTC $93,000 – $94,000
   - Standard: BTC $94,000 – $95,000 (closer)
   - Max: BTC $95,000 – $96,000 (closest)

---

## 🛑 Stop Servers

### Stop Backend (Port 8001)
```bash
pkill -f "uvicorn.*api.main:app"
```

### Stop Frontend (Port 3000)
```bash
pkill -f "vite.*kalshi_demo_v2"
```

### Stop All
```bash
pkill -f "uvicorn.*api.main:app" && pkill -f "vite.*kalshi_demo_v2"
```

---

## 📚 Documentation

- **Quick Start**: `QUICK_START.md`
- **Full Testing Guide**: `LOCAL_TESTING_GUIDE.md`
- **Frontend Compatibility**: `FRONTEND_COMPATIBILITY.md`
- **Strike Improvement**: `STRIKE_IMPROVEMENT_FIX.md`

---

## ✅ Verification Checklist

- [x] Backend running on port 8001
- [x] Frontend running on port 3000
- [ ] Frontend configured to use port 8001 (or backend moved to 8000)
- [ ] Can access http://localhost:3000
- [ ] Can access http://localhost:8001/docs
- [ ] API returns different strikes per tier
- [ ] Frontend displays different strike ranges per tier
- [ ] Strike ranges improve (closer to threshold) for higher tiers









