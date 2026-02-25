"""NBADataFetcher — centralised, OOP handler for all nba_api endpoint requests.

This is the **single source of truth** for NBA data in Mainstreamers.  Every
``nba_api`` call flows through this class, which provides:

* Automatic retry with exponential back-off for timeouts / connection errors.
* Configurable per-request timeout.
* Rate-limiting delay between consecutive API requests.
* Direct parsing of JSON responses into our ``Player`` and ``DailySchedule``
  model objects.
* Seamless integration with the hourly scraping schedule via
  :meth:`run_full_ingestion`.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Type

from mainstreamers.db.database import Database
from mainstreamers.models.daily_schedule import DailySchedule, GameEntry
from mainstreamers.models.player import Player

logger = logging.getLogger(__name__)


# =====================================================================
#  Configuration
# =====================================================================

@dataclass
class FetcherConfig:
    """Tuning knobs for ``NBADataFetcher``.

    Attributes
    ----------
    season : str
        NBA season string, e.g. ``"2025-26"``.
    max_retries : int
        Maximum attempts per endpoint call (including the initial one).
    base_delay : float
        Seconds to wait between consecutive API requests (rate-limit).
    backoff_factor : float
        Multiplier for exponential back-off on retries.
    timeout : int
        Per-request timeout in seconds passed to ``nba_api``.
    cooldown : timedelta
        Minimum interval between full ingestion runs.
    """

    season: str = "2025-26"
    max_retries: int = 3
    base_delay: float = 1.0
    backoff_factor: float = 2.0
    timeout: int = 30
    cooldown: timedelta = field(default_factory=lambda: timedelta(hours=1))


# =====================================================================
#  NBADataFetcher
# =====================================================================

class NBADataFetcher:
    """Object-oriented handler for **all** ``nba_api`` interactions.

    Parameters
    ----------
    db : Database | None
        Optional database for caching.  When ``None``, responses are
        returned without persistence.
    config : FetcherConfig | None
        Tuning parameters.  Defaults to sensible values.
    """

    def __init__(
        self,
        db: Optional[Database] = None,
        config: Optional[FetcherConfig] = None,
    ) -> None:
        self.db = db
        self.cfg = config or FetcherConfig()

    # -----------------------------------------------------------------
    # Low-level: retry wrapper
    # -----------------------------------------------------------------

    def _request_with_retry(
        self,
        endpoint_cls: Type,
        **kwargs: Any,
    ) -> Any:
        """Call an ``nba_api`` endpoint class with retry + back-off.

        Parameters
        ----------
        endpoint_cls
            The endpoint class to instantiate (e.g. ``ScoreboardV2``).
        **kwargs
            Arguments forwarded to the endpoint constructor.

        Returns
        -------
        Any
            The instantiated endpoint object, or ``None`` if all retries
            failed.
        """
        last_exc: Optional[Exception] = None

        for attempt in range(self.cfg.max_retries):
            try:
                result = endpoint_cls(timeout=self.cfg.timeout, **kwargs)
                self._rate_limit_pause()
                return result

            except (TimeoutError, ConnectionError, OSError) as exc:
                # Retryable network / timeout errors
                last_exc = exc
                wait = self.cfg.base_delay * (self.cfg.backoff_factor ** attempt)
                logger.warning(
                    "Retry %d/%d for %s (wait %.1fs): %s",
                    attempt + 1,
                    self.cfg.max_retries,
                    endpoint_cls.__name__ if hasattr(endpoint_cls, "__name__") else str(endpoint_cls),
                    wait,
                    exc,
                )
                time.sleep(wait)

            except Exception as exc:
                # Non-retryable (bad params, auth, etc.)
                logger.error(
                    "Non-retryable error for %s: %s",
                    endpoint_cls.__name__ if hasattr(endpoint_cls, "__name__") else str(endpoint_cls),
                    exc,
                )
                return None

        logger.error(
            "All %d retries exhausted for %s. Last error: %s",
            self.cfg.max_retries,
            endpoint_cls.__name__ if hasattr(endpoint_cls, "__name__") else str(endpoint_cls),
            last_exc,
        )
        return None

    def _rate_limit_pause(self) -> None:
        """Sleep for ``base_delay`` seconds to respect NBA.com rate limits."""
        time.sleep(self.cfg.base_delay)

    # -----------------------------------------------------------------
    # Player game logs
    # -----------------------------------------------------------------

    def fetch_player_game_logs(
        self,
        player_id: int,
        season: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch per-game stats for a single player.

        Parameters
        ----------
        player_id : int
            ``nba_api`` player identifier.
        season : str | None
            NBA season string.  Defaults to ``self.cfg.season``.

        Returns
        -------
        list[dict]
            Normalised game-log rows (suitable for DB insertion **and**
            model hydration).  Empty list on failure.
        """
        from nba_api.stats.endpoints import PlayerGameLog

        season = season or self.cfg.season
        resp = self._request_with_retry(
            PlayerGameLog,
            player_id=player_id,
            season=season,
            season_type_all_star="Regular Season",
        )
        if resp is None:
            return []

        try:
            raw_rows = resp.get_normalized_dict().get("PlayerGameLog", [])
        except Exception:
            logger.exception("Failed to parse PlayerGameLog for %d", player_id)
            return []

        normalised: List[Dict[str, Any]] = []
        for r in raw_rows:
            normalised.append({
                "player_id": player_id,
                "game_id": str(r.get("Game_ID", r.get("GAME_ID", ""))),
                "game_date": r.get("GAME_DATE", ""),
                "matchup": r.get("MATCHUP", ""),
                "wl": r.get("WL", ""),
                "min": float(r.get("MIN", 0) or 0),
                "pts": float(r.get("PTS", 0) or 0),
                "reb": float(r.get("REB", 0) or 0),
                "ast": float(r.get("AST", 0) or 0),
                "stl": float(r.get("STL", 0) or 0),
                "blk": float(r.get("BLK", 0) or 0),
                "tov": float(r.get("TOV", 0) or 0),
                "fga": float(r.get("FGA", 0) or 0),
                "fgm": float(r.get("FGM", 0) or 0),
                "fg3m": float(r.get("FG3M", 0) or 0),
                "fta": float(r.get("FTA", 0) or 0),
                "ftm": float(r.get("FTM", 0) or 0),
                "plus_minus": float(r.get("PLUS_MINUS", 0) or 0),
            })

        return normalised

    # -----------------------------------------------------------------
    # All active player IDs
    # -----------------------------------------------------------------

    def fetch_all_active_player_ids(self) -> List[int]:
        """Return a list of ``nba_api`` IDs for every active NBA player.

        Uses the static ``players`` module — no network call required.
        """
        from nba_api.stats.static import players as static_players

        try:
            active = static_players.get_active_players()
            return [int(p["id"]) for p in active]
        except Exception:
            logger.exception("Failed to retrieve active player list")
            return []

    # -----------------------------------------------------------------
    # Today's schedule → DailySchedule
    # -----------------------------------------------------------------

    def fetch_todays_schedule(
        self,
        target_date: Optional[date] = None,
        detect_b2b: bool = True,
    ) -> DailySchedule:
        """Fetch the game slate for *target_date* and return a populated
        :class:`DailySchedule` instance.

        Parameters
        ----------
        target_date : date | None
            Defaults to today.
        detect_b2b : bool
            If *True*, also fetches yesterday's schedule for B2B detection.

        Returns
        -------
        DailySchedule
            Fully populated schedule (games, tip-offs, B2B flags).
        """
        from nba_api.stats.endpoints import ScoreboardV2

        target = target_date or date.today()

        # ── Today ────────────────────────────────────────────────────
        today_headers = self._fetch_scoreboard_headers(ScoreboardV2, target)
        schedule = DailySchedule.from_scoreboard_response(
            game_date=target,
            game_headers=today_headers,
        )

        # ── Yesterday (B2B detection) ────────────────────────────────
        if detect_b2b:
            yesterday = target - timedelta(days=1)
            yesterday_headers = self._fetch_scoreboard_headers(ScoreboardV2, yesterday)
            yesterday_teams: set[str] = set()
            for g in yesterday_headers:
                yesterday_teams.add(str(g.get("HOME_TEAM_ABBREVIATION", "")))
                yesterday_teams.add(str(g.get("VISITOR_TEAM_ABBREVIATION", "")))

            today_teams = set(schedule.teams_playing())
            schedule.back_to_back_teams = sorted(today_teams & yesterday_teams)

        return schedule

    def _fetch_scoreboard_headers(
        self,
        endpoint_cls: Type,
        target_date: date,
    ) -> List[Dict[str, Any]]:
        """Fetch ``GameHeader`` rows from ``ScoreboardV2``."""
        fmt = target_date.strftime("%Y-%m-%d")
        resp = self._request_with_retry(endpoint_cls, game_date=fmt)
        if resp is None:
            return []
        try:
            return resp.get_normalized_dict().get("GameHeader", [])
        except Exception:
            logger.exception("Failed to parse ScoreboardV2 for %s", fmt)
            return []

    # -----------------------------------------------------------------
    # Live box score → list[Player]
    # -----------------------------------------------------------------

    def fetch_live_box_score(self, game_id: str) -> List[Player]:
        """Fetch a real-time box score and parse into :class:`Player` objects.

        Parameters
        ----------
        game_id : str
            NBA game identifier (e.g. "0022500123").

        Returns
        -------
        list[Player]
            One ``Player`` per player in the box score, with stats
            populated from the live data.
        """
        from nba_api.stats.endpoints import BoxScoreTraditionalV2

        resp = self._request_with_retry(
            BoxScoreTraditionalV2,
            game_id=game_id,
        )
        if resp is None:
            return []

        try:
            player_rows = resp.get_normalized_dict().get("PlayerStats", [])
        except Exception:
            logger.exception("Failed to parse BoxScoreTraditionalV2 for %s", game_id)
            return []

        return self._parse_box_score_to_players(player_rows)

    def _parse_box_score_to_players(
        self,
        player_rows: List[Dict[str, Any]],
    ) -> List[Player]:
        """Convert raw BoxScore player rows into ``Player`` instances.

        Parameters
        ----------
        player_rows : list[dict]
            Rows from the ``PlayerStats`` result set.

        Returns
        -------
        list[Player]
        """
        players: List[Player] = []
        for r in player_rows:
            # Parse minutes — may be "30:45" string or numeric
            raw_min = r.get("MIN", 0) or 0
            if isinstance(raw_min, str) and ":" in raw_min:
                parts = raw_min.split(":")
                minutes = float(parts[0]) + float(parts[1]) / 60
            else:
                minutes = float(raw_min)

            # Map START_POSITION (e.g. "G", "F", "C") to standard codes
            pos_raw = str(r.get("START_POSITION", "") or "")
            position = _map_position(pos_raw)

            p = Player(
                player_id=int(r.get("PLAYER_ID", 0)),
                name=str(r.get("PLAYER_NAME", "")),
                team_abbreviation=str(r.get("TEAM_ABBREVIATION", "")),
                position=position,
                minutes_per_game=round(minutes, 1),
                points=float(r.get("PTS", 0) or 0),
                rebounds=float(r.get("REB", 0) or 0),
                assists=float(r.get("AST", 0) or 0),
                steals=float(r.get("STL", 0) or 0),
                blocks=float(r.get("BLK", 0) or 0),
                turnovers=float(r.get("TO", r.get("TOV", 0)) or 0),
                threes_made=float(r.get("FG3M", 0) or 0),
            )
            players.append(p)

        return players

    # -----------------------------------------------------------------
    # Team defensive ratings
    # -----------------------------------------------------------------

    def fetch_team_defense_ratings(
        self,
        season: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch league-wide team defensive stats.

        Returns
        -------
        list[dict]
            Normalised rows with ``team_abbreviation``, ``season``,
            ``defensive_rating``, ``pace``, ``opp_pts``, ``opp_fg_pct``.
        """
        from nba_api.stats.endpoints import LeagueDashTeamStats

        season = season or self.cfg.season
        resp = self._request_with_retry(
            LeagueDashTeamStats,
            season=season,
            season_type_all_star="Regular Season",
            measure_type_detailed_defense="Defense",
        )
        if resp is None:
            return []

        try:
            teams = resp.get_normalized_dict().get("LeagueDashTeamStats", [])
        except Exception:
            logger.exception("LeagueDashTeamStats parse failed")
            return []

        normalised: List[Dict[str, Any]] = []
        for t in teams:
            normalised.append({
                "team_abbreviation": str(t.get("TEAM_ABBREVIATION", "")),
                "season": season,
                "defensive_rating": float(t.get("DEF_RATING", 0) or 0),
                "pace": float(t.get("PACE", 0) or 0),
                "opp_pts": float(t.get("OPP_PTS", t.get("PTS", 0)) or 0),
                "opp_fg_pct": float(t.get("OPP_FG_PCT", t.get("FG_PCT", 0)) or 0),
            })

        return normalised

    # -----------------------------------------------------------------
    # Full ingestion orchestrator
    # -----------------------------------------------------------------

    def run_full_ingestion(
        self,
        player_ids: Optional[List[int]] = None,
        force: bool = False,
    ) -> bool:
        """Run a complete data ingestion cycle (game logs + team defense).

        Respects the cooldown interval stored in the database's
        ``scrape_log``.  Pass ``force=True`` to bypass the cooldown.

        Parameters
        ----------
        player_ids : list[int] | None
            Optional whitelist.  When *None*, fetches all active players.
        force : bool
            Bypass the cooldown timer.

        Returns
        -------
        bool
            ``True`` if the ingestion actually ran; ``False`` if skipped.
        """
        if self.db is None:
            logger.error("Cannot run ingestion without a database")
            return False

        self.db.init_schema()

        # ── Cooldown check ───────────────────────────────────────────
        last = self.db.last_scrape_time()
        now = datetime.now(timezone.utc)
        if not force and last and (now - last) < self.cfg.cooldown:
            remaining = self.cfg.cooldown - (now - last)
            logger.info("Skipping ingestion — cooldown has %s remaining", remaining)
            return False

        scrape_id = self.db.insert_scrape("full")
        logger.info("Starting full ingestion (id=%d)…", scrape_id)

        # ── Player game logs ─────────────────────────────────────────
        if player_ids is None:
            player_ids = self.fetch_all_active_player_ids()

        total_new = 0
        for pid in player_ids:
            rows = self.fetch_player_game_logs(pid)
            if rows:
                total_new += self.db.insert_game_logs(rows)

        logger.info("Inserted %d new game-log rows", total_new)

        # ── Team defense ─────────────────────────────────────────────
        defense_rows = self.fetch_team_defense_ratings()
        if defense_rows:
            count = self.db.upsert_team_defense(defense_rows)
            logger.info("Upserted %d team-defense rows", count)

        self.db.finish_scrape(scrape_id)
        logger.info("Ingestion %d finished.", scrape_id)
        return True

    # -----------------------------------------------------------------
    # Convenience: hydrate Player objects from cached DB data
    # -----------------------------------------------------------------

    def hydrate_players_from_db(
        self,
        player_ids: List[int],
        n_recent: int = 5,
    ) -> List[Player]:
        """Build ``Player`` objects from cached game logs in the database.

        For each player ID, fetches the last *n_recent* games and
        computes moving averages.

        Parameters
        ----------
        player_ids : list[int]
            Player IDs to look up.
        n_recent : int
            Number of recent games for moving-average computation.

        Returns
        -------
        list[Player]
            Populated ``Player`` instances with averaged stats.
        """
        if self.db is None:
            logger.warning("No DB — cannot hydrate players")
            return []

        from nba_api.stats.static import players as static_players

        # Build a name/team lookup from static data
        try:
            all_players = {
                int(p["id"]): p for p in static_players.get_active_players()
            }
        except Exception:
            all_players = {}

        result: List[Player] = []
        for pid in player_ids:
            logs = self.db.get_recent_games(pid, n_recent)
            if not logs:
                continue

            info = all_players.get(pid, {})
            p = Player(
                player_id=pid,
                name=info.get("full_name", f"Player {pid}"),
                team_abbreviation=str(logs[0].get("matchup", "")[:3]),  # approximate
            )
            p.compute_moving_averages(logs, n_recent)
            result.append(p)

        return result

    # -----------------------------------------------------------------
    # Dunder
    # -----------------------------------------------------------------

    def __repr__(self) -> str:
        return (
            f"NBADataFetcher(season={self.cfg.season!r}, "
            f"retries={self.cfg.max_retries}, "
            f"timeout={self.cfg.timeout}s)"
        )


# =====================================================================
#  Helpers
# =====================================================================

_POS_MAP = {
    "G": "PG",
    "F": "SF",
    "C": "C",
    "G-F": "SG",
    "F-G": "SF",
    "F-C": "PF",
    "C-F": "C",
}


def _map_position(raw: str) -> str:
    """Map nba_api position codes to PG/SG/SF/PF/C."""
    raw = raw.strip().upper()
    if raw in ("PG", "SG", "SF", "PF", "C"):
        return raw
    return _POS_MAP.get(raw, raw or "")
