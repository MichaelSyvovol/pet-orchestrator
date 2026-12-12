"""SemVer parsing and Conventional Commit title classification (stdlib only)."""
import re

BUMPS = ("none", "patch", "minor", "major")

_NUM = r"(0|[1-9]\d*)"
_PRE_ID = r"(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)"
_SEMVER = re.compile(rf"^v?{_NUM}\.{_NUM}\.{_NUM}(?:-({_PRE_ID}(?:\.{_PRE_ID})*))?"
                     r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$")
_TITLE = re.compile(r"^(\w+)(\([^)]*\))?(!)?: \S")
_BREAKING = re.compile(r"^BREAKING[ -]CHANGE:", re.MULTILINE)
_TAG = re.compile(r"(?:^|-)v(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)$")


def parse(v):
    m = _SEMVER.match(v)
    if not m:
        raise ValueError(f"not a SemVer version: {v!r}")
    return int(m[1]), int(m[2]), int(m[3]), m[4] or ""


def _key(v):
    major, minor, patch, pre = parse(v)
    if not pre:
        return (major, minor, patch, 1, ())
    # numeric identifiers sort below alphanumeric ones, per SemVer 2.0.0
    ids = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
    return (major, minor, patch, 0, ids)


def newer(a, b):
    return _key(a) > _key(b)


def title_bump(title, body=""):
    m = _TITLE.match(title)
    if not m:
        return None
    if m[3] or _BREAKING.search(body):
        return "major"
    return {"feat": "minor", "fix": "patch", "perf": "patch"}.get(m[1], "none")


def effective(bump, current):
    return "minor" if bump == "major" and parse(current)[0] == 0 else bump


def tag_version(tag):
    m = _TAG.search(tag)
    return m[1] if m else None
