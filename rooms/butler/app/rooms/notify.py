# rooms/butler/app/rooms/notify.py — the notify room (ntfy): a short
# message to the user's devices, on the topic their notification app
# listens to, and a check that the butler's token is still taken (it sends
# nothing).
#
# Every title the butler publishes starts with "AI: ", whatever the caller
# gives, so a message written by the AI can never pass for one of the
# house's own alerts (a repair, a disk warning, the morning summary); a
# message without a title is "AI: Note". At most 20 messages go out per
# rolling hour; the count lives in the butler and starts again when the
# butler restarts. No errand reads, deletes or changes a message, and
# none may ever: tell() sends the butler's own messages (the code the user
# must give before more is deleted, core/sure.py), and what the user's
# devices are told that way must stay out of Claude's reach. Their title
# starts with "Butler: ", which no errand can write.

import threading

from core import client as clientmod
from core.opkit import Op, Refused

ROOM = 'notify'
DOES = "a message to the user's devices"
SECRETS = ('NOTIFY_TOKEN',)
PING = '/v1/health'

TOPIC = "spielhaus"
PREFIX = "AI: "
OWN = "Butler: "
TITLE_CAP = 80
UNTITLED = "Note"
MESSAGE_CAP = 1000
PER_HOUR = 20
HOUR = 3600.0


class _Count:
    """When the last messages went out (seconds of app.clock())."""

    def __init__(self):
        self.lock = threading.Lock()
        self.sent = []


def _client(app):
    return app.client(ROOM, lambda: clientmod.Client(
        app, ROOM, clientmod.KeyHeader("Authorization", "NOTIFY_TOKEN",
                                       prefix="Bearer ")))


def _message(ctx):
    """The message text: like Args.text, but line breaks are allowed."""
    value = ctx.args.raw("message")
    bad = Refused("bad_args", "“message” of notify.send must be a text of "
                  "1 to %d characters (line breaks allowed, no other control "
                  "characters); see `butler help notify.send`." % MESSAGE_CAP)
    if value is None:
        raise Refused("bad_args", "notify.send needs “message”; see `butler "
                      "help notify.send`.")
    if not isinstance(value, str) or len(value) > MESSAGE_CAP or not value.strip():
        raise bad
    if any((ord(char) < 32 and char != "\n") or 127 <= ord(char) < 160
           for char in value):
        raise bad
    return value


def _send(ctx):
    app = ctx.app
    title = ctx.args.text("title", TITLE_CAP, required=False).strip() or UNTITLED
    message = _message(ctx)
    urgent = ctx.args.flag("urgent")
    count = app.client("notify-count", _Count)
    now = app.clock()
    with count.lock:
        count.sent[:] = [stamp for stamp in count.sent if now - stamp < HOUR]
        if len(count.sent) >= PER_HOUR:
            raise Refused("too_many", "The butler has sent %d messages in the "
                          "last hour, the most it sends; try "
                          "again later." % PER_HOUR, 429)
        count.sent.append(now)
    try:
        _client(app).post("/", {"topic": TOPIC, "title": PREFIX + title,
                                "message": message,
                                "priority": 4 if urgent else 3})
    except Refused:
        with count.lock:
            if now in count.sent:
                count.sent.remove(now)
        raise
    return {"sent": True}


def tell(app, title, message):
    """Send a message of the butler's own to the user's devices, loud. True
    when the notify room took it. It does not count against the AI's
    twenty an hour, and nothing of it is ever given back to a caller."""
    try:
        _client(app).post("/", {"topic": TOPIC, "title": OWN + title,
                                "message": message, "priority": 4})
    except Refused:
        return False
    return True


def _check(ctx):
    found = clientmod.as_dict(_client(ctx.app).get("/v1/account"))
    name = found.get("username")
    if not isinstance(name, str) or not name or name == "*":
        raise clientmod.refusal("refused_key", ROOM)
    return {"ok": True}


OPS = [
    Op("notify.send", _send,
       '\'{"title": "Film ready", "message": "A Film is in the Watch room."}\'',
       "Send a short message to the user's devices. Its title always starts "
       "with \"AI: \". At most 20 messages an hour.",
       details=("title: optional, up to 80 characters (\"AI: \" is put in "
                "front); without one the notification app shows \"AI: Note\".",
                "message: up to 1000 characters; line breaks are allowed.",
                "urgent: true sends it with high priority (a louder alert); "
                "use it only when the user must act soon."),
       example='butler notify.send \'{"title": "Done", "message": "The '
               'download finished."}\'',
       keys=("title", "message", "urgent")),
    Op("notify.check", _check, "",
       "Check that the notify room takes the butler's token; nothing is "
       "sent."),
]
