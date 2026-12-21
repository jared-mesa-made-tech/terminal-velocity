"""Watch Terminal Velocity live: what you said, what Haiku did, what it replied.

python scripts/talk_watch.py        # follows ~/Library/Logs/TerminalVelocity/talk-events.log (Ctrl-C to stop)
"""

import json
import time
from pathlib import Path

LOG = Path("~/Library/Logs/TerminalVelocity/talk-events.log").expanduser()
MARK = {
    "you": "\033[1;36myou \033[0m",
    "do": "\033[33m  do\033[0m",
    "say": "\033[1;37m say\033[0m",
    "done": "\033[32mdone\033[0m",
    "err": "\033[31m err\033[0m",
}


def show(line: str) -> None:
    try:
        ts, rec = line.split(" ", 1)
        m = json.loads(rec)
    except ValueError:
        return
    clock = time.strftime("%H:%M:%S", time.localtime(float(ts)))
    text = m.get("text") or (f"finished in {m['secs']} s" if m.get("secs") is not None else "")
    if m["kind"] == "you":
        print()
    print(f"{clock}  {MARK.get(m['kind'], m['kind'])}  +{m.get('t', 0):>5}s  {text}", flush=True)


def main() -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.touch()
    print("Terminal Velocity, live (Ctrl-C to stop watching; it keeps running)\n", flush=True)
    with LOG.open() as f:
        lines = f.readlines()
        for line in lines[-12:]:
            show(line)
        while True:
            line = f.readline()
            if line:
                show(line)
            else:
                time.sleep(0.2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
