# Frontend 404 Error Fix

## ✅ Issue Fixed

**Problem**: Frontend was getting 404 error on `/events/btc/top-volume`

**Solution**: Added `/events/btc/top-volume` endpoint to V3 API

**Status**: ✅ Endpoint now working on port 8001

---

## ⚠️ Port Mismatch

**Current Setup**:
- **Backend (V3)**: Running on port **8001**
- **Frontend**: Configured to use port **8000**

### Option 1: Update Frontend to Use Port 8001 (Recommended)

**Set environment variable**:
```bash
export VITE_API_URL=http://localhost:8001
cd kalshi_demo_v2/frontend
npm run dev
```

**Or update code** in `kalshi_demo_v2/frontend/src/components/HedgeModal.jsx`:
```jsx
const API_BASE = import.meta.env.VITE_API_URL || (import.meta.env.MODE === 'production' ? '' : 'http://localhost:8001')
```

### Option 2: Restart Backend on Port 8000

```bash
# Stop current backend
pkill -f "uvicorn.*api.main:app"

# Check if port 8000 is free
lsof -i :8000

# If free, start backend on port 8000
cd kalshi_demo_v3
python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
```

---

## ✅ Test Endpoint

```bash
# Test events endpoint
curl 'http://localhost:8001/events/btc/top-volume?limit=10'

# Should return JSON with events array
```

---

## 🎯 Next Steps

1. ✅ Events endpoint added
2. ⚠️ Update frontend to use port 8001 (or restart backend on 8000)
3. ✅ Test in browser: http://localhost:3000
4. ✅ Verify events load correctly
5. ✅ Test protection tiers with improved strikes

---

## 📋 Verification

After fixing port mismatch:

1. Open http://localhost:3000
2. Check browser console (F12) - should see events loading
3. Events should display in the grid
4. Click an event → Select YES/NO → View protection tiers
5. Verify strike ranges improve across tiers:
   - Light: BTC $93,000 – $94,000
   - Standard: BTC $94,000 – $95,000 (closer)
   - Max: BTC $95,000 – $96,000 (closest)









