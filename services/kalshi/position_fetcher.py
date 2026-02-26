"""
Position Fetcher - Check user positions from Kalshi API
Returns YES/NO side and stake amount, or None if mixed position
"""
from decimal import Decimal
from typing import Optional, Dict
from dataclasses import dataclass

from utils.logging import get_logger
from utils.decimal_utils import DecimalMath as DM

logger = get_logger(__name__)


@dataclass
class UserPosition:
    """User position information."""
    side: Optional[str]  # "YES", "NO", or None (mixed)
    stake_usd: Decimal
    yes_stake_usd: Decimal
    no_stake_usd: Decimal
    eligible: bool  # True if pure YES or pure NO


class PositionFetcher:
    """
    Fetch and validate user positions from Kalshi API.
    
    For demo: If Kalshi API doesn't expose positions, accepts positions as parameters
    or simulates pure YES/NO positions.
    """
    
    def __init__(self, simulate_positions: bool = False, default_stake_usd: Decimal = Decimal('100')):
        """
        Initialize position fetcher.
        
        Args:
            simulate_positions: If True, simulate positions for demo (default: False)
            default_stake_usd: Default stake for simulation (default: $100)
        """
        self.simulate_positions = simulate_positions
        self.default_stake_usd = default_stake_usd
    
    async def fetch_position(
        self,
        market_id: str,
        yes_stake_usd: Optional[Decimal] = None,
        no_stake_usd: Optional[Decimal] = None
    ) -> UserPosition:
        """
        Fetch user position for a market.
        
        Args:
            market_id: Kalshi market ID
            yes_stake_usd: Optional YES stake (for demo/testing)
            no_stake_usd: Optional NO stake (for demo/testing)
            
        Returns:
            UserPosition: Position information
        """
        if self.simulate_positions:
            # Simulate pure YES position for demo
            logger.info("Simulating position for demo", market_id=market_id)
            return UserPosition(
                side="YES",
                stake_usd=self.default_stake_usd,
                yes_stake_usd=self.default_stake_usd,
                no_stake_usd=Decimal('0'),
                eligible=True
            )
        
        # If positions provided as parameters, use them (actual Kalshi positions)
        # This is the primary path - positions come from Kalshi API or frontend
        if yes_stake_usd is not None or no_stake_usd is not None:
            yes_stake = DM.to_decimal(yes_stake_usd) if yes_stake_usd is not None else Decimal('0')
            no_stake = DM.to_decimal(no_stake_usd) if no_stake_usd is not None else Decimal('0')
            
            logger.debug(
                "Using provided position stakes",
                market_id=market_id,
                yes_stake_usd=float(yes_stake),
                no_stake_usd=float(no_stake)
            )
            
            return self._determine_position(yes_stake, no_stake)
        
        # TODO: Fetch from Kalshi API if available
        # For now, return None (no position) - API endpoint will need to provide positions
        logger.warning(
            "Position API not implemented - positions must be provided as parameters",
            market_id=market_id
        )
        return UserPosition(
            side=None,
            stake_usd=Decimal('0'),
            yes_stake_usd=Decimal('0'),
            no_stake_usd=Decimal('0'),
            eligible=False
        )
    
    def _determine_position(self, yes_stake_usd: Decimal, no_stake_usd: Decimal) -> UserPosition:
        """
        Determine position side from YES/NO stakes.
        
        Args:
            yes_stake_usd: YES stake amount
            no_stake_usd: NO stake amount
            
        Returns:
            UserPosition: Position information
        """
        yes_stake = DM.to_decimal(yes_stake_usd) if yes_stake_usd else Decimal('0')
        no_stake = DM.to_decimal(no_stake_usd) if no_stake_usd else Decimal('0')
        
        # Check for pure YES position
        if yes_stake > 0 and no_stake == 0:
            return UserPosition(
                side="YES",
                stake_usd=yes_stake,
                yes_stake_usd=yes_stake,
                no_stake_usd=Decimal('0'),
                eligible=True
            )
        
        # Check for pure NO position
        if no_stake > 0 and yes_stake == 0:
            return UserPosition(
                side="NO",
                stake_usd=no_stake,
                yes_stake_usd=Decimal('0'),
                no_stake_usd=no_stake,
                eligible=True
            )
        
        # Mixed position or no position
        return UserPosition(
            side=None,
            stake_usd=yes_stake + no_stake,
            yes_stake_usd=yes_stake,
            no_stake_usd=no_stake,
            eligible=False
        )

