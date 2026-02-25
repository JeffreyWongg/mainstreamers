"""DeadlineClock — countdown timer with auto-rollover to the next day.

Tracks the time remaining until the earliest tip-off of the *active* slate.
When the current time passes the deadline, the clock automatically rolls
over to evaluate the next day's schedule.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from .daily_schedule import DailySchedule


@dataclass
class DeadlineClock:
    """Global waiver-wire countdown timer.

    Attributes
    ----------
    schedule_today : DailySchedule
        Today's (or active day's) populated schedule.
    schedule_tomorrow : DailySchedule
        Next day's schedule — used for rollover display.
    deadline_utc : datetime | None
        The earliest tip-off of the *active* slate in UTC.
    active_date : date
        The date currently being evaluated (may be tomorrow if we rolled
        over).
    rolled_over : bool
        ``True`` if the clock has advanced past today's deadline and is
        now showing tomorrow's slate.
    """

    schedule_today: DailySchedule
    schedule_tomorrow: DailySchedule
    deadline_utc: Optional[datetime] = None
    active_date: date = None  # type: ignore[assignment]
    rolled_over: bool = False

    # ------------------------------------------------------------------
    # Construction helper
    # ------------------------------------------------------------------

    @classmethod
    def from_now(cls, now: Optional[datetime] = None) -> "DeadlineClock":
        """Build a clock based on the current UTC time.

        1. Fetch today's schedule and find the earliest tip-off.
        2. If ``now ≥ earliest tip-off`` (or no games today), roll over
           to tomorrow.
        3. Pre-fetch tomorrow's schedule so the UI can show what's next.

        Parameters
        ----------
        now : datetime | None
            Override for the current time (useful in tests).  Must be
            timezone-aware (UTC).  Defaults to ``datetime.now(UTC)``.
        """
        if now is None:
            now = datetime.now(timezone.utc)

        today = now.date()
        tomorrow = today + timedelta(days=1)

        sched_today = DailySchedule()
        sched_today.fetch_schedule(today)

        sched_tomorrow = DailySchedule()
        sched_tomorrow.fetch_schedule(tomorrow)

        earliest = sched_today.earliest_tipoff()

        if earliest is None or now >= earliest:
            # Today's slate is locked — roll over
            return cls(
                schedule_today=sched_today,
                schedule_tomorrow=sched_tomorrow,
                deadline_utc=sched_tomorrow.earliest_tipoff(),
                active_date=tomorrow,
                rolled_over=True,
            )

        return cls(
            schedule_today=sched_today,
            schedule_tomorrow=sched_tomorrow,
            deadline_utc=earliest,
            active_date=today,
            rolled_over=False,
        )

    @classmethod
    def from_schedules(
        cls,
        sched_today: DailySchedule,
        sched_tomorrow: DailySchedule,
        now: Optional[datetime] = None,
    ) -> "DeadlineClock":
        """Build a clock from pre-fetched schedules (avoids extra API calls).

        Parameters
        ----------
        sched_today : DailySchedule
            Already-populated schedule for today.
        sched_tomorrow : DailySchedule
            Already-populated schedule for tomorrow.
        now : datetime | None
            Override for the current UTC time.
        """
        if now is None:
            now = datetime.now(timezone.utc)

        earliest = sched_today.earliest_tipoff()

        if earliest is None or now >= earliest:
            return cls(
                schedule_today=sched_today,
                schedule_tomorrow=sched_tomorrow,
                deadline_utc=sched_tomorrow.earliest_tipoff(),
                active_date=sched_tomorrow.game_date,
                rolled_over=True,
            )

        return cls(
            schedule_today=sched_today,
            schedule_tomorrow=sched_tomorrow,
            deadline_utc=earliest,
            active_date=sched_today.game_date,
            rolled_over=False,
        )

    # ------------------------------------------------------------------
    # Countdown
    # ------------------------------------------------------------------

    def time_remaining(self, now: Optional[datetime] = None) -> Optional[timedelta]:
        """Return the time remaining until the active deadline.

        Returns ``None`` if there is no deadline (no games on either day).
        Returns a **negative** timedelta if the deadline has already passed.
        """
        if self.deadline_utc is None:
            return None
        if now is None:
            now = datetime.now(timezone.utc)
        return self.deadline_utc - now

    def time_remaining_str(self, now: Optional[datetime] = None) -> str:
        """Human-readable countdown string, e.g. ``'2h 14m 07s'``.

        Returns ``'No upcoming games'`` when no deadline exists, and
        ``'LOCKED 🔒'`` when the deadline has passed.
        """
        remaining = self.time_remaining(now)
        if remaining is None:
            return "No upcoming games"
        if remaining.total_seconds() <= 0:
            return "LOCKED 🔒"
        total_seconds = int(remaining.total_seconds())
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours}h {minutes:02d}m {seconds:02d}s"

    # ------------------------------------------------------------------
    # Active schedule accessor
    # ------------------------------------------------------------------

    @property
    def active_schedule(self) -> DailySchedule:
        """Return the schedule that the clock is counting down to."""
        if self.rolled_over:
            return self.schedule_tomorrow
        return self.schedule_today

    # ------------------------------------------------------------------
    # Dunder
    # ------------------------------------------------------------------

    def __repr__(self) -> str:
        return (
            f"DeadlineClock(date={self.active_date}, "
            f"deadline={self.deadline_utc}, "
            f"rolled_over={self.rolled_over})"
        )
