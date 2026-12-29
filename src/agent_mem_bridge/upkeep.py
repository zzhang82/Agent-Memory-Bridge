"""Read a store and say what upkeep it needs: the funnel, copies, disagreements and trust.

Nothing here writes. ``consolidate.py`` applies and undoes what this module finds.
See docs/adr/0003-memory-upkeep.md for why similar text is only ever a candidate.
"""

from __future__ import annotations

import math
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from .embedding_index import (
    active_embedding_config,
    embedding_config_is_true_semantic,
    embedding_tokens,
    load_vector,
)
from .managed_records import NOT_KNOWLEDGE
from .memory_cli import _SUPERSEDED_SQL, display_memory_label
from .postmortem_rules import RECORD_TYPE as POSTMORTEM
from .query import LEXICAL_STOPWORDS, recall_candidates
from .recall_eligibility import filter_default_recall_candidates
from .relation_metadata import resolve_validity_status
from .repository import MEMORY_ROW_SELECT, MemoryRow, memory_row_select
from .structured_record import normalize_field_name, parse_structured_content
from .trust import Trust, TrustEvidence, load_trust_evidence, origin, score_memory

# Cosine over the words of two claims. On benchmark/decision-recall-cases.json, 0.5 finds 19 of the 24
# rewritten decisions and pairs no unrelated decisions.
WORD_SIMILARITY = 0.5
# Embedding models put unrelated short texts much closer together than word counts do.
SEMANTIC_SIMILARITY = 0.85

SAME_TEXT = "same text as another record"
SAME_WORDS = "same words in the same order as another record"
ALMOST_SAME = "almost the same text as another record"
DISAGREES = "may disagree with another record"
NEEDS_LOOK = "trust is low"

# Tag that records "these two are both right", so the pair is not reported again.
DISTINCT_TAG = "distinct_from:"

RECALL_CHECK_LIMIT = 5
_RECALL_CHECK_SAMPLES = 10
_CLAIM_WORDS = 12
_CHARS_PER_TOKEN = 4

# Fields that say where a record came from, not what it says.
_BOOKKEEPING_FIELDS = frozenset(
    {
        "supersedes",
        "supersedes_record_ids_json",
        "evidence_refs",
        "evidence_refs_json",
        "source",
        "confidence",
    }
)
_OPENING = "'\"([{“‘「『"
_CLOSING = ".,;:!?'\")]}”’」』。，；：！？、"
# Without "was", because "the owner was Ann" and "the owner is Ann" say different things.
_FILLER_WORDS = frozenset("a an the that is are be of please".split())
_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.DOTALL)
_BULLET_RE = re.compile(r"^[-*•][ \t]+(?=[^\s\d])")
# Bold around words, not the ``**`` of a glob or of code.
_BOLD_RE = re.compile(r"(?<!\S)\*\*(?=[^\s*/.])([^*]*[^\s*/])\*\*(?=[\s.,:;!?。，：；！？]|$)")
# In ``src/a.py.``, ``..`` and a lone ``.`` the last one can be part of a path.
_FULL_STOP_RE = re.compile(r"[^/\\._:~$@=]+[.。]")


def meaningful_text(content: str) -> str:
    """The record without the lines that only say where it came from."""

    return "\n".join(
        line
        for line in content.splitlines()
        if normalize_field_name(line.partition(":")[0]) not in _BOOKKEEPING_FIELDS or ":" not in line
    )


def _words(content: str) -> tuple[list[str], list[str]]:
    """The words of a record in order, and the code in it. A word has ``\\0<number>\\0`` where the code was."""

    if "\0" in content:
        return [content], []
    code: list[str] = []

    def put_aside(match: re.Match[str]) -> str:
        code.append(match[2])
        return f"\0{len(code) - 1}\0"

    words: list[str] = []
    for line in _CODE_RE.sub(put_aside, content).split("\n"):
        text = line.strip(" \t\r")
        indent = line[: line.index(text)]
        # An indented ``source:`` is not a field of the record.
        if not text or (not indent and not meaningful_text(text)):
            continue
        text = _BOLD_RE.sub(r"\1", _BULLET_RE.sub("", text))
        # Not str.split: a no-break or ideographic space can be part of a file name.
        found = [word for word in re.split(r"[ \t]+", text) if word]
        if _FULL_STOP_RE.fullmatch(found[-1]):
            found[-1] = found[-1][:-1]
        words.extend([*(["\n"] if words else []), *([indent] if indent else []), *found])
    return words, code


def _with_code(words: list[str], code: list[str]) -> tuple[str, ...]:
    return tuple(re.sub(r"\0(\d+)\0", lambda match: code[int(match[1])], word) if code else word for word in words)


def text_key(content: str) -> tuple[str, ...]:
    """The words of a record in order. Only records with equal words may be archived without a person or a model.

    What does not count: blank lines, repeated spaces in a line, bullets, bold, the marks around code, and the full
    stop after the last word of a line. Every other character counts, because it can name something else:
    ``Src/a.py`` and ``src/a.py``, ``A.py`` with a full-width A, ``save`` and ``save!``, ``docs/`` and ``docs/**``.
    Code counts exactly as it is written, and a full stop after a path stays.
    """

    return _with_code(*_words(content))


def word_key(content: str) -> tuple[str, ...]:
    """``text_key`` without filler words. A capital ``A`` stays, because it can be a name, and so does code."""

    words, code = _words(content)
    return _with_code([word for word in words if word not in _FILLER_WORDS], code)


def loose_text_key(content: str) -> tuple[str, ...]:
    """The words without case, layout, quotes, brackets, punctuation at the ends, and forms such as full width.

    Records that are equal here are worth a look by a person. They are never archived for it.
    """

    text = unicodedata.normalize("NFKC", meaningful_text(content)).replace("**", "").replace("`", "").casefold()
    words = (word.lstrip(_OPENING).rstrip(_CLOSING) for word in text.split())
    return tuple(word for word in words if word and word not in {"-", "*", "•"})


def loose_word_key(content: str) -> tuple[str, ...]:
    return tuple(word for word in loose_text_key(content) if word not in _FILLER_WORDS)


def claim_text(memory: MemoryRow) -> str:
    record = parse_structured_content(memory.content)
    return record.first("claim") or f"{memory.title or ''}\n{meaningful_text(memory.content)}"


@dataclass(frozen=True, slots=True)
class Fold:
    """A copy, and the record that says the same thing and is kept."""

    copy: MemoryRow
    keeper: MemoryRow
    layer: int
    # Set when another record points at the copy by id, so it stays where it is.
    held_by: str | None = None
    # Set when only the loose key is equal. A person has to say whether the difference matters, so it stays as well.
    almost: bool = False


@dataclass(slots=True)
class Survey:
    stored: int = 0
    replaced: int = 0
    replaced_ids: list[str] = field(default_factory=list)
    expired: list[MemoryRow] = field(default_factory=list)
    current: dict[str, MemoryRow] = field(default_factory=dict)
    trust: dict[str, Trust] = field(default_factory=dict)
    folds: list[Fold] = field(default_factory=list)
    disagreements: list[list[MemoryRow]] = field(default_factory=list)
    # The same text in more than one namespace. Reported only.
    shared: list[list[MemoryRow]] = field(default_factory=list)
    finished_signals: int = 0
    similarity: dict[str, Any] = field(default_factory=dict)

    def archivable(self, layer: int) -> list[Fold]:
        return [fold for fold in self.folds if fold.held_by is None and not fold.almost and fold.layer <= layer]


def survey_store(
    conn: sqlite3.Connection,
    *,
    namespace: str | None,
    threshold: float | None = None,
    repository_root: Path | None = None,
) -> Survey:
    """Read every durable record in ``namespace`` (all namespaces when None)."""

    survey = Survey()
    where = (
        "kind = 'memory' AND COALESCE(is_learning_candidate, 0) = 0"
        f" AND id NOT IN (SELECT memory_id FROM memory_metadata WHERE record_type IN {NOT_KNOWLEDGE})"
    )
    params: tuple[str, ...] = ()
    if namespace is not None:
        where += " AND namespace = ?"
        params = (namespace,)
    replaced = conn.execute(f"SELECT id FROM memories WHERE {where} AND {_SUPERSEDED_SQL} ORDER BY id", params)
    survey.replaced_ids = [str(row["id"]) for row in replaced]
    survey.replaced = len(survey.replaced_ids)
    live: list[MemoryRow] = []
    for row in conn.execute(
        f"SELECT {MEMORY_ROW_SELECT} FROM memories WHERE {where} AND NOT {_SUPERSEDED_SQL} ORDER BY created_at, id",
        params,
    ):
        memory = MemoryRow.from_sqlite(row)
        status = resolve_validity_status(valid_from=memory.valid_from, valid_until=memory.valid_until)
        (survey.expired if status == "expired" else live).append(memory)
    survey.stored = survey.replaced + len(survey.expired) + len(live)
    survey.current = {memory.id: memory for memory in live}
    survey.finished_signals = _finished_signals(conn, namespace)

    evidence = load_trust_evidence(conn, live)
    # A postmortem has a number that other text refers to, so two alike postmortems both stay.
    foldable = [memory for memory in live if memory.record_type != POSTMORTEM]
    groups = _groups((memory.namespace, text_key(memory.content) or memory.id) for memory in foldable)
    same_text = [[foldable[index] for index in indexes] for indexes in groups if len(indexes) > 1]
    for group in same_text:
        origins = {origin(asdict(memory)) for memory in group}
        for memory in group:
            evidence.copies[memory.id] |= origins
    survey.trust = {memory.id: score_memory(memory, evidence, repository_root=repository_root) for memory in live}
    referenced = _referenced_ids(conn, survey.current)

    folded: set[str] = set()

    def fold(members: list[MemoryRow], layer: int, *, almost: bool = False) -> MemoryRow:
        keeper, *copies = sorted(members, key=lambda memory: _keep_order(memory, survey.trust, referenced))
        for copy in copies:
            if almost and known_apart(keeper, copy):
                continue
            survey.folds.append(Fold(copy, keeper, layer, referenced.get(copy.id), almost))
            folded.add(copy.id)
        return keeper

    def fold_by(
        members: list[MemoryRow],
        layer: int,
        key: Callable[[str], tuple[str, ...]],
        loose: Callable[[str], tuple[str, ...]],
    ) -> list[MemoryRow]:
        """Fold what is equal, then report what is almost equal. Returns the records that are kept."""

        kept = [fold([members[index] for index in same], layer) for same in _groups(key(m.content) for m in members)]
        variants = [[kept[index] for index in same] for same in _groups(loose(m.content) or m.id for m in kept)]
        return [fold(group, layer, almost=True) for group in variants]

    for indexes in _groups((memory.namespace, loose_text_key(memory.content) or memory.id) for memory in foldable):
        fold_by([foldable[index] for index in indexes], 1, text_key, loose_text_key)
    survey.shared = [
        [foldable[index] for index in indexes]
        for indexes in _groups(text_key(memory.content) or memory.id for memory in foldable)
        if len({foldable[index].namespace for index in indexes}) > 1
    ]

    unique = [memory for memory in foldable if memory.id not in folded]
    clusters = _similar_clusters(conn, unique, survey, evidence, threshold)
    for cluster in clusters:
        kept = fold_by(cluster, 2, word_key, loose_word_key)
        if len(kept) > 1:
            survey.disagreements.append(sorted(kept, key=lambda memory: (memory.created_at, memory.id)))
    return survey


def _keep_order(memory: MemoryRow, trust: dict[str, Trust], referenced: dict[str, str]) -> tuple[Any, ...]:
    """Sort the record to keep first: one that others point at, then the most trusted, then the oldest."""

    return (memory.id not in referenced, -trust[memory.id].score, memory.created_at, memory.id)


def _groups(keys: Iterable[Any]) -> list[list[int]]:
    found: dict[Any, list[int]] = defaultdict(list)
    for index, key in enumerate(keys):
        found[key].append(index)
    return list(found.values())


def _referenced_ids(conn: sqlite3.Connection, current: dict[str, MemoryRow]) -> dict[str, str]:
    """Map each record that a current record points at to one record that points at it.

    A contradiction from another namespace has no effect, so it does not decide which copy is kept.
    """

    referenced: dict[str, str] = {}
    for row in conn.execute(
        "SELECT e.target_id, e.source_id, e.relation, s.namespace"
        " FROM memory_edges e CROSS JOIN memories s ON s.id = e.source_id"
        " WHERE e.relation != 'supersedes' ORDER BY e.source_id"
    ):
        target, source = str(row["target_id"]), str(row["source_id"])
        if target in current and target != source:
            if row["relation"] == "contradicts" and row["namespace"] != current[target].namespace:
                continue
            referenced.setdefault(target, source)
    return referenced


def _finished_signals(conn: sqlite3.Connection, namespace: str | None) -> int:
    """Signals past their expiry. ``signal-cleanup`` already deletes these, so they are only counted."""

    sql = "SELECT COUNT(*) FROM memories WHERE kind = 'signal' AND expires_at IS NOT NULL AND julianday(expires_at) < julianday('now')"
    if namespace is None:
        return int(conn.execute(sql).fetchone()[0])
    return int(conn.execute(f"{sql} AND namespace = ?", (namespace,)).fetchone()[0])


def _similar_clusters(
    conn: sqlite3.Connection,
    memories: list[MemoryRow],
    survey: Survey,
    evidence: TrustEvidence,
    threshold: float | None,
) -> list[list[MemoryRow]]:
    """Group records of one namespace and type around the most trusted one they resemble."""

    vectors, provider, default = _vectors(conn, memories)
    limit = default if threshold is None else threshold
    survey.similarity = {
        "provider": provider,
        "threshold": limit,
        "compared": len(vectors),
        "without_vector": len(memories) - len(vectors),
    }
    clusters: list[list[MemoryRow]] = []
    lanes: dict[tuple[str, str], list[MemoryRow]] = defaultdict(list)
    for memory in memories:
        if memory.id in vectors:
            lanes[(memory.namespace, memory.record_type or "")].append(memory)
    for lane in lanes.values():
        lane.sort(key=lambda memory: (-survey.trust[memory.id].score, memory.created_at, memory.id))
        postings: dict[Any, list[tuple[str, float]]] = defaultdict(list)
        by_id = {memory.id: memory for memory in lane}
        for memory in lane:
            for axis, value in vectors[memory.id].items():
                postings[axis].append((memory.id, value))
        taken: set[str] = set()
        for seed in lane:
            if seed.id in taken:
                continue
            scores: dict[str, float] = defaultdict(float)
            for axis, value in vectors[seed.id].items():
                for other_id, other in postings[axis]:
                    scores[other_id] += value * other
            members = [
                by_id[other_id]
                for other_id, score in scores.items()
                if other_id != seed.id
                and other_id not in taken
                and score >= limit
                and not known_apart(seed, by_id[other_id])
            ]
            if members:
                taken.update((seed.id, *(memory.id for memory in members)))
                clusters.append([seed, *members])
    return clusters


def known_apart(left: MemoryRow, right: MemoryRow) -> bool:
    """True when the store already says how two records relate, or that both are right."""

    for one, other in ((left, right), (right, left)):
        if f"{DISTINCT_TAG}{other.id}" in one.tags:
            return True
        if any(edge.get("target_id") == other.id for edge in one.metadata_edges):
            return True
    return False


def _vectors(conn: sqlite3.Connection, memories: list[MemoryRow]) -> tuple[dict[str, dict[Any, float]], str, float]:
    """Unit vectors: the stored embeddings of a semantic model when there is one, else word counts.

    Reading never calls the embedding command. A record without a stored vector is left out and counted.
    """

    config = active_embedding_config()
    if embedding_config_is_true_semantic(config):
        stored: dict[str, dict[Any, float]] = {}
        hashes = {memory.id: memory.content_hash for memory in memories}
        for row in conn.execute(
            "SELECT memory_id, content_hash, vector_json FROM memory_embeddings"
            " WHERE embedding_model = ? AND embedding_dim = ?",
            (config.model, config.dim),
        ):
            if hashes.get(str(row["memory_id"])) == row["content_hash"]:
                vector = load_vector(str(row["vector_json"]))
                if vector:
                    stored[str(row["memory_id"])] = _unit(dict(enumerate(vector)))
        return stored, f"embeddings ({config.model})", SEMANTIC_SIMILARITY
    words = {
        memory.id: _unit(
            Counter(word for word in embedding_tokens(claim_text(memory)) if word not in LEXICAL_STOPWORDS)
        )
        for memory in memories
    }
    return {memory_id: vector for memory_id, vector in words.items() if vector}, "words", WORD_SIMILARITY


def _unit(vector: dict[Any, float] | Counter[Any]) -> dict[Any, float]:
    norm = math.sqrt(sum(value * value for value in vector.values()))
    return {axis: value / norm for axis, value in vector.items()} if norm else {}


def funnel(survey: Survey) -> list[dict[str, Any]]:
    """Each step, how many records reach it, and why the others fell out."""

    copies = {fold.copy.id for fold in survey.folds}
    same = [fold for fold in survey.folds if not fold.almost]
    disputed = {memory.id for cluster in survey.disagreements for memory in cluster}
    unique = [memory for memory_id, memory in survey.current.items() if memory_id not in copies]
    low = [memory for memory in unique if survey.trust[memory.id].level == "needs a look"]
    checked = [
        memory for memory in unique if memory.id not in disputed and survey.trust[memory.id].level != "needs a look"
    ]
    trusted = [memory for memory in checked if survey.trust[memory.id].level == "trusted"]
    usable = [memory.id for memory in checked if survey.trust[memory.id].level == "usable"]
    return [
        {"step": "stored", "count": survey.stored, "dropped": []},
        {
            "step": "current",
            "count": len(survey.current),
            "dropped": _dropped(
                ("replaced by a newer record", survey.replaced_ids),
                ("expired", [memory.id for memory in survey.expired]),
            ),
        },
        {
            "step": "unique",
            "count": len(unique),
            "dropped": _dropped(
                (SAME_TEXT, [fold.copy.id for fold in same if fold.layer == 1]),
                (SAME_WORDS, [fold.copy.id for fold in same if fold.layer == 2]),
                (ALMOST_SAME, [fold.copy.id for fold in survey.folds if fold.almost]),
            ),
        },
        {
            "step": "checked",
            "count": len(checked),
            "dropped": _dropped(
                (DISAGREES, sorted(disputed)),
                (NEEDS_LOOK, [memory.id for memory in low if memory.id not in disputed]),
            ),
        },
        {
            "step": "trusted",
            "count": len(trusted),
            "dropped": _dropped(("usable, with little to back it", usable)),
        },
    ]


def _dropped(*reasons: tuple[str, list[str]]) -> list[dict[str, Any]]:
    return [{"reason": reason, "count": len(ids), "ids": ids} for reason, ids in reasons if ids]


def label(memory: MemoryRow) -> str:
    return display_memory_label(memory.title, memory.content)


def tokens(content: str) -> int:
    """A rough size, at four characters a token."""

    return max(1, len(content) // _CHARS_PER_TOKEN)


def check_recall(
    conn: sqlite3.Connection,
    db_path: Path,
    survey: Survey,
    folds: list[Fold],
) -> dict[str, Any]:
    """Ask for each kept record, and a few untouched ones, with and without the copies.

    ``after`` leaves the copies out of the same query, which is what archiving them does.
    """

    top = _recall_reader(conn, db_path)
    copies = {fold.copy.id for fold in folds}
    keepers = list({fold.keeper.id: fold.keeper for fold in folds}.values())[:_RECALL_CHECK_SAMPLES]
    related = copies | {memory.id for memory in keepers}
    untouched = [memory for memory_id, memory in survey.current.items() if memory_id not in related]
    step = max(1, len(untouched) // _RECALL_CHECK_SAMPLES)
    samples = untouched[::step][:_RECALL_CHECK_SAMPLES]

    def measure(excluded: set[str]) -> dict[str, int]:
        kept = [(memory.id, top(memory, excluded)) for memory in keepers]
        other = [(memory.id, top(memory, excluded)) for memory in samples]
        return {
            "kept_found": sum(memory_id in found for memory_id, found in kept),
            "copies_shown": sum(len(copies & set(found)) for _, found in kept),
            "untouched_found": sum(memory_id in found for memory_id, found in other),
        }

    return {
        "limit": RECALL_CHECK_LIMIT,
        "kept_asked": len(keepers),
        "untouched_asked": len(samples),
        "before": measure(set()),
        "after": measure(copies),
    }


def _recall_reader(conn: sqlite3.Connection, db_path: Path) -> Callable[[MemoryRow, set[str]], list[str]]:
    view = SimpleNamespace(db_path=db_path)

    def top(memory: MemoryRow, excluded: set[str]) -> list[str]:
        items = recall_candidates(
            view,
            namespace=memory.namespace,
            query=" ".join(claim_text(memory).split()[:_CLAIM_WORDS]),
            limit=RECALL_CHECK_LIMIT * 5,
            kind="memory",
            signal_status=None,
            tags_any=None,
            session_id=None,
            actor=None,
            correlation_id=None,
            since=None,
            retrieval_mode="lexical",
            connection=conn,
            exclude_ids=excluded,
        )
        eligible, _ = filter_default_recall_candidates(view, items, connection=conn, suppress_relation_targets=True)
        return [str(item["id"]) for item in eligible[:RECALL_CHECK_LIMIT]]

    return top


def read_current(conn: sqlite3.Connection, memory_id: str) -> MemoryRow | None:
    """One record, only if nothing has replaced it."""

    row = conn.execute(
        f"SELECT {memory_row_select()} FROM memories WHERE id = ? AND kind = 'memory' AND NOT {_SUPERSEDED_SQL}",
        (memory_id,),
    ).fetchone()
    return MemoryRow.from_sqlite(row) if row is not None else None
