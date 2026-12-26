"""``agent-memory-bridge postmortem``: numbered failures that come back before the same files change."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import re
import sqlite3
import sys
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .decision_check import path_matches
from .managed_records import find_number
from .memory_cli import resolve_default_namespace, truncate_on_word
from .paths import resolve_bridge_db_path
from .postmortem_rules import CAN_BE_EMPTY, CARRIED, RECORD_TYPE, STATES
from .project_resolution import main_checkout
from .repository_snapshot_store import _git, repository_identity
from .state_io import open_database_read_only
from .storage import MemoryStore
from .structured_record import build_structured_content, parse_structured_content, split_header

TAG = f"kind:{RECORD_TYPE}"
SEARCH_LIMIT = 10
SHOWN_BEFORE_EDIT = 2
# Next to the files: the version of each postmortem that its file last had the text of.
SYNCED = ".amb-postmortems.json"
SYNCED_SCHEMA = "amb.postmortem_folder.v1"
# What ``read_markdown`` finds in a text.
_FROM_TEXT = ("claim", "date", "state", *CAN_BE_EMPTY)
_MAX_FIELD_CHARS = 500
_COLUMNS = "id, title, content, actor, source_client, created_at"

# How folders of Markdown postmortems usually name things.
_SECTIONS = {
    "cause": re.compile(r"root cause|^causes?\b|^why (it|this) happened", re.IGNORECASE),
    "prevention": re.compile(r"prevention|preventive|action items?|how we prevent", re.IGNORECASE),
    "bad": re.compile(r"^bad\b", re.IGNORECASE),
    "good": re.compile(r"^good\b", re.IGNORECASE),
}
_LABEL_RE = re.compile(r"^[\s>*+-]*\**(date|status|state|number|id|applies[ _]to)\**\s*:\**\s*(.+?)\s*$", re.IGNORECASE)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_NUMBER_RE = re.compile(r"\bPM[-_ ]?(\d+)\b[\s:.–—-]*", re.IGNORECASE)
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_STATES = {"mitigated": "mitigated", "closed": "closed", "resolved": "closed", "done": "closed", "fixed": "closed"}

_IMPORT_NOTES = {
    "older": "AMB has a newer text of these, so they were left alone. Export the folder to update them",
    "renumbered": "The number was taken, so these got a new one",
    "went_back": "These went back to an earlier text. AMB keeps the one in between as an older version",
    "unsaved": "The next import cannot tell an edit from an old copy, because this could not be written",
}


def list_postmortems(conn: sqlite3.Connection, namespace: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        f"""
        SELECT {_COLUMNS} FROM memories
        WHERE id IN (SELECT memory_id FROM memory_metadata WHERE record_type = ?) AND namespace = ?
          AND NOT EXISTS (SELECT 1 FROM memory_revisions r WHERE r.predecessor_id = memories.id)
        """,
        (RECORD_TYPE, namespace),
    )
    found = [_postmortem(row) for row in rows]
    return sorted(found, key=lambda item: (len(item["number"]), item["number"]))


def _postmortem(row: sqlite3.Row) -> dict[str, Any]:
    header, body = split_header(str(row["content"]))
    record = parse_structured_content("\n".join(header))
    return {
        "id": row["id"],
        "number": record.first("number") or row["id"],
        "state": record.first("state") or "open",
        **{name: " | ".join(record.values(name)) or None for name in CARRIED},
        "claim": record.first("claim") or row["title"] or "",
        "actor": row["actor"],
        "source_client": row["source_client"],
        "created_at": row["created_at"],
        "body": body.removeprefix("\n"),
    }


def matching(items: list[dict[str, Any]], path: str) -> list[dict[str, Any]]:
    """Postmortems whose ``applies_to`` names the path. Nothing is guessed from the text."""

    return [
        item
        for item in items
        if any(path_matches(glob, path) for glob in (item["applies_to"] or "").split("|") if glob.strip())
    ]


def before_edit(db_path: Path, namespace: str, paths: list[str], already_shown: list[str]) -> str | None:
    """What an agent should know before it changes these files. Each postmortem is shown once a session."""

    if not paths or not db_path.is_file():
        return None
    conn = open_database_read_only(db_path)
    try:
        items = list_postmortems(conn, namespace)
    finally:
        conn.close()
    found = {item["number"]: item for path in paths for item in matching(items, path)}
    fresh = [item for number, item in found.items() if number not in already_shown]
    if not fresh:
        return None
    shown = fresh[:SHOWN_BEFORE_EDIT]
    already_shown.extend(item["number"] for item in shown)
    lines = [f"[amb-postmortem] This file failed before. Check your change against it (`recall` on `{namespace}`):"]
    for item in shown:
        parts = [f"{item['number']} {truncate_on_word(item['claim'], 120)}"]
        parts.extend(
            f"{name.capitalize()}: {truncate_on_word(item[name], 160)}"
            for name in ("cause", "prevention")
            if item[name]
        )
        lines.append("- " + ". ".join(part.rstrip(".") for part in parts) + ".")
    if len(fresh) > len(shown):
        lines.append(f"- and {len(fresh) - len(shown)} more: `agent-memory-bridge postmortem list --path {paths[0]}`")
    return "\n".join(lines)


def read_markdown(text: str, name: str) -> dict[str, str]:
    """The fields of a Markdown postmortem. What it does not say stays empty."""

    fields = {"source_file": name}
    title = ""
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    in_code = False
    for line in text.splitlines():
        in_code ^= line.lstrip().startswith("```")
        heading = None if in_code else _HEADING_RE.match(line)
        if heading:
            title = title or (heading[2] if len(heading[1]) == 1 else "")
            field = next((field for field, wanted in _SECTIONS.items() if wanted.search(heading[2])), None)
            current = sections.setdefault(field, []) if field and len(heading[1]) > 1 else None
            continue
        if current is not None:
            current.append(line)
        elif not in_code and (label := _LABEL_RE.match(line)):
            key = label[1].lower().replace(" ", "_")
            fields.setdefault({"status": "state", "id": "number"}.get(key, key), label[2])
    if "applies_to" in fields:
        fields["applies_to"] = re.sub(r"\s*,\s*", " | ", fields["applies_to"].replace("`", ""))
    title = title or Path(name).stem.replace("-", " ").replace("_", " ")
    number = _NUMBER_RE.search(fields.pop("number", "")) or _NUMBER_RE.match(title) or _NUMBER_RE.match(Path(name).stem)
    if number:
        fields["number"] = f"PM-{int(number[1]):03d}"
    fields["claim"] = _NUMBER_RE.sub("", title, count=1).strip() if _NUMBER_RE.match(title) else title
    for field, lines in sections.items():
        if words := _first_paragraph(lines):
            fields[field] = truncate_on_word(words, _MAX_FIELD_CHARS)
    written = _DATE_RE.search(fields.pop("date", "")) or _DATE_RE.search(name)
    if written:
        fields["date"] = written[0]
    said = re.findall(r"[a-z]+", fields.pop("state", "").lower())
    fields["state"] = _STATES.get(said[0], "open") if said else "open"
    return fields


def _state(fields: Mapping[str, str | None]) -> str | None:
    """The state that these fields can have: nothing is closed without a cause and a prevention."""

    closable = fields.get("cause") and fields.get("prevention")
    return "mitigated" if fields["state"] == "closed" and not closable else fields["state"]


def _first_paragraph(lines: list[str]) -> str:
    text = "\n".join(lines).strip()
    paragraph = re.split(r"\n\s*\n", text)[0] if text else ""
    return " ".join(re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line).strip() for line in paragraph.splitlines())


def source_of(folder: Path) -> dict[str, str]:
    """Where a file came from: the folder, and what tells its repository from another with the same folder.

    ``source_folder`` is the path in the repository, or the folder name outside one. ``source_repository`` has what
    is known of ``origin`` (the remote), ``root`` (the first commit) and ``place`` (a hash of where it is).
    """

    folder = folder.resolve()
    root = next((one for one in (folder, *folder.parents) if (one / ".git").exists()), None)
    if root is None:
        return {"source_folder": folder.name, "source_repository": f"place={_short_hash(folder)}"}
    known = {"origin": repository_identity(root)["remote_origin"]}
    if known["origin"].startswith("file/"):
        known["origin"] = ""  # A clone of a folder. The first commit says of which repository.
    if _git(root, "rev-parse", "--is-shallow-repository") == "false":
        known["root"] = (_git(root, "rev-list", "--max-parents=0", "HEAD") or "").split("\n")[-1][:12]
    known["place"] = _short_hash(main_checkout(root) or root)
    return {
        "source_folder": folder.relative_to(root).as_posix(),
        "source_repository": " ".join(f"{name}={value.replace(' ', '%20')}" for name, value in known.items() if value),
    }


def _short_hash(folder: Path) -> str:
    return hashlib.sha256(folder.as_posix().encode()).hexdigest()[:12]


def _known_by(source: dict[str, Any]) -> dict[str, str]:
    return dict(part.split("=", 1) for part in (source["source_repository"] or "").split() if "=" in part)


def same_source(one: dict[str, Any], other: dict[str, Any]) -> bool:
    """The best thing that both sides know decides: the remote, else the first commit, else the place."""

    if one["source_folder"] != other["source_folder"]:
        return False
    left, right = _known_by(one), _known_by(other)
    name = next((name for name in ("origin", "root", "place") if name in left and name in right), None)
    return name is not None and left[name].casefold() == right[name].casefold()


def _versions(conn: sqlite3.Connection, memory_id: str) -> dict[str, dict[str, Any] | None]:
    """A postmortem and what it was before, oldest first. A version that was forgotten has only its id left."""

    rows = conn.execute(
        f"""
        WITH RECURSIVE version(version_id) AS (
            SELECT ? UNION
            SELECT r.predecessor_id FROM memory_revisions r JOIN version ON r.successor_id = version_id
        )
        SELECT version_id, {_COLUMNS} FROM version LEFT JOIN memories ON id = version_id ORDER BY created_at, memories.rowid
        """,
        (memory_id,),
    )
    return {row["version_id"]: _postmortem(row) if row["id"] else None for row in rows}


@dataclass(frozen=True, slots=True)
class _Known:
    """A file, the postmortem it is, and the version it last had the text of. ``None``: AMB does not know."""

    item: dict[str, Any]
    versions: list[dict[str, Any]]
    base: dict[str, Any] | None


class _Synced:
    """``.amb-postmortems.json``: per file, a version id for each store and namespace that uses the folder."""

    def __init__(self, conn: sqlite3.Connection, folder: Path, namespace: str) -> None:
        self.path = folder / SYNCED
        self.ids = self._read()
        self.files: dict[str, _Known] = {}
        items = list_postmortems(conn, namespace)
        versions = {item["id"]: _versions(conn, item["id"]) for item in items}
        now = {version_id: item for item in items for version_id in versions[item["id"]]}
        self._ours = set(now)
        named = set()
        for name, ids in self.ids.items():
            for version_id in ids:
                if version_id in now and now[version_id]["id"] not in named:
                    item = now[version_id]
                    self.files[name] = self._known(item, versions[item["id"]], version_id)
                    named.add(item["id"])
        here = source_of(folder)
        for item in items:
            if item["id"] not in named and item["source_file"] not in self.files and same_source(item, here):
                self.files[item["source_file"]] = self._known(item, versions[item["id"]], None)

    def _known(self, item: dict[str, Any], versions: dict[str, Any], base: str | None) -> _Known:
        there = [version for version in versions.values() if version]
        # With one text there is only one that the file can come from.
        only = item if len(there) == len(versions) and len({_text(one) for one in there}) == 1 else None
        return _Known(item, there, (versions[base] if base else None) or only)

    def _read(self) -> dict[str, list[str]]:
        if not self.path.is_file():
            return {}
        try:
            files = json.loads(self.path.read_text(encoding="utf-8"))["files"]
            # A single id is what an export wrote before 0.45.0.
            files = {name: [ids] if isinstance(ids, str) else ids for name, ids in files.items()}
            if all(isinstance(ids, list) for ids in files.values()):
                return {str(name): [str(one) for one in ids] for name, ids in files.items()}
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
        raise ValueError(
            f"{self.path} is not readable. Restore it, or delete it: then AMB does not know which files it exported"
        )

    def save(self, now: dict[str, str]) -> None:
        """Note the version that each of these files has the text of. What other stores noted stays."""

        ids = dict(self.ids)
        for name, version_id in now.items():
            ids[name] = [*(one for one in ids.get(name, []) if one not in self._ours), version_id]
        text = json.dumps({"schema": SYNCED_SCHEMA, "files": dict(sorted(ids.items()))}, indent=2) + "\n"
        if ids and not (self.path.is_file() and self.path.read_text(encoding="utf-8") == text):
            self.path.write_text(text, encoding="utf-8", newline="\n")


def _text(item: dict[str, Any]) -> str:
    return render_postmortem(item).strip()


def import_folder(
    store: MemoryStore, folder: Path, namespace: str, actor: str, take: Sequence[str] = ()
) -> dict[str, list[str]]:
    """Store each file with its text as it is. A file that was edited since the last time becomes a revision.

    A file is compared with the version it last had the text of. When only AMB has something newer, the file is left
    alone. When both changed, nothing is imported, unless ``take`` names the file.
    """

    if not folder.is_dir():
        raise ValueError(f"not a folder: {folder}")
    take = [Path(name).as_posix() for name in take]
    source = source_of(folder)
    files = []
    for path in sorted(folder.rglob("*.md")):
        if not path.is_file() or path.name.lower() in {"readme.md", "index.md", "template.md"}:
            continue
        text = path.read_text(encoding="utf-8")
        if text.strip():
            files.append((read_markdown(text, path.relative_to(folder).as_posix()), text))
    # Files with a number go first, lowest first, so that each one can keep it.
    files.sort(key=lambda file: (0, int(file[0]["number"][3:])) if "number" in file[0] else (1, 0))
    if missing := set(take) - {fields["source_file"] for fields, _ in files}:
        raise ValueError(f"no such file in {folder}: {', '.join(sorted(missing))}")
    with store._connect() as conn:
        synced = _Synced(conn, folder, namespace)
    known = synced.files
    for fields, _ in files:
        if (one := known.get(fields["source_file"])) is None or "number" not in fields:
            continue
        was = read_markdown(one.item["body"], fields["source_file"]).get("number")
        if fields["number"] not in (was, one.item["number"]):
            raise ValueError(
                f"{fields['source_file']} was imported as {one.item['number']} and now says {fields['number']}, "
                "so it may be another incident. Nothing was imported. Give a new incident its own file"
            )
    changes = {
        name: _change(known[name], fields, text.strip(), name in take)
        for fields, text in files
        if (name := fields["source_file"]) in known
    }
    if both := [f"{name} ({known[name].item['number']})" for name, change in changes.items() if change is None]:
        raise ValueError(
            f"changed here and in AMB, or edited from a text that AMB cannot tell: {', '.join(both)}. Nothing was "
            "imported. `postmortem show` prints AMB's text. To keep the file, import with `--take FILE`. "
            "To keep AMB's text, delete the file and export"
        )
    report: dict[str, list[str]] = {
        name: [] for name in ("added", "changed", "unchanged", "older", "renumbered", "went_back", "unsaved")
    }
    now = {}
    for fields, text in files:
        name = fields["source_file"]
        if name not in known:
            fields["state"] = str(_state(fields))
            content = f"{build_structured_content({'record_type': RECORD_TYPE, **fields, **source})}\n\n{text}"
            result = store.store(namespace=namespace, content=content, actor=actor, tags=["imported"])
            now[name] = str(result["id"])
            report["added" if result["stored"] else "unchanged"].append(name)
            with store._connect() as conn:
                if fields.get("number") and find_number(conn, fields["number"], namespace) != result["id"]:
                    report["renumbered"].append(name)
            continue
        item, change = known[name].item, changes[name]
        if isinstance(change, str):
            now[name] = change
            report["unchanged" if change == item["id"] else "older"].append(name)
            continue
        assert change is not None
        if item["source_file"] == name and same_source(item, source):
            # A clone may know less about its repository than the one that was imported first.
            both_know = {**_known_by(item), **_known_by(source)}
            change["source_repository"] = " ".join(f"{key}={value}" for key, value in both_know.items())
        header = "\n".join(f"{key}: {value or ''}".rstrip() for key, value in change.items())
        content = f"record_type: {RECORD_TYPE}\n{header}\n\n{text}"
        result = store.revise(item["id"], replacement_content=content, actor=actor, reason=f"{name} changed")
        now[name] = str(result["successor_id"])
        report["changed"].append(name)
        if text.strip() in {_text(version) for version in known[name].versions}:
            report["went_back"].append(name)
    try:
        synced.save(now)
    except OSError:
        report["unsaved"].append(SYNCED)
    return report


def _change(known: _Known, fields: dict[str, str], text: str, take: bool) -> dict[str, str | None] | str | None:
    """The fields of the next version. Or the id of the version that the file has, or None when both sides changed."""

    item = known.item
    if text == _text(item):
        return str(item["id"])
    base = item if take else known.base
    if base is None:
        # An edit back to an older text and an old copy look the same. AMB keeps what it has, and says so.
        return next((str(one["id"]) for one in reversed(known.versions) if text == _text(one)), None)
    if text == _text(base):
        return str(base["id"])
    was = read_markdown(_text(base), fields["source_file"])
    edited = [name for name in _FROM_TEXT if fields.get(name) != was.get(name)]
    if "state" not in edited and _state(fields) != _state(was):
        edited.append("state")  # The file already said closed, and now it also says why.
    if _text(base) != _text(item) or any(base[name] != item[name] for name in edited):
        return None
    # What the edit did not touch stays as it is in AMB, such as a state that was changed there.
    now = {name: fields.get(name) if name in edited else item[name] for name in _FROM_TEXT}
    now["date"] = now["date"] or item["date"]
    return {**now, "state": _state(now)}


def export_folder(conn: sqlite3.Connection, folder: Path, namespace: str) -> list[Path]:
    """Write one Markdown file per postmortem. An imported one gets its own text back.

    Every name is chosen, and checked against what is on disk, before the first file is written.
    """

    synced = _Synced(conn, folder, namespace)
    names = {known.item["id"]: name for name, known in synced.files.items()}
    plan = _Plan(folder)
    # A file that is there and was not edited since keeps its name. What comes from elsewhere takes a free one.
    waiting = []
    for item in list_postmortems(conn, namespace):
        name = names.get(item["id"])
        written = {_text(one) for one in (item, synced.files[name].base) if one} if name else set()
        if not name or not plan.keep(Path(name), item, written):
            waiting.append(item)
    for item in sorted(waiting, key=lambda item: item["id"] not in names):
        if item["id"] in names and plan.is_other_file(Path(names[item["id"]])):
            raise ValueError(
                f"{folder / names[item['id']]} has changes that AMB does not have. "
                "Nothing was written. Import the folder first, or delete the file to get AMB's text"
            )
        plan.take_free(Path(names.get(item["id"]) or item["source_file"] or f"{item['number']}.md"), item)
    for name, item in plan.files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(render_postmortem(item) + "\n", encoding="utf-8", newline="\n")
    if plan.files:
        synced.save({name: item["id"] for name, item in plan.files.items()})
    return [folder / name for name in plan.files]


class _Plan:
    """The files of an export. macOS and Windows treat some names as one, so each name also takes those."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.files: dict[str, dict[str, Any]] = {}
        self._file_keys: set[str] = set()
        self._folder_keys: set[str] = set()
        self._on_disk: set[tuple[int, int]] = set()

    def keep(self, name: Path, item: dict[str, Any], written: set[str]) -> bool:
        """Write over a file that holds a text AMB had for this postmortem."""

        path = self._inside(name, item)
        if not self.is_other_file(name):
            return False
        try:
            if path.read_text(encoding="utf-8").strip() not in written:
                return False
        except UnicodeDecodeError:
            return False
        self._on_disk.add(_file_id(path))
        self._add(name, item)
        return True

    def is_other_file(self, name: Path) -> bool:
        path = self.folder / name
        return path.is_file() and _file_id(path) not in self._on_disk

    def take_free(self, name: Path, item: dict[str, Any]) -> None:
        """This name, or the first free one with the number in front. A file in place of its folder moves it up."""

        self._inside(name, item)
        tries = itertools.chain(
            [""], (f"{item['number']}-{f'{count}-' if count > 1 else ''}" for count in itertools.count(1))
        )
        for prefix in tries:
            for new in (name.with_name(prefix + name.name), Path(prefix + name.name)):
                if self._is_free(new):
                    self._add(new, item)
                    return

    def _inside(self, name: Path, item: dict[str, Any]) -> Path:
        path = self.folder / name
        if not path.resolve().is_relative_to(self.folder.resolve()):
            raise ValueError(f"{item['number']} names a file outside the folder: {name}")
        return path

    def _is_free(self, name: Path) -> bool:
        folders = {_file_key(one) for one in name.parents[:-1]}
        return not (
            _file_key(name) in self._file_keys | self._folder_keys
            or folders & self._file_keys
            or os.path.lexists(self.folder / name)
            or any((self.folder / one).is_file() for one in name.parents[:-1])
        )

    def _add(self, name: Path, item: dict[str, Any]) -> None:
        self._file_keys.add(_file_key(name))
        self._folder_keys.update(_file_key(one) for one in name.parents[:-1])
        self.files[name.as_posix()] = item


def _file_id(path: Path) -> tuple[int, int]:
    found = path.stat()
    return found.st_dev, found.st_ino


def _file_key(name: Path) -> str:
    parts = (part.rstrip(". ") or part for part in name.parts)
    return unicodedata.normalize("NFC", "/".join(parts)).casefold()


def _text_is_behind(item: dict[str, Any]) -> bool:
    said = {**item, "state": read_markdown(item["body"], "")["state"]}
    return bool(item["body"].strip()) and _state(said) != item["state"]


def render_postmortem(item: dict[str, Any]) -> str:
    """The text as it was written, or the fields as Markdown that ``read_markdown`` reads back."""

    if item["body"].strip():
        return str(item["body"])
    lines = [f"# {item['number']}: {item['claim']}", "", f"- Date: {item['date']}", f"- State: {item['state']}"]
    if item["applies_to"]:
        lines.append(f"- Applies to: {item['applies_to']}")
    for title, name in (("Root cause", "cause"), ("Bad", "bad"), ("Good", "good"), ("Prevention", "prevention")):
        if item[name]:
            lines.extend(["", f"## {title}", "", str(item[name])])
    return "\n".join(lines)


def add_postmortem_parser(subparsers: Any) -> None:
    parser = subparsers.add_parser(
        "postmortem",
        help="Keep numbered postmortems, and show them before the same files change.",
        description="Run it on the machine that holds the store. Agents can use `store`, `revise` and `recall` instead.",
    )
    commands = parser.add_subparsers(dest="postmortem_command", required=True)
    add = commands.add_parser("add", help="Write one.")
    add.add_argument("claim", help="What went wrong.")
    update = commands.add_parser("update", help="Add what was learned, or change the state.")
    update.add_argument("number", help="Such as PM-001.")
    for command in (add, update):
        command.add_argument("--state", choices=STATES, help="closed needs a cause and a prevention.")
        command.add_argument("--date", help="When it happened. Default: today.")
        command.add_argument("--cause", help="The root cause.")
        command.add_argument("--bad", help="What the code did, or a link to the diff.")
        command.add_argument("--good", help="What it does now, or a link to the diff.")
        command.add_argument("--prevention", help="The test or gate that stops it.")
        command.add_argument("--applies-to", help="Path globs, separated by |. Shown before such a file changes.")
        command.add_argument("--link", action="append", metavar="ID", help="A record this is about.")
        command.add_argument("--by", default="operator", help="Who writes it.")
    listing = commands.add_parser("list", help="List them.")
    listing.add_argument("--path", help="Only those that apply to this file.")
    listing.add_argument("--state", choices=STATES)
    search = commands.add_parser("search", help="Find those that fit a task.")
    search.add_argument("query")
    show = commands.add_parser("show", help="Print one as Markdown.")
    show.add_argument("number", help="Such as PM-001.")
    reading = commands.add_parser("import", help="Read a folder of Markdown files. Run it again to pick up changes.")
    reading.add_argument("folder", type=Path)
    reading.add_argument("--by", default="operator", help="Who writes them.")
    reading.add_argument(
        "--take", action="append", default=[], metavar="FILE", help="Take this file also where AMB has something newer."
    )
    writing = commands.add_parser("export", help="Write a folder of Markdown files.")
    writing.add_argument("folder", type=Path)
    for command in (listing, search, show):
        command.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")
    for command in (add, update, listing, search, show, reading, writing):
        command.add_argument("--namespace", help="Default: bound namespace, else project:<folder>.")


def run_postmortem(args: argparse.Namespace) -> int:
    namespace = resolve_default_namespace(args.namespace)
    db_path = resolve_bridge_db_path()
    try:
        if args.postmortem_command in {"add", "update"}:
            print(_write(MemoryStore(db_path), namespace, args))
        elif args.postmortem_command == "import":
            report = import_folder(MemoryStore(db_path), args.folder, namespace, args.by, args.take)
            counts = [f"{len(names)} {what}" for what, names in list(report.items())[:4] if names]
            print(", ".join(counts) or "No files found.")
            for what, said in _IMPORT_NOTES.items():
                if report[what]:
                    print(f"{said}: {', '.join(report[what])}")
        else:
            conn = open_database_read_only(db_path)
            try:
                if args.postmortem_command == "export":
                    print(f"Wrote {len(export_folder(conn, args.folder, namespace))} files to {args.folder}")
                items = list_postmortems(conn, namespace)
            finally:
                conn.close()
            if args.postmortem_command != "export":
                return _print(_select(items, db_path, namespace, args), args)
            behind = [item["number"] for item in items if _text_is_behind(item)]
            if behind:
                print("The state changed after the text was written. Edit the file of: " + ", ".join(behind))
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge postmortem: {exc}", file=sys.stderr)
        return 2
    return 0


def _write(store: MemoryStore, namespace: str, args: argparse.Namespace) -> str:
    names = ("claim", "state", "date", "cause", "bad", "good", "prevention", "applies_to")
    fields = {name: value for name in names if (value := getattr(args, name, None))}
    if args.link:
        fields["evidence_refs"] = " | ".join(args.link)
    content = build_structured_content({"record_type": RECORD_TYPE, **fields})
    if args.postmortem_command == "add":
        memory_id = str(store.store(namespace=namespace, content=content, actor=args.by)["id"])
    else:
        with store._connect() as conn:
            found = find_number(conn, args.number, namespace)
        if found is None:
            raise ValueError(f"no postmortem {args.number} in {namespace}")
        memory_id = str(store.revise(found, replacement_content=content, actor=args.by)["successor_id"])
    with store._connect() as conn:
        return _line(next(item for item in list_postmortems(conn, namespace) if item["id"] == memory_id))


def _select(
    items: list[dict[str, Any]], db_path: Path, namespace: str, args: argparse.Namespace
) -> list[dict[str, Any]]:
    if args.postmortem_command == "show":
        return [item for item in items if item["number"].casefold() == args.number.casefold()]
    if args.postmortem_command == "search":
        by_id = {item["id"]: item for item in items}
        found = MemoryStore(db_path).recall(namespace, args.query, tags_any=[TAG], limit=SEARCH_LIMIT)["items"]
        return [by_id[item["id"]] for item in found if item["id"] in by_id]
    items = matching(items, args.path) if args.path else items
    return [item for item in items if args.state in (None, item["state"])]


def _print(items: list[dict[str, Any]], args: argparse.Namespace) -> int:
    if args.format == "json":
        print(json.dumps(items, indent=2, ensure_ascii=False))
    elif args.postmortem_command == "show":
        print("\n".join(render_postmortem(item) for item in items))
    else:
        print("\n".join(_line(item) for item in items) or "No postmortems found.")
    return 0 if items or args.postmortem_command != "show" else 1


def _line(item: dict[str, Any]) -> str:
    return f"{item['number']} {item['date'] or ''} {item['state']:<9} {truncate_on_word(item['claim'], 100)}"
