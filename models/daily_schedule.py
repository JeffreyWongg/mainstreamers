"""DailySchedule model — represents the NBA game slate for a single date."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass
class GameEntry:
    """A single game on the daily slate.

    Attributes
    ----------
    home_team : str
        Home team abbreviation.
    away_team : str
        Away team abbreviation.
    game_id : str
        NBA game identifier.
    tipoff_utc : datetime | None
        Scheduled tip-off in UTC.  ``None`` if unavailable.
    """

    home_team: str = ""
    away_team: str = ""
    game_id: str = ""
    tipoff_utc: Optional[datetime] = None


@dataclass
class DailySchedule:
    """The full slate of NBA games scheduled for a given date.

    Attributes
    ----------
    game_date : date
        Calendar date of the slate.
    games : list[GameEntry]
        Structured list of games with tip-off times.
    back_to_back_teams : list[str]
        Team abbreviations playing the second game of a back-to-back.
    """

    game_date: date = field(default_factory=date.today)
    games: List[GameEntry] = field(default_factory=list)
    back_to_back_teams: List[str] = field(default_factory=list)

    # ------------------------------------------------------------------
    # Construction from pre-fetched data (preferred path)
    # ------------------------------------------------------------------

    @classmethod
    def from_scoreboard_response(
        cls,
        game_date: date,
        game_headers: List[Dict[str, Any]],
    ) -> "DailySchedule":
        """Build a ``DailySchedule`` from pre-fetched ``ScoreboardV2`` data.

        This is the **preferred** construction path — it keeps the model
        layer free of direct ``nba_api`` I/O.  The
        :class:`~mainstreamers.services.nba_data_fetcher.NBADataFetcher`
        supplies the raw ``GameHeader`` rows.

        Parameters
        ----------
        game_date : date
            Calendar date the data represents.
        game_headers : list[dict]
            Raw ``GameHeader`` dictionaries from ``ScoreboardV2``.

        Returns
        -------
        DailySchedule
        """
        schedule = cls(game_date=game_date)

        for g in game_headers:
            home = str(g.get("HOME_TEAM_ABBREVIATION", "") or g.get("HOME_TEAM_ID", ""))
            away = str(g.get("VISITOR_TEAM_ABBREVIATION", "") or g.get("VISITOR_TEAM_ID", ""))
            game_id = str(g.get("GAME_ID", ""))
            tipoff_utc = cls._parse_tipoff(g)

            schedule.games.append(GameEntry(
                home_team=home,
                away_team=away,
                game_id=game_id,
                tipoff_utc=tipoff_utc,
            ))

        return schedule

    # ------------------------------------------------------------------
    # Schedule fetching (legacy — still functional)
    # ------------------------------------------------------------------


    def fetch_schedule(self, target_date: Optional[date] = None) -> None:
        """Pull today's (or *target_date*'s) schedule from ``nba_api``.

        Populates ``self.games`` (including tip-off times) and detects
        back-to-back teams by also checking yesterday's slate.

        Parameters
        ----------
        target_date : date | None
            Defaults to today.
        """
        from nba_api.stats.endpoints import ScoreboardV2

        self.game_date = target_date or date.today()

        # ── Today's games ────────────────────────────────────────────
        fmt = self.game_date.strftime("%Y-%m-%d")
        try:
            sb = ScoreboardV2(game_date=fmt)
            headers = sb.get_normalized_dict().get("GameHeader", [])
        except Exception:
            logger.exception("Failed to fetch scoreboard for %s", fmt)
            headers = []

        self.games = []
        today_teams: set[str] = set()

        for g in headers:
            home = str(g.get("HOME_TEAM_ABBREVIATION", "") or g.get("HOME_TEAM_ID", ""))
            away = str(g.get("VISITOR_TEAM_ABBREVIATION", "") or g.get("VISITOR_TEAM_ID", ""))
            game_id = str(g.get("GAME_ID", ""))

            # Parse tip-off time — nba_api exposes GAME_STATUS_TEXT or
            # GAME_DATE_EST / GAME_ET fields depending on version.
            tipoff_utc = self._parse_tipoff(g)

            self.games.append(GameEntry(
                home_team=home,
                away_team=away,
                game_id=game_id,
                tipoff_utc=tipoff_utc,
            ))
            today_teams.update([home, away])

        # ── Yesterday's games (for B2B detection) ────────────────────
        yesterday = self.game_date - timedelta(days=1)
        fmt_y = yesterday.strftime("%Y-%m-%d")
        try:
            sb_y = ScoreboardV2(game_date=fmt_y)
            headers_y = sb_y.get_normalized_dict().get("GameHeader", [])
        except Exception:
            logger.exception("Failed to fetch yesterday scoreboard for %s", fmt_y)
            headers_y = []

        yesterday_teams: set[str] = set()
        for g in headers_y:
            yesterday_teams.add(str(g.get("HOME_TEAM_ABBREVIATION", "")))
            yesterday_teams.add(str(g.get("VISITOR_TEAM_ABBREVIATION", "")))

        self.back_to_back_teams = sorted(today_teams & yesterday_teams)

    # ------------------------------------------------------------------
    # Tip-off helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_tipoff(game_header: dict) -> Optional[datetime]:
        """Best-effort extraction of UTC tip-off from a GameHeader row.

        The ``ScoreboardV2`` endpoint may include ``GAME_DATE_EST`` or
        ``GAME_STATUS_TEXT`` with a time string.  We try multiple fields and
        fall back to ``None`` if nothing is parseable.
        """
        # Try GAME_DATE_EST (full ISO-ish datetime in US/Eastern)
        raw = game_header.get("GAME_DATE_EST") or game_header.get("GAME_DATE_TIME_EST")
        if raw:
            try:
                from zoneinfo import ZoneInfo
                dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    # Assume Eastern
                    eastern = ZoneInfo("US/Eastern")
                    dt = dt.replace(tzinfo=eastern)
                return dt.astimezone(timezone.utc)
            except (ValueError, TypeError):
                pass

        # Try GAME_STATUS_TEXT which sometimes looks like "7:00 pm ET"
        status_text = str(game_header.get("GAME_STATUS_TEXT", ""))
        if "ET" in status_text.upper() and ":" in status_text:
            try:
                from zoneinfo import ZoneInfo
                time_part = status_text.upper().replace("ET", "").strip().rstrip("PM").rstrip("AM")
                is_pm = "PM" in status_text.upper()
                parts = time_part.strip().split(":")
                hour = int(parts[0])
                minute = int(parts[1]) if len(parts) > 1 else 0
                if is_pm and hour != 12:
                    hour += 12
                if not is_pm and hour == 12:
                    hour = 0
                eastern = ZoneInfo("US/Eastern")
                dt = datetime(
                    game_header.get("GAME_DATE_EST", datetime.now()).year
                    if isinstance(game_header.get("GAME_DATE_EST"), datetime)
                    else datetime.now().year,
                    datetime.now().month,
                    datetime.now().day,
                    hour,
                    minute,
                    tzinfo=eastern,
                )
                return dt.astimezone(timezone.utc)
            except (ValueError, TypeError, IndexError):
                pass

        return None

    def earliest_tipoff(self) -> Optional[datetime]:
        """Return the earliest tip-off time (UTC) across today's slate.

        Returns ``None`` if no tip-off times are available.
        """
        tipoffs = [g.tipoff_utc for g in self.games if g.tipoff_utc is not None]
        return min(tipoffs) if tipoffs else None

    # ------------------------------------------------------------------
    # Team / opponent queries
    # ------------------------------------------------------------------

    def teams_playing(self) -> List[str]:
        """Return a flat, sorted list of all team abbreviations with a game."""
        teams: set[str] = set()
        for g in self.games:
            teams.update([g.home_team, g.away_team])
        return sorted(teams)

    def is_back_to_back(self, team_abbreviation: str) -> bool:
        """Check whether *team_abbreviation* is on the tail end of a B2B."""
        return team_abbreviation in self.back_to_back_teams

    def opponent_for(self, team_abbreviation: str) -> Optional[str]:
        """Return the opposing team abbreviation, or *None* if not playing."""
        for g in self.games:
            if g.home_team == team_abbreviation:
                return g.away_team
            if g.away_team == team_abbreviation:
                return g.home_team
        return None

    # ------------------------------------------------------------------
    # Dunder
    # ------------------------------------------------------------------

    def __repr__(self) -> str:
        earliest = self.earliest_tipoff()
        tip_str = earliest.strftime("%H:%M UTC") if earliest else "N/A"
        return (
            f"DailySchedule(date={self.game_date}, "
            f"games={len(self.games)}, "
            f"earliest_tip={tip_str}, "
            f"b2b={self.back_to_back_teams})"
        )
