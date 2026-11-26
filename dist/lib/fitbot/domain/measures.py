"""Every measure fitbot knows, by name: the catalogue adopted from Health Connect.

A new measure is added in its group's module, following a standard's definition, and
listed here; its table comes with a migration.
"""

from __future__ import annotations

from fitbot.domain import activity, body, sleep, vitals
from fitbot.domain.record import Measure

MEASURES: dict[str, Measure] = {
    m.name: m for group in (activity, body, sleep, vitals) for m in group.MEASURES
}
