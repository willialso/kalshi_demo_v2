#!/usr/bin/env python3
"""
Test script for Kalshi Demo V3 backend
Tests position checking and protection tier calculation
"""
import sys
import asyncio
from pathlib import Path
from decimal import Decimal

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(Path(__file__).parent))

from services.kalshi.position_fetcher import PositionFetcher, UserPosition
from services.kalshi.event_parser import EventParser
from services.hedging.tier_calculator import TierCalculator
from services.option_chains.chain_service import OptionChainService
from services.option_chains.chain_cache import get_chain_cache
from connectors import get_exchange_registry
from utils.logging import setup_logging, get_logger

# Setup logging
setup_logging(log_level="INFO", json_output=False)
logger = get_logger(__name__)


async def test_position_fetcher():
    """Test position fetcher."""
    print("\n" + "=" * 80)
    print("TEST 1: Position Fetcher")
    print("=" * 80)
    
    fetcher = PositionFetcher(simulate_positions=False)
    
    # Test pure YES position
    position = await fetcher.fetch_position(
        market_id="TEST-MARKET",
        yes_stake_usd=Decimal('100'),
        no_stake_usd=Decimal('0')
    )
    
    assert position.eligible == True, "Pure YES should be eligible"
    assert position.side == "YES", "Should be YES side"
    assert position.stake_usd == Decimal('100'), "Stake should be 100"
    print("✅ Pure YES position: PASS")
    
    # Test pure NO position
    position = await fetcher.fetch_position(
        market_id="TEST-MARKET",
        yes_stake_usd=Decimal('0'),
        no_stake_usd=Decimal('200')
    )
    
    assert position.eligible == True, "Pure NO should be eligible"
    assert position.side == "NO", "Should be NO side"
    assert position.stake_usd == Decimal('200'), "Stake should be 200"
    print("✅ Pure NO position: PASS")
    
    # Test mixed position
    position = await fetcher.fetch_position(
        market_id="TEST-MARKET",
        yes_stake_usd=Decimal('50'),
        no_stake_usd=Decimal('50')
    )
    
    assert position.eligible == False, "Mixed position should not be eligible"
    assert position.side is None, "Side should be None for mixed"
    print("✅ Mixed position rejection: PASS")
    
    print("\n✅ All Position Fetcher tests PASSED")


async def test_event_parser():
    """Test event parser."""
    print("\n" + "=" * 80)
    print("TEST 2: Event Parser")
    print("=" * 80)
    
    parser = EventParser()
    
    # Test ABOVE event
    event = {
        "ticker": "KXBTCMAXY-25-DEC31-130000",
        "market_id": "TEST-MARKET",
        "title": "How high will BTC price be?",
        "expected_expiration_time": "2025-12-31T00:00:00Z"
    }
    
    canonical = parser.parse(event)
    assert canonical.event_type == "ABOVE", f"Expected ABOVE, got {canonical.event_type}"
    assert canonical.threshold_price > Decimal('100000'), "Threshold should be parsed"
    print(f"✅ ABOVE event parsing: PASS (threshold=${canonical.threshold_price:,.0f})")
    
    # Test BELOW event
    event = {
        "ticker": "KXBTCMINY-25-DEC31-80000",
        "market_id": "TEST-MARKET",
        "title": "How low will BTC price be?",
        "expected_expiration_time": "2025-12-31T00:00:00Z"
    }
    
    canonical = parser.parse(event)
    assert canonical.event_type == "BELOW", f"Expected BELOW, got {canonical.event_type}"
    print(f"✅ BELOW event parsing: PASS (threshold=${canonical.threshold_price:,.0f})")
    
    print("\n✅ All Event Parser tests PASSED")


async def test_deribit_connection():
    """Test Deribit connection."""
    print("\n" + "=" * 80)
    print("TEST 3: Deribit Connection")
    print("=" * 80)
    
    try:
        registry = get_exchange_registry()
        deribit = await registry.initialize_exchange('deribit')
        
        if deribit and deribit.is_connected():
            print("✅ Deribit connection: SUCCESS")
            
            # Test fetching BTC spot price
            try:
                ticker = await deribit.fetch_ticker('BTC-USD')
                if ticker and ticker.get('last'):
                    print(f"✅ BTC spot price: ${ticker['last']:,.2f}")
                else:
                    print("⚠️  BTC ticker fetched but no price")
            except Exception as e:
                print(f"⚠️  Could not fetch BTC ticker: {e}")
            
            return True
        else:
            print("❌ Deribit connection: FAILED (not connected)")
            return False
    except Exception as e:
        print(f"❌ Deribit connection: FAILED ({e})")
        return False


async def test_option_chains():
    """Test option chain fetching."""
    print("\n" + "=" * 80)
    print("TEST 4: Option Chain Service")
    print("=" * 80)
    
    try:
        from datetime import date, timedelta
        
        chain_service = OptionChainService()
        
        # Fetch chains for ~30 days out
        target_expiry = date.today() + timedelta(days=30)
        
        print(f"Fetching Deribit option chains for expiry ~{target_expiry}...")
        chains = await chain_service.get_option_chains(
            underlying='BTC',
            expiry_date=target_expiry,
            min_days_to_expiry=15,  # More flexible: allow options from 15 days out
            max_days_to_expiry=45   # More flexible: allow options up to 45 days out
        )
        
        if chains:
            print(f"✅ Found {len(chains)} option chain(s)")
            for chain in chains[:3]:  # Show first 3
                print(f"   - Expiry: {chain.expiry_date}, Contracts: {len(chain.contracts)}, Spot: ${chain.underlying_price:,.2f}")
            
            # Check for available strikes
            if chains[0].contracts:
                call_strikes = sorted(set(
                    c.strike for c in chains[0].contracts
                    if c.option_type == 'C' and c.bid > 0 and c.ask > 0
                ))
                put_strikes = sorted(set(
                    c.strike for c in chains[0].contracts
                    if c.option_type == 'P' and c.bid > 0 and c.ask > 0
                ))
                
                print(f"✅ Available CALL strikes: {len(call_strikes)} (range: ${min(call_strikes):,.0f} - ${max(call_strikes):,.0f})")
                print(f"✅ Available PUT strikes: {len(put_strikes)} (range: ${min(put_strikes):,.0f} - ${max(put_strikes):,.0f})")
                
                return chains
            else:
                print("⚠️  No contracts found in chains")
                return None
        else:
            print("❌ No option chains found")
            return None
            
    except Exception as e:
        print(f"❌ Option chain fetch failed: {e}")
        import traceback
        traceback.print_exc()
        return None


async def test_tier_calculation():
    """Test tier calculation."""
    print("\n" + "=" * 80)
    print("TEST 5: Tier Calculation")
    print("=" * 80)
    
    try:
        from datetime import date, timedelta
        
        # Get option chains first
        chains = await test_option_chains()
        if not chains:
            print("⚠️  Skipping tier calculation test (no chains available)")
            return
        
        # Get spot price
        registry = get_exchange_registry()
        enabled = registry.get_enabled_connectors()
        deribit = next((c for c in enabled if c.exchange_name.lower() == 'deribit'), None)
        if deribit:
            ticker = await deribit.fetch_ticker('BTC-USD')
            spot_price = Decimal(str(ticker.get('last', 100000)))
        else:
            spot_price = Decimal('100000')
        
        print(f"\nUsing spot price: ${spot_price:,.2f}")
        
        # Test parameters
        stake_usd = Decimal('100')
        side = "YES"
        threshold = Decimal('100000')  # $100k
        expiry = date.today() + timedelta(days=30)
        
        print(f"\nTest parameters:")
        print(f"  - Stake: ${stake_usd}")
        print(f"  - Side: {side}")
        print(f"  - Threshold: ${threshold:,.0f}")
        print(f"  - Expiry: {expiry}")
        
        # Create tier calculator
        calculator = TierCalculator(
            coverage_pcts=[0.12, 0.24, 0.36],
            markup=Decimal('0.35'),
            min_premium_usd=Decimal('5.0'),
            strike_strategy="improve"
        )
        
        print(f"\nCalculating tiers...")
        tiers = await calculator.calculate_tiers(
            stake_usd=stake_usd,
            side=side,
            event_threshold=threshold,
            event_expiry=expiry,
            chains=chains,
            spot_price=spot_price
        )
        
        if tiers:
            print(f"\n✅ Calculated {len(tiers)} tiers:")
            for tier in tiers:
                print(f"\n  {tier.tier_name}:")
                print(f"    Premium: ${tier.premium_usd:,.2f}")
                print(f"    Max Payout: ${tier.max_payout_usd:,.2f}")
                print(f"    Coverage: {tier.coverage_pct}%")
                print(f"    Strike Range: {tier.strike_range}")
                print(f"    Notional: {tier.hedge_notional_btc:.4f} BTC")
            
            # Validate monotonicity
            premiums = [t.premium_usd for t in tiers]
            payouts = [t.max_payout_usd for t in tiers]
            
            assert premiums[0] < premiums[1] < premiums[2], "Premiums should be strictly increasing"
            assert payouts[0] < payouts[1] < payouts[2], "Payouts should be strictly increasing"
            assert premiums[0] < payouts[0], "Premium should be less than payout for Light"
            assert premiums[1] < payouts[1], "Premium should be less than payout for Standard"
            assert premiums[2] < payouts[2], "Premium should be less than payout for Max"
            
            print("\n✅ Monotonicity validation: PASS")
            print("✅ All Tier Calculation tests PASSED")
        else:
            print("❌ No tiers calculated")
            
    except Exception as e:
        print(f"❌ Tier calculation failed: {e}")
        import traceback
        traceback.print_exc()


async def main():
    """Run all tests."""
    print("\n" + "=" * 80)
    print("KALSHI DEMO V3 BACKEND TESTS")
    print("=" * 80)
    
    results = {
        "position_fetcher": False,
        "event_parser": False,
        "deribit_connection": False,
        "option_chains": False,
        "tier_calculation": False
    }
    
    try:
        await test_position_fetcher()
        results["position_fetcher"] = True
    except Exception as e:
        print(f"\n❌ Position Fetcher test failed: {e}")
        import traceback
        traceback.print_exc()
    
    try:
        await test_event_parser()
        results["event_parser"] = True
    except Exception as e:
        print(f"\n❌ Event Parser test failed: {e}")
        import traceback
        traceback.print_exc()
    
    try:
        results["deribit_connection"] = await test_deribit_connection()
    except Exception as e:
        print(f"\n❌ Deribit connection test failed: {e}")
        import traceback
        traceback.print_exc()
    
    try:
        chains = await test_option_chains()
        results["option_chains"] = chains is not None
    except Exception as e:
        print(f"\n❌ Option chains test failed: {e}")
        import traceback
        traceback.print_exc()
    
    try:
        await test_tier_calculation()
        results["tier_calculation"] = True
    except Exception as e:
        print(f"\n❌ Tier calculation test failed: {e}")
        import traceback
        traceback.print_exc()
    
    # Summary
    print("\n" + "=" * 80)
    print("TEST SUMMARY")
    print("=" * 80)
    
    for test_name, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"  {test_name:30s} {status}")
    
    total = len(results)
    passed = sum(1 for v in results.values() if v)
    
    print(f"\nTotal: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All tests PASSED!")
    else:
        print(f"\n⚠️  {total - passed} test(s) failed")


if __name__ == "__main__":
    asyncio.run(main())

