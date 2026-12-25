"""How far a stored record can be relied on, with the reasons.

The score is computed when it is read and is never stored. It orders reports and picks which
of two copies to keep. It does not change recall ranking and does not retire a record.
Actors and clients are what the caller declared, as everywhere in AMB.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .query import _confirmation_commits, _dependency_states
from .recheck import dependency_recheck_status
from .repository import ARCHIVE_REASON, MemoryRow
from .structured_record import parse_structured_content

BASE_SCORE = 50
TRUSTED_SCORE = 70
USABLE_SCORE = 40

# (points, ceiling for repeats). A judgment, not learned from data. Age alone never lowers the score.
WEIGHTS: dict[str, tuple[int, int]] = {
    "stated by the user or reviewed": (20, 20),
    "gives a reason": (5, 5),
    "has evidence": (5, 5),
    "confirmed against a commit": (10, 10),
    "stored by another session": (5, 15),
    "found helpful": (5, 15),
    "written automatically or tentative": (-15, -15),
    "reported outdated or misleading": (-20, -40),
    "something it depends on changed": (-25, -25),
    "a record it was built from was deleted": (-15, -15),
}

_STATED_CONFIDENCE = {"validated", "human-reviewed", "manual"}
_TENTATIVE_CONFIDENCE = {"candidate", "low", "tentative", "strong-candidate"}
_AUTOMATIC_APP = "agent-memory-bridge"
_REASON_FIELDS = ("reason", "rationale", "why", "cause", "fix")
_SQL_BATCH = 400


@dataclass(frozen=True, slots=True)
class Trust:
    score: int
    reasons: tuple[tuple[str, int], ...] = ()

    @property
    def level(self) -> str:
        if self.score >= TRUSTED_SCORE:
            return "trusted"
        return "usable" if self.score >= USABLE_SCORE else "needs a look"

    def as_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "level": self.level,
            "reasons": [{"reason": reason, "points": points} for reason, points in self.reasons],
        }

    def summary(self) -> str:
        reasons = ", ".join(f"{reason} {points:+d}" for reason, points in self.reasons)
        return f"{self.score} ({self.level})" + (f": {reasons}" if reasons else "")


@dataclass(slots=True)
class TrustEvidence:
    """What the rest of the store says about a set of records."""

    supporters: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    copies: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    helpful: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    harmful: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    dependencies: dict[str, dict[str, Any]] = field(default_factory=dict)


def origin(row: Any) -> str:
    """Name where a record came from: its client and session, or the actor when no session was given."""

    return "|".join(
        str(part or "")
        for part in (row["source_client"], row["session_id"] or row["client_session_id"] or row["actor"])
    )


def load_trust_evidence(conn: sqlite3.Connection, memories: Iterable[MemoryRow]) -> TrustEvidence:
    evidence = TrustEvidence()
    rows = list(memories)
    ids = [memory.id for memory in rows]
    for start in range(0, len(ids), _SQL_BATCH):
        batch = ids[start : start + _SQL_BATCH]
        marks = ", ".join("?" for _ in batch)
        for row in conn.execute(
            f"""
            SELECT e.target_id, e.source_id
            FROM memory_edges e
            JOIN memories source ON source.id = e.source_id
            WHERE e.target_id IN ({marks}) AND e.relation = 'supports' AND e.source_id != e.target_id
              AND source.kind = 'memory' AND COALESCE(source.is_learning_candidate, 0) = 0
              AND NOT EXISTS (SELECT 1 FROM memory_revisions r WHERE r.predecessor_id = e.source_id)
            """,
            batch,
        ):
            evidence.supporters[str(row["target_id"])].add(str(row["source_id"]))
        for row in conn.execute(
            f"""
            SELECT r.successor_id, m.source_client, m.session_id, m.client_session_id, m.actor
            FROM memory_revisions r
            JOIN memories m ON m.id = r.predecessor_id
            WHERE r.successor_id IN ({marks}) AND r.reason LIKE '{ARCHIVE_REASON}%'
            """,
            batch,
        ):
            evidence.copies[str(row["successor_id"])].add(origin(row))
        # The current head of each feedback chain: corrections and retractions replace the vote before them.
        for row in conn.execute(
            f"""
            SELECT head.memory_id, head.outcome, COUNT(DISTINCT head.feedback_identity_digest) AS votes
            FROM retrieval_feedback head
            WHERE head.memory_id IN ({marks}) AND head.feedback_type != 'retraction'
              AND NOT EXISTS (
                  SELECT 1 FROM retrieval_feedback child WHERE child.supersedes_feedback_id = head.feedback_id
              )
            GROUP BY head.memory_id, head.outcome
            """,
            batch,
        ):
            if row["outcome"] == "helpful":
                evidence.helpful[str(row["memory_id"])] += int(row["votes"])
            elif row["outcome"] in ("outdated", "misleading"):
                evidence.harmful[str(row["memory_id"])] += int(row["votes"])
    targets = {
        str(edge["target_id"])
        for memory in rows
        for edge in memory.metadata_edges
        if edge.get("relation") == "depends_on" and edge.get("target_id")
    }
    evidence.dependencies = _dependency_states(conn, sorted(targets))
    return evidence


def score_memory(memory: MemoryRow, evidence: TrustEvidence, *, repository_root: Path | None = None) -> Trust:
    record = parse_structured_content(memory.content)
    label = memory.confidence_label or ""
    source = (record.first("source") or "").casefold()
    counts: dict[str, int] = {
        "stated by the user or reviewed": int(source.startswith("user") or label in _STATED_CONFIDENCE),
        "gives a reason": int(any(record.first(name) for name in _REASON_FIELDS)),
        "has evidence": int(bool(record.values("evidence_refs") or evidence.supporters.get(memory.id))),
        "confirmed against a commit": int(bool(_confirmation_commits(memory))),
        "stored by another session": len(evidence.copies.get(memory.id, set()) - {origin(asdict(memory))}),
        "found helpful": evidence.helpful.get(memory.id, 0),
        "written automatically or tentative": int(
            (memory.source_app or "").startswith(_AUTOMATIC_APP) or label in _TENTATIVE_CONFIDENCE
        ),
        "reported outdated or misleading": evidence.harmful.get(memory.id, 0),
        "something it depends on changed": int(_needs_recheck(memory, evidence, repository_root)),
        "a record it was built from was deleted": int(
            any(issue.get("type") == "missing_dependency" for issue in memory.lineage_issues)
        ),
    }
    reasons: list[tuple[str, int]] = []
    for reason, count in counts.items():
        points, ceiling = WEIGHTS[reason]
        total = max(points * count, ceiling) if points < 0 else min(points * count, ceiling)
        if total:
            reasons.append((reason, total))
    return Trust(max(0, min(100, BASE_SCORE + sum(points for _, points in reasons))), tuple(reasons))


def _needs_recheck(memory: MemoryRow, evidence: TrustEvidence, repository_root: Path | None) -> bool:
    status = dependency_recheck_status(
        memory.content,
        records_by_id=evidence.dependencies,
        repository_root=repository_root,
        confirmation_commits=_confirmation_commits(memory),
    )
    return status["recheck_status"] == "needs_recheck"
