"""How dates look to the student: one style everywhere (task 8.28). Must not import Qt.

"23 Dec 2026", or "23 Dec 2026, 16:14" where the time helps, always in local time.
"""

from __future__ import annotations

from datetime import datetime, timedelta


def day_text(moment: datetime) -> str:
    """ "23 Dec 2026"."""
    local = moment.astimezone()
    return f"{local.day} {local:%b %Y}"


def short_day_text(moment: datetime, now: datetime | None = None) -> str:
    """ "23 Dec", or "23 Dec 2025" when it is not this year (a notebook card, task 9.6)."""
    local, today = moment.astimezone(), (now or datetime.now().astimezone()).astimezone()
    return f"{local.day} {local:%b}" if local.year == today.year else day_text(moment)


def moment_text(moment: datetime) -> str:
    """ "23 Dec 2026, 16:14"."""
    return f"{day_text(moment)}, {moment.astimezone():%H:%M}"


def recent_text(moment: datetime, now: datetime | None = None) -> str:
    """ "today, 14:10", "yesterday", or "18 Dec 2026"."""
    local, today = moment.astimezone(), (now or datetime.now().astimezone()).astimezone()
    if local.date() == today.date():
        return f"today, {local:%H:%M}"
    if local.date() == today.date() - timedelta(days=1):
        return "yesterday"
    return day_text(moment)
