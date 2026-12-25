"""An agent's note that it applied a skill, and which version it had. No I/O: see ``managed_records``."""

from __future__ import annotations

from datetime import datetime

from .structured_record import StructuredRecord

RECORD_TYPE = "skill-use"
PREFIX = None


def new_record(asked: StructuredRecord, *, actor: str | None, now: datetime) -> dict[str, str | None]:
    skill, version, agent = asked.first("skill"), asked.first("version"), actor or asked.first("agent")
    if not skill or not version or not agent:
        raise ValueError("a skill use needs `skill:` and `version:` lines, and an actor")
    # The day is part of the text, so a day has one record per agent, skill and version.
    return {
        "record_type": RECORD_TYPE,
        "claim": f"{agent} applied {skill} {version}",
        "skill": skill,
        "version": version,
        "agent": agent,
        "used_on": now.date().isoformat(),
    }


def revised_record(
    before: StructuredRecord, asked: StructuredRecord, *, author: str | None, actor: str | None, now: datetime
) -> dict[str, str | None]:
    raise ValueError("a skill use is not revised: store another one")


def is_same(known: StructuredRecord, fields: dict[str, str | None]) -> bool:
    return False  # The store already finds an equal text.


def summary(record: StructuredRecord) -> str:
    return f"{record.first('agent')} applied {record.first('skill')} {record.first('version')}"
