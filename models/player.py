"""Player model — encapsulates an NBA player's identity, stats, and fantasy value."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .scoring_config import ScoringConfig


@dataclass
class Player:
    """Represents a single NBA player and their relevant fantasy statistics.

    Stat fields hold *per-game averages* by default, but can be overwritten
    with moving-average values via :meth:`compute_moving_averages`.

    Attributes
    ----------
    player_id : int
        Unique identifier sourced from ``nba_api``.
    name : str
        Full display name (e.g. "Nikola Jokić").
    team_abbreviation : str
        Three-letter team code (e.g. "DEN").
    position : str
        Primary position (PG / SG / SF / PF / C).
    games_played : int
        Total regular-season games played so far.
    minutes_per_game : float
        Average minutes per game.
    usage_rate : float
        Usage rate percentage (0–100).
    points, rebounds, assists, steals, blocks, turnovers : float
        Per-game stat averages.
    field_goal_pct : float
        Field-goal percentage (0–1).
    free_throw_pct : float
        Free-throw percentage (0–1).
    threes_made : float
        Three-pointers made per game.
    fantasy_points : float | None
        Computed fantasy points — populated by :meth:`compute_fantasy_points`.
    streamer_score : float | None
        Composite streamer ranking score — populated by
        :meth:`compute_streamer_score`.
    """

    # ── Identity ─────────────────────────────────────────────────────
    player_id: int = 0
    name: str = ""
    team_abbreviation: str = ""
    position: str = ""

    # ── Counting / rate stats ────────────────────────────────────────
    games_played: int = 0
    minutes_per_game: float = 0.0
    usage_rate: float = 0.0

    points: float = 0.0
    rebounds: float = 0.0
    assists: float = 0.0
    steals: float = 0.0
    blocks: float = 0.0
    turnovers: float = 0.0

    field_goal_pct: float = 0.0
    free_throw_pct: float = 0.0
    threes_made: float = 0.0

    # ── Derived ──────────────────────────────────────────────────────
    fantasy_points: Optional[float] = None
    streamer_score: Optional[float] = None

    # ------------------------------------------------------------------
    # Fantasy point calculation
    # ------------------------------------------------------------------

    def compute_fantasy_points(
        self, config: Optional[ScoringConfig] = None
    ) -> float:
        """Calculate fantasy points using configurable scoring weights.

        Parameters
        ----------
        config : ScoringConfig | None
            Scoring weights to apply.  Falls back to ESPN Standard defaults
            when *None*.

        Returns
        -------
        float
            Computed fantasy points.  Also sets ``self.fantasy_points``.
        """
        cfg = config or ScoringConfig()
        self.fantasy_points = cfg.score(
            pts=self.points,
            reb=self.rebounds,
            ast=self.assists,
            stl=self.steals,
            blk=self.blocks,
            tov=self.turnovers,
            fg3m=self.threes_made,
        )
        return self.fantasy_points

    # ------------------------------------------------------------------
    # Moving averages (last N games)
    # ------------------------------------------------------------------

    def compute_moving_averages(
        self, game_logs: List[Dict[str, Any]], n: int = 5
    ) -> None:
        """Overwrite stat fields with the mean of the last *n* game logs.

        Parameters
        ----------
        game_logs : list[dict]
            Rows from the ``player_game_logs`` SQLite table, **newest-first**.
            Expected keys: ``pts``, ``reb``, ``ast``, ``stl``, ``blk``,
            ``tov``, ``fg3m``, ``min``, ``fga``, ``fgm``, ``fta``, ``ftm``.
        n : int
            Number of recent games to average over (default 5).
        """
        recent = game_logs[:n]
        if not recent:
            return

        count = len(recent)

        def _avg(key: str) -> float:
            return sum(float(g.get(key, 0) or 0) for g in recent) / count

        self.points = _avg("pts")
        self.rebounds = _avg("reb")
        self.assists = _avg("ast")
        self.steals = _avg("stl")
        self.blocks = _avg("blk")
        self.turnovers = _avg("tov")
        self.threes_made = _avg("fg3m")
        self.minutes_per_game = _avg("min")

        # Derived shooting percentages
        total_fga = sum(float(g.get("fga", 0) or 0) for g in recent)
        total_fgm = sum(float(g.get("fgm", 0) or 0) for g in recent)
        total_fta = sum(float(g.get("fta", 0) or 0) for g in recent)
        total_ftm = sum(float(g.get("ftm", 0) or 0) for g in recent)

        self.field_goal_pct = (total_fgm / total_fga) if total_fga else 0.0
        self.free_throw_pct = (total_ftm / total_fta) if total_fta else 0.0

    # ------------------------------------------------------------------
    # Usage-rate spike detection
    # ------------------------------------------------------------------

    @staticmethod
    def compute_usage_increase(
        game_logs: List[Dict[str, Any]],
        season_avg_usage: float,
        n: int = 5,
    ) -> float:
        """Return the percentage-point increase in usage over recent games.

        Approximated USG% per game:
            ``100 × (FGA + 0.44 × FTA + TOV) / (MIN / 48 × team_possessions)``

        Since team possessions aren't in the game log, we use the simplified
        proxy:  ``(FGA + 0.44 × FTA + TOV) / MIN`` and compare the recent
        average to the season-long average.

        Parameters
        ----------
        game_logs : list[dict]
            Rows from SQLite, newest-first.
        season_avg_usage : float
            The player's season-long usage rate (0–100).
        n : int
            Number of recent games to consider.

        Returns
        -------
        float
            Positive value = usage is *up* vs. season average (percentage
            points).  Clamped to ``[0, 100]``.
        """
        recent = game_logs[:n]
        if not recent:
            return 0.0

        proxies: List[float] = []
        for g in recent:
            minutes = float(g.get("min", 0) or 0)
            if minutes <= 0:
                continue
            fga = float(g.get("fga", 0) or 0)
            fta = float(g.get("fta", 0) or 0)
            tov = float(g.get("tov", 0) or 0)
            proxy = (fga + 0.44 * fta + tov) / minutes * 48
            proxies.append(proxy)

        if not proxies:
            return 0.0

        recent_proxy = sum(proxies) / len(proxies)
        increase = recent_proxy - season_avg_usage
        return max(0.0, min(increase, 100.0))

    # ------------------------------------------------------------------
    # Composite Streamer Score
    # ------------------------------------------------------------------

    def compute_streamer_score(
        self,
        matchup_difficulty: float,
        usg_increase: float = 0.0,
        config: Optional[ScoringConfig] = None,
    ) -> float:
        """Compute the composite Streamer Score.

        Formula::

            streamer_score = fpts × (1 + usg_increase / 100) × (1 - difficulty)

        Parameters
        ----------
        matchup_difficulty : float
            0–1 value from :class:`TeamMatchup`.  0 = easiest.
        usg_increase : float
            Percentage-point usage increase (from :meth:`compute_usage_increase`).
        config : ScoringConfig | None
            Scoring weights (defaults to ESPN Standard).

        Returns
        -------
        float
            The streamer score.  Also sets ``self.streamer_score``.
        """
        if self.fantasy_points is None:
            self.compute_fantasy_points(config)

        fpts = self.fantasy_points or 0.0
        self.streamer_score = round(
            fpts * (1 + usg_increase / 100) * (1 - matchup_difficulty), 2
        )
        return self.streamer_score

    # ------------------------------------------------------------------
    # Streamer eligibility check
    # ------------------------------------------------------------------

    def is_streaming_candidate(self, ownership_threshold: float = 50.0) -> bool:
        """Return *True* if the player qualifies as a waiver-wire streamer.

        A player is a streaming candidate when:
        1. They have a positive fantasy-point projection.
        2. Their assumed ownership is at or below *ownership_threshold*.

        Parameters
        ----------
        ownership_threshold : float
            Maximum ESPN roster-ownership percentage to still be
            considered a "streamer" (default 50%).
        """
        # Ownership data isn't in nba_api; for now this returns True
        # for any player with positive projected value.
        return (self.fantasy_points or 0) > 0

    # ------------------------------------------------------------------
    # Dunder
    # ------------------------------------------------------------------

    def __repr__(self) -> str:
        score_str = (
            f", fpts={self.fantasy_points:.1f}" if self.fantasy_points else ""
        )
        return (
            f"Player(id={self.player_id}, name='{self.name}', "
            f"team='{self.team_abbreviation}', pos='{self.position}'"
            f"{score_str})"
        )
