"""Terminal Velocity recipes: directions Haiku worked out once, replayed next time.

After a job that took several looks, Haiku ends its reply with one line
``RECIPE: <the job in a few words> => <the steps in words>``. The talk server strips that line (the user never sees
it) and saves it here. On the next request a plain word match, run on this Mac with no AI call, attaches the closest
recipe to the request, so a job that took five rounds of looking takes one or two.

Recipes are directions, not click spots: keyboard shortcuts and button names, which survive window sizes and screens.
A line with screen coordinates in it is refused. The newest frame still decides where things are.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

FILE = Path(os.getenv("TALK_RECIPES", "~/.terminalvelocity/recipes.json")).expanduser()
MAX = 200
LINE = re.compile(r"^\s*RECIPE:\s*(.+?)\s*=>\s*(.+?)\s*$", re.M | re.I)
COORDS = re.compile(r"\b\d{2,4}\s*[, ]\s*\d{2,4}\b")
STOP = set(
    "a an the to in on of for and or my me i it is be can you please just this that with at from up into some "
    "go do make get put let lets now then want would like could will new open".split()
)


def words(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in STOP or len(w) < 2:
            continue
        out.add(w[:-1] if len(w) > 3 and w.endswith("s") else w)
    return out


def load() -> list[dict]:
    try:
        data = json.loads(FILE.read_text())
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _write(items: list[dict]) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=1))
    os.chmod(tmp, 0o600)
    tmp.replace(FILE)


def score(request: set[str], when: str) -> float:
    w = words(when)
    if not w or not request:
        return 0.0
    hit = len(w & request)
    return hit / len(w) if hit >= 2 or (hit == 1 and len(w) == 1) else 0.0


def find(text: str, items: list[dict] | None = None, least: float = 0.5) -> dict | None:
    """The best-matching recipe for this request, or None. Pure word overlap: microseconds, no model."""
    req = words(text)
    best, top = None, least
    for r in load() if items is None else items:
        s = score(req, r.get("when", ""))
        if s >= top:
            best, top = r, s
    return best


def take(reply: str) -> tuple[str, list[tuple[str, str]]]:
    """Split RECIPE lines out of a reply: (what is left to show, [(when, steps), ...])."""
    found = [(m.group(1), m.group(2)) for m in LINE.finditer(reply)]
    return LINE.sub("", reply).strip(), found


def save(when: str, steps: str) -> bool:
    """Store a recipe, replacing one for the same job. Refuses click coordinates and junk."""
    when, steps = when.strip()[:160], steps.strip()[:900]
    if len(words(when)) < 1 or len(steps) < 8 or COORDS.search(steps):
        return False
    items = load()
    w = words(when)
    items = [r for r in items if not (w and words(r.get("when", "")) == w)]
    items.append({"when": when, "steps": steps, "t": round(time.time())})
    _write(items[-MAX:])
    return True


def note(r: dict) -> str:
    return (
        f"(Saved recipe from a similar job before ({r['when']}): {r['steps']} "
        "Follow it if it fits, finding buttons by name on this screenshot; if the screen differs, work it out.)\n"
    )
