#!/usr/bin/env python3
"""
Validation tests for tier calculation
Tests Premium < MaxPayout, coverage percentages, and monotonicity
"""
import sys
import asyncio
from pathlib import Path
from decimal import Decimal
from datetime import date, timedelta

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(Path(__file__).parent))

from services.hedging.tier_calculator import TierCalculator, ProtectionTier
from services.option_chains.chain_service import OptionChainService
from services.option_chains.chain_cache import get_chain_cache
from connectors import get_exchange_registry
from utils.logging import setup_logging, get_logger

setup_logging(log_level="INFO", json_output=False)
logger = get_logger(__name__)


async def test_premium_less_than_max_payout(tiers: list[ProtectionTier]):
    """Test 1: Ensure Premium < MaxPayout for all tiers."""
    print("\n" + "=" * 80)
    print("TEST 1: Premium < MaxPayout Validation")
    print("=" * 80)
    
    all_pass = True
    for tier in tiers:
        if tier.premium_usd >= tier.max_payout_usd:
            print(f"❌ {tier.tier_name}: Premium ${tier.premium_usd} >= MaxPayout ${tier.max_payout_usd}")
            all_pass = False
        else:
            ratio = tier.max_payout_usd / tier.premium_usd
            print(f"✅ {tier.tier_name}: Premium ${tier.premium_usd} < MaxPayout ${tier.max_payout_usd} (ratio: {ratio:.2f})")
    
    if all_pass:
        print("\n✅ All tiers have Premium < MaxPayout")
    else:
        print("\n❌ Some tiers violate Premium < MaxPayout requirement")
    
    return all_pass


async def test_coverage_percentages(tiers: list[ProtectionTier], stake_usd: Decimal):
    """Test 2: Ensure max payouts are at least coverage percentage of stake."""
    print("\n" + "=" * 80)
    print("TEST 2: Coverage Percentage Validation")
    print("=" * 80)
    
    coverage_pcts = [Decimal('0.12'), Decimal('0.24'), Decimal('0.36')]
    tier_names = ["Light", "Standard", "Max"]
    
    all_pass = True
    for i, (tier, coverage_pct, tier_name) in enumerate(zip(tiers, coverage_pcts, tier_names)):
        coverage_minimum = stake_usd * coverage_pct
        if tier.max_payout_usd < coverage_minimum:
            print(f"❌ {tier.tier_name}: MaxPayout ${tier.max_payout_usd} < {coverage_pct * 100}% of stake ${coverage_minimum}")
            all_pass = False
        else:
            print(f"✅ {tier.tier_name}: MaxPayout ${tier.max_payout_usd} >= {coverage_pct * 100}% of stake ${coverage_minimum}")
    
    if all_pass:
        print("\n✅ All tiers meet coverage percentage minimums")
    else:
        print("\n❌ Some tiers violate coverage percentage requirement")
    
    return all_pass


async def test_value_ratio_and_monotonicity(tiers: list[ProtectionTier]):
    """Test 3: Ensure ratio >= 1.1 and monotonicity of premium/payout."""
    print("\n" + "=" * 80)
    print("TEST 3: Value Ratio and Monotonicity Validation")
    print("=" * 80)
    
    MIN_VALUE_RATIO = Decimal('1.1')
    
    # Test value ratio
    print("\n📊 Value Ratio Test (MaxPayout / Premium >= 1.1):")
    ratio_pass = True
    for tier in tiers:
        ratio = tier.max_payout_usd / tier.premium_usd if tier.premium_usd > 0 else Decimal('0')
        if ratio < MIN_VALUE_RATIO:
            print(f"❌ {tier.tier_name}: Ratio {ratio:.2f} < 1.1 (Premium ${tier.premium_usd}, MaxPayout ${tier.max_payout_usd})")
            ratio_pass = False
        else:
            print(f"✅ {tier.tier_name}: Ratio {ratio:.2f} >= 1.1 (Premium ${tier.premium_usd}, MaxPayout ${tier.max_payout_usd})")
    
    # Test premium monotonicity
    print("\n📈 Premium Monotonicity Test (strictly increasing):")
    premium_mono_pass = True
    premiums = [t.premium_usd for t in tiers]
    if not (premiums[0] < premiums[1] < premiums[2]):
        print(f"❌ Premiums not strictly increasing: ${premiums[0]} < ${premiums[1]} < ${premiums[2]}")
        premium_mono_pass = False
    else:
        print(f"✅ Premiums strictly increasing: ${premiums[0]} < ${premiums[1]} < ${premiums[2]}")
    
    # Test payout monotonicity
    print("\n📈 MaxPayout Monotonicity Test (strictly increasing):")
    payout_mono_pass = True
    payouts = [t.max_payout_usd for t in tiers]
    if not (payouts[0] < payouts[1] < payouts[2]):
        print(f"❌ MaxPayouts not strictly increasing: ${payouts[0]} < ${payouts[1]} < ${payouts[2]}")
        payout_mono_pass = False
    else:
        print(f"✅ MaxPayouts strictly increasing: ${payouts[0]} < ${payouts[1]} < ${payouts[2]}")
    
    all_pass = ratio_pass and premium_mono_pass and payout_mono_pass
    
    if all_pass:
        print("\n✅ All value ratio and monotonicity tests passed")
    else:
        print("\n❌ Some value ratio or monotonicity tests failed")
    
    return all_pass


async def run_validation_tests():
    """Run all validation tests with $100 stake."""
    print("\n" + "=" * 80)
    print("TIER CALCULATION VALIDATION TESTS")
    print("=" * 80)
    
    # Setup
    stake_usd = Decimal('100')
    side = "YES"
    threshold = Decimal('100000')
    expiry = date.today() + timedelta(days=30)
    
    print(f"\nTest Parameters:")
    print(f"  - Stake: ${stake_usd}")
    print(f"  - Side: {side}")
    print(f"  - Threshold: ${threshold:,.0f}")
    print(f"  - Expiry: {expiry}")
    
    # Get option chains
    registry = get_exchange_registry()
    await registry.initialize_exchange('deribit')
    
    chain_service = OptionChainService()
    chain_cache = get_chain_cache()
    
    cache_key = f"expiry-{expiry.isoformat()}"
    
    async def fetch_chains():
        chains = await chain_service.get_option_chains(
            underlying='BTC',
            expiry_date=expiry,
            min_days_to_expiry=15,
            max_days_to_expiry=45
        )
        return chains
    
    chains = await chain_cache.get(cache_key, fetch_chains, ttl_seconds=180)
    
    if not chains:
        print("\n❌ No option chains available - cannot run validation tests")
        return False
    
    # Get spot price
    enabled = registry.get_enabled_connectors()
    deribit = next((c for c in enabled if c.exchange_name.lower() == 'deribit'), None)
    if deribit:
        ticker = await deribit.fetch_ticker('BTC-USD')
        spot_price = Decimal(str(ticker.get('last', 100000)))
    else:
        spot_price = Decimal('100000')
    
    print(f"  - Spot Price: ${spot_price:,.2f}")
    
    # Calculate tiers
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
    
    if not tiers:
        print("\n❌ No tiers calculated - cannot run validation tests")
        return False
    
    print(f"\n✅ Calculated {len(tiers)} tiers")
    print("\n" + "=" * 80)
    print("TIER OUTPUT")
    print("=" * 80)
    for tier in tiers:
        print(f"\n  {tier.tier_name}:")
        print(f"    Premium: ${tier.premium_usd:,.2f}")
        print(f"    Max Payout: ${tier.max_payout_usd:,.2f}")
        print(f"    Coverage: {tier.coverage_pct}%")
        print(f"    Strike Range: {tier.strike_range}")
        ratio = tier.max_payout_usd / tier.premium_usd if tier.premium_usd > 0 else Decimal('0')
        print(f"    Ratio: {ratio:.2f}")
    
    # Run validation tests
    test1_pass = await test_premium_less_than_max_payout(tiers)
    test2_pass = await test_coverage_percentages(tiers, stake_usd)
    test3_pass = await test_value_ratio_and_monotonicity(tiers)
    
    # Summary
    print("\n" + "=" * 80)
    print("VALIDATION TEST SUMMARY")
    print("=" * 80)
    
    print(f"\n  Test 1 (Premium < MaxPayout): {'✅ PASS' if test1_pass else '❌ FAIL'}")
    print(f"  Test 2 (Coverage Percentages): {'✅ PASS' if test2_pass else '❌ FAIL'}")
    print(f"  Test 3 (Ratio & Monotonicity): {'✅ PASS' if test3_pass else '❌ FAIL'}")
    
    all_pass = test1_pass and test2_pass and test3_pass
    
    if all_pass:
        print("\n🎉 All validation tests PASSED!")
    else:
        print("\n⚠️  Some validation tests FAILED")
    
    return all_pass


if __name__ == "__main__":
    success = asyncio.run(run_validation_tests())
    sys.exit(0 if success else 1)

