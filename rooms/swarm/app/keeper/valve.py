# rooms/swarm/app/keeper/valve.py — the valve: one small file that says
# whether the crawler may run.
#
# The crawler's container does not start bitmagnet by itself. A small
# script there (rooms/swarm/crawl/run.sh) reads this file every two
# seconds: it runs bitmagnet while the file says `run` and was written
# within the last 90 seconds, and stops it otherwise. So the room's own
# program can stop the crawler at once (the breaker, a new generation, the
# operator), and a room whose own program is gone crawls nothing: nobody
# would watch the cap and the server then.
#
# The file is one line, `<word> <time> <why>`: run or hold, the Unix time
# of writing, and one word for the reason. It is written beside itself and
# moved into place, so the reader never sees half a line. The crawler's
# container mounts the folder read-only.

import os

NAME = "crawl"
WORDS = ("run", "hold")
STALE_SECONDS = 90


def write(folder, word, why, now):
    """Say `word` (run or hold) for the reason `why` (letters and _ only)."""
    if word not in WORDS or not why.replace("_", "").isalpha():
        raise ValueError("valve")
    path = os.path.join(folder, NAME)
    part = path + ".new"
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644), "w",
              encoding="ascii") as handle:
        handle.write("%s %d %s\n" % (word, int(now), why))
    os.replace(part, path)


def read(folder):
    """(word, time, why) as written, or None."""
    try:
        with open(os.path.join(folder, NAME), encoding="ascii") as handle:
            parts = handle.readline(200).split()
    except (OSError, UnicodeDecodeError):
        return None
    if len(parts) != 3 or parts[0] not in WORDS or not parts[1].isdigit():
        return None
    return parts[0], int(parts[1]), parts[2]


def runs(folder, now):
    """True when the file lets the crawler run right now (what run.sh decides)."""
    told = read(folder)
    return told is not None and told[0] == "run" and 0 <= now - told[1] <= STALE_SECONDS
