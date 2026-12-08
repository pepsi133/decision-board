#!/usr/bin/env python3
"""Check the structure of this plugin repository.

Checks:
- .claude-plugin/plugin.json parses, has name, description and version, and its name is
  decision-board.
- .claude-plugin/marketplace.json parses, has name, owner.name and a plugins list, and lists one
  entry named decision-board with a source. The entry sets no version, because plugin.json wins
  over it and the two would drift.
- Each skills/<name>/SKILL.md has frontmatter with name and description. The name equals the
  folder name and is kebab-case. The description is not empty and has at most 1024 characters.
- Each file under commands/ and agents/ is Markdown with frontmatter. The loader skips every
  other file without a message.
- Each roadmap/{backlog,in-progress,done}/*.md has frontmatter with type, proposed_by and created.

Python 3 standard library only. The frontmatter reader takes `key: value` lines at column 0 and
ignores every other line. It reads structure only: the quality of the text and the behaviour of the
skills are for the tests and for a person.

Usage: python3 scripts/validate-plugin.py [root]
Prints one `path: message` line for each problem. The exit status is 1 when there is a problem.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

PLUGIN_NAME = "decision-board"
KEBAB_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ROADMAP_TYPES = {"plugin"}
KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):\s*(.*)$")


def frontmatter(path: Path) -> dict[str, str] | None:
    """Return the top-level `key: value` pairs of the frontmatter, or None when there is none."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        m = KEY_RE.match(line)
        if m:
            value = m.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            fields[m.group(1)] = value
    return None  # no closing line


def check_manifest(root: Path) -> list[str]:
    rel = ".claude-plugin/plugin.json"
    path = root / rel
    if not path.is_file():
        return [f"{rel}: file not found"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"{rel}: invalid JSON: {exc}"]
    if not isinstance(data, dict):
        return [f"{rel}: top-level JSON value must be an object"]
    out = []
    for key in ("name", "description", "version"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            out.append(f"{rel}: missing or empty required field '{key}'")
    if isinstance(data.get("name"), str) and data["name"] != PLUGIN_NAME:
        out.append(f"{rel}: 'name' is '{data['name']}', must be '{PLUGIN_NAME}'")
    return out


def check_marketplace(root: Path) -> list[str]:
    rel = ".claude-plugin/marketplace.json"
    path = root / rel
    if not path.is_file():
        return [f"{rel}: file not found"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"{rel}: invalid JSON: {exc}"]
    if not isinstance(data, dict):
        return [f"{rel}: top-level JSON value must be an object"]
    out = []
    if not isinstance(data.get("name"), str) or not data["name"].strip():
        out.append(f"{rel}: missing or empty required field 'name'")
    owner = data.get("owner")
    if not isinstance(owner, dict) or not isinstance(owner.get("name"), str) or not owner["name"].strip():
        out.append(f"{rel}: 'owner' must be an object with a non-empty 'name'")
    plugins = data.get("plugins")
    if not isinstance(plugins, list) or not plugins:
        out.append(f"{rel}: 'plugins' must be a non-empty list")
        return out
    entries = [p for p in plugins if isinstance(p, dict) and p.get("name") == PLUGIN_NAME]
    if len(entries) != 1:
        out.append(f"{rel}: 'plugins' must hold exactly one entry named '{PLUGIN_NAME}'")
        return out
    entry = entries[0]
    if not isinstance(entry.get("source"), str) or not entry["source"].strip():
        out.append(f"{rel}: the '{PLUGIN_NAME}' entry has no 'source'")
    if "version" in entry:
        out.append(f"{rel}: the '{PLUGIN_NAME}' entry sets 'version'; leave it to plugin.json")
    return out


def check_skills(root: Path) -> list[str]:
    out = []
    skills = root / "skills"
    dirs = sorted(p for p in skills.iterdir() if p.is_dir()) if skills.is_dir() else []
    if not dirs:
        return ["skills: no skill folder found"]
    for d in dirs:
        rel = f"skills/{d.name}/SKILL.md"
        path = d / "SKILL.md"
        if not KEBAB_RE.match(d.name):
            out.append(f"skills/{d.name}: folder name is not kebab-case")
        if not path.is_file():
            out.append(f"{rel}: file not found")
            continue
        fields = frontmatter(path)
        if fields is None:
            out.append(f"{rel}: no frontmatter, or the frontmatter has no closing '---' line")
            continue
        name = fields.get("name")
        if not name:
            out.append(f"{rel}: frontmatter has no 'name'")
        elif name != d.name:
            out.append(f"{rel}: frontmatter name '{name}' does not match folder '{d.name}'")
        description = fields.get("description")
        if not description:
            out.append(f"{rel}: frontmatter has no 'description', or it is empty")
        elif len(description) > 1024:
            out.append(f"{rel}: 'description' is {len(description)} characters, max is 1024")
    return out


def check_components(root: Path) -> list[str]:
    out = []
    for kind in ("commands", "agents"):
        folder = root / kind
        if not folder.is_dir():
            continue
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            rel = path.relative_to(root).as_posix()
            if path.suffix != ".md":
                out.append(f"{rel}: not a .md file, the loader skips it")
            elif frontmatter(path) is None:
                out.append(f"{rel}: no frontmatter")
    return out


def check_roadmap(root: Path) -> list[str]:
    out = []
    for status in ("backlog", "in-progress", "done"):
        folder = root / "roadmap" / status
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.md")):
            rel = path.relative_to(root).as_posix()
            fields = frontmatter(path)
            if fields is None:
                out.append(f"{rel}: no frontmatter")
                continue
            if fields.get("type") not in ROADMAP_TYPES:
                out.append(f"{rel}: 'type' must be one of {sorted(ROADMAP_TYPES)}")
            if not fields.get("proposed_by"):
                out.append(f"{rel}: frontmatter has no 'proposed_by'")
            if not DATE_RE.match(fields.get("created", "")):
                out.append(f"{rel}: 'created' must be YYYY-MM-DD")
    return out


def main(argv: list[str]) -> int:
    root = Path(argv[1]).resolve() if len(argv) > 1 else Path(__file__).resolve().parent.parent
    problems = check_manifest(root) + check_marketplace(root) + check_skills(root) + check_components(root) + check_roadmap(root)
    for line in problems:
        print(line)
    if problems:
        return 1
    print("ok: manifest, marketplace file, skills and roadmap files pass the structure check")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
