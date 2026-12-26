"""Postmortems: numbered, linked, and shown before the same files change (#163)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from agent_mem_bridge.cli import main
from agent_mem_bridge.consolidate import consolidate
from agent_mem_bridge.database_maintenance import inspect_database
from agent_mem_bridge.managed_records import find_number
from agent_mem_bridge.postmortems import export_folder, import_folder, list_postmortems, matching, source_of
from agent_mem_bridge.storage import MemoryStore
from agent_mem_bridge.triggers import run_trigger_hook

NS = "project:shop"
TWO_WRITERS = """# PM-012: Two writers lost an update

**Date:** 2026-03-04
**Status:** Resolved
Applies to: src/store/*.py | schema.sql

## Root cause

The read and the write were in
two transactions.

## Prevention

- `test_two_writers` runs both at once.

## Timeline

Status: it broke twice
confidence: 90%
"""


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MemoryStore:
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_DB_PATH", str(tmp_path / "home" / "bridge.db"))
    return MemoryStore(tmp_path / "home" / "bridge.db")


def lines(**fields: str) -> str:
    return "\n".join(["record_type: postmortem", *(f"{name}: {value}" for name, value in fields.items())])


def written(store: MemoryStore, claim: str, **fields: str) -> str:
    return str(store.store(NS, lines(claim=claim, **fields), actor="lead", source_client="codex")["id"])


def listed(store: MemoryStore) -> dict[str, dict[str, Any]]:
    with store._connect() as conn:
        return {item["number"]: item for item in list_postmortems(conn, NS)}


def files(folder: Path) -> dict[str, str]:
    # On Windows, "*.md" also finds a folder INCIDENT.MD.
    pages = [path for path in folder.rglob("*.md") if path.is_file()]
    return {path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8") for path in pages}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    pages = tmp_path / "postmortems"
    (pages / "2026").mkdir(parents=True)
    (pages / "PM-012-two-writers.md").write_text(TWO_WRITERS, encoding="utf-8")
    (pages / "2026" / "2026-05-01-stale-cache.md").write_text(
        "# Cache was stale\n\n- **Applies to:** `src/cache.py`, `*.lock`\n", encoding="utf-8"
    )
    (pages / "README.md").write_text("# How we write these\n", encoding="utf-8")
    return pages


def test_numbers_go_up_and_are_never_used_again(store: MemoryStore) -> None:
    written(store, "First")
    second = written(store, "Second")
    store.forget(second)
    written(store, "Third")
    written(store, "Copied from an old one", number="PM-001")
    assert list(listed(store)) == ["PM-001", "PM-003", "PM-004"]
    assert written(store, "third") == listed(store)["PM-003"]["id"]  # Told twice on one day, written once.


def test_closing_needs_a_cause_and_a_prevention(store: MemoryStore) -> None:
    item = written(store, "Wrong port in production", cause="A typo")
    with pytest.raises(ValueError, match="prevention"):
        store.revise(item, replacement_content=lines(state="closed"))
    with pytest.raises(ValueError, match="open, mitigated, closed"):
        store.revise(item, replacement_content=lines(state="done"))
    with pytest.raises(ValueError, match="2027-01-31"):
        store.revise(item, replacement_content=lines(date="last week"))
    store.revise(item, replacement_content=lines(state="closed", prevention="CI compares the ports"))
    now = listed(store)["PM-001"]
    assert (now["state"], now["cause"], now["prevention"]) == ("closed", "A typo", "CI compares the ports")


def test_recall_brings_the_linked_postmortem_with_who_wrote_it(store: MemoryStore) -> None:
    rule = str(store.store(NS, "record_type: decision\nclaim: Write through one connection.")["id"])
    other = str(store.store(NS, "record_type: decision\nclaim: Use one connection pool.")["id"])
    first = written(store, "Two writers lost an update", evidence_refs=rule, cause="Two transactions")
    store.revise(first, replacement_content=lines(state="mitigated"))
    # The link follows the decision to its next version.
    newer = store.revise(rule, replacement_content="record_type: decision\nclaim: Write through one writer connection.")

    found = {item["id"]: item for item in store.recall(NS, "connection", kind="memory")["items"]}
    (linked,) = found[newer["successor_id"]]["postmortems"]
    assert linked == {
        "id": listed(store)["PM-001"]["id"],
        "number": "PM-001",
        "state": "mitigated",
        "date": linked["date"],
        "claim": "Two writers lost an update",
        "cause": "Two transactions",
        "actor": "lead",
        "source_client": "codex",
    }
    assert "postmortems" not in found[other]


def test_search_puts_the_postmortem_that_fits_first(
    store: MemoryStore, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import_folder(store, folder, NS, "lead")
    written(store, "Wrong port in production", cause="A typo in the deploy file")
    store.store(NS, "record_type: decision\nclaim: Deploy to production on Mondays.")
    for query, number in (("deploy production port", "PM-014"), ("two transactions update", "PM-012")):
        assert main(["postmortem", "search", query, "--namespace", NS]) == 0
        output = capsys.readouterr().out
        assert output.startswith(number) and "Mondays" not in output
        found = store.recall(NS, query, tags_any=["kind:postmortem"])["items"]
        assert f"number: {number}" in found[0]["content"]


def test_a_markdown_folder_round_trips(store: MemoryStore, folder: Path, tmp_path: Path) -> None:
    report = import_folder(store, folder, NS, "lead")
    assert {what: len(names) for what, names in report.items() if names} == {"added": 2}
    items = listed(store)
    writers, cache = items["PM-012"], items["PM-013"]
    assert (writers["state"], writers["date"]) == ("closed", "2026-03-04")
    assert writers["cause"] == "The read and the write were in two transactions."
    assert writers["prevention"] == "`test_two_writers` runs both at once."
    assert (cache["claim"], cache["date"], cache["state"]) == ("Cache was stale", "2026-05-01", "open")
    assert cache["applies_to"] == "src/cache.py | *.lock"

    originals = {name: text for name, text in files(folder).items() if name != "README.md"}
    with store._connect() as conn:
        export_folder(conn, tmp_path / "out", NS)
    assert files(tmp_path / "out") == originals
    # Prose such as "Status: it broke twice" is not the state of the record, for this version or an older one.
    assert inspect_database(store.db_path)["ok"] is True


def test_importing_again_only_takes_what_changed(store: MemoryStore, folder: Path) -> None:
    import_folder(store, folder, NS, "lead")
    page = folder / "PM-012-two-writers.md"
    page.write_text("\n", encoding="utf-8")  # An empty file became a new version with every import.
    assert import_folder(store, folder, NS, "lead")["changed"] == []
    page.write_text(TWO_WRITERS.replace("it broke twice", "it broke three times"), encoding="utf-8")
    report = import_folder(store, folder, NS, "lead")
    assert (report["changed"], len(report["unchanged"]), report["added"]) == ([page.name], 1, [])
    assert "three times" in listed(store)["PM-012"]["body"]
    assert len(listed(store)) == 2


def test_an_import_says_when_a_number_was_taken(
    store: MemoryStore, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    written(store, "Already here", number="PM-030")
    assert main(["postmortem", "import", str(folder), "--namespace", NS]) == 0
    output = capsys.readouterr().out
    assert "2 added" in output and "new one: PM-012-two-writers.md" in output
    assert sorted(listed(store)) == ["PM-030", "PM-031", "PM-032"]


def test_one_written_from_fields_can_be_exported_and_read_back(store: MemoryStore, tmp_path: Path) -> None:
    fields = {"cause": "A typo", "bad": "port 80", "good": "port 8080", "prevention": "CI", "applies_to": "deploy/*"}
    written(store, "Wrong port", state="closed", date="2026-02-03", **fields)
    with store._connect() as conn:
        export_folder(conn, tmp_path / "out", NS)
    import_folder(store, tmp_path / "out", "project:copy", "lead")
    with store._connect() as conn:
        (copy,) = list_postmortems(conn, "project:copy")
    wanted = {"number": "PM-001", "claim": "Wrong port", "state": "closed", "date": "2026-02-03", **fields}
    assert {name: copy[name] for name in wanted} == wanted


def test_an_export_cannot_leave_its_folder(store: MemoryStore, tmp_path: Path) -> None:
    written(store, "Bad name", source_file="../outside.md")
    with store._connect() as conn, pytest.raises(ValueError, match="outside the folder"):
        export_folder(conn, tmp_path / "out", NS)
    assert not (tmp_path / "outside.md").exists()


@pytest.mark.parametrize(
    ("client", "event", "key"),
    [
        ("claude-code", "PreToolUse", "tool_input"),
        ("cursor", "postToolUse", "tool_input"),
        ("vscode", "preToolUse", "toolArgs"),
    ],
)
def test_the_agent_is_told_once_before_it_changes_such_a_file(
    store: MemoryStore,
    folder: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    client: str,
    event: str,
    key: str,
) -> None:
    monkeypatch.setattr("agent_mem_bridge.triggers.is_scratch_path", lambda path: False)
    repo = tmp_path / "shop"
    (repo / ".git").mkdir(parents=True)
    import_folder(store, folder, NS, "lead")
    home = store.db_path.parent

    def edit(path: str, tool: str = "Edit", **more: str) -> str:
        payload = {"hook_event_name": event, "session_id": "s", "cwd": str(repo), "tool_name": tool}
        answer = run_trigger_hook(client, {**payload, key: {"file_path": path, **more}}, bridge_home=home)
        return json.dumps(answer)

    assert "amb-postmortem" not in edit(str(repo / "README.md"))
    said = edit(str(repo / "src" / "store" / "write.py"))
    assert "PM-012 Two writers lost an update" in said and "runs both at once" in said
    assert "amb-postmortem" not in edit(str(repo / "schema.sql"))
    assert "amb-postmortem" not in edit(str(tmp_path / "elsewhere" / "schema.sql"))


def test_a_patch_names_its_files(store: MemoryStore, folder: Path, tmp_path: Path) -> None:
    from agent_mem_bridge.triggers import _changed_paths

    patch = "*** Begin Patch\n*** Update File: src/a.py\n*** Add File: b.sql\n*** End Patch"
    assert _changed_paths("apply_patch", {"input": patch}, str(tmp_path)) == ["src/a.py", "b.sql"]
    assert _changed_paths("Bash", {"command": "rm schema.sql"}, str(tmp_path)) == []
    import_folder(store, folder, NS, "lead")
    assert [item["number"] for item in matching(list(listed(store).values()), "schema.sql")] == ["PM-012"]


def test_consolidation_keeps_two_alike_postmortems(store: MemoryStore) -> None:
    written(store, "The deploy failed", date="2026-01-01")
    written(store, "The deploy failed", date="2026-02-01")
    report = consolidate(store.db_path, namespace=NS, layer=2, apply=True)
    assert (report["archived"], report["may_disagree"]) == ([], [])


def test_the_command_line(store: MemoryStore, capsys: pytest.CaptureFixture[str]) -> None:
    def postmortem(*args: str) -> int:
        return main(["postmortem", *args, "--namespace", NS])

    rule = str(store.store(NS, "Write through one connection.")["id"])
    assert postmortem("add", "Two writers", "--cause", "Race", "--applies-to", "src/*", "--link", rule) == 0
    assert postmortem("update", "pm-1", "--state", "closed", "--prevention", "A test") == 0
    assert postmortem("update", "PM-009", "--state", "closed") == 2
    capsys.readouterr()
    assert postmortem("list", "--path", "src/a.py", "--state", "closed", "--format", "json") == 0
    (item,) = json.loads(capsys.readouterr().out)
    assert (item["number"], item["evidence_refs"]) == ("PM-001", rule)
    assert postmortem("list", "--path", "docs/a.md") == 0
    assert "No postmortems" in capsys.readouterr().out
    assert postmortem("show", "PM-001") == 0
    assert "## Prevention\n\nA test" in capsys.readouterr().out
    assert postmortem("show", "PM-002") == 1
    with store._connect() as conn:
        assert find_number(conn, "PM-1", NS) == item["id"]
    assert main(["memory", "trail", rule]) == 0
    assert "PM-001" in capsys.readouterr().out


def test_the_same_file_name_in_two_folders_is_two_incidents(store: MemoryStore, tmp_path: Path) -> None:
    """#173: the second import replaced the incident of the first."""
    texts = {"first": "# PM-001 A stalled build\n", "second": "# PM-002 A stalled migration\n", "third": "# A leak\n"}
    for name, text in texts.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / "incident.md").write_text(text, encoding="utf-8")
        assert import_folder(store, tmp_path / name, NS, "lead")["added"] == ["incident.md"]
    claims = {number: item["claim"] for number, item in listed(store).items()}
    assert claims == {"PM-001": "A stalled build", "PM-002": "A stalled migration", "PM-003": "A leak"}

    # Each folder can be imported again, also after AMB's number was written into the file.
    (tmp_path / "third" / "incident.md").write_text("# PM-003 A leak in the cache\n", encoding="utf-8")
    changed = {name: import_folder(store, tmp_path / name, NS, "lead")["changed"] for name in texts}
    assert changed == {"first": [], "second": [], "third": ["incident.md"]}
    assert listed(store)["PM-003"]["claim"] == "A leak in the cache"

    # An export keeps all of them, and the folder that a file came from gets its own text back.
    with store._connect() as conn:
        export_folder(conn, tmp_path / "second", NS)
    written_files = files(tmp_path / "second")
    assert len(written_files) == 3 and written_files["incident.md"] == texts["second"]


def test_a_file_that_became_another_incident_is_refused(
    store: MemoryStore, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import_folder(store, folder, NS, "lead")
    before = listed(store)
    page = folder / "PM-012-two-writers.md"
    page.write_text("# PM-040 Another failure\n", encoding="utf-8")
    (folder / "new.md").write_text("# New\n", encoding="utf-8")
    assert main(["postmortem", "import", str(folder), "--namespace", NS]) == 2
    assert "imported as PM-012 and now says PM-040" in capsys.readouterr().err
    assert listed(store) == before


def git(*args: object) -> None:
    user = ("-c", "user.name=a", "-c", "user.email=a@example.com", "-c", "commit.gpgsign=false")
    subprocess.run(["git", *user, *map(str, args)], check=True, capture_output=True)


def repository(root: Path, text: str, *, origin: str | None = None, commit: bool = True) -> Path:
    pages = root / "docs" / "postmortems"
    pages.mkdir(parents=True)
    (pages / "incident.md").write_text(text, encoding="utf-8")
    git("init", root)
    if origin:
        git("-C", root, "remote", "add", "origin", origin)
    if commit:
        git("-C", root, "add", "-A")
        git("-C", root, "commit", "-m", text)
    return pages


@pytest.mark.parametrize("commit", [False, True])
@pytest.mark.parametrize("origins", [(None, None), ("https://example.invalid/{}/shop.git",) * 2])
def test_two_repositories_with_the_same_folder_name_are_two_sources(
    store: MemoryStore, tmp_path: Path, commit: bool, origins: tuple[str | None, str | None]
) -> None:
    """#173: both were called shop:docs/postmortems, so the second import replaced the incident of the first."""
    teams = {}
    for team, origin in zip(("east", "west"), origins, strict=True):
        origin = origin.format(team) if origin else None
        teams[team] = repository(tmp_path / team / "shop", f"# Incident from {team}\n", origin=origin, commit=commit)
    for pages in teams.values():
        assert import_folder(store, pages, NS, "lead")["added"] == ["incident.md"]
    assert {item["claim"] for item in listed(store).values()} == {"Incident from east", "Incident from west"}
    for team, pages in teams.items():
        assert import_folder(store, pages, NS, "lead")["unchanged"] == ["incident.md"]
        (pages / "incident.md").write_text(f"# Incident from {team}, again\n", encoding="utf-8")
        assert import_folder(store, pages, NS, "lead")["changed"] == ["incident.md"]
    assert {item["claim"] for item in listed(store).values()} == {
        "Incident from east, again",
        "Incident from west, again",
    }


@pytest.mark.parametrize("origin", [None, "https://example.invalid/team/shop.git"])
def test_every_checkout_of_a_repository_is_one_source(store: MemoryStore, tmp_path: Path, origin: str | None) -> None:
    """A clone or a worktree with another folder name imports the same incidents, also in turns."""
    shop = repository(tmp_path / "shop", "# Incident\n", origin=origin)
    git("clone", tmp_path / "shop", tmp_path / "local-clone")
    git("-C", tmp_path / "shop", "worktree", "add", tmp_path / "worktree")
    checkouts = [tmp_path / "local-clone" / "docs" / "postmortems", tmp_path / "worktree" / "docs" / "postmortems"]
    if origin:
        # A shallow clone does not have the first commit, and ssh names the same remote.
        git("clone", "--depth", "1", (tmp_path / "shop").as_uri(), tmp_path / "shallow")
        git("-C", tmp_path / "shallow", "remote", "set-url", "origin", "git@example.invalid:Team/shop.git")
        checkouts.append(tmp_path / "shallow" / "docs" / "postmortems")
    import_folder(store, shop, NS, "lead")
    latest = "# Incident\n"
    for number, pages in enumerate([*checkouts, shop, *checkouts]):
        assert import_folder(store, pages, NS, "lead")["added"] == []
        (pages / "incident.md").write_text(latest, encoding="utf-8")  # As a pull does.
        assert import_folder(store, pages, NS, "lead")["unchanged"] == ["incident.md"]
        latest = f"# Incident, version {number}\n"
        (pages / "incident.md").write_text(latest, encoding="utf-8")
        assert import_folder(store, pages, NS, "lead")["changed"] == ["incident.md"]
    assert len(listed(store)) == 1

    # An edit of an old copy would undo what the other checkouts changed.
    (shop / "incident.md").write_text("# Incident, from an old copy\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"changed here and in AMB.*incident.md \(PM-001\)"):
        import_folder(store, shop, NS, "lead")
    assert listed(store)["PM-001"]["body"] == latest.strip()


def test_the_source_does_not_hold_the_login_of_a_remote(tmp_path: Path) -> None:
    pages = repository(tmp_path / "shop", "# A\n", origin="https://me:secret@example.invalid/team/shop.git")
    said = source_of(pages)
    assert said["source_folder"] == "docs/postmortems"
    assert "origin=example.invalid/team/shop " in said["source_repository"]
    assert "secret" not in str(said) and tmp_path.name not in str(said)


def test_an_export_gives_every_incident_its_own_file(store: MemoryStore, tmp_path: Path) -> None:
    """#180: a name with the number in front could be the name of another file."""
    pages = {
        "one": ("PM-003-incident.md", "# PM-001 First incident\n"),
        "two": ("incident.md", "# PM-002 Second incident\n"),
        "three": ("incident.md", "# PM-003 Third incident\n"),
        "four": ("Incident.md", "# PM-004 A file that is the same one on macOS and Windows\n"),
    }
    for folder, (name, text) in pages.items():
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_text(text, encoding="utf-8")
        import_folder(store, tmp_path / folder, NS, "lead")
    out = tmp_path / "out"
    with store._connect() as conn:
        written_paths = export_folder(conn, out, NS)
    exported = files(out)
    assert sorted(exported.values()) == sorted(text for _, text in pages.values())
    assert sorted(path.relative_to(out).as_posix() for path in written_paths) == sorted(exported)
    assert len({name.casefold() for name in exported}) == 4
    assert exported["PM-003-incident.md"].startswith("# PM-001") and exported["incident.md"].startswith("# PM-002")

    # The folder can be written and read again without a second copy of anything.
    with store._connect() as conn:
        export_folder(conn, out, NS)
    assert files(out) == exported
    again = import_folder(store, out, NS, "lead")
    assert len(again["unchanged"]) == 4 and again["added"] == []


def exported(store: MemoryStore, folder: Path) -> dict[str, str]:
    with store._connect() as conn:
        export_folder(conn, folder, NS)
    return files(folder)


def brought_in(store: MemoryStore, folder: Path, pages: dict[str, str]) -> None:
    for name, text in pages.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    assert import_folder(store, folder, NS, "lead")["added"] == sorted(pages)


@pytest.mark.parametrize("order", [("one", "two"), ("two", "one")])
def test_an_export_does_not_need_a_file_and_a_folder_of_one_name(
    store: MemoryStore, tmp_path: Path, order: tuple[str, str]
) -> None:
    """#180: macOS and Windows cannot hold incident.md next to a folder INCIDENT.MD."""
    pages = {"one": {"incident.md": "# First\n"}, "two": {"INCIDENT.MD/details.md": "# Second\n"}}
    for folder in order:
        brought_in(store, tmp_path / folder, pages[folder])
    out = exported(store, tmp_path / "out")
    assert sorted(out.values()) == ["# First\n", "# Second\n"]
    taken = {name.casefold() for name in out}
    assert not taken & {parent.as_posix().casefold() for name in out for parent in Path(name).parents}
    assert exported(store, tmp_path / "out") == out
    assert import_folder(store, tmp_path / "out", NS, "lead")["added"] == []


def test_an_export_can_be_imported_again_without_numbers(store: MemoryStore, tmp_path: Path) -> None:
    """#183: only the text and the name were left, and those do not say that it is the same incident."""
    source, out = tmp_path / "source", tmp_path / "out"
    brought_in(store, source, {"incident.md": "# Incident without a number\n"})
    assert exported(store, out) == {"incident.md": "# Incident without a number\n"}
    assert import_folder(store, out, NS, "lead")["unchanged"] == ["incident.md"]

    # An edit in the exported folder changes that incident, which still belongs to the first folder.
    (out / "incident.md").write_text("# Incident with a cause\n", encoding="utf-8")
    assert import_folder(store, out, NS, "lead")["changed"] == ["incident.md"]
    (source / "incident.md").write_text("# Incident with a cause\n", encoding="utf-8")
    assert import_folder(store, source, NS, "lead")["unchanged"] == ["incident.md"]
    assert exported(store, out) == {"incident.md": "# Incident with a cause\n"}
    assert [item["number"] for item in listed(store).values()] == ["PM-001"]

    # The folder can move, and what is not from this store is new there.
    out.rename(tmp_path / "moved")
    assert import_folder(store, tmp_path / "moved", NS, "lead")["unchanged"] == ["incident.md"]
    assert import_folder(store, tmp_path / "moved", "project:other", "lead")["added"] == ["incident.md"]


@pytest.mark.parametrize("text", ["# Outage\n\nDate: 2026-03-04\n", "# PM-001 Outage\n\nDate: 2026-03-04\n"])
def test_the_same_text_from_two_places_is_two_incidents(store: MemoryStore, tmp_path: Path, text: str) -> None:
    brought_in(store, tmp_path / "one", {"incident.md": text})
    brought_in(store, tmp_path / "two", {"incident.md": text})
    assert list(listed(store)) == ["PM-001", "PM-002"]


def test_one_written_in_amb_can_be_edited_in_the_exported_file(store: MemoryStore, tmp_path: Path) -> None:
    assert not any(import_folder(store, tmp_path, NS, "lead").values())
    assert not (tmp_path / ".amb-postmortems.json").exists()
    written(store, "Wrong port")
    page = tmp_path / "PM-001.md"
    exported(store, tmp_path)
    page.write_text(page.read_text(encoding="utf-8").replace("Wrong port", "Wrong port in CI"), encoding="utf-8")
    assert import_folder(store, tmp_path, NS, "lead")["changed"] == ["PM-001.md"]
    assert {number: item["claim"] for number, item in listed(store).items()} == {"PM-001": "Wrong port in CI"}


def test_an_export_does_not_write_over_a_text_that_amb_never_had(store: MemoryStore, tmp_path: Path) -> None:
    here, other = tmp_path / "here", tmp_path / "other"
    brought_in(store, here, {"a.md": "# A\n"})
    brought_in(store, other, {"b.md": "# B\n"})
    (here / "b.md").write_text("# Mine, not imported\n", encoding="utf-8")
    assert exported(store, here) == {"a.md": "# A\n", "b.md": "# Mine, not imported\n", "PM-002-b.md": "# B\n"}
    assert exported(store, here)["PM-002-b.md"] == "# B\n"

    (here / "a.md").write_text("# A, edited\n", encoding="utf-8")
    before = files(here)
    with pytest.raises(ValueError, match="a.md has changes that AMB does not have"):
        exported(store, here)
    assert files(here) == before


ONE, TWO = "# Leak\n\none\n", "# Leak\n\ntwo\n"

# What the file held at the last import or export, what AMB has now, what is in the file, what an import does,
# and whether an export may write. AMB had one, then two, and three where it moved on. "lost": no notes.
SIDES = [
    ("two", "two", "two", "unchanged", True),
    ("two", "two", "mine", "changed", False),
    ("two", "two", "one", "changed", False),  # #185: an edit back to an old text is an edit.
    ("two", "three", "two", "older", True),  # #185: a file that nobody edited does not undo what is new.
    ("two", "three", "three", "unchanged", True),
    ("two", "three", "mine", "conflict", False),
    ("two", "three", "one", "conflict", False),
    ("lost", "two", "two", "unchanged", True),
    ("lost", "two", "mine", "conflict", False),
    ("lost", "two", "one", "older", False),
    ("lost", "three", "three", "unchanged", True),
    ("lost", "three", "mine", "conflict", False),
    ("lost", "three", "two", "older", False),
]


@pytest.mark.parametrize("first", ["import", "export"])
@pytest.mark.parametrize(
    ("place", "base", "now", "file", "imported", "exports"),
    # Without its notes, nothing says that a file in the exported folder is not a new incident.
    [(place, *sides) for place in ("source", "out") for sides in SIDES if (place, sides[0]) != ("out", "lost")],
)
def test_neither_side_loses_an_edit(
    store: MemoryStore,
    tmp_path: Path,
    first: str,
    place: str,
    base: str,
    now: str,
    file: str,
    imported: str,
    exports: bool,
) -> None:
    def text(name: str) -> str:
        return f"# Leak\n\n{name}\n"

    def change(folder: Path, name: str) -> None:
        (folder / "incident.md").write_text(text(name), encoding="utf-8")
        assert import_folder(store, folder, NS, "lead")["changed"] == ["incident.md"]

    source, other, pages = tmp_path / "source", tmp_path / "other", tmp_path / place
    brought_in(store, source, {"incident.md": text("one")})
    change(source, "two")
    exported(store, pages)
    if now == "three":
        exported(store, other)
        change(other, "three")
    notes = pages / ".amb-postmortems.json"
    if base == "lost":
        notes.unlink()
    (pages / "incident.md").write_text(text(file), encoding="utf-8")
    noted = notes.read_text(encoding="utf-8") if notes.exists() else None

    if first == "export" and not exports:
        with pytest.raises(ValueError, match="has changes that AMB does not have"):
            exported(store, pages)
        assert files(pages) == {"incident.md": text(file)}
    if first == "import" and imported == "conflict":
        with pytest.raises(ValueError, match="Nothing was imported"):
            import_folder(store, pages, NS, "lead")
        assert listed(store)["PM-001"]["body"] == text(now).strip()
        assert import_folder(store, pages, NS, "lead", ["incident.md"])["changed"] == ["incident.md"]
        now = file
    elif first == "import":
        assert import_folder(store, pages, NS, "lead")[imported] == ["incident.md"]
        now = file if imported == "changed" else now
    assert listed(store)["PM-001"]["body"] == text(now).strip()
    if first == "import" or exports:
        assert exported(store, pages) == {"incident.md": text(now)}
        assert import_folder(store, pages, NS, "lead")["unchanged"] == ["incident.md"]
    else:
        assert (notes.read_text(encoding="utf-8") if notes.exists() else None) == noted
    assert list(listed(store)) == ["PM-001"]


@pytest.mark.parametrize("place", ["source", "out"])
def test_an_old_file_that_nobody_edited_is_left_alone(store: MemoryStore, tmp_path: Path, place: str) -> None:
    """#185: importing it put the old text back."""
    source, out = tmp_path / "source", tmp_path / "out"
    brought_in(store, source, {"incident.md": ONE})
    exported(store, out)
    old, new = (tmp_path / place, out if place == "source" else source)
    (new / "incident.md").write_text(TWO, encoding="utf-8")
    assert import_folder(store, new, NS, "lead")["changed"] == ["incident.md"]
    for _ in range(2):
        assert import_folder(store, old, NS, "lead")["older"] == ["incident.md"]
        assert listed(store)["PM-001"]["body"] == TWO.strip()
    assert main(["postmortem", "import", str(old), "--namespace", NS, "--take", "incident.md"]) == 0
    assert listed(store)["PM-001"]["body"] == ONE.strip()
    assert exported(store, new) == {"incident.md": ONE}


def test_an_edit_keeps_what_was_changed_in_amb(store: MemoryStore, folder: Path) -> None:
    """The text says that it is open, so an import of a corrected typo opened it again."""
    page = folder / "2026" / "2026-05-01-stale-cache.md"
    import_folder(store, folder, NS, "lead")
    done = ["--state", "closed", "--cause", "No key", "--prevention", "test_cache"]
    assert main(["postmortem", "update", "PM-013", "--namespace", NS, *done]) == 0
    text = page.read_text(encoding="utf-8")
    page.write_text(text.replace("Cache was", "The cache was"), encoding="utf-8")
    assert import_folder(store, folder, NS, "lead")["changed"] == ["2026/2026-05-01-stale-cache.md"]
    cache = listed(store)["PM-013"]
    assert (cache["claim"], cache["state"], cache["cause"]) == ("The cache was stale", "closed", "No key")

    # A line that is gone from the file is gone from the record. Both sides may not change the same field.
    page.write_text("# The cache was stale\n", encoding="utf-8")
    import_folder(store, folder, NS, "lead")
    assert listed(store)["PM-013"]["applies_to"] is None and listed(store)["PM-013"]["state"] == "closed"
    assert main(["postmortem", "update", "PM-013", "--namespace", NS, "--state", "open"]) == 0
    page.write_text("# The cache was stale\n\nStatus: mitigated\n", encoding="utf-8")
    with pytest.raises(ValueError, match="PM-013"):
        import_folder(store, folder, NS, "lead")


def test_a_file_closes_with_the_cause_that_amb_has(
    store: MemoryStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """#188: the text alone has no cause, so closing it in the file only made it mitigated."""
    page = tmp_path / "source" / "incident.md"

    def edit(text: str) -> str:
        page.write_text(f"# A failed build\n\n{text}\n", encoding="utf-8")
        assert import_folder(store, page.parent, NS, "lead")["changed"] == ["incident.md"]
        return str(listed(store)["PM-001"]["state"])

    brought_in(store, page.parent, {"incident.md": "# A failed build\n\nStatus: open\n"})
    assert edit("Status: closed") == "mitigated"
    assert edit("Status: closed\n\n## Cause\n\nWrong port\n\n## Prevention\n\nA smoke check") == "closed"
    assert edit("Status: closed\n\n## Cause\n\nWrong port") == "mitigated"
    assert edit("Status: open") == "open"
    more = ["--cause", "Wrong port", "--prevention", "A smoke check"]
    assert main(["postmortem", "update", "PM-001", "--namespace", NS, *more]) == 0
    assert edit("Status: closed") == "closed"
    assert listed(store)["PM-001"]["prevention"] == "A smoke check"
    capsys.readouterr()
    assert main(["postmortem", "export", str(page.parent), "--namespace", NS]) == 0
    assert "The state changed" not in capsys.readouterr().out


def test_an_export_from_before_the_release_is_still_known(store: MemoryStore, tmp_path: Path) -> None:
    """#187: main wrote one id for each file before it wrote a list."""
    brought_in(store, tmp_path / "source", {"incident.md": ONE})
    out, notes = tmp_path / "out", tmp_path / "out" / ".amb-postmortems.json"
    exported(store, out)
    now = notes.read_text(encoding="utf-8")
    files_then = {name: ids[0] for name, ids in json.loads(now)["files"].items()}
    notes.write_text(json.dumps({"schema": "amb.postmortem_export.v1", "files": files_then}), encoding="utf-8")
    assert import_folder(store, out, NS, "lead")["unchanged"] == ["incident.md"]
    assert notes.read_text(encoding="utf-8") == now


def test_two_projects_can_share_an_exported_folder(store: MemoryStore, tmp_path: Path) -> None:
    source, out = tmp_path / "source", tmp_path / "out"
    brought_in(store, source, {"incident.md": ONE})
    exported(store, out)
    assert import_folder(store, out, "project:other", "lead")["added"] == ["incident.md"]
    (out / "incident.md").write_text(TWO, encoding="utf-8")
    for namespace in (NS, "project:other"):
        report = import_folder(store, out, namespace, "lead")
        assert (report["changed"], report["added"]) == (["incident.md"], [])


def test_a_folder_that_cannot_be_written_can_be_imported(
    store: MemoryStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "source" / ".amb-postmortems.json").mkdir(parents=True)
    (tmp_path / "source" / "a.md").write_text(ONE, encoding="utf-8")
    assert main(["postmortem", "import", str(tmp_path / "source"), "--namespace", NS]) == 0
    assert "could not be written: .amb-postmortems.json" in capsys.readouterr().out
    with pytest.raises(ValueError, match=r"no such file in .*: b.md"):
        import_folder(store, tmp_path / "source", NS, "lead", ["b.md"])


def test_two_files_that_differ_in_case_stay_two_files(store: MemoryStore, tmp_path: Path) -> None:
    (tmp_path / "a.md").write_text("# Lower\n", encoding="utf-8")
    if (tmp_path / "A.md").exists():
        pytest.skip("this file system ignores case")
    brought_in(store, tmp_path, {"A.md": "# Upper\n", "a.md": "# Lower\n"})
    assert exported(store, tmp_path) == {"A.md": "# Upper\n", "a.md": "# Lower\n"}


def test_a_client_of_a_remote_store_is_not_told_about_the_local_one(
    store: MemoryStore, folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#176: with a remote authority, the store on this machine is an old copy at best."""
    monkeypatch.setattr("agent_mem_bridge.triggers.is_scratch_path", lambda path: False)
    (tmp_path / "shop" / ".git").mkdir(parents=True)
    import_folder(store, folder, NS, "lead")
    store.store(NS, "record_type: open-item\nclaim: Old local task\nexpected_by: 2000-01-01", actor="writer")

    def said(event: str, session: str) -> str:
        payload = {"hook_event_name": event, "session_id": session, "cwd": str(tmp_path / "shop"), "tool_name": "Edit"}
        payload["tool_input"] = {"file_path": str(tmp_path / "shop" / "schema.sql")}  # type: ignore[assignment]
        return json.dumps(run_trigger_hook("claude-code", payload, bridge_home=store.db_path.parent))

    assert "Old local task" in said("SessionStart", "a") and "PM-012" in said("PreToolUse", "a")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_AUTHORITY_URL", "http://127.0.0.1:9/mcp")
    start, edit = said("SessionStart", "b"), said("PreToolUse", "b")
    assert "[amb-trigger]" in start and "[amb-items]" not in start
    assert "[amb-trigger]" in edit and "PM-012" not in edit
