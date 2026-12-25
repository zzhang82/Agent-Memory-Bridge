"""The register entry of one skill: which version is current. No I/O: see ``managed_records``."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .structured_record import StructuredRecord

RECORD_TYPE = "skill"
PREFIX = None  # A skill goes by its name.
REVIEW_AFTER = timedelta(days=180)

FIELDS = ("name", "version", "digest", "scope", "review_by", "install", "withdrawn")
_DIGEST_RE = re.compile(r"[0-9a-f]{64}")


def new_record(asked: StructuredRecord, *, actor: str | None, now: datetime) -> dict[str, str | None]:
    fields = {name: asked.first(name) for name in FIELDS}
    if not fields["name"] or not fields["version"] or not _DIGEST_RE.fullmatch(fields["digest"] or ""):
        raise ValueError("a skill needs `name:`, `version:` and `digest:` lines; `skills register` works them out")
    return _complete(fields, now)


def revised_record(
    before: StructuredRecord, asked: StructuredRecord, *, author: str | None, actor: str | None, now: datetime
) -> dict[str, str | None]:
    fields = {name: asked.first(name) or before.first(name) for name in FIELDS}
    if fields["name"] != before.first("name"):
        raise ValueError(f"register {fields['name']} as its own skill; this one is {before.first('name')}")
    if not _DIGEST_RE.fullmatch(fields["digest"] or ""):
        raise ValueError("the digest of a skill is a SHA-256 in hexadecimal")
    if fields["digest"] != before.first("digest"):
        if fields["version"] == before.first("version"):
            raise ValueError(
                f"{fields['name']} changed but its version is still {fields['version']}: raise the version"
            )
        # These belong to one version.
        fields.update({name: asked.first(name) for name in ("review_by", "install", "withdrawn")})
    return _complete(fields, now)


def is_same(known: StructuredRecord, fields: dict[str, str | None]) -> bool:
    if known.first("name") != fields["name"]:
        return False
    if known.first("version") == fields["version"] and known.first("digest") == fields["digest"]:
        return True
    raise ValueError(f"{fields['name']} is registered as version {known.first('version')}: change it with `revise`")


def summary(record: StructuredRecord) -> str:
    withdrawn = record.first("withdrawn")
    return f"version {record.first('version')}" + (f", {withdrawn} was withdrawn" if withdrawn else "")


def _complete(fields: dict[str, str | None], now: datetime) -> dict[str, str | None]:
    review_by = fields["review_by"] = fields["review_by"] or (now + REVIEW_AFTER).date().isoformat()
    try:
        date.fromisoformat(review_by)
    except ValueError as exc:
        raise ValueError(f"review_by must be a date such as 2027-01-31, not {review_by!r}") from exc
    fields["scope"] = fields["scope"] or "all"
    return {"record_type": RECORD_TYPE, "claim": f"Skill {fields['name']} is at version {fields['version']}", **fields}
