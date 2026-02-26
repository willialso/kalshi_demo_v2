"""
Hedge Tracker - Track net hedge exposure across users and tiers
For demo: tracks exposure but doesn't feed back into pricing
"""
from decimal import Decimal
from typing import Dict, Tuple, Optional
from dataclasses import dataclass
from datetime import date

from utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class HedgeStructure:
    """Hedge structure identifier."""
    event_key: str  # e.g., "BTC>=120K@2025-12-31"
    structure_type: str  # "PUT_SPREAD" or "CALL_SPREAD"
    k1: Decimal
    k2: Decimal
    expiry_date: date
    
    def to_key(self) -> str:
        """Convert to registry key."""
        return f"{self.event_key}|{self.structure_type}|{self.k1}|{self.k2}|{self.expiry_date.isoformat()}"


class HedgeTracker:
    """
    Track net hedge exposure across users and tiers.
    
    For demo: tracks exposure but doesn't feed back into pricing.
    In production: could adjust markup based on net exposure.
    """
    
    def __init__(self):
        """Initialize hedge tracker."""
        # In-memory registry: key -> (net_notional_btc, gross_max_payout_usd)
        self._exposure_registry: Dict[str, Tuple[Decimal, Decimal]] = {}
    
    def add_protection(
        self,
        event_key: str,
        structure_type: str,
        k1: Decimal,
        k2: Decimal,
        expiry_date: date,
        hedge_notional_btc: Decimal,
        max_payout_usd: Decimal,
        tier_name: str,
        user_stake_usd: Decimal,
        side: str
    ):
        """
        Add protection trade to hedge exposure.
        
        Args:
            event_key: Event identifier (e.g., "BTC>=120K@2025-12-31")
            structure_type: "PUT_SPREAD" or "CALL_SPREAD"
            k1: Lower strike
            k2: Upper strike
            expiry_date: Expiry date
            hedge_notional_btc: Hedge notional in BTC
            max_payout_usd: Max payout in USD
            tier_name: Tier name (Light/Standard/Max)
            user_stake_usd: User's stake in USD
            side: "YES" or "NO"
        """
        structure = HedgeStructure(event_key, structure_type, k1, k2, expiry_date)
        key = structure.to_key()
        
        # Get current exposure or initialize to zero
        current_notional, current_max_payout = self._exposure_registry.get(key, (Decimal('0'), Decimal('0')))
        
        # Add new exposure
        new_notional = current_notional + hedge_notional_btc
        new_max_payout = current_max_payout + max_payout_usd
        
        # Update registry
        self._exposure_registry[key] = (new_notional, new_max_payout)
        
        # Log hedge exposure
        logger.info(
            "[HEDGE_LOG] Protection trade added",
            market=event_key,
            tier=tier_name,
            user_stake_usd=float(user_stake_usd),
            side=side,
            added_hedge_notional_btc=float(hedge_notional_btc),
            structure=structure_type,
            k1=float(k1),
            k2=float(k2),
            net_hedge_notional_btc=float(new_notional),
            gross_max_payout_usd=float(new_max_payout),
            note="If live, would buy {:.6f} BTC of {}/{} {} spread on Deribit.".format(
                float(new_notional), k1, k2, structure_type.replace('_', ' ').lower()
            )
        )
    
    def get_exposure(
        self,
        event_key: str,
        structure_type: str,
        k1: Decimal,
        k2: Decimal,
        expiry_date: date
    ) -> Tuple[Decimal, Decimal]:
        """
        Get current exposure for a hedge structure.
        
        Returns:
            Tuple of (net_notional_btc, gross_max_payout_usd)
        """
        structure = HedgeStructure(event_key, structure_type, k1, k2, expiry_date)
        key = structure.to_key()
        return self._exposure_registry.get(key, (Decimal('0'), Decimal('0')))
    
    def get_all_exposures(self) -> Dict[str, Tuple[Decimal, Decimal]]:
        """Get all exposures."""
        return self._exposure_registry.copy()


# Singleton instance
_hedge_tracker_instance: Optional[HedgeTracker] = None


def get_hedge_tracker() -> HedgeTracker:
    """Get singleton hedge tracker instance."""
    global _hedge_tracker_instance
    
    if _hedge_tracker_instance is None:
        _hedge_tracker_instance = HedgeTracker()
    
    return _hedge_tracker_instance









