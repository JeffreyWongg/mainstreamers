"""Player filtering utilities for the Mainstreamers pipeline.

Provides functions to narrow a list of Player objects down to only those
with a game on the active daily slate.
"""

from __future__ import annotations

from typing import List

from mainstreamers.models.daily_schedule import DailySchedule
from mainstreamers.models.player import Player


def filter_players_with_game_today(
    players: List[Player],
    schedule: DailySchedule,
) -> List[Player]:
    """Return only players whose team has a game on *schedule*.

    Parameters
    ----------
    players : list[Player]
        Full roster of players to evaluate.
    schedule : DailySchedule
        The active daily schedule (today or tomorrow after rollover).

    Returns
    -------
    list[Player]
        Subset of *players* whose ``team_abbreviation`` appears in
        ``schedule.teams_playing()``.
    """
    active_teams = set(schedule.teams_playing())
    return [p for p in players if p.team_abbreviation in active_teams]


def filter_streaming_candidates(
    players: List[Player],
    schedule: DailySchedule,
    min_minutes: float = 15.0,
    ownership_threshold: float = 50.0,
) -> List[Player]:
    """Return streamer-eligible players who have a game today.

    Combines the game-day filter with minimum-minutes and ownership checks.

    Parameters
    ----------
    players : list[Player]
        Full roster of players.
    schedule : DailySchedule
        The active daily schedule.
    min_minutes : float
        Minimum average minutes per game (default 15).
    ownership_threshold : float
        Maximum ownership % to be considered a streamer (default 50).

    Returns
    -------
    list[Player]
        Filtered, sorted by ``streamer_score`` descending (if set),
        otherwise by ``fantasy_points`` descending.
    """
    playing = filter_players_with_game_today(players, schedule)

    candidates = [
        p
        for p in playing
        if p.minutes_per_game >= min_minutes
        and p.is_streaming_candidate(ownership_threshold)
    ]

    # Sort by streamer_score (primary) then fantasy_points (fallback)
    candidates.sort(
        key=lambda p: (p.streamer_score or 0, p.fantasy_points or 0),
        reverse=True,
    )
    return candidates
