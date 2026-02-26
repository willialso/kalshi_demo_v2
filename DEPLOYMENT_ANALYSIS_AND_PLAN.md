# Kalshi Demo V3 Deployment Analysis & Plan

## Current State Analysis

### Render Services (from render.yaml)

1. **retro-demo-api** (Historical Retro Demo)
   - Service name: `retro-demo-api`
   - Path: `retro_demo/`
   - Domains: `retro-api.atticustrade.com`, `retro.atticustrade.com`, `www.retro.atticustrade.com`
   - Status: ✅ **MUST NOT BE MODIFIED** - Working correctly
   - Risk: **NONE** - Separate service, separate paths

2. **atticusPro_liveDemo** (Platform Demo)
   - Service name: `atticusPro_liveDemo`
   - Type: Static site
   - Path: `institutional_frontend/`
   - Domain: `pro.atticustrade.com`
   - Status: ✅ **MUST NOT BE MODIFIED** - Separate static service
   - Risk: **NONE** - Separate service, separate paths

3. **kalshi-demo** (Currently V2)
   - Service name: `kalshi-demo`
   - Path: `kalshi_demo_v2/`
   - Domains: `kalshi-demo.atticustrade.com`, `kalshi.atticustrade.com`
   - Status: ⚠️ **NEEDS UPDATE TO V3** - This is what we're replacing
   - Risk: **LOW** - Same service name, just path change

### Key Findings

✅ **Safe to Deploy V3:**
- All services are isolated by path (`retro_demo/`, `institutional_frontend/`, `kalshi_demo_v2/`)
- V3 will use `kalshi_demo_v3/` path - no conflicts
- Service name stays `kalshi-demo` - Render will update in place
- Domains stay the same - no DNS changes needed

⚠️ **Missing Files in V3:**
- ❌ `kalshi_demo_v3/requirements.txt` - **NEEDS TO BE CREATED**
- ❌ `kalshi_demo_v3/frontend/package.json` - **NEEDS TO BE CREATED**
- ❌ `kalshi_demo_v3/frontend/` - **NEEDS TO BE SET UP** (currently only has `src/`)

✅ **V3 Has:**
- ✅ Backend API (`kalshi_demo_v3/api/main.py`)
- ✅ Config files (`kalshi_demo_v3/configs/`)
- ✅ Connectors (`kalshi_demo_v3/connectors/`)
- ✅ Services (`kalshi_demo_v3/services/`)
- ✅ Utils (`kalshi_demo_v3/utils/`)

## Deployment Plan

### Phase 1: Prepare V3 for Deployment (Before Git Push)

#### 1.1 Create Missing Files

**A. Create `kalshi_demo_v3/requirements.txt`**
- Copy from `kalshi_demo_v2/requirements.txt`
- Verify all dependencies are compatible with V3 code
- May need to add any new dependencies used in V3

**B. Set Up Frontend**
- Copy `kalshi_demo_v2/frontend/` structure to `kalshi_demo_v3/frontend/`
- Update `package.json` if needed
- Ensure `vite.config.js` exists
- Ensure build process works (`npm run build`)

**C. Verify Frontend Compatibility**
- V3 backend API endpoints must match what frontend expects
- Check API base URL configuration
- Verify all API routes are compatible

#### 1.2 Update render.yaml

**Current V2 Configuration (lines 49-79):**
```yaml
  # Kalshi Demo Platform V2 - Single Web Service (Backend + Frontend)
  - type: web
    name: kalshi-demo
    env: python
    region: oregon
    plan: starter
    buildCommand: pip install -r kalshi_demo_v2/requirements.txt && cd kalshi_demo_v2/frontend && npm ci && npm run build
    startCommand: cd /opt/render/project/src/kalshi_demo_v2 && PYTHONPATH=/opt/render/project/src/kalshi_demo_v2 python3 -m uvicorn api.main:app --host 0.0.0.0 --port $PORT
    envVars:
      - key: PYTHONPATH
        value: /opt/render/project/src/kalshi_demo_v2
      - key: KALSHI_DEMO_FRONTEND_ROOT
        value: /opt/render/project/src/kalshi_demo_v2/frontend/dist
```

**New V3 Configuration:**
```yaml
  # Kalshi Demo Platform V3 - Single Web Service (Backend + Frontend)
  - type: web
    name: kalshi-demo
    env: python
    region: oregon
    plan: starter
    buildCommand: pip install -r kalshi_demo_v3/requirements.txt && cd kalshi_demo_v3/frontend && npm ci && npm run build
    startCommand: cd /opt/render/project/src/kalshi_demo_v3 && PYTHONPATH=/opt/render/project/src/kalshi_demo_v3 python3 -m uvicorn api.main:app --host 0.0.0.0 --port $PORT
    envVars:
      - key: PYTHONPATH
        value: /opt/render/project/src/kalshi_demo_v3
      - key: KALSHI_DEMO_FRONTEND_ROOT
        value: /opt/render/project/src/kalshi_demo_v3/frontend/dist
```

**Key Changes:**
- `kalshi_demo_v2` → `kalshi_demo_v3` (4 occurrences)
- Service name stays `kalshi-demo` (Render will update in place)
- Domains stay the same (no DNS changes)

### Phase 2: Pre-Deployment Verification

#### 2.1 Local Testing Checklist
- [ ] V3 backend runs locally (`python -m uvicorn api.main:app`)
- [ ] V3 frontend builds successfully (`npm run build`)
- [ ] V3 frontend connects to V3 backend
- [ ] All API endpoints work correctly
- [ ] Frontend displays events correctly
- [ ] Hedge modal works correctly
- [ ] Protection tiers display correctly

#### 2.2 File Structure Verification
- [ ] `kalshi_demo_v3/requirements.txt` exists
- [ ] `kalshi_demo_v3/frontend/package.json` exists
- [ ] `kalshi_demo_v3/frontend/vite.config.js` exists
- [ ] `kalshi_demo_v3/frontend/dist/` can be built
- [ ] `kalshi_demo_v3/api/main.py` serves static files correctly

#### 2.3 Compatibility Checks
- [ ] V3 API endpoints match frontend expectations
- [ ] Environment variables are compatible
- [ ] No breaking changes in API responses
- [ ] Frontend API base URL is correct

### Phase 3: Git Push Strategy

#### 3.1 What to Commit

**Files to Add:**
```bash
# V3 files (new)
git add kalshi_demo_v3/

# Updated render.yaml
git add render.yaml

# Any updated frontend files (if copied from v2)
git add kalshi_demo_v3/frontend/
```

**Files NOT to Commit:**
- `kalshi_demo_v2/` - Keep as-is (backup/reference)
- `retro_demo/` - Unchanged
- `institutional_frontend/` - Unchanged
- `render.yaml` changes to other services - Only update kalshi-demo section

#### 3.2 Commit Message
```
Update Kalshi Demo to V3 - Deploy in place of V2

- Update render.yaml: Change kalshi-demo service from v2 to v3
- Add kalshi_demo_v3/ with backend, frontend, and configs
- Maintain same service name and domains (no DNS changes)
- No changes to retro-demo-api or atticusPro_liveDemo services
```

#### 3.3 Git Commands
```bash
# Stage changes
git add kalshi_demo_v3/
git add render.yaml

# Review changes
git status
git diff render.yaml  # Verify only kalshi-demo section changed

# Commit
git commit -m "Update Kalshi Demo to V3 - Deploy in place of V2"

# Push
git push origin main
```

### Phase 4: Render Deployment

#### 4.1 What Happens on Push

1. **Render Detects Changes:**
   - Render monitors `render.yaml` for changes
   - Detects `kalshi-demo` service configuration changed
   - Service name unchanged → Render updates existing service

2. **Build Process:**
   - Runs: `pip install -r kalshi_demo_v3/requirements.txt`
   - Runs: `cd kalshi_demo_v3/frontend && npm ci && npm run build`
   - Creates: `kalshi_demo_v3/frontend/dist/`

3. **Start Process:**
   - Runs: `cd /opt/render/project/src/kalshi_demo_v3 && python3 -m uvicorn api.main:app`
   - Sets: `PYTHONPATH=/opt/render/project/src/kalshi_demo_v3`
   - Sets: `KALSHI_DEMO_FRONTEND_ROOT=/opt/render/project/src/kalshi_demo_v3/frontend/dist`

4. **Service Update:**
   - Same service name (`kalshi-demo`)
   - Same domains (`kalshi-demo.atticustrade.com`, `kalshi.atticustrade.com`)
   - No DNS changes needed
   - Zero downtime deployment (Render handles this)

#### 4.2 Other Services Impact

**retro-demo-api:**
- ✅ **NO IMPACT** - Separate service, separate paths
- render.yaml section unchanged
- Build/start commands unchanged

**atticusPro_liveDemo:**
- ✅ **NO IMPACT** - Separate static service, separate paths
- render.yaml section unchanged
- Build command unchanged

### Phase 5: Post-Deployment Verification

#### 5.1 Immediate Checks (5 minutes after push)
- [ ] Render build succeeds (check build logs)
- [ ] Service starts successfully (check logs)
- [ ] Health check passes (`/health` endpoint)
- [ ] Frontend loads (`https://kalshi-demo.atticustrade.com`)
- [ ] API responds (`https://kalshi-demo.atticustrade.com/api`)

#### 5.2 Functional Checks (10 minutes after deployment)
- [ ] Events load correctly
- [ ] Event cards display properly
- [ ] Hedge modal opens
- [ ] Protection tiers display
- [ ] Selection logic works (price diversity, date handling)
- [ ] Formatting looks correct (reduced white space, larger fonts)

#### 5.3 Rollback Plan (If Issues)

**Option A: Quick Rollback via Git**
```bash
# Revert render.yaml change
git revert HEAD
git push origin main
# Render will rebuild with V2
```

**Option B: Manual Rollback in Render Dashboard**
1. Go to Render Dashboard → `kalshi-demo` service
2. Go to Settings → Environment
3. Manually change paths back to `kalshi_demo_v2`
4. Trigger manual deploy

**Option C: Keep V2 Available**
- V2 files remain in repo (`kalshi_demo_v2/`)
- Can switch back by updating render.yaml
- No data loss, just path change

## Risk Assessment

### Low Risk ✅
- **Service Isolation**: All services use different paths
- **Service Name**: Same name = Render updates in place (no new service)
- **Domains**: Same domains = No DNS changes needed
- **Rollback**: Easy to revert (just change render.yaml)

### Medium Risk ⚠️
- **Missing Files**: V3 needs `requirements.txt` and frontend setup
- **API Compatibility**: Must ensure V3 API matches frontend expectations
- **Build Process**: Frontend build must work correctly

### Mitigation Strategies
1. **Test Locally First**: Verify everything works before pushing
2. **Incremental Updates**: Can update render.yaml in stages if needed
3. **Monitor Build Logs**: Watch Render build logs for errors
4. **Quick Rollback**: Keep V2 code available for quick revert

## Critical Pre-Deployment Checklist

### Must Complete Before Push:
- [ ] Create `kalshi_demo_v3/requirements.txt`
- [ ] Set up `kalshi_demo_v3/frontend/` (copy from v2 if needed)
- [ ] Verify frontend builds successfully
- [ ] Test V3 locally (backend + frontend)
- [ ] Update `render.yaml` (only kalshi-demo section)
- [ ] Verify render.yaml changes (no other services modified)
- [ ] Review git diff before commit
- [ ] Ensure V2 code remains in repo (for rollback)

### Must Verify After Push:
- [ ] Render build succeeds
- [ ] Service starts without errors
- [ ] Frontend loads correctly
- [ ] API endpoints respond
- [ ] No impact on retro-demo-api
- [ ] No impact on atticusPro_liveDemo

## Summary

**Deployment Strategy:**
- ✅ Update existing `kalshi-demo` service (same name, same domains)
- ✅ Change paths from `kalshi_demo_v2` → `kalshi_demo_v3`
- ✅ No changes to other services
- ✅ Easy rollback if needed

**Key Actions Required:**
1. Create missing V3 files (`requirements.txt`, frontend setup)
2. Update `render.yaml` (only kalshi-demo section)
3. Test locally before pushing
4. Push to GitHub
5. Monitor Render deployment
6. Verify functionality

**Estimated Time:**
- Preparation: 30-60 minutes
- Testing: 15-30 minutes
- Deployment: 5-10 minutes (automatic)
- Verification: 10-15 minutes
- **Total: ~1-2 hours**

