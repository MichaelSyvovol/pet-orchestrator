import json
import subprocess
from pathlib import Path

MANIFEST = ".claude-plugin/plugin.json"
HOOKS = "hooks/hooks.json"


def _load(text):
    return json.loads(text.lstrip("﻿")) if text.strip() else {}


def extract(files):
    skills, agents, commands = set(), set(), set()
    for path in files:
        parts = path.split("/")
        if len(parts) == 3 and parts[0] == "skills" and parts[2] == "SKILL.md":
            skills.add(parts[1])
        elif len(parts) == 2 and parts[1].endswith(".md"):
            if parts[0] == "agents":
                agents.add(parts[1][:-3])
            elif parts[0] == "commands":
                commands.add(parts[1][:-3])
    hooks = set()
    for event, entries in _load(files.get(HOOKS, "")).get("hooks", {}).items():
        for entry in entries:
            hooks.add(f"{event}:{entry.get('matcher', '')}")
    name = _load(files.get(MANIFEST, "")).get("name")
    return {
        "plugin": [name] if name else [],
        "skills": sorted(skills),
        "agents": sorted(agents),
        "commands": sorted(commands),
        "hooks": sorted(hooks),
    }


def at_path(root):
    root = Path(root)
    files = {}
    for p in root.rglob("*"):
        rel = p.relative_to(root).as_posix()
        if rel.startswith(".git/") or not p.is_file():
            continue
        files[rel] = p.read_text(encoding="utf-8") if rel in (MANIFEST, HOOKS) else ""
    return extract(files)


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True, encoding="utf-8").stdout


def at_ref(root, ref, prefix=""):
    """Surface at a git ref; prefix ("plugin/") is the plugin's folder in the repo."""
    names = _git(root, "ls-tree", "-r", "--name-only", ref, *([prefix] if prefix else [])).splitlines()
    return extract({n[len(prefix):]: _git(root, "show", f"{ref}:{n}") if n[len(prefix):] in (MANIFEST, HOOKS) else ""
                    for n in names if n.startswith(prefix)})


def diff(old, new):
    old_items = {(k, v) for k, vs in old.items() for v in vs}
    new_items = {(k, v) for k, vs in new.items() for v in vs}
    if old_items - new_items:
        return "major"
    return "minor" if new_items - old_items else "none"
