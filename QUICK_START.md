# Quick Start - Local Testing

## ✅ Current Status

**Backend**: Port 8000 (may need to start V3 server)
**Frontend**: Port 3000 (running)

---

## 🚀 Start Servers

### Option 1: Use Start Script (Recommended)

```bash
cd kalshi_demo_v3
./START_SERVERS.sh
```

### Option 2: Manual Start

**Terminal 1 - Backend**:
```bash
cd kalshi_demo_v3
python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
```

**Terminal 2 - Frontend**:
```bash
cd kalshi_demo_v2/frontend
npm run dev
```

---

## 🌐 Access URLs

- **Frontend**: http://localhost:3000
- **Backend API**: http://localhost:8000
- **API Docs**: http://localhost:8000/docs
- **API Root**: http://localhost:8000/api

---

## 🧪 Test API Endpoints

### Test Position Check
```bash
curl 'http://localhost:8000/kalshi/position-check?market_id=test&yes_stake_usd=100&no_stake_usd=0'
```

### Test Protection Tiers (with improved strikes)
```bash
curl 'http://localhost:8000/kalshi/protection-tiers?market_id=test&event_ticker=KXBTC2025100&threshold_price=100000&expiry_date=2026-01-13&yes_stake_usd=100&no_stake_usd=0'
```

---

## 📋 Expected Response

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

**Note**: Strikes improve across tiers (93K → 94K → 95K)

---

## 🔍 Verify Strike Improvement

1. Open http://localhost:3000 in browser
2. Select a BTC event
3. Choose YES or NO position
4. View protection tiers
5. Check strike ranges - should be different per tier:
   - Light: $93K - $94K
   - Standard: $94K - $95K (closer)
   - Max: $95K - $96K (closest)

---

## ⚠️ Frontend Update Needed

**Current**: Frontend uses V2 API (`/kalshi/hedge-quote`)
**Required**: Update to V3 API (`/kalshi/protection-tiers`)

See `FRONTEND_COMPATIBILITY.md` for migration details.

---

## 🛑 Stop Servers

```bash
# Stop backend
pkill -f "uvicorn.*api.main:app"

# Stop frontend
pkill -f "vite.*kalshi_demo_v2"
```

---

## 📚 More Info

- **Full Testing Guide**: `LOCAL_TESTING_GUIDE.md`
- **Frontend Compatibility**: `FRONTEND_COMPATIBILITY.md`
- **Strike Improvement**: `STRIKE_IMPROVEMENT_FIX.md`









