"""Streamer reasoning — generates human-readable 'Why' explanations.

Each streamer in the ranked output gets a short tag + explanation string
describing *why* they are a strong pickup today.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from mainstreamers.models.daily_schedule import DailySchedule
from mainstreamers.models.player import Player


# ── Reason tags ──────────────────────────────────────────────────────

@dataclass
class StreamerReason:
    """One atomic reason why a player is a good streamer today.

    Attributes
    ----------
    tag : str
        Emoji badge, e.g. "🟢", "🟡".
    category : str
        Short label like "Soft matchup", "Usage spike".
    detail : str
        Full human-readable sentence fragment.
    """

    tag: str
    category: str
    detail: str

    def __str__(self) -> str:
        return f"{self.tag} {self.detail}"


# ── Builder ──────────────────────────────────────────────────────────

def explain_streamer(
    player: Player,
    schedule: DailySchedule,
    matchup_difficulty: float = 0.5,
    usg_increase: float = 0.0,
    fpts_l5_delta: float = 0.0,
) -> List[StreamerReason]:
    """Build a list of reasons for streaming *player* today.

    Parameters
    ----------
    player : Player
        The candidate player.
    schedule : DailySchedule
        The active daily schedule.
    matchup_difficulty : float
        0–1 positional matchup difficulty (0 = easiest).
    usg_increase : float
        Percentage-point usage increase vs. season average.
    fpts_l5_delta : float
        Difference between last-5-game FPTS average and season average
        (positive = hot streak).

    Returns
    -------
    list[StreamerReason]
        Ordered by impact — most significant reason first.
    """
    reasons: List[StreamerReason] = []

    # ── Soft / tough matchup ─────────────────────────────────────────
    if matchup_difficulty <= 0.30:
        opp = schedule.opponent_for(player.team_abbreviation) or "OPP"
        rank = _difficulty_to_rank(matchup_difficulty)
        reasons.append(
            StreamerReason(
                tag="🟢",
                category="Soft matchup",
                detail=f"Soft matchup: {opp} {rank} vs {player.position}",
            )
        )
    elif matchup_difficulty <= 0.45:
        opp = schedule.opponent_for(player.team_abbreviation) or "OPP"
        reasons.append(
            StreamerReason(
                tag="🟢",
                category="Soft matchup",
                detail=f"Favorable matchup vs {opp}",
            )
        )

    # ── Usage spike (injured starter, role change) ───────────────────
    if usg_increase >= 10.0:
        reasons.append(
            StreamerReason(
                tag="🟡",
                category="Usage spike",
                detail=f"Starter injured: +{usg_increase:.0f}% USG",
            )
        )
    elif usg_increase >= 5.0:
        reasons.append(
            StreamerReason(
                tag="🟡",
                category="Usage spike",
                detail=f"Usage up +{usg_increase:.0f}% recently",
            )
        )

    # ── Rest / B2B edge ──────────────────────────────────────────────
    opp_team = schedule.opponent_for(player.team_abbreviation)
    if opp_team and schedule.is_back_to_back(opp_team):
        reasons.append(
            StreamerReason(
                tag="🔵",
                category="Rest edge",
                detail=f"Opp ({opp_team}) on B2B — fatigue edge",
            )
        )

    # ── Hot streak ───────────────────────────────────────────────────
    if fpts_l5_delta >= 5.0:
        reasons.append(
            StreamerReason(
                tag="🟠",
                category="Hot streak",
                detail=f"Hot: +{fpts_l5_delta:.0f} FPTS vs season avg (L5)",
            )
        )
    elif fpts_l5_delta >= 2.5:
        reasons.append(
            StreamerReason(
                tag="🟠",
                category="Hot streak",
                detail=f"Trending up: +{fpts_l5_delta:.1f} FPTS (L5)",
            )
        )

    # ── Fallback ─────────────────────────────────────────────────────
    if not reasons:
        reasons.append(
            StreamerReason(
                tag="⚪",
                category="Solid option",
                detail="Consistent production, available on WW",
            )
        )

    return reasons


# ── Helpers ──────────────────────────────────────────────────────────

def _difficulty_to_rank(difficulty: float) -> str:
    """Map a 0–1 difficulty score to an approximate league rank string."""
    # 0 = worst defense (allows most) → rank 30th
    # 1 = best defense → rank 1st
    rank = max(1, min(30, int(30 - difficulty * 30)))
    return f"{rank}{'st' if rank == 1 else 'nd' if rank == 2 else 'rd' if rank == 3 else 'th'} DEF"


def primary_reason(reasons: List[StreamerReason]) -> str:
    """Return the single most impactful reason as a display string."""
    if not reasons:
        return ""
    return str(reasons[0])
