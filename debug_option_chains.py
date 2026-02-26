#!/usr/bin/env python3
"""
Debug script to investigate option chain expiry date filtering issue
"""
import sys
import asyncio
from pathlib import Path
from datetime import date, datetime

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(Path(__file__).parent))

from connectors import get_exchange_registry
from utils.logging import setup_logging, get_logger

setup_logging(log_level="DEBUG", json_output=False)
logger = get_logger(__name__)


async def debug_deribit_instruments():
    """Debug Deribit instrument expiry dates."""
    print("\n" + "=" * 80)
    print("DEBUG: Deribit Option Instruments Expiry Dates")
    print("=" * 80)
    
    registry = get_exchange_registry()
    deribit = await registry.initialize_exchange('deribit')
    
    if not deribit or not deribit.is_connected():
        print("❌ Could not connect to Deribit")
        return
    
    # Fetch instruments directly
    try:
        instruments = await deribit._raw_request('GET', 'get_instruments', {
            'currency': 'BTC',
            'kind': 'option'
        })
        
        print(f"\n✅ Fetched {len(instruments)} option instruments")
        
        # Sample first 10 instruments to see date formats
        print("\n📋 Sample instruments (first 10):")
        for i, inst in enumerate(instruments[:10]):
            print(f"\n  Instrument {i+1}:")
            print(f"    Instrument Name: {inst.get('instrument_name', 'N/A')}")
            print(f"    Expiry Timestamp: {inst.get('expiration_timestamp', 'N/A')}")
            print(f"    Expiry: {inst.get('expiry', 'N/A')}")
            print(f"    Creation Timestamp: {inst.get('creation_timestamp', 'N/A')}")
            print(f"    All keys: {list(inst.keys())}")
            
            # Try to parse expiry
            expiry_ts = inst.get('expiration_timestamp') or inst.get('expiry')
            if expiry_ts:
                try:
                    # Handle milliseconds
                    if expiry_ts > 1e10:
                        expiry_date = datetime.fromtimestamp(expiry_ts / 1000).date()
                    else:
                        expiry_date = datetime.fromtimestamp(expiry_ts).date()
                    
                    days_to_expiry = (expiry_date - date.today()).days
                    print(f"    Parsed Expiry Date: {expiry_date}")
                    print(f"    Days to Expiry: {days_to_expiry}")
                except Exception as e:
                    print(f"    ❌ Error parsing: {e}")
        
        # Check date ranges
        print("\n📊 Expiry Date Analysis:")
        valid_dates = []
        today = date.today()
        
        for inst in instruments:
            expiry_ts = inst.get('expiration_timestamp') or inst.get('expiry')
            if expiry_ts:
                try:
                    if expiry_ts > 1e10:
                        expiry_date = datetime.fromtimestamp(expiry_ts / 1000).date()
                    else:
                        expiry_date = datetime.fromtimestamp(expiry_ts).date()
                    
                    days_to_expiry = (expiry_date - today).days
                    valid_dates.append((expiry_date, days_to_expiry))
                except:
                    pass
        
        if valid_dates:
            valid_dates.sort(key=lambda x: x[1])
            print(f"  Total valid dates: {len(valid_dates)}")
            print(f"  Earliest expiry: {valid_dates[0][0]} ({valid_dates[0][1]} days)")
            print(f"  Latest expiry: {valid_dates[-1][0]} ({valid_dates[-1][1]} days)")
            
            # Check for dates around 30 days
            target_days = 30
            matches = [d for d in valid_dates if abs(d[1] - target_days) <= 14]
            print(f"\n  Dates within ±14 days of {target_days} days: {len(matches)}")
            if matches:
                print(f"    Examples: {matches[:5]}")
        
    except Exception as e:
        print(f"❌ Error fetching instruments: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(debug_deribit_instruments())









