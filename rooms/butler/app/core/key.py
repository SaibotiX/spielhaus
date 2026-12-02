# rooms/butler/app/core/key.py — `butler key`: the user's code as the
# master key of one session (core/sure.py holds the limit and the key; this
# is the errand that shows, asks for, takes and gives back).
#
#   butler key                        where the hourly limit stands
#   butler key '{"send": true}'       send the code to the user's devices now
#   butler key '{"code": "123456"}'   the code the user read out: the limit
#                                     is off until this session ends
#   butler key '{"end": true}'        give the key back
#
# What it is for: at the start of a long run the user says "send me the
# key", gives Claude the six digits and can leave; the run, its clean-up
# included, is then not stopped at the eleventh deletion of an hour. Nothing
# opens without the user: the code goes to the user's devices, which the AI
# room cannot read, three codes an hour at most, and five wrong ones void a
# code. The second look before every errand that cannot be undone stays as it
# is. A code is never echoed, and what is said about the key names no session.

from core.opkit import Refused

NONE = ("The butler runs %s errands that cannot be undone within an hour "
        "(\"counted\": how many of this hour's are used); a further one "
        "needs the user's code. Only when the user asks for a master key "
        "(for a long run, a big clean-up): `butler key '{\"send\": true}'` "
        "sends the code to the user's devices now, and `butler key "
        "'{\"code\": \"<the six digits>\"}'` with what the user read out "
        "lifts the limit until this session ends. Never ask for it by "
        "yourself and never guess a code.")
OPEN = ("The user's code was given in this session: the hourly limit is off "
        "until the session ends (its terminal is closed, another "
        "conversation starts in it, or the butler restarts) or `butler key "
        "'{\"end\": true}'` gives the key back. The second look before each "
        "such errand stays, and so does the rule to delete and change only "
        "what the user asked for.")
OPEN_HOUR = ("The user's code was given by a command that names no session "
             "(it runs outside the AI room's terminals), so it opened the "
             "hour that follows and no more.")
OFF = ("The hourly limit is switched off in this house (the operator's setting): "
       "no code is sent and none is needed, and \"counted\" only says how "
       "many errands that cannot be undone ran within the last hour. The "
       "second look before each such errand stays, and so does the rule to "
       "delete and change only what the user asked for.")
NOTHING_OFF = ("nothing: the hourly limit is switched off, so there is no "
               "key to send, to take or to give back")
SENT = ("A six-digit code went to the user's devices (title \"Butler: a code "
        "for Claude\"); it is good for %d minutes. Tell the user in one "
        "line that it is there. When the user gives it to you, run `butler "
        "key '{\"code\": \"<the six digits>\"}'`. Never guess one: five "
        "wrong ones void the code.")
ON_DEVICE = ("Nothing was sent: a code is on the user's devices already, "
             "good for %d more minutes. Ask the user for that one.")
ONE = ("butler key takes one of “send”, “code” and “end” at a time (“every” "
       "only with “end”); see `butler help key`.")
SIX = ("“code” of key must be the six digits the user read in their "
       "notification app; see `butler help key`.")


def _view(app, who, did=None):
    """Where the limit stands for the caller, with the sentence that says
    what it means."""
    out = app.sure.state(who)
    limit = out.pop("limit")
    out["limit"] = "off" if limit is None else "%d an hour" % limit
    out["note"] = (OFF if limit is None else
                   {"open": OPEN, "open for this hour": OPEN_HOUR}.get(
                       out["key"], NONE % limit))
    if did:
        out["did"] = did
    return out


def run(ctx):
    app, who = ctx.app, ctx.session
    code = ctx.args.text("code", 12, required=False).strip()
    send, end = ctx.args.flag("send"), ctx.args.flag("end")
    every = ctx.args.flag("every")
    if (bool(code) + send + end) > 1 or (every and not end):
        raise Refused("bad_args", ONE)
    if app.sure.limit is None and (code or send or end):
        # the limit is off: no code goes to the user's devices, and a code
        # that was given is not held against one. An "end" still ends what
        # an earlier setting may have opened (the AI room sends it).
        if end:
            app.sure.end(who, every)
        return _view(app, who, [NOTHING_OFF])
    if end:
        ended = app.sure.end(who, every)
        return _view(app, who, [
            "ended: the limit holds again" if ended else
            "nothing: no key was open for this session"])
    if code:
        if not (code.isascii() and code.isdigit() and len(code) == 6):
            raise Refused("bad_args", SIX)
        app.sure.give(code, who)
        return _view(app, who, ["the user's code was right"])
    if send:
        if app.sure.state(who)["key"] != "none":
            return _view(app, who, ["nothing: the key is open already"])
        sent, minutes = app.sure.request(who)
        out = _view(app, who)
        out["sent"] = sent
        out["note"] = (SENT if sent else ON_DEVICE) % minutes
        return out
    return _view(app, who)
