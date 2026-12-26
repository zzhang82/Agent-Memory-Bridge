"""Find agent rules that no longer match the repository.

``agent-memory-bridge scan`` reads the instruction files coding agents load
(CLAUDE.md, AGENTS.md, GEMINI.md, Cursor and Copilot rules) and reports, with
``file:line``:

- paths a rule names that do not exist in the repository,
- package-manager commands that do not match the lockfile next to them,
- ``npm run``/``make`` targets that are not defined,
- the same rule worded differently in two files, which usually means one copy
  was updated and the other was not,
- rules that state a decision which was replaced, when this machine has the
  project's AMB store.

It changes nothing. It needs no AMB store, no account and no network.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .replaced_rules import NEGATION_RE as _NEGATION_RE
from .replaced_rules import Replaced, load_replaced, old_rules

RULE_FILE_NAMES = frozenset(
    {"CLAUDE.md", "AGENTS.md", "GEMINI.md", ".cursorrules", ".windsurfrules", ".clinerules", "copilot-instructions.md"}
)
SKIP_DIRS = frozenset(
    {".git", "node_modules", "vendor", "dist", "build", ".venv", "venv", "__pycache__", ".next", "target", ".tox"}
)
JS_LOCKFILES = {
    "package-lock.json": "npm",
    "yarn.lock": "yarn",
    "pnpm-lock.yaml": "pnpm",
    "bun.lock": "bun",
    "bun.lockb": "bun",
}
PY_LOCKFILES = {"uv.lock": "uv", "poetry.lock": "poetry", "Pipfile.lock": "pipenv"}
PACKAGE_MANAGER_BUILTINS = frozenset(
    {
        "add", "audit", "bin", "cache", "ci", "config", "create", "dedupe", "dlx", "env", "exec", "fetch", "i",
        "import", "info", "init", "install", "link", "list", "ls", "outdated", "pack", "patch", "prune", "publish",
        "rebuild", "remove", "rm", "run", "setup", "store", "un", "uninstall", "unlink", "up", "update", "upgrade",
        "version", "why", "workspace", "workspaces", "x",
    }
)  # fmt: skip
# Subcommands that act on the project's own dependencies; `npm view` or `npm publish` do not.
PROJECT_COMMANDS = frozenset(
    {
        "install",
        "i",
        "ci",
        "add",
        "run",
        "test",
        "start",
        "exec",
        "x",
        "dlx",
        "remove",
        "rm",
        "uninstall",
        "update",
        "up",
    }
)
KNOWN_BINARIES = frozenset(
    {"tsc", "tsx", "eslint", "prettier", "biome", "vitest", "jest", "next", "vite", "turbo", "tsup", "playwright", "nx"}
)
SIMILAR_RULE_MIN = 0.82

_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s#]+)(?:#[^)]*)?\)")
_CODE_RE = re.compile(r"`([^`\s]+)`")
_CODE_SPAN_RE = re.compile(r"`([^`]+)`")
_EXTENSION_RE = re.compile(
    r"\.(md|mdc|py|ts|tsx|js|jsx|mjs|cjs|json|ya?ml|toml|sh|go|rs|java|kt|rb|sql|txt|lock|cfg|ini|css|scss|html)$"
)
_JS_COMMAND_RE = re.compile(r"(?<![\w./-])(npm|yarn|pnpm|bun)\s+([a-z][\w:.-]*)((?:\s+[^\s`|;&]+)*)")
_PY_COMMAND_RE = re.compile(r"(?<![\w./-])(poetry|uv|pipenv)\s+(run|sync|add|install|lock|shell|pip)\b")
_MAKE_RE = re.compile(r"(?<![\w./-])make\s+([A-Za-z][\w.-]*)")
_BULLET_RE = re.compile(r"^\s{0,3}(?:[-*+]|\d+[.)])\s+(?P<text>.+)$")
_WORKSPACE_FLAG_RE = re.compile(r"(?:^|\s)(-r|--recursive|--filter|-F|-C|--dir|--prefix|-w|--workspace)\b")


@dataclass(frozen=True, slots=True)
class Finding:
    kind: str
    file: str
    line: int
    detail: str
    text: str
    suggestion: str = ""
    other_file: str = ""
    other_line: int = 0
    other_text: str = ""
    current_id: str = ""


@dataclass(frozen=True, slots=True)
class _Line:
    number: int
    text: str
    negated: bool
    in_fence: bool
    paragraph: int

    def commands(self) -> list[str]:
        """Shell text on this line: the whole line inside a code block, else only its `code spans`."""
        return [self.text] if self.in_fence else _CODE_SPAN_RE.findall(self.text)


def find_rule_files(root: Path) -> list[Path]:
    """Instruction files agents load, one per real file (symlinked copies count once)."""
    found: list[Path] = []
    seen: set[Path] = set()
    for directory, subdirs, files in os.walk(root):
        subdirs[:] = sorted(d for d in subdirs if d not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(directory) / name
            is_cursor_rule = name.endswith(".mdc") and ".cursor" in path.parts
            if name not in RULE_FILE_NAMES and not is_cursor_rule:
                continue
            real = path.resolve()
            if real in seen or not real.is_file():
                continue
            seen.add(real)
            found.append(path)
    return found


def repository_paths(root: Path) -> set[str]:
    """Relative paths of files and directories (with a trailing slash), tracked by git when it is a git repo."""
    files = _git_files(root)
    if files is None:
        files = []
        for directory, subdirs, names in os.walk(root):
            subdirs[:] = [d for d in subdirs if d not in SKIP_DIRS]
            rel = Path(directory).relative_to(root)
            files.extend((rel / name).as_posix() for name in names)
    paths: set[str] = set()
    for file in files:
        paths.add(file)
        parts = file.split("/")
        for index in range(1, len(parts)):
            paths.add("/".join(parts[:index]) + "/")
    return paths


def scan_repository(root: Path, replaced: Mapping[tuple[str, ...], Replaced] | None = None) -> dict[str, Any]:
    """``replaced`` holds the decisions that no longer hold; without it only the files are compared."""

    root = root.resolve()
    rule_files = find_rule_files(root)
    paths = repository_paths(root)
    findings: list[Finding] = []
    bullets: list[tuple[str, int, str]] = []
    for rule_file in rule_files:
        relative = rule_file.relative_to(root).as_posix()
        lines = _read_rule_lines(rule_file)
        if replaced:
            findings.extend(
                Finding(
                    kind="replaced_decision",
                    file=relative,
                    line=rule.line,
                    detail=f"The current decision is: {rule.replaced.current}",
                    text=rule.text,
                    current_id=rule.replaced.current_id,
                )
                for rule in old_rules(rule_file.read_text(encoding="utf-8", errors="replace"), replaced)
            )
        findings.extend(_missing_paths(root, rule_file, relative, lines, paths))
        findings.extend(_package_manager_mismatches(root, rule_file, relative, lines))
        findings.extend(_missing_targets(root, rule_file, relative, lines))
        bullets.extend(
            (relative, line.number, match.group("text").strip())
            for line in lines
            if (match := _BULLET_RE.match(line.text))
        )
    findings.extend(_diverging_rules(bullets))
    return {
        "root": str(root),
        "rule_files": [path.relative_to(root).as_posix() for path in rule_files],
        "findings": [asdict(finding) for finding in findings],
    }


def _read_rule_lines(path: Path) -> list[_Line]:
    lines: list[_Line] = []
    in_fence = False
    heading_negated = False
    paragraph = 0
    for number, text in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        stripped = text.strip()
        if not stripped:
            paragraph += 1
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if not in_fence and stripped.startswith("#"):
            heading_negated = bool(_NEGATION_RE.search(stripped))
            paragraph += 1
            continue
        negated = heading_negated or bool(_NEGATION_RE.search(text))
        lines.append(_Line(number, text, negated, in_fence, paragraph))
    return lines


def _missing_paths(root: Path, rule_file: Path, relative: str, lines: list[_Line], paths: set[str]) -> list[Finding]:
    findings: list[Finding] = []
    base = rule_file.parent.relative_to(root).as_posix()
    external = _paragraphs_about_other_repositories(lines, paths)
    candidates: list[tuple[_Line, str]] = []
    for line in lines:
        if line.in_fence or line.negated or line.paragraph in external:
            continue
        targets = {t for t in _LINK_RE.findall(line.text) if not t.startswith(("http:", "https:", "mailto:", "#"))}
        targets |= {t for t in _CODE_RE.findall(line.text) if _looks_like_path(t)}
        for target in sorted(targets):
            target = target.rstrip(".:,")
            if not target or target.startswith(("../", "/", "~")) or "://" in target or "..." in target:
                continue
            if _path_exists(target, base, paths) or _is_convention_or_placeholder(target):
                continue
            candidates.append((line, target))
    ignored = _git_ignored(root, [_from_root(base, target) for _, target in candidates])
    for line, target in candidates:
        if _from_root(base, target) in ignored:
            continue  # build output such as dist/ is named in rules but never committed
        findings.append(
            Finding(
                kind="missing_path",
                file=relative,
                line=line.number,
                detail=f"`{target}` does not exist in the repository.",
                text=line.text.strip(),
                suggestion=_closest_path(target, paths),
            )
        )
    return findings


def _looks_like_path(token: str) -> bool:
    if "/" not in token or any(char in token for char in "*<>{}$|[]()=,;@#"):
        return False
    if token.startswith(("http", "-", "~")) or "://" in token:
        return False
    return token.endswith("/") or bool(_EXTENSION_RE.search(token))


def _from_root(base: str, target: str) -> str:
    cleaned = target.removeprefix("./")
    return cleaned if base == "." else f"{base}/{cleaned}"


def _paragraphs_about_other_repositories(lines: list[_Line], paths: set[str]) -> set[int]:
    """Paragraphs that point at another repository, whose paths cannot be checked here."""
    external: set[int] = set()
    for line in lines:
        mentions_url = re.search(r"github\.com/[\w.-]+/[\w.-]+", line.text)
        named = [
            token
            for token in _CODE_RE.findall(line.text)
            if re.fullmatch(r"[\w.-]+/[\w.-]+", token)
            and not _EXTENSION_RE.search(token)
            and token not in paths
            and f"{token}/" not in paths
        ]
        if mentions_url or named:
            external.add(line.paragraph)
    return external


def _git_ignored(root: Path, relative_paths: list[str]) -> set[str]:
    if not relative_paths:
        return set()
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["git", "-C", str(root), "check-ignore", "--no-index", "--stdin"],
            input="\n".join(relative_paths).encode("utf-8"),
            capture_output=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    ignored = set(result.stdout.decode("utf-8", errors="replace").splitlines())
    return ignored | {path.rstrip("/") for path in ignored} | {f"{path}/" for path in ignored}


def _is_convention_or_placeholder(target: str) -> bool:
    """Paths a rule uses as a pattern, not a reference to one file.

    Hidden folders (``.cache/``) are usually created at run time, ``_components/``
    names a folder convention, and ``upgrade-vA-B-to-vX-Y.md`` is a template.
    """
    first = target.removeprefix("./").split("/")[0]
    if first.startswith((".", "_")):
        return True
    return bool(re.search(r"(?<![A-Za-z])v?[A-Z]-[A-Z](?![A-Za-z])|\b(?:example|your|my)[-_]", target))


def _path_exists(target: str, base: str, paths: set[str]) -> bool:
    cleaned = target[2:] if target.startswith("./") else target
    bare = cleaned.rstrip("/")
    candidates = {bare, f"{base}/{bare}" if base != "." else bare}
    for candidate in candidates:
        if candidate in paths or f"{candidate}/" in paths:
            return True
    # Rules often name a path relative to a package folder ("src/app/" inside frontend/).
    suffix = "/" + bare
    return any(path.rstrip("/").endswith(suffix) for path in paths)


def _closest_path(target: str, paths: set[str]) -> str:
    """The existing path a moved or renamed reference most likely means, or "" when unsure."""
    bare = target.rstrip("/")
    name = bare.rsplit("/", 1)[-1]
    is_dir = target.endswith("/")
    pool = [path for path in paths if path.endswith("/") == is_dir]

    def path_score(path: str) -> float:
        return difflib.SequenceMatcher(None, bare, path.rstrip("/")).ratio()

    same_name = [path for path in pool if path.rstrip("/").rsplit("/", 1)[-1] == name]
    if same_name:
        best = max(same_name, key=path_score)
        return best if path_score(best) >= 0.65 else ""
    suffix = Path(name).suffix
    names: dict[str, list[str]] = {}
    for path in pool:
        candidate = path.rstrip("/").rsplit("/", 1)[-1]
        if Path(candidate).suffix == suffix:
            names.setdefault(candidate, []).append(path)
    close = difflib.get_close_matches(name, list(names), n=1, cutoff=0.85)
    if not close:
        return ""
    best = max(names[close[0]], key=path_score)
    return best if path_score(best) >= 0.65 else ""


def _package_manager_mismatches(root: Path, rule_file: Path, relative: str, lines: list[_Line]) -> list[Finding]:
    js_lock = _nearest_lockfile(root, rule_file.parent, JS_LOCKFILES)
    py_lock = _nearest_lockfile(root, rule_file.parent, PY_LOCKFILES)
    findings: list[Finding] = []
    for line in lines:
        if line.negated:
            continue
        mentioned: list[tuple[str, dict[str, str], tuple[str, str] | None]] = []
        for command in line.commands():
            mentioned += [
                (m.group(1), JS_LOCKFILES, js_lock)
                for m in _JS_COMMAND_RE.finditer(command)
                if m.group(2) in PROJECT_COMMANDS and not re.search(r"\s(-g|--global)\b", m.group(0))
            ]
            mentioned += [(m.group(1), PY_LOCKFILES, py_lock) for m in _PY_COMMAND_RE.finditer(command)]
        reported: set[str] = set()
        for manager, lockfiles, lock in mentioned:
            if lock is None or lock[1] == manager or manager in reported:
                continue
            if any(
                _has_lockfile(root, rule_file.parent, name) for name, owner in lockfiles.items() if owner == manager
            ):
                continue
            reported.add(manager)
            findings.append(
                Finding(
                    kind="package_manager_mismatch",
                    file=relative,
                    line=line.number,
                    detail=f"Says `{manager}`, but the project is locked with {lock[1]} (`{lock[0]}`).",
                    text=line.text.strip(),
                )
            )
    return findings


def _nearest_lockfile(root: Path, start: Path, lockfiles: dict[str, str]) -> tuple[str, str] | None:
    for directory in _up_to_root(root, start):
        for name, manager in lockfiles.items():
            if (directory / name).is_file():
                return (directory / name).relative_to(root).as_posix(), manager
    return None


def _has_lockfile(root: Path, start: Path, name: str) -> bool:
    return any((directory / name).is_file() for directory in _up_to_root(root, start))


def _missing_targets(root: Path, rule_file: Path, relative: str, lines: list[_Line]) -> list[Finding]:
    package = _nearest_file(root, rule_file.parent, "package.json")
    makefile = _nearest_file(root, rule_file.parent, "Makefile")
    scripts = _package_scripts(root, package) if package else None
    binaries = _package_binaries(root, package) if package else set()
    targets = _make_targets(makefile) if makefile else None
    findings: list[Finding] = []
    for line in lines:
        if line.negated:
            continue
        commands = " ; ".join(line.commands())
        if scripts is not None and package is not None:
            for match in _JS_COMMAND_RE.finditer(commands):
                script = _script_name(match)
                implicit = match.group(2) != "run"
                if script and script not in scripts and not (implicit and script in binaries):
                    findings.append(
                        Finding(
                            kind="missing_script",
                            file=relative,
                            line=line.number,
                            detail=f"`{script}` is not a script in `{package.relative_to(root).as_posix()}`.",
                            text=line.text.strip(),
                            suggestion=_closest_name(script, scripts),
                        )
                    )
        if targets is not None and makefile is not None:
            for match in _MAKE_RE.finditer(commands):
                target = match.group(1)
                if target not in targets:
                    findings.append(
                        Finding(
                            kind="missing_make_target",
                            file=relative,
                            line=line.number,
                            detail=f"`make {target}` is not a target in `{makefile.relative_to(root).as_posix()}`.",
                            text=line.text.strip(),
                            suggestion=_closest_name(target, targets),
                        )
                    )
    return findings


def _script_name(match: re.Match[str]) -> str | None:
    manager, command, rest = match.group(1), match.group(2), match.group(3) or ""
    if _WORKSPACE_FLAG_RE.search(rest):
        return None
    if command == "run":
        first = rest.split()[0] if rest.split() else ""
        return first if first and not first.startswith("-") else None
    if manager in {"pnpm", "yarn", "bun"} and command not in PACKAGE_MANAGER_BUILTINS:
        return command if manager != "bun" else None
    return None


def _package_scripts(root: Path, package: Path) -> set[str]:
    """Scripts in the nearest package.json, plus those of workspace packages for a monorepo root."""
    scripts = set(_read_scripts(package))
    data = _read_json(package)
    if data.get("workspaces") or (package.parent / "pnpm-workspace.yaml").is_file():
        for directory, subdirs, files in os.walk(package.parent):
            subdirs[:] = [d for d in subdirs if d not in SKIP_DIRS]
            if "package.json" in files and Path(directory) != package.parent:
                scripts |= _read_scripts(Path(directory) / "package.json")
    return scripts


def _package_binaries(root: Path, package: Path) -> set[str]:
    """Names `pnpm <name>` can run without a script: dependencies and common tool binaries."""
    names = set(KNOWN_BINARIES)
    packages = [package]
    if (package.parent / "pnpm-workspace.yaml").is_file() or _read_json(package).get("workspaces"):
        for directory, subdirs, files in os.walk(package.parent):
            subdirs[:] = [d for d in subdirs if d not in SKIP_DIRS]
            if "package.json" in files:
                packages.append(Path(directory) / "package.json")
    for path in packages:
        data = _read_json(path)
        for field in ("dependencies", "devDependencies", "optionalDependencies"):
            deps = data.get(field)
            if isinstance(deps, dict):
                names |= {name.rsplit("/", 1)[-1] for name in deps}
    return names


def _read_scripts(package: Path) -> set[str]:
    scripts = _read_json(package).get("scripts")
    return set(scripts) if isinstance(scripts, dict) else set()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _make_targets(makefile: Path) -> set[str] | None:
    text = makefile.read_text(encoding="utf-8", errors="replace")
    if re.search(r"^-?include\s", text, re.M):
        return None  # targets may come from included files
    targets = set(re.findall(r"^([A-Za-z0-9][\w.-]*)\s*:(?!=)", text, re.M))
    for line in re.findall(r"^\.PHONY\s*:(.*)$", text, re.M):
        targets |= set(line.split())
    return targets


def _closest_name(name: str, names: Iterable[str]) -> str:
    close = difflib.get_close_matches(name, sorted(names), n=1, cutoff=0.6)
    return close[0] if close else ""


def _nearest_file(root: Path, start: Path, name: str) -> Path | None:
    for directory in _up_to_root(root, start):
        if (directory / name).is_file():
            return directory / name
    return None


def _up_to_root(root: Path, start: Path) -> list[Path]:
    directories = []
    current = start.resolve()
    while True:
        directories.append(current)
        if current == root or root not in current.parents:
            break
        current = current.parent
    return directories


def _diverging_rules(bullets: list[tuple[str, int, str]]) -> list[Finding]:
    """The same rule twice for one folder, with a different number or the opposite polarity.

    Files in different folders may set different rules on purpose (a sub-package
    with its own line length), so only files that apply to the same folder are
    compared: CLAUDE.md, AGENTS.md and .cursor/rules side by side.
    """
    findings: list[Finding] = []
    normalized = [(file, line, text, _normalize(text)) for file, line, text in bullets if len(text) >= 20]
    for index, (file, line, text, norm) in enumerate(normalized):
        for other_file, other_line, other_text, other_norm in normalized[index + 1 :]:
            if other_file == file or norm == other_norm or _scope(file) != _scope(other_file):
                continue
            if difflib.SequenceMatcher(None, norm, other_norm).ratio() < SIMILAR_RULE_MIN:
                continue
            if not _differs_in_value(norm, other_norm):
                continue
            findings.append(
                Finding(
                    kind="diverging_rule",
                    file=file,
                    line=line,
                    detail="Two files give this rule different values.",
                    text=text,
                    other_file=other_file,
                    other_line=other_line,
                    other_text=other_text,
                )
            )
    return findings


def _scope(relative: str) -> str:
    parts = relative.split("/")
    if ".cursor" in parts:
        parts = parts[: parts.index(".cursor")]
    elif parts[-2:-1] == [".github"]:
        parts = parts[:-2]
    else:
        parts = parts[:-1]
    return "/".join(parts)


def _differs_in_value(left: str, right: str) -> bool:
    left_words, right_words = left.split(), right.split()
    changed: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, left_words, right_words).get_opcodes():
        if tag != "equal":
            changed += left_words[i1:i2] + right_words[j1:j2]
    if any(re.search(r"\d", word) for word in changed):
        return True
    return bool(_NEGATION_RE.search(left)) != bool(_NEGATION_RE.search(right))


def _normalize(text: str) -> str:
    return " ".join(re.sub(r"[*_`]", "", text).lower().split())


def _git_files(root: Path) -> list[str] | None:
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return [path for path in result.stdout.decode("utf-8", errors="replace").split("\0") if path]


SECTION_TITLES = {
    "replaced_decision": "States a decision that was replaced",
    "missing_path": "Points to a file or folder that does not exist",
    "package_manager_mismatch": "Names a package manager the project does not use",
    "missing_script": "Runs a script that is not defined",
    "missing_make_target": "Runs a make target that is not defined",
    "diverging_rule": "Same rule, different wording in two files",
}


def render_scan(report: dict[str, Any]) -> str:
    findings = report["findings"]
    files = report["rule_files"]
    if not files:
        return "No agent rule files found (CLAUDE.md, AGENTS.md, GEMINI.md, Cursor or Copilot rules)."
    lines = [
        f"Scanned {len(files)} rule file{'s' if len(files) != 1 else ''}: {len(findings)} finding{'s' if len(findings) != 1 else ''}."
    ]
    for kind, title in SECTION_TITLES.items():
        group = [finding for finding in findings if finding["kind"] == kind]
        if not group:
            continue
        lines += ["", f"{title} ({len(group)})"]
        for finding in group:
            lines.append(f"  {finding['file']}:{finding['line']}  {finding['detail']}")
            if kind == "replaced_decision":
                lines.append(f"      the file says: {finding['text']}")
            if finding["suggestion"]:
                lines.append(f"      closest match: {finding['suggestion']}")
            if finding["other_file"]:
                lines.append(f"      {finding['file']}:{finding['line']}  {finding['text']}")
                lines.append(f"      {finding['other_file']}:{finding['other_line']}  {finding['other_text']}")
    if findings and all(finding["kind"] == "replaced_decision" for finding in findings):
        lines += ["", "Change the file. The current decisions are already saved."]
    elif findings:
        lines += [
            "",
            "Fix the file, or record the current rule once with `agent-memory-bridge decisions import`",
            "so every agent reads one version.",
        ]
    return "\n".join(lines)


def run_scan(args: argparse.Namespace) -> int:
    root = Path(args.path).expanduser()
    if not root.is_dir():
        print(f"scan: {root} is not a directory", file=sys.stderr)
        return 2
    try:
        replaced = load_replaced(root.resolve())
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"scan: the memory store was not read ({exc}), so only the files are compared", file=sys.stderr)
        replaced = {}
    report = scan_repository(root, replaced)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_scan(report))
    return 1 if args.fail_on_findings and report["findings"] else 0


def add_scan_parser(subparsers: Any) -> None:
    parser = subparsers.add_parser(
        "scan",
        help="Find rules in CLAUDE.md, AGENTS.md and other agent files that no longer match the repo.",
    )
    parser.add_argument("path", nargs="?", default=".", help="Repository folder to scan (default: here).")
    parser.add_argument("--json", action="store_true", help="Print the findings as JSON.")
    parser.add_argument(
        "--fail-on-findings", action="store_true", help="Exit with status 1 when anything is found (for CI)."
    )
