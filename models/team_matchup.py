"""TeamMatchup model — defensive profile of an opposing team by position."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional


@dataclass
class TeamMatchup:
    """Models the defensive strength of a team, broken down by position.

    Used to compute a *matchup difficulty score* that adjusts a streamer's
    projected fantasy output.

    Attributes
    ----------
    team_abbreviation : str
        Three-letter code of the *defending* team (e.g. "BOS").
    season : str
        NBA season identifier (e.g. "2025-26").
    defensive_rating : float
        Team-wide defensive rating (points allowed per 100 possessions).
    position_defense : dict[str, float]
        Mapping of position ("PG", "SG", …) → fantasy points allowed
        per game to that position.  Higher = weaker defense at that spot.
    pace : float
        Possessions per 48 minutes — affects opportunity volume.
    """

    team_abbreviation: str = ""
    season: str = ""
    defensive_rating: float = 0.0
    position_defense: Dict[str, float] = field(default_factory=dict)
    pace: float = 0.0

    # ------------------------------------------------------------------
    # Public API (to be implemented)
    # ------------------------------------------------------------------

    def fetch_defensive_stats(self) -> None:
        """Populate defensive metrics from ``nba_api``."""
        raise NotImplementedError

    def matchup_difficulty(self, position: str) -> float:
        """Return a 0–1 difficulty score for *position* vs. this team.

        0 = easiest matchup (team allows the most FPTS at this position).
        1 = hardest matchup.

        Parameters
        ----------
        position : str
            One of "PG", "SG", "SF", "PF", "C".
        """
        raise NotImplementedError

    def is_favorable_matchup(
        self, position: str, threshold: float = 0.4
    ) -> bool:
        """Return *True* when ``matchup_difficulty`` ≤ *threshold*."""
        raise NotImplementedError

    def __repr__(self) -> str:
        return (
            f"TeamMatchup(team='{self.team_abbreviation}', "
            f"def_rtg={self.defensive_rating}, pace={self.pace})"
        )
