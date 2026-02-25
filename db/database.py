"""SQLite database layer for caching nba_api scrape results.

Stores player game logs, team defensive stats, and scrape timestamps
so the app can compute short-term trends without hitting API rate limits.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "mainstreamers.db"

# ── SQL Statements ───────────────────────────────────────────────────

_CREATE_PLAYER_GAME_LOGS = """
CREATE TABLE IF NOT EXISTS player_game_logs (
    player_id      INTEGER  NOT NULL,
    game_id        TEXT     NOT NULL,
    game_date      TEXT     NOT NULL,
    matchup        TEXT,
    wl             TEXT,
    min            REAL     DEFAULT 0,
    pts            REAL     DEFAULT 0,
    reb            REAL     DEFAULT 0,
    ast            REAL     DEFAULT 0,
    stl            REAL     DEFAULT 0,
    blk            REAL     DEFAULT 0,
    tov            REAL     DEFAULT 0,
    fga            REAL     DEFAULT 0,
    fgm            REAL     DEFAULT 0,
    fg3m           REAL     DEFAULT 0,
    fta            REAL     DEFAULT 0,
    ftm            REAL     DEFAULT 0,
    plus_minus     REAL     DEFAULT 0,
    scraped_at     TEXT     NOT NULL,
    PRIMARY KEY (player_id, game_id)
);
"""

_CREATE_TEAM_DEFENSE = """
CREATE TABLE IF NOT EXISTS team_defense (
    team_abbreviation  TEXT NOT NULL,
    season             TEXT NOT NULL,
    defensive_rating   REAL DEFAULT 0,
    pace               REAL DEFAULT 0,
    opp_pts            REAL DEFAULT 0,
    opp_fg_pct         REAL DEFAULT 0,
    scraped_at         TEXT NOT NULL,
    PRIMARY KEY (team_abbreviation, season)
);
"""

_CREATE_SCRAPE_LOG = """
CREATE TABLE IF NOT EXISTS scrape_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    scrape_type TEXT    NOT NULL,
    started_at  TEXT    NOT NULL,
    finished_at TEXT
);
"""


class Database:
    """Thin wrapper around a local SQLite database.

    Parameters
    ----------
    db_path : str | Path | None
        Path to the ``.db`` file.  Defaults to ``<project_root>/mainstreamers.db``.
        Pass ``':memory:'`` for an ephemeral in-memory database (useful in tests).
    """

    def __init__(self, db_path: Optional[str | Path] = None) -> None:
        self._path = str(db_path or _DEFAULT_DB_PATH)
        self._conn: Optional[sqlite3.Connection] = None

    # ── Connection management ────────────────────────────────────────

    @property
    def conn(self) -> sqlite3.Connection:
        """Lazy-open a connection with row-factory enabled."""
        if self._conn is None:
            self._conn = sqlite3.connect(self._path)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL;")
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    # ── Schema ───────────────────────────────────────────────────────

    def init_schema(self) -> None:
        """Create tables if they don't already exist."""
        with self.conn:
            self.conn.execute(_CREATE_PLAYER_GAME_LOGS)
            self.conn.execute(_CREATE_TEAM_DEFENSE)
            self.conn.execute(_CREATE_SCRAPE_LOG)

    # ── Player game logs ─────────────────────────────────────────────

    def insert_game_logs(self, rows: List[Dict[str, Any]]) -> int:
        """Insert or ignore game-log rows.  Returns the number of new rows."""
        sql = """
        INSERT OR IGNORE INTO player_game_logs
            (player_id, game_id, game_date, matchup, wl,
             min, pts, reb, ast, stl, blk, tov,
             fga, fgm, fg3m, fta, ftm, plus_minus, scraped_at)
        VALUES
            (:player_id, :game_id, :game_date, :matchup, :wl,
             :min, :pts, :reb, :ast, :stl, :blk, :tov,
             :fga, :fgm, :fg3m, :fta, :ftm, :plus_minus, :scraped_at)
        """
        now = datetime.now(timezone.utc).isoformat()
        enriched = [{**r, "scraped_at": now} for r in rows]
        with self.conn:
            cursor = self.conn.executemany(sql, enriched)
        return cursor.rowcount

    def get_recent_games(
        self, player_id: int, n: int = 5
    ) -> List[Dict[str, Any]]:
        """Return the last *n* game-log rows for a player, newest first."""
        sql = """
        SELECT * FROM player_game_logs
        WHERE player_id = ?
        ORDER BY game_date DESC
        LIMIT ?
        """
        rows = self.conn.execute(sql, (player_id, n)).fetchall()
        return [dict(r) for r in rows]

    # ── Team defense ─────────────────────────────────────────────────

    def upsert_team_defense(self, rows: List[Dict[str, Any]]) -> int:
        """Insert or replace team-defensive-rating rows."""
        sql = """
        INSERT OR REPLACE INTO team_defense
            (team_abbreviation, season, defensive_rating, pace,
             opp_pts, opp_fg_pct, scraped_at)
        VALUES
            (:team_abbreviation, :season, :defensive_rating, :pace,
             :opp_pts, :opp_fg_pct, :scraped_at)
        """
        now = datetime.now(timezone.utc).isoformat()
        enriched = [{**r, "scraped_at": now} for r in rows]
        with self.conn:
            cursor = self.conn.executemany(sql, enriched)
        return cursor.rowcount

    def get_team_defense(
        self, team_abbreviation: str, season: str
    ) -> Optional[Dict[str, Any]]:
        """Look up cached defensive stats for a single team."""
        sql = """
        SELECT * FROM team_defense
        WHERE team_abbreviation = ? AND season = ?
        """
        row = self.conn.execute(sql, (team_abbreviation, season)).fetchone()
        return dict(row) if row else None

    # ── Scrape log ───────────────────────────────────────────────────

    def insert_scrape(self, scrape_type: str = "full") -> int:
        """Record the start of a new scrape.  Returns the row id."""
        sql = """
        INSERT INTO scrape_log (scrape_type, started_at)
        VALUES (?, ?)
        """
        now = datetime.now(timezone.utc).isoformat()
        with self.conn:
            cursor = self.conn.execute(sql, (scrape_type, now))
        return cursor.lastrowid  # type: ignore[return-value]

    def finish_scrape(self, scrape_id: int) -> None:
        """Mark a scrape as finished."""
        sql = "UPDATE scrape_log SET finished_at = ? WHERE id = ?"
        now = datetime.now(timezone.utc).isoformat()
        with self.conn:
            self.conn.execute(sql, (now, scrape_id))

    def last_scrape_time(
        self, scrape_type: str = "full"
    ) -> Optional[datetime]:
        """Return the *started_at* timestamp of the most recent scrape."""
        sql = """
        SELECT started_at FROM scrape_log
        WHERE scrape_type = ?
        ORDER BY id DESC LIMIT 1
        """
        row = self.conn.execute(sql, (scrape_type,)).fetchone()
        if row is None:
            return None
        return datetime.fromisoformat(row["started_at"])

    # ── Dunder ───────────────────────────────────────────────────────

    def __repr__(self) -> str:
        return f"Database(path='{self._path}')"
