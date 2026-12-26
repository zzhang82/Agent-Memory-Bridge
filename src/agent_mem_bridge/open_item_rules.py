"""What an open item may become, and who may say so. No I/O: see ``managed_records`` for the transaction."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, datetime, time, timedelta

from .structured_record import StructuredRecord, same_text

RECORD_TYPE = "open-item"
PREFIX = "OI"
STATES = ("open", "returned", "blocked", "done")
STEPS = ("reminder", "alternate", "person")
DEFAULT_EXPECTED_DAYS = 7
STEP_INTERVAL = timedelta(days=1)

# A revision that leaves one of these out keeps the value it had.
CARRIED = ("claim", "brief", "owner", "alternate_owner", "expected_by", "evidence", "check", "blocked_reason")
# These are worked out here. What a caller writes in them is not used.
DERIVED = (
    "number",
    "opened_by",
    "worked_by",
    "returned_by",
    "returned_at",
    "checked_by",
    "checked_at",
    "escalated_at",
    "postponed",
)
FIELDS = ("record_type", "state", "escalation", *CARRIED, *DERIVED)

KEEPS_NUMBER = False

_OWNER_MAY_CHANGE = ("owner", "alternate_owner", "expected_by", "evidence", "blocked_reason", "check", "escalation")

_EVIDENCE_RE = re.compile(r"https?://\S+|\S.*@sha256:[0-9a-f]{64}|commit:[0-9a-f]{7,64}|record:[0-9A-Za-z]{20,40}")


def state_of(item: StructuredRecord) -> str:
    """The state, where ``done`` counts only with a check by someone who did not do the work.

    An AMB from before these rules can write any state. Such an item still waits for its check.
    """

    state = (item.first("state") or "open").lower()
    if state == "done" and (not item.first("checked_by") or _same(item.first("checked_by"), item.first("worked_by"))):
        return "returned"
    return state if state in STATES else "open"


def _refuse_status(asked: StructuredRecord) -> None:
    if asked.first("status") not in (None, "active"):
        raise ValueError(f"an open item has a `state:` line, not `status:`: {', '.join(STATES)}")


def new_record(asked: StructuredRecord, *, actor: str | None, now: datetime) -> dict[str, str | None]:
    _refuse_status(asked)
    if not asked.first("claim"):
        raise ValueError("an open item needs a `claim:` line that says what has to be done")
    if (asked.first("state") or "open").lower() != "open":
        raise ValueError("a new open item starts as `state: open`; use `revise` to return, block or close it")
    owner = asked.first("owner") or actor
    if not owner:
        raise ValueError("an open item needs an `owner:` line, or an actor")
    due = asked.first("expected_by")
    expected = _parse_due(due) if due else now + timedelta(days=DEFAULT_EXPECTED_DAYS)
    return {
        **_empty(),
        "claim": asked.first("claim"),
        "state": "open",
        "owner": owner,
        "alternate_owner": asked.first("alternate_owner"),
        "expected_by": _stamp(expected),
        "brief": asked.first("brief"),
        "opened_by": actor,
        "worked_by": owner,
    }


def revised_record(
    before: StructuredRecord, asked: StructuredRecord, *, author: str | None, actor: str | None, now: datetime
) -> dict[str, str | None]:
    _refuse_status(asked)
    number = before.first("number") or "this open item"
    was = state_of(before)
    state = (asked.first("state") or was).lower()
    if state not in STATES:
        raise ValueError(f"the state of an open item is one of: {', '.join(STATES)}")
    if was == "done" and state != "open":
        raise ValueError(f"{number} is done. To work on it again, revise it with `state: open`")

    item: dict[str, str | None] = {**_empty(), **{name: before.first(name) for name in (*CARRIED, *DERIVED)}}
    item.update({name: value for name in CARRIED if (value := asked.first(name))})
    item.update({"record_type": RECORD_TYPE, "state": state, "escalation": before.first("escalation")})
    if due := asked.first("expected_by"):
        moved_to = _parse_due(due)
        item["expected_by"] = _stamp(moved_to)
        if (old := read_moment(before.first("expected_by"))) and moved_to > old:
            item.update({"postponed": str(times_postponed(before) + 1), "escalation": None})
    if state != was:
        item["escalation"] = None
        if state in {"open", "blocked"}:
            item.update(dict.fromkeys(("evidence", "check", "returned_by", "returned_at", "checked_by", "checked_at")))
    if state != "open" and any(item[name] != before.first(name) for name in ("claim", "brief")):
        raise ValueError(f"change what {number} asks for only while its state is open")
    step = asked.first("escalation")
    if step and step != item["escalation"]:
        _escalate(item, before, step, now)
    _worked(item, item["owner"])
    if not before.first("number"):  # An older AMB wrote it, and left out who worked on it.
        _worked(item, author)

    if state != "blocked":
        item["blocked_reason"] = None
    elif not item["blocked_reason"]:
        raise ValueError(f"to block {number}, add a `blocked_reason:` line")
    if state == "returned" and (was != "returned" or item["evidence"] != before.first("evidence")):
        _need_actor(actor, f"to return {number}")
        _need_evidence(item["evidence"], number)
        item.update({"returned_by": actor, "returned_at": _stamp(now), "check": None})
        _worked(item, actor)
    elif state == "done":
        _close(item, before, asked, actor=actor, now=now, number=number)
    if not item["escalation"]:
        item["escalated_at"] = None
    return item


def refuse_principal(
    before: StructuredRecord,
    asked: StructuredRecord,
    *,
    author: str | None,
    principal: str,
    more: Iterable[str] = (),
) -> str | None:
    """Why this principal may not make this revision, or None. Only a gateway knows who really asks.

    Who opened the item may change all of it. Its owner and the alternate owner may do the work and move it.
    Anyone else may only judge returned work. ``more`` names what the caller changes outside these fields.
    """

    number = before.first("number") or "this open item"
    if principal == (before.first("opened_by") or author):
        return None
    works = principal in (before.first("owner"), before.first("alternate_owner"))
    was = state_of(before)
    state = (asked.first("state") or was).lower()
    if not works and not (was == "returned" and state in {"open", "done"}):
        return f"{number} belongs to {before.first('owner')}. Someone else may only close returned work or send it back"
    allowed = {"record_type", "state", "status", "supersedes", *DERIVED, *(_OWNER_MAY_CHANGE if works else ("check",))}
    changed = [
        name for name in asked.fields if name not in allowed and _as_stored(name, asked) != _as_stored(name, before)
    ]
    if changed := [*changed, *more]:
        return f"only who opened {number} may change its {', '.join(changed)}"
    return None


def _as_stored(name: str, record: StructuredRecord) -> object:
    return read_moment(record.first(name)) if name == "expected_by" else record.values(name)


def is_same(known: StructuredRecord, fields: dict[str, str | None]) -> bool:
    """The same work, unless it was finished: then it is new work."""

    return state_of(known) != "done" and all(same_text(known.first(name), fields[name]) for name in ("claim", "brief"))


def summary(item: StructuredRecord) -> str:
    """The state in a few words, for a list of versions."""

    state = state_of(item)
    if state == "returned":
        evidence = re.sub(r"(@sha256:[0-9a-f]{8})[0-9a-f]+", r"\1", item.first("evidence") or "nothing")
        return f"returned by {item.first('returned_by') or 'someone'} with {evidence}"
    if state == "done":
        return f"done, checked by {item.first('checked_by')}: {item.first('check')}"
    if state == "blocked":
        return f"blocked: {item.first('blocked_reason')}"
    due = (item.first("expected_by") or "")[:10]
    escalation = item.first("escalation")
    return f"open, {item.first('owner')} by {due or 'no date'}" + (f", escalated: {escalation}" if escalation else "")


def _close(
    item: dict[str, str | None],
    before: StructuredRecord,
    asked: StructuredRecord,
    *,
    actor: str | None,
    now: datetime,
    number: str,
) -> None:
    _need_actor(actor, f"to close {number}")
    _need_evidence(item["evidence"], number)
    if _same(actor, item["worked_by"]):
        raise ValueError(
            f"{actor} worked on {number} and cannot close it. Another agent or person has to compare the evidence "
            "with the claim"
        )
    if state_of(before) == "returned" and before.first("evidence") not in (None, item["evidence"]):
        raise ValueError(f"the evidence of {number} is not what was returned. Send it back with `state: open`")
    if not asked.first("check"):
        raise ValueError(f"to close {number}, add a `check:` line that says what you compared and found")
    item.update({"checked_by": actor, "checked_at": _stamp(now)})


def _escalate(item: dict[str, str | None], before: StructuredRecord, step: str, now: datetime) -> None:
    last_step = item["escalation"]
    ahead = STEPS[STEPS.index(last_step) + 1 :] if last_step in STEPS else STEPS
    if step not in ahead:
        raise ValueError(f"the next escalation is {ahead[0]}" if ahead else "there is no escalation after person")
    last = read_moment(before.first("escalated_at"))
    if last and now - last < STEP_INTERVAL:
        raise ValueError("an open item moves one escalation step a day")
    item.update({"escalation": step, "escalated_at": _stamp(now)})
    # Someone else has to check returned work, so its owner stays. Late work gets a new owner.
    if step == "alternate" and item["state"] != "returned":
        if not item["alternate_owner"]:
            raise ValueError("there is no alternate owner; the next escalation is person")
        item.update({"owner": item["alternate_owner"], "alternate_owner": None})


def _empty() -> dict[str, str | None]:
    return {"record_type": RECORD_TYPE, **dict.fromkeys(name for name in FIELDS if name != "record_type")}


def _worked(item: dict[str, str | None], name: str | None) -> None:
    if name and not _same(name, item["worked_by"]):
        item["worked_by"] = " | ".join(part for part in (item["worked_by"], name) if part)


def _same(name: str | None, names: str | None) -> bool:
    return (name or "").strip().casefold() in {part.strip().casefold() for part in (names or "").split("|")}


def _need_actor(actor: str | None, purpose: str) -> None:
    if not actor:
        raise ValueError(f"{purpose}, pass `actor`: the record has to say who did it")


def _need_evidence(evidence: str | None, number: str) -> None:
    parts = [part.strip() for part in (evidence or "").split(" | ") if part.strip()]
    if not parts or not all(_EVIDENCE_RE.fullmatch(part) for part in parts):
        raise ValueError(
            f"{number} needs an `evidence:` line that can be checked: `<file>@sha256:<hash>`, a URL, `commit:<hash>` "
            "or `record:<id>`, separated by ` | `"
        )


def times_postponed(item: StructuredRecord) -> int:
    count = item.first("postponed") or ""
    return int(count) if count.isdecimal() else 0


def read_moment(value: str | None) -> datetime | None:
    """A stored time, or None for a record that an older version or a person wrote in another form."""

    try:
        return _parse_due(value) if value else None
    except ValueError:
        return None


def _parse_due(value: str) -> datetime:
    try:
        moment = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValueError(f"expected_by must be a date such as 2027-01-31, not {value!r}") from exc
    if len(value.strip()) == 10:  # A date alone means the end of that day.
        moment = datetime.combine(moment.date(), time(23, 59, 59))
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")
