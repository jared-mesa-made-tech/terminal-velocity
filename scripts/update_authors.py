"""Write AUTHORS.md from the git history: everyone who wrote or co-wrote a commit.

    python scripts/update_authors.py            # rewrites AUTHORS.md
    python scripts/update_authors.py --check    # exit 1 when AUTHORS.md is out of date

Names only, never email addresses. A GitHub noreply address (12345+name@users.noreply.github.com) becomes an
@name link. AI assistants and bots are listed once at the end instead of as people. The upstream project
(walidboulanouar/freefall) and this fork's own work (commits after the fork point) are listed separately.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM_REF = "upstream/main"  # the original project's history
NOT_PEOPLE = re.compile(r"^(claude|codex|copilot|chatgpt|gemini|cursor|devin)\b|\bgpt-|\[bot\]|^dependabot", re.I)
IGNORED = {"fake"}  # placeholder names in test commits
NOREPLY = re.compile(r"^(?:\d+\+)?([A-Za-z0-9-]+)@users\.noreply\.github\.com$", re.I)
TRAILER = re.compile(r"^co-authored-by:\s*(.+?)\s*<([^>]*)>\s*$", re.I | re.M)
MAINTAINER = ("Walid Boulanouar", "walidboulanouar")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def people(rev_range: str) -> tuple[dict[str, tuple[str, str | None, int]], set[str]]:
    """{key: (name, github handle or None, commits)} and the AI or bot names seen."""
    out: dict[str, tuple[str, str | None, int]] = {}
    tools: set[str] = set()
    log = git("log", rev_range, "--format=%x1e%an%x1f%ae%x1f%b")
    for rec in log.split("\x1e")[1:]:
        name, email, body = (rec.split("\x1f", 2) + ["", ""])[:3]
        found = [(name.strip(), email.strip())] + [(n.strip(), e.strip()) for n, e in TRAILER.findall(body)]
        for n, e in found:
            if not n or n.lower() in IGNORED:
                continue
            if NOT_PEOPLE.search(n) or NOT_PEOPLE.search(e.split("@")[0]):
                tools.add(re.sub(r"\s+\d[\d.]*$", "", n))
                continue
            m = NOREPLY.match(e)
            # Link only a handle GitHub itself vouches for (a noreply address); a bare name may be anyone's.
            handle = m.group(1) if m and not m.group(1).isdigit() else None
            key = (handle or n).lower()
            old = out.get(key)
            real = n if " " in n or not old else old[0]
            out[key] = (real, handle or (old[1] if old else None), (old[2] if old else 0) + 1)
    # The same person under a name and a handle (e.g. "Adel Dahani" and dahani9091): keep one row.
    by_name = {v[0].lower(): k for k, v in out.items()}
    for k, (n, h, c) in list(out.items()):
        if h and n.lower() in by_name and by_name[n.lower()] != k and by_name[n.lower()] in out:
            other = by_name.pop(n.lower())
            on, oh, oc = out.pop(other)
            out[k] = (n if " " in n else on, h, c + oc)
    return out, tools


def row(name: str, handle: str | None) -> str:
    if handle and handle.lower() != name.lower():
        return f"{name} ([@{handle}](https://github.com/{handle}))"
    if handle:
        return f"[@{handle}](https://github.com/{handle})"
    return name


def render() -> str:
    base = git("merge-base", "HEAD", UPSTREAM_REF).strip()
    up, up_tools = people(UPSTREAM_REF)
    fork, fork_tools = people(f"{base}..HEAD")
    up.pop(MAINTAINER[1].lower(), None)
    up.pop(MAINTAINER[0].lower(), None)
    up.pop("walid", None)
    ups = sorted(up.values(), key=lambda v: (-v[2], v[0].lower()))
    lines = [
        "# Authors",
        "",
        "Freefall is built by its contributors. This file is generated from the git history by",
        "`python scripts/update_authors.py`; run it again after merging upstream changes.",
        "",
        "## Freefall (the original project)",
        "",
        f"Created and maintained by **{MAINTAINER[0]}** ([@{MAINTAINER[1]}](https://github.com/{MAINTAINER[1]})), at",
        "[walidboulanouar/freefall](https://github.com/walidboulanouar/freefall).",
        "",
        f"With commits and co-authored work from {len(ups)} contributors:",
        "",
    ]
    lines += [f"- {row(n, h)}" for n, h, _ in ups]
    lines += ["", "## Terminal Velocity (this fork)", ""]
    forks = sorted(fork.values(), key=lambda v: (-v[2], v[0].lower()))
    lines += [f"- {row(n, h)}" for n, h, _ in forks] or ["- (no fork commits yet)"]
    tools = sorted(up_tools | fork_tools)
    if tools:
        lines += ["", "## Tools", "", "Commits on both sides credit AI assistance: " + ", ".join(tools) + "."]
    lines += ["", "Missing from this list, or want your name shown differently? Open an issue or a pull request.", ""]
    return "\n".join(lines)


def main() -> int:
    text = render()
    path = ROOT / "AUTHORS.md"
    if "--check" in sys.argv:
        return 0 if path.exists() and path.read_text() == text else 1
    path.write_text(text)
    print(f"wrote {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
