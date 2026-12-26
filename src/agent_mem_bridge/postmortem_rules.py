"""What a postmortem holds, and when it may be closed. No I/O: see ``managed_records`` for the transaction."""

from __future__ import annotations

from datetime import date, datetime

from .structured_record import StructuredRecord, same_text

RECORD_TYPE = "postmortem"
PREFIX = "PM"
STATES = ("open", "mitigated", "closed")

CARRIED = (
    "claim",
    "date",
    "cause",
    "bad",
    "good",
    "prevention",
    "applies_to",
    "evidence_refs",
    "source_file",
    "source_folder",
    "source_repository",
)
# A revision with such a field and no value, as in ``cause:``, empties it. Without the field, the old value stays.
CAN_BE_EMPTY = ("cause", "bad", "good", "prevention", "applies_to")
# An imported folder keeps the numbers that code and docs already refer to.
KEEPS_NUMBER = True


def new_record(asked: StructuredRecord, *, actor: str | None, now: datetime) -> dict[str, str | None]:
    if not asked.first("claim"):
        raise ValueError("a postmortem needs a `claim:` line that says what went wrong")
    return _checked({**_given(asked), "date": asked.first("date") or now.date().isoformat()}, asked.first("state"))


def revised_record(
    before: StructuredRecord, asked: StructuredRecord, *, author: str | None, actor: str | None, now: datetime
) -> dict[str, str | None]:
    fields = {**_given(before), "number": before.first("number")}
    fields.update({name: value for name, value in _given(asked).items() if value})
    return _checked(fields, asked.first("state") or before.first("state"))


def is_same(known: StructuredRecord, fields: dict[str, str | None]) -> bool:
    return all(same_text(known.first(name), fields[name]) for name in ("claim", "date")) and all(
        known.first(name) == fields[name] for name in ("source_file", "source_folder", "source_repository")
    )


def summary(record: StructuredRecord) -> str:
    parts = [record.first("state") or "open", record.first("date") or ""]
    if prevention := record.first("prevention"):
        parts.append(f"prevented by: {prevention}")
    return ", ".join(part for part in parts if part)


def _given(record: StructuredRecord) -> dict[str, str | None]:
    return {name: " | ".join(record.values(name)) or None for name in CARRIED}


def _checked(fields: dict[str, str | None], state: str | None) -> dict[str, str | None]:
    state = (state or "open").lower()
    if state not in STATES:
        raise ValueError(f"the state of a postmortem is one of: {', '.join(STATES)}")
    if state == "closed" and not (fields["cause"] and fields["prevention"]):
        raise ValueError("to close a postmortem, add a `cause:` and a `prevention:`: the test or gate that stops it")
    try:
        date.fromisoformat(fields["date"] or "")
    except ValueError as exc:
        raise ValueError(f"the date of a postmortem must look like 2027-01-31, not {fields['date']!r}") from exc
    return {"record_type": RECORD_TYPE, "number": None, "state": state, **fields}
