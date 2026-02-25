"""ScoringConfig — configurable fantasy point weights.

ESPN Standard defaults are provided; users can override via the Streamlit
sidebar to match their league's custom scoring system.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ScoringConfig:
    """Per-category fantasy point weights.

    Attributes
    ----------
    points : float
        Weight for points scored (default 1).
    rebounds : float
        Weight for rebounds (default 1).
    assists : float
        Weight for assists (default 1).
    steals : float
        Weight for steals (default 2).
    blocks : float
        Weight for blocks (default 2).
    turnovers : float
        Weight for turnovers (default −1).
    threes_made : float
        Weight for three-pointers made (default 0 in ESPN Standard).
    """

    points: float = 1.0
    rebounds: float = 1.0
    assists: float = 1.0
    steals: float = 2.0
    blocks: float = 2.0
    turnovers: float = -1.0
    threes_made: float = 0.0

    def score(
        self,
        pts: float,
        reb: float,
        ast: float,
        stl: float,
        blk: float,
        tov: float,
        fg3m: float = 0.0,
    ) -> float:
        """Apply weights and return the total fantasy points."""
        return (
            pts * self.points
            + reb * self.rebounds
            + ast * self.assists
            + stl * self.steals
            + blk * self.blocks
            + tov * self.turnovers
            + fg3m * self.threes_made
        )

    def __repr__(self) -> str:
        return (
            f"ScoringConfig(PTS={self.points}, REB={self.rebounds}, "
            f"AST={self.assists}, STL={self.steals}, BLK={self.blocks}, "
            f"TO={self.turnovers}, 3PM={self.threes_made})"
        )
