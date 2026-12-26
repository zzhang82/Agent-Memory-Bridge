"""``agent-memory-bridge skills``: which version of each skill is current, who has it, and who used it.

AMB keeps the register. Installers copy the files: ``verify`` compares them and changes nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from .agent_guidance import SKILL_DIRS
from .paths import resolve_bridge_db_path, resolve_skill_catalogs
from .repository import fetch_row_by_id
from .skill_rules import RECORD_TYPE
from .skill_use_rules import RECORD_TYPE as USE_TYPE
from .state_io import open_database_read_only
from .storage import MemoryStore
from .structured_record import build_structured_content, parse_structured_content

VERIFY_SCHEMA = "skills.verify.v1"
DEFAULT_NAMESPACE = "global"
WRONG = ("missing", "older", "different", "unreadable")
MAX_SKILL_FILES = 5_000
_FRONT_MATTER_RE = re.compile(r"\A---\n(.*?)\n---(?:\n|\Z)", re.DOTALL)
_VERSION_RE = re.compile(r"^\s*(?:[\w-]+-)?version:\s*[\"']?([^\s\"']+)", re.MULTILINE)
_SKIPPED = {".git", ".DS_Store", "__pycache__", "node_modules"}


def skill_file(path: Path) -> Path | None:
    """The file that makes a path a skill: ``<name>/SKILL.md``, or a single Markdown file."""

    if path.suffix == ".md" and path.is_file():
        return path
    return path / "SKILL.md" if (path / "SKILL.md").is_file() else None


def digest_of(path: Path) -> str:
    """One hash over all files of a skill, also those behind a link.

    Line endings do not count, because Git changes them on Windows.
    """

    whole = hashlib.sha256()
    for file in [path] if path.is_file() else sorted(_files_in(path, (path.resolve(),))):
        name = file.name if file == path else file.relative_to(path).as_posix()
        data = file.read_bytes()
        if b"\0" not in data:
            data = data.replace(b"\r\n", b"\n")
        whole.update(f"{name}\0{len(data)}\0".encode())
        whole.update(data)
    return whole.hexdigest()


def _files_in(folder: Path, above: tuple[Path, ...]) -> list[Path]:
    """Follow links to folders, because an agent reads what is behind them. Refuse what cannot be read completely."""

    found: list[Path] = []
    for one in folder.iterdir():
        if one.name in _SKIPPED:
            continue
        if one.is_dir():
            real = one.resolve()
            if real in above:
                raise ValueError(f"{one} links to a folder that it is in")
            found.extend(_files_in(one, (*above, real)))
        elif one.is_file():
            found.append(one)
        elif one.is_symlink():
            raise ValueError(f"{one} links to something that is not there")
        if len(found) > MAX_SKILL_FILES:
            raise ValueError(f"{folder} has more than {MAX_SKILL_FILES} files")
    return found


def version_of(path: Path) -> str | None:
    """The version in the front matter: ``version:``, or a longer name such as ``amb-version:``."""

    file = skill_file(path)
    text = file.read_text(encoding="utf-8", errors="replace") if file else ""
    front = _FRONT_MATTER_RE.match(text)
    found = _VERSION_RE.search(front[1]) if front else None
    return found[1] if found else None


def registered(conn: sqlite3.Connection, namespace: str) -> dict[str, dict[str, Any]]:
    """The current entry of every skill, with the versions it had before."""

    rows = conn.execute(
        """
        SELECT m.id, m.content FROM memories m JOIN memory_metadata mm ON mm.memory_id = m.id
        WHERE mm.record_type = ? AND m.namespace = ?
          AND NOT EXISTS (SELECT 1 FROM memory_revisions r WHERE r.predecessor_id = m.id)
        """,
        (RECORD_TYPE, namespace),
    ).fetchall()
    entries = {}
    for row in rows:
        record = parse_structured_content(str(row["content"]))
        entry = {
            name: record.first(name)
            for name in ("name", "version", "digest", "scope", "review_by", "withdrawn", "install")
        }
        entries[str(entry["name"])] = {"id": str(row["id"]), **entry, "earlier": _earlier(conn, str(row["id"]))}
    return dict(sorted(entries.items()))


def _earlier(conn: sqlite3.Connection, memory_id: str) -> list[dict[str, str | None]]:
    """The versions before this one, the latest first."""

    found = []
    current: str | None = memory_id
    while current:
        row = conn.execute(
            "SELECT predecessor_id FROM memory_revisions WHERE successor_id = ? LIMIT 1", (current,)
        ).fetchone()
        current = str(row["predecessor_id"]) if row else None
        source = fetch_row_by_id(conn, current) if current else None
        if source is not None:
            record = parse_structured_content(str(source["content"]))
            found.append({name: record.first(name) for name in ("version", "digest", "install", "review_by")})
    return found


def last_uses(conn: sqlite3.Connection) -> list[dict[str, str]]:
    """The last use of each skill by each agent, from every namespace. An agent says this about itself."""

    rows = conn.execute(
        "SELECT m.content FROM memories m JOIN memory_metadata mm ON mm.memory_id = m.id WHERE mm.record_type = ?"
        " ORDER BY m.created_at, m.id",
        (USE_TYPE,),
    )
    latest: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        record = parse_structured_content(str(row["content"]))
        use = {name: record.first(name) or "" for name in ("skill", "agent", "version", "used_on")}
        latest[(use["skill"], use["agent"])] = use
    return [latest[key] for key in sorted(latest)]


def default_catalogs(project: Path | None) -> dict[str, Path]:
    """The skill folders of the clients on this machine, and those from the configuration."""

    catalogs = {}
    for label, root in (("project", project), ("home", Path.home())):
        for folder in SKILL_DIRS:
            if root is not None and (root / folder).is_dir():
                catalogs[f"{label}:{folder.split('/')[0].lstrip('.')}"] = root / folder
    return {**catalogs, **parse_catalogs(resolve_skill_catalogs())}


def parse_catalogs(values: tuple[str, ...]) -> dict[str, Path]:
    catalogs = {}
    for value in values:
        name, separator, path = value.partition("=")
        if not separator or not name.strip() or not path.strip():
            raise ValueError(f"a catalog is written as name=path, not {value!r}")
        catalogs[name.strip()] = Path(path.strip()).expanduser()
    return catalogs


def verify(
    conn: sqlite3.Connection, namespace: str, catalogs: dict[str, Path], *, today: date | None = None
) -> dict[str, Any]:
    """Compare every catalog with the register. Reads only."""

    skills = registered(conn, namespace)
    uses = last_uses(conn)
    findings = []
    for catalog, folder in catalogs.items():
        if not folder.is_dir():
            continue
        for name, entry in skills.items():
            path = next((one for one in (folder / name, folder / f"{name}.md") if skill_file(one)), None)
            if path is None and not _in_scope(catalog, entry["scope"]):
                continue
            findings.append({"catalog": catalog, "skill": name, "wanted": entry["version"], **_compare(path, entry)})
    unreachable = [catalog for catalog, folder in catalogs.items() if not folder.is_dir()]
    day = (today or datetime.now(UTC).date()).isoformat()
    return {
        "schema": VERIFY_SCHEMA,
        "namespace": namespace,
        "ok": not unreachable and not any(finding["state"] in WRONG for finding in findings),
        "skills": len(skills),
        "catalogs": {name: str(path) for name, path in catalogs.items()},
        "unreachable": unreachable,
        "findings": findings,
        "not_registered": {
            catalog: sorted(set(_names(folder)) - set(skills))
            for catalog, folder in catalogs.items()
            if skills and folder.is_dir()
        },
        "review_due": [name for name, entry in skills.items() if (entry["review_by"] or day) < day],
        "old_uses": [
            {**use, "current": skills[use["skill"]]["version"]}
            for use in uses
            if use["skill"] in skills and use["version"] != skills[use["skill"]]["version"]
        ],
    }


def _compare(path: Path | None, entry: dict[str, Any]) -> dict[str, Any]:
    if path is None:
        return {"state": "missing", "found": None}
    try:
        digest = digest_of(path)
    except (OSError, ValueError) as exc:
        return {"state": "unreadable", "found": None, "reason": str(exc)}
    if digest == entry["digest"]:
        return {"state": "ok", "found": entry["version"]}
    known = next((old for old in entry["earlier"] if old["digest"] == digest), None)
    if known:
        return {"state": "older", "found": known["version"], "withdrawn": known["version"] == entry["withdrawn"]}
    return {"state": "different", "found": version_of(path)}


def _in_scope(catalog: str, scope: str | None) -> bool:
    names = {part.strip().casefold() for part in (scope or "all").split("|")}
    return bool({"all", catalog.casefold(), catalog.casefold().partition(":")[2]} & names)


def _names(folder: Path) -> list[str]:
    return [path.stem if path.is_file() else path.name for path in folder.iterdir() if skill_file(path)]


def register(store: MemoryStore, namespace: str, path: Path, actor: str, **given: str | None) -> tuple[str, str]:
    """Make the files at ``path`` the current version. Returns what happened and the version."""

    if skill_file(path) is None:
        raise ValueError(f"no SKILL.md in {path}")
    digest = digest_of(path)
    name = path.stem if path.is_file() else path.resolve().name
    fields = {"name": name, "version": given.pop("version", None) or version_of(path) or digest[:12], "digest": digest}
    content = _entry({**fields, **given})
    with store._connect() as conn:
        entry = registered(conn, namespace).get(name)
    if entry is None:
        store.store(namespace=namespace, content=content, actor=actor)
        return "registered", fields["version"]
    if entry["digest"] == digest and not any(given.values()):
        return "unchanged", str(entry["version"])
    if entry["digest"] == digest:
        fields["version"] = str(entry["version"])
        content = _entry({**fields, **given})
    store.revise(entry["id"], replacement_content=content, actor=actor, reason=f"registered {fields['version']}")
    return "updated", fields["version"]


def undo(store: MemoryStore, namespace: str, name: str, actor: str) -> dict[str, Any]:
    """Make the version before the current one current again, and say that the current one is withdrawn."""

    with store._connect() as conn:
        entry = registered(conn, namespace).get(name)
    if entry is None:
        raise ValueError(f"no skill {name} in {namespace}")
    before = next((old for old in entry["earlier"] if old["digest"] != entry["digest"]), None)
    if before is None:
        raise ValueError(f"{name} has no earlier version")
    content = _entry({"name": name, **before, "withdrawn": entry["version"]})
    store.revise(entry["id"], replacement_content=content, actor=actor, reason=f"withdrew {entry['version']}")
    return {"name": name, "version": before["version"], "withdrawn": entry["version"], "install": before["install"]}


def _entry(fields: dict[str, str | None]) -> str:
    return build_structured_content({"record_type": RECORD_TYPE, **{k: v for k, v in fields.items() if v}})


def record_use(store: MemoryStore, namespace: str, skill: str, version: str, agent: str) -> None:
    content = build_structured_content({"record_type": USE_TYPE, "skill": skill, "version": version})
    store.store(namespace=namespace, content=content, actor=agent)


def render_verify(report: dict[str, Any], *, limit: int = 20) -> str:
    if not report["skills"]:
        return f"No skills are registered in {report['namespace']}. Add one: `skills register <folder>`."
    lines = []
    for catalog, folder in report["catalogs"].items():
        if catalog in report["unreachable"]:
            lines.append(f"{catalog}: no folder at {folder}")
            continue
        mine = [finding for finding in report["findings"] if finding["catalog"] == catalog]
        wrong = [finding for finding in mine if finding["state"] in WRONG]
        lines.append(f"{catalog}: {len(mine) - len(wrong)} of {len(mine)} skills are current")
        for finding in wrong[:limit]:
            lines.append(f"- {finding['skill']}: {_says(finding)}")
        if len(wrong) > limit:
            lines.append(f"- and {len(wrong) - limit} more (`--format json` lists all)")
        if extra := report["not_registered"].get(catalog):
            lines.append(
                f"- {len(extra)} not in the register: {', '.join(extra[:5])}{', ...' if len(extra) > 5 else ''}"
            )
    if not report["catalogs"]:
        lines.append("No skill folders found. Name them with `--catalog name=path`.")
    for use in report["old_uses"][:limit]:
        lines.append(
            f"{use['agent']} last used {use['skill']} {use['version']} on {use['used_on']}, not {use['current']}"
        )
    if report["review_due"]:
        lines.append(f"Review is due: {', '.join(report['review_due'][:limit])}")
    return "\n".join(lines)


def _says(finding: dict[str, Any]) -> str:
    wanted, found = finding["wanted"], finding["found"]
    if finding["state"] == "missing":
        return f"missing, {wanted} is current"
    if finding["state"] == "older":
        return (
            f"has {found}, {'which was withdrawn' if finding['withdrawn'] else 'an older version'}; {wanted} is current"
        )
    if finding["state"] == "unreadable":
        return f"could not be compared: {finding['reason']}"
    return f"has other content than {wanted}" + (f" (it says {found})" if found else "")


def add_skills_parser(subparsers: Any) -> None:
    parser = subparsers.add_parser(
        "skills",
        help="Keep a register of skills, find agents with another version, and see who used which.",
        description="AMB does not copy skill files. Run it on the machine that holds the store.",
    )
    commands = parser.add_subparsers(dest="skills_command", required=True)
    add = commands.add_parser("register", help="Make the files in a folder the current version.")
    add.add_argument("folder", type=Path, nargs="+", help="A skill, or a folder of skills.")
    add.add_argument("--version", help="Default: the version in the front matter, else the start of the digest.")
    add.add_argument("--scope", help="Catalogs that must have it, separated by |. Default: all.")
    add.add_argument("--review-by", metavar="DATE", help="Default: in 180 days.")
    add.add_argument("--install", help="How to get this version. `undo` prints it again.")
    check = commands.add_parser("verify", help="Compare skill folders with the register. Changes nothing.")
    check.add_argument(
        "--catalog", action="append", metavar="NAME=PATH", help="Only these. Default: the clients on this machine."
    )
    listing = commands.add_parser("list", help="List the current versions, and who last used them.")
    use = commands.add_parser("use", help="Record that an agent applied a skill.")
    use.add_argument("skill")
    use.add_argument("--version", required=True, help="The version the agent has.")
    back = commands.add_parser("undo", help="Go back to the version before the current one.")
    back.add_argument("skill")
    for command in (add, back):
        command.add_argument("--by", default="operator", help="Who does this.")
    use.add_argument("--by", required=True, help="The agent.")
    for command in (check, listing):
        command.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")
    for command in (add, check, listing, use, back):
        command.add_argument("--namespace", default=DEFAULT_NAMESPACE, help="Default: global.")


def run_skills(args: argparse.Namespace) -> int:
    db_path = resolve_bridge_db_path()
    try:
        if args.skills_command == "register":
            return _register_all(MemoryStore(db_path), args)
        if args.skills_command == "use":
            record_use(MemoryStore(db_path), args.namespace, args.skill, args.version, args.by)
            print(f"{args.by} applied {args.skill} {args.version}")
            return 0
        if args.skills_command == "undo":
            done = undo(MemoryStore(db_path), args.namespace, args.skill, args.by)
            print(f"{done['name']} is back at {done['version']}. {done['withdrawn']} is withdrawn.")
            print(f"Install it again: {done['install'] or 'the register does not say how'}")
            print("`skills verify` lists who still has the withdrawn version.")
            return 0
        conn = open_database_read_only(db_path)
        try:
            if args.skills_command == "verify":
                catalogs = parse_catalogs(tuple(args.catalog)) if args.catalog else default_catalogs(Path.cwd())
                report = verify(conn, args.namespace, catalogs)
                print(json.dumps(report, indent=2) if args.format == "json" else render_verify(report))
                return 0 if report["ok"] else 1
            entries, uses = registered(conn, args.namespace), last_uses(conn)
        finally:
            conn.close()
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge skills: {exc}", file=sys.stderr)
        return 2
    for name, entry in entries.items():
        entry["last_used"] = [use for use in uses if use["skill"] == name]
    if args.format == "json":
        print(json.dumps(list(entries.values()), indent=2, ensure_ascii=False))
        return 0
    for name, entry in entries.items():
        used = "; ".join(f"{use['agent']} {use['version']} on {use['used_on']}" for use in entry["last_used"])
        print(f"{name} {entry['version']}, review by {entry['review_by']}. Last used: {used or 'nobody said so'}")
    return 0


def _register_all(store: MemoryStore, args: argparse.Namespace) -> int:
    paths = []
    for folder in args.folder:
        inside = [] if skill_file(folder) or not folder.is_dir() else sorted(folder.iterdir())
        paths.extend([one for one in inside if (one / "SKILL.md").is_file()] or [folder])
    failed = False
    for path in paths:
        try:
            given = {"version": args.version, "scope": args.scope, "review_by": args.review_by, "install": args.install}
            what, version = register(store, args.namespace, path, args.by, **given)
            print(f"{what}: {path.name} {version}")
        except (OSError, ValueError) as exc:
            failed = True
            print(f"agent-memory-bridge skills: {exc}", file=sys.stderr)
    return 2 if failed else 0
