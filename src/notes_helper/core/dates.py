"""How dates look to the student: one style everywhere (task 8.28). Must not import Qt.

"23 Dec 2026", or "23 Dec 2026, 16:14" where the time helps, always in local time.
"""

from __future__ import annotations

from datetime import datetime


def day_text(moment: datetime) -> str:
    """ "23 Dec 2026"."""
    local = moment.astimezone()
    return f"{local.day} {local:%b %Y}"


def moment_text(moment: datetime) -> str:
    """ "23 Dec 2026, 16:14"."""
    return f"{day_text(moment)}, {moment.astimezone():%H:%M}"
