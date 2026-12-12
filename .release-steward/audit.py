"""Deterministic release audit: read-only, stdlib only, runs locally and in CI."""
import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import surface
import versions

PLUGIN_JSON = ".claude-plugin/plugin.json"
MANIFEST = ".release-please-manifest.json"


@dataclass
class Finding:
    level: str
    code: str
    message: str


def _git(root, *args):
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              encoding="utf-8")
    except OSError:
        return None


def _json(path):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}


def _pyproject_version(path):
    text = path.read_text(encoding="utf-8-sig")
    try:
        import tomllib
    except ImportError:
        # shortcut: first `version =` after [project], no multi-line strings; drop on 3.11+ only
        m = re.search(r'^\[project\]\s*$(?:(?!^\[).)*?^version\s*=\s*["\']([^"\']+)["\']', text,
                      re.MULTILINE | re.DOTALL)
        return m[1] if m else None
    return tomllib.loads(text).get("project", {}).get("version")


def _declared_versions(pkg):
    """(file, version) pairs found under one package directory."""
    out = []
    plugin_json = _json(pkg / PLUGIN_JSON)
    if v := plugin_json.get("version"):
        out.append((PLUGIN_JSON, v))
    name = plugin_json.get("name")
    for plugin in _json(pkg / ".claude-plugin/marketplace.json").get("plugins", []):
        if plugin.get("version") and (name is None or plugin.get("name") == name):
            out.append((".claude-plugin/marketplace.json", plugin["version"]))
    v = _json(pkg / "package.json").get("version")
    if v:
        out.append(("package.json", v))
    if (pkg / "pyproject.toml").is_file() and (v := _pyproject_version(pkg / "pyproject.toml")):
        out.append(("pyproject.toml", v))
    return out


def _extra_versions(pkg, entry):
    """(file, version) for the package's release-please extra-files that carry $.version."""
    out = []
    for f in entry.get("extra-files", []):
        if isinstance(f, dict) and f.get("type") == "json" and f.get("jsonpath") == "$.version" \
                and f.get("path") != PLUGIN_JSON and (v := _json(pkg / f["path"]).get("version")):
            out.append((f["path"], v))
    return out


def _plugin_dir(cfg):
    """Folder of the plugin whose plugin.json release-please updates; the root by default."""
    for f in cfg.get(".", {}).get("extra-files", []):
        path = f.get("path", "") if isinstance(f, dict) else ""
        if path.endswith("/" + PLUGIN_JSON):
            return path[:-len(PLUGIN_JSON)]
    return ""


def _tags(root):
    r = _git(root, "tag", "--sort=creatordate")
    if r is None or r.returncode:
        return []
    return r.stdout.split()


def _tag_prefix(pkg):
    return f"{pkg.get('component', '')}{pkg.get('tag-separator', '-')}" if pkg.get("include-component-in-tag") else ""


def _own_tags(tags, prefix):
    """(tag, version) for tags named {prefix}v{X.Y.Z}; prefix None accepts any prefix."""
    out = []
    for tag in tags:
        v = versions.tag_version(tag)
        if v is None or (prefix is not None and tag != f"{prefix}v{v}"):
            continue
        try:
            versions.parse(v)
        except ValueError:
            continue
        out.append((tag, v))
    return out


def _check_tags(add, root, path, current, tags):
    latest = tags[0][1]
    for _, v in tags[1:]:
        if versions.newer(v, latest):
            latest = v
    # The manifest may lead the tag: CI audits main before release-please tags the merged release PR.
    try:
        if versions.newer(latest, current):
            add("fail", "tag-mismatch", f"{path}: latest tag is {latest}, newer than manifest {current}")
    except ValueError:
        pass
    last = {}
    for tag, v in tags:
        major, minor, *_ = versions.parse(v)
        line = (tag[:-len(v)], major, minor)
        if line in last and not versions.newer(v, last[line][1]):
            add("fail", "tag-order", f"{tag} was created after {last[line][0]} but is not newer")
        last[line] = (tag, v)
    changelog = root / path / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8-sig").replace("\r\n", "\n") if changelog.is_file() else ""
    if not re.search(rf"^##\s+\[?{re.escape(current)}\]?(?![0-9A-Za-z.+-])", text, re.MULTILINE):
        add("fail", "changelog-missing", f"{path}/CHANGELOG.md has no heading for {current}")


def _current(manifest):
    if "." in manifest:
        return ".", manifest["."]
    return next(iter(manifest.items())) if len(manifest) == 1 else None


def run_checks(root, pr_title=None, pr_body="", base_ref=None, plugin_version=None):
    root = Path(root)
    out = []
    add = lambda level, code, msg: out.append(Finding(level, code, msg))

    manifest = _json(root / MANIFEST)
    cfg = _json(root / "release-please-config.json").get("packages", {})
    for path, expected in manifest.items():
        for name, found in _declared_versions(root / path) + _extra_versions(root / path, cfg.get(path, {})):
            if found != expected:
                add("fail", "manifest-mismatch",
                    f"{path}: {name} is {found}, manifest says {expected}")

    current = (_current(manifest) or (None, None))[1]
    tags = _tags(root)
    plugin_dir = _plugin_dir(cfg)
    # Without a config only a single package can own the tags, whatever their prefix.
    prefixes = ({p: _tag_prefix(cfg.get(p, {})) for p in manifest} if cfg
                else {p: None for p in manifest} if len(manifest) == 1 else {})
    for path, prefix in prefixes.items():
        if own := _own_tags(tags, prefix):
            _check_tags(add, root, path, manifest[path], own)

    tag_names = set(tags)
    for path, pkg in cfg.items():
        ver = pkg.get("release-as")
        if ver and f"{_tag_prefix(pkg)}v{ver}" in tag_names:
            add("fail", "release-as-stale",
                f"{path}: release-as {ver} is already released; remove release-as in a follow-up PR")

    title = versions.title_bump(pr_title, pr_body) if pr_title is not None else None
    if pr_title is not None and title is None:
        add("fail", "title-format", f"PR title is not a Conventional Commit: {pr_title!r}")

    if base_ref and base_ref.startswith("-"):
        add("fail", "base-ref-missing", f"base ref {base_ref!r} starts with '-', so it is not a ref name")
    elif base_ref and ((r := _git(root, "rev-parse", "--verify", "-q", f"{base_ref}^{{commit}}")) is None
                       or r.returncode):
        add("fail", "base-ref-missing",
            f"base ref {base_ref!r} not found (shallow clone? fetch it first)")
    elif (root / plugin_dir / PLUGIN_JSON).is_file():
        if title and base_ref:
            detected = versions.effective(
                surface.diff(surface.at_ref(root, base_ref, plugin_dir), surface.at_path(root / plugin_dir)),
                current or _json(root / plugin_dir / PLUGIN_JSON).get("version") or "0.0.0")
            if versions.BUMPS.index(detected) > versions.BUMPS.index(title):
                add("fail", "bump-too-small",
                    f"surface change needs {detected}, PR title gives {title}")
    else:
        add("unverified", "no-detector", "no API detector ran for this project type")

    vendored = root / ".release-steward/VERSION"
    if plugin_version and vendored.is_file():
        old = vendored.read_text(encoding="utf-8").strip()
        try:
            stale = old == "unversioned" or versions.newer(plugin_version, old)
        except ValueError:
            stale = False
        if stale:
            add("warn", "vendored-stale", f"vendored scripts are {old}, plugin is {plugin_version}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--pr-title")
    ap.add_argument("--pr-body", default="")
    ap.add_argument("--base-ref")
    ap.add_argument("--plugin-version")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="accepted; the audit never writes")
    a = ap.parse_args(argv)
    found = run_checks(a.root, a.pr_title, a.pr_body, a.base_ref, a.plugin_version)
    if a.json:
        print(json.dumps([asdict(f) for f in found]))
    else:
        for f in found:
            print(f"{f.level.upper()} {f.code}: {f.message}")
        if not found:
            print("OK")
    return 1 if any(f.level == "fail" for f in found) else 0


if __name__ == "__main__":
    sys.exit(main())
