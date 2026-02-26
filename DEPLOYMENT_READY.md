# ✅ Kalshi Demo V3 - Deployment Ready

## Pre-Deployment Checklist - ALL COMPLETE ✅

### ✅ Files Created
- [x] `kalshi_demo_v3/requirements.txt` - Copied from v2, all dependencies included
- [x] `kalshi_demo_v3/frontend/package.json` - Frontend dependencies configured
- [x] `kalshi_demo_v3/frontend/vite.config.js` - Build configuration
- [x] `kalshi_demo_v3/frontend/tailwind.config.js` - Styling configuration
- [x] `kalshi_demo_v3/frontend/postcss.config.js` - PostCSS configuration
- [x] `kalshi_demo_v3/frontend/index.html` - Frontend entry point
- [x] `kalshi_demo_v3/frontend/src/` - All React components copied from v2

### ✅ Backend Configuration
- [x] Static file serving added to `kalshi_demo_v3/api/main.py`
- [x] Health check endpoint `/health` added
- [x] Frontend paths updated to use `kalshi_demo_v3` instead of `kalshi_demo_v2`
- [x] API endpoints compatible with frontend

### ✅ Render Configuration
- [x] `render.yaml` updated - Only `kalshi-demo` service changed
- [x] Service name: `kalshi-demo` (unchanged - updates in place)
- [x] Domains: `kalshi-demo.atticustrade.com`, `kalshi.atticustrade.com` (unchanged)
- [x] Build command: Points to `kalshi_demo_v3/`
- [x] Start command: Points to `kalshi_demo_v3/`
- [x] Environment variables: Updated to v3 paths

### ✅ Other Services - NO CHANGES
- [x] `retro-demo-api` - Unchanged (lines 2-31)
- [x] `atticusPro_liveDemo` - Unchanged (lines 33-47)

## Git Status

**Files Ready to Commit:**
```
M  render.yaml                    (Updated kalshi-demo service to v3)
?? kalshi_demo_v3/                (New directory with all v3 code)
```

**Files NOT Changed (Safe):**
- `retro_demo/` - Unchanged
- `institutional_frontend/` - Unchanged
- `kalshi_demo_v2/` - Remains in repo (for rollback if needed)

## Deployment Steps

### Step 1: Review Changes
```bash
git diff render.yaml  # Verify only kalshi-demo section changed
git status            # Review files to be committed
```

### Step 2: Commit Changes
```bash
git add kalshi_demo_v3/
git add render.yaml
git commit -m "Update Kalshi Demo to V3 - Deploy in place of V2

- Update render.yaml: Change kalshi-demo service from v2 to v3
- Add kalshi_demo_v3/ with backend, frontend, and configs
- Maintain same service name and domains (no DNS changes)
- No changes to retro-demo-api or atticusPro_liveDemo services
- Includes improved selection logic and formatting fixes"
```

### Step 3: Push to GitHub
```bash
git push origin main
```

### Step 4: Monitor Render Deployment
1. Go to Render Dashboard → `kalshi-demo` service
2. Watch build logs for:
   - ✅ Python dependencies install successfully
   - ✅ Frontend builds successfully (`npm run build`)
   - ✅ Service starts without errors
3. Check service logs for:
   - ✅ Frontend found and mounted
   - ✅ API endpoints responding
   - ✅ No errors on startup

### Step 5: Verify Deployment
- [ ] Frontend loads: `https://kalshi-demo.atticustrade.com`
- [ ] API responds: `https://kalshi-demo.atticustrade.com/api`
- [ ] Health check: `https://kalshi-demo.atticustrade.com/health`
- [ ] Events load correctly
- [ ] Hedge modal works
- [ ] Protection tiers display correctly
- [ ] Selection logic works (price diversity, date handling)
- [ ] Formatting looks correct

## Rollback Plan (If Needed)

**Quick Rollback:**
```bash
# Revert render.yaml change
git revert HEAD
git push origin main
# Render will rebuild with V2
```

**Manual Rollback in Render Dashboard:**
1. Go to Render Dashboard → `kalshi-demo` service
2. Settings → Environment
3. Change paths back to `kalshi_demo_v2`
4. Trigger manual deploy

## Key Improvements in V3

1. **Selection Logic:**
   - Balanced price diversity (50-75% difference)
   - Single choice for "when will" events with same dates
   - Better threshold extraction from tickers

2. **Formatting:**
   - Reduced white space in event cards
   - Increased font sizes for better readability
   - Improved protection tier display

3. **Backend:**
   - Improved market fetching and processing
   - Better error handling
   - More robust volume/probability extraction

## Expected Deployment Time

- **Build Time:** ~5-10 minutes
- **Deploy Time:** ~2-3 minutes
- **Total:** ~7-13 minutes

## Post-Deployment Verification Checklist

- [ ] Build succeeds in Render logs
- [ ] Service starts successfully
- [ ] Frontend loads at root URL
- [ ] API endpoints respond correctly
- [ ] Events display with correct data
- [ ] Selection logic works (price diversity)
- [ ] Formatting looks professional
- [ ] No errors in browser console
- [ ] No errors in Render service logs
- [ ] Other services unaffected (retro-demo, pro.atticustrade.com)

