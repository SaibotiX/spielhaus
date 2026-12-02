# rooms/ai/app/link/butlerkey.py — the room tells the butler when a terminal
# has ended, so that the user's code does not outlive the session it was
# given in.
#
# The butler lets ten errands that cannot be undone run within an hour; the
# user's code, given to Claude, lifts that limit until the session ends
# (rooms/butler: core/sure.py, `butler key`). The butler cannot see a
# terminal end, so the room says it: one call of the butler's own errand
# `key` with "end", through the door every `butler` command uses, carrying
# the ended terminal's mark (AI_TERMINAL), or "every" when the room starts
# and all its terminals are gone. It only ever takes a key away, holds no
# secret and prints nothing but an error's class. A butler that cannot be
# reached needs no telling: a butler that starts has no key open.

import http.client
import json
import os
import threading

from link import butlercli

TIMEOUT = 10                            # seconds; the room never waits long for this


def ended(mark=None, env=None):
    """Tell the butler that the terminal `mark` has ended (None: every
    terminal). True when the butler took it; False when it could not be
    told, which changes nothing in the room."""
    env = os.environ if env is None else env
    if mark is not None and not (isinstance(mark, str)
                                 and butlercli.MARK_RE.fullmatch(mark)):
        return False
    asked = {"op": "key", "args": {"end": True}}
    if mark is None:
        asked["args"]["every"] = True
    else:
        asked["session"] = {"terminal": mark}
    path = env.get("BUTLER_SOCKET", "") or butlercli.DEFAULT_SOCKET
    try:
        resp = butlercli.send(path, json.dumps(asked).encode("ascii"), TIMEOUT)
    except butlercli.Stop:
        return False
    try:
        answer = json.loads(resp.read(64 * 1024).decode("utf-8"))
        return (resp.status == 200 and isinstance(answer, dict)
                and answer.get("ok") is True)
    except (OSError, ValueError, http.client.HTTPException) as error:
        print("ai: error %s" % type(error).__name__, flush=True)
        return False
    finally:
        butlercli.finish(resp)


def later(mark=None, env=None):
    """ended() in a thread of its own: the caller (a terminal's reader, the
    room's start) never waits for the butler."""
    thread = threading.Thread(target=ended, args=(mark, env), daemon=True,
                              name="ai-butler-key")
    thread.start()
    return thread
