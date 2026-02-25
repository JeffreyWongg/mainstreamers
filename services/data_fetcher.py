"""DataFetcher — orchestrates data ingestion and persists to SQLite.

This service delegates **all** API I/O to
:class:`~mainstreamers.services.nba_data_fetcher.NBADataFetcher` and
focuses solely on database persistence and scrape-log management.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from mainstreamers.db.database import Database
from mainstreamers.services.nba_data_fetcher import NBADataFetcher, FetcherConfig

logger = logging.getLogger(__name__)


class DataFetcher:
    """Fetches NBA data via :class:`NBADataFetcher` and caches in SQLite.

    Parameters
    ----------
    db : Database
        An initialised :class:`Database` instance.
    season : str
        NBA season string, e.g. ``"2025-26"``.
    cooldown_minutes : int
        Minimum minutes between full scrapes (default 60).
    """

    def __init__(
        self,
        db: Database,
        season: str = "2025-26",
        cooldown_minutes: int = 60,
    ) -> None:
        self.db = db
        self.season = season
        self.cooldown = timedelta(minutes=cooldown_minutes)

        # Compose the API handler
        self._api = NBADataFetcher(
            db=db,
            config=FetcherConfig(
                season=season,
                cooldown=self.cooldown,
            ),
        )

    # ------------------------------------------------------------------
    # Player game logs
    # ------------------------------------------------------------------

    def fetch_player_game_logs(
        self, player_ids: Optional[List[int]] = None
    ) -> int:
        """Fetch per-game stats for players and insert into the DB.

        Parameters
        ----------
        player_ids : list[int] | None
            Explicit list of player IDs.  When *None*, fetches all
            active players.

        Returns
        -------
        int
            Total number of **new** game-log rows inserted.
        """
        if player_ids is None:
            player_ids = self._api.fetch_all_active_player_ids()

        total_new = 0
        for pid in player_ids:
            rows = self._api.fetch_player_game_logs(pid)
            if rows:
                total_new += self.db.insert_game_logs(rows)

        logger.info("Inserted %d new game-log rows", total_new)
        return total_new

    # ------------------------------------------------------------------
    # Team defensive stats
    # ------------------------------------------------------------------

    def fetch_team_defense(self) -> int:
        """Fetch league-wide team defensive ratings and cache in DB.

        Returns
        -------
        int
            Number of rows upserted.
        """
        defense_rows = self._api.fetch_team_defense_ratings()
        if not defense_rows:
            return 0

        count = self.db.upsert_team_defense(defense_rows)
        logger.info("Upserted %d team-defense rows", count)
        return count

    # ------------------------------------------------------------------
    # Master scrape (rate-limited)
    # ------------------------------------------------------------------

    def run_scrape(
        self, player_ids: Optional[List[int]] = None, force: bool = False
    ) -> bool:
        """Run a full data scrape if the cooldown has elapsed.

        Parameters
        ----------
        player_ids : list[int] | None
            Optional player-ID whitelist.
        force : bool
            If *True*, ignore the cooldown timer.

        Returns
        -------
        bool
            *True* if a scrape actually ran, *False* if skipped.
        """
        self.db.init_schema()

        last = self.db.last_scrape_time()
        now = datetime.now(timezone.utc)
        if not force and last and (now - last) < self.cooldown:
            remaining = self.cooldown - (now - last)
            logger.info(
                "Skipping scrape — cooldown has %s remaining",
                remaining,
            )
            return False

        scrape_id = self.db.insert_scrape("full")
        logger.info("Starting full scrape (id=%d)…", scrape_id)

        self.fetch_player_game_logs(player_ids)
        self.fetch_team_defense()

        self.db.finish_scrape(scrape_id)
        logger.info("Scrape %d finished.", scrape_id)
        return True

    # ------------------------------------------------------------------
    # Expose the underlying API handler
    # ------------------------------------------------------------------

    @property
    def api(self) -> NBADataFetcher:
        """Direct access to the :class:`NBADataFetcher` instance."""
        return self._api
