#!/usr/bin/env python3
"""Consistency checks that need no game data (run by CI and by tests/test_check_docs.py).

    check_docs.py [REPO-ROOT]

1. every relative Markdown link and every backticked repository path (scripts/, tools/, config/, docs/, ...) exists;
2. dumps.toml: unique release ids, known statuses, each status defined in docs/status.md, 40-hex SHA-1, a profile per dump
   and a config/<profile>.cfg for the PlayStation releases;
3. the status column of the README release table equals dumps.toml;
4. the launcher manifest (recomplauncher.json): valid, its programs and config exist, input extensions cover every
   platform, setting ids unique, every setting names a declared config.

Prints one line per problem; exit status 1 when there is any.
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

STATUSES = ("planned", "alpha", "beta", "stable")
PATH_ROOTS = ("scripts/", "tools/", "config/", "docs/", "tests/", "sfc/", "gba/", "ps1/", "psp/", ".github/", "packaging/")
# Files that exist only on a developer's machine or in a build, not in a clone.
LOCAL_ONLY = {"config/local.toml"}
SKIP_PATH_CHECK = ("docs/adr/",)  # decisions are history: they may name what a later decision replaced
LINK = re.compile(r"\]\(([^)\s]+)\)")
TICK = re.compile(r"`([^`\n]+)`")


def md_files(root: Path):
    for p in sorted(root.rglob("*.md")):
        rel = p.relative_to(root).as_posix()
        if not rel.startswith(("docs/agents/",)) and "node_modules" not in rel and ".git/" not in rel and not rel.startswith("."):
            yield p


def check_links(root: Path, problems: list[str]) -> None:
    for md in md_files(root):
        rel = md.relative_to(root).as_posix()
        text = md.read_text(encoding="utf-8")
        for target in LINK.findall(text):
            if re.match(r"[a-z]+:", target) or target.startswith("#"):
                continue
            if not (md.parent / target.split("#")[0]).exists():
                problems.append(f"{rel}: broken link ({target})")
        if rel.startswith(SKIP_PATH_CHECK):
            continue
        for tick in TICK.findall(text):
            word = tick.split()[0] if tick.split() else ""
            if not word.startswith(PATH_ROOTS) or any(c in word for c in "*<>{}$|") or word in LOCAL_ONLY:
                continue
            path = word.rstrip(",.;:)")
            if path.endswith("/..."):
                continue
            target = root / path
            if not target.exists() and not (target.parent.is_dir() and any(target.parent.glob(target.name + "*"))):
                problems.append(f"{rel}: `{path}` does not exist")


def check_dumps(root: Path, problems: list[str]) -> dict[str, str]:
    data = tomllib.loads((root / "dumps.toml").read_text(encoding="utf-8"))
    status_doc = (root / "docs" / "status.md").read_text(encoding="utf-8") if (root / "docs" / "status.md").exists() else ""
    ids, statuses = set(), {}
    for rel in data.get("release", []):
        rid = rel["id"]
        if rid in ids:
            problems.append(f"dumps.toml: duplicate release {rid}")
        ids.add(rid)
        statuses[rid] = rel["status"]
        if rel["status"] not in STATUSES:
            problems.append(f"dumps.toml: {rid}: unknown status {rel['status']!r}")
        elif f"`{rel['status']}`" not in status_doc:
            problems.append(f"docs/status.md does not define {rel['status']!r} (used by {rid})")
        if not rel.get("dump"):
            problems.append(f"dumps.toml: {rid} lists no dump")
        for d in rel.get("dump", []):
            if not re.fullmatch(r"[0-9a-f]{40}", d.get("sha1", "")):
                problems.append(f"dumps.toml: {rid}: {d.get('name')}: bad sha1")
            prof = d.get("profile")
            if not prof:
                problems.append(f"dumps.toml: {rid}: {d.get('name')}: no profile")
            elif rel["platform"] in ("playstation", "playstation-portable") and not (root / "config" / f"{prof}.cfg").exists():
                problems.append(f"dumps.toml: {rid}: config/{prof}.cfg does not exist")
    return statuses


def check_readme_table(root: Path, statuses: dict[str, str], problems: list[str]) -> None:
    readme = (root / "README.md").read_text(encoding="utf-8")
    seen = set()
    for line in readme.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and cells and cells[0].strip("`") in statuses:
            rid = cells[0].strip("`")
            seen.add(rid)
            if f"`{statuses[rid]}`" not in line and statuses[rid] not in cells:
                problems.append(f"README.md: {rid} should be {statuses[rid]} (dumps.toml)")
    for rid in statuses:
        if rid not in seen:
            problems.append(f"README.md: release table lacks {rid}")


def check_manifest(root: Path, problems: list[str]) -> None:
    path = root / "packaging" / "recomplauncher.json"
    if not path.exists():
        problems.append("packaging/recomplauncher.json is missing")
        return
    try:
        m = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        problems.append(f"packaging/recomplauncher.json: {e}")
        return
    for key in ("start", "prepare"):
        progs = m.get(key, {}).get("program", [])
        if not any((root / prog).exists() for prog in progs):
            problems.append(f"manifest: none of {key}.program {progs} exists")
    ids = [i["id"] for i in m.get("inputs", [])]
    if len(ids) != len(set(ids)) or not ids:
        problems.append("manifest: input ids must be unique and non-empty")
    exts = {e for i in m.get("inputs", []) for f in i.get("formats", []) for e in f.get("extensions", [])}
    for need in ("sfc", "gba", "cue", "iso"):
        if need not in exts:
            problems.append(f"manifest: no input accepts .{need}")
    configs = {c["id"] for c in m.get("config", [])}
    sids = [s["id"] for s in m.get("settings", [])]
    if len(sids) != len(set(sids)):
        problems.append("manifest: duplicate setting ids")
    for s in m.get("settings", []):
        controls = sum(k in s for k in ("choices", "slider", "bindings", "text"))
        if controls != 1:
            problems.append(f"manifest: setting {s['id']} needs exactly one control")
        if s.get("in", "main") != "args" and s.get("in", "main") not in configs:
            problems.append(f"manifest: setting {s['id']} uses an undeclared config")


def check(root: Path) -> list[str]:
    problems: list[str] = []
    check_links(root, problems)
    statuses = check_dumps(root, problems)
    check_readme_table(root, statuses, problems)
    check_manifest(root, problems)
    return problems


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1]
    problems = check(root)
    for p in problems:
        print(p)
    print(f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
