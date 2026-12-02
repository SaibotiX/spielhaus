# rooms/butler/app/rooms/torrentsshare.py — how long the torrent client goes
# on uploading: the house's share rule, as the client itself reports it.
# Part of the torrents room (rooms/torrents.py: torrents.transfer). Only a
# reader: no errand lives here, nothing registers this module, and nothing
# here changes a setting.
#
# It says what the client uploads by itself, so an answer to "upload
# nothing any more" need not guess. The rule is the house's: the torrent
# room sets it at every start (rooms/torrents/wire.sh: a
# ratio, a time, a time without anybody taking, and what happens then). The
# butler shows it and changes nothing: the settings of a download client stay
# out of the errands' reach.
#
# The client's settings hold its login and more. Only the few values named
# below are read out of that answer, each as a flag or a number within
# bounds, and nothing else of it is kept or passed on.
#
# And what one finished torrent has given (given, for torrents.list): how
# much a torrent that still seeds has uploaded and how far it is from the
# ratio at which the rule above ends it. A row's "speed" alone says only
# how fast it downloads.

from core import client as clientmod
from core import shape, tally
from core.opkit import Refused

from rooms import torrentsparts as parts

PREFERENCES = parts.API + "/app/preferences"
MOST_RATIO, MOST_MINUTES = 1000, 366 * 24 * 60
THEN = {0: "the client stops it then (it stays in its list, its files stay)",
        1: "the client takes it out of its list then (its files stay)",
        3: "the client takes it out of its list then, with its files"}
NO_LIMIT = ("no limit is set: a finished torrent goes on uploading until it "
            "is stopped or removed")
HELP = ("seeding: how long a finished torrent goes on uploading, by the "
        "client's own settings (left out when it does not say). up_limit: "
        "the most it uploads in all, \"none\" for no limit. A torrent also "
        "uploads while it downloads. Both are the house's settings: the "
        "operator changes them on the server, no errand does. `butler "
        "torrents.stop` ends one torrent's upload at once; a torrent of the "
        "inbox leaves the client when it has landed.")
ROW_HELP = ("speed: how fast a torrent downloads right now; a row without it "
            "receives nothing at that moment. left: what it still lacks. eta: "
            "the time left, only while it is downloading. A torrent the client "
            "has no description of yet (getting info, or queued or stopped "
            "before it had one) says neither \"size\" nor \"left\": nobody "
            "knows them yet. A torrent that has all of its data (percent 100) "
            "says none of speed, left and eta; it says what it "
            "gives: \"upload_speed\" while it seeds (how fast it uploads right "
            "now, \"0 B/s\" when nobody takes anything), \"uploaded\" (what "
            "it has uploaded in all), \"ratio\" (that, divided by what it "
            "downloaded) and \"seeded_for\" (how long it has seeded so far). "
            "torrents.transfer says at which ratio or time the house's rule "
            "ends a torrent's seeding (\"seeding\"), and how fast the client "
            "downloads and uploads in all (\"down\", \"up\").")


def given(item, row):
    """What a finished torrent has uploaded, for its row in torrents.list
    (`item`: the client's own entry, `row`: its row so far):
    "upload_speed" while it seeds, "uploaded", "ratio" and "seeded_for",
    each only when the client says it as a number one can reckon with (it
    says -1 for a ratio it does not reckon). {} for a torrent that is not
    through: its row says how it downloads."""
    if not parts.finished(row):
        return {}
    found = {"uploaded": shape.size(parts.count(item.get("uploaded")))}
    if row.get("state") == "seeding":
        found["upload_speed"] = parts.rate(item.get("upspeed"))
    ratio = _number(item.get("ratio"), MOST_RATIO)
    if ratio is not None:
        found["ratio"] = round(float(ratio), 2)
    seconds = parts.count(item.get("seeding_time"))
    if seconds is not None and 0 < seconds <= MOST_MINUTES * 60:
        found["seeded_for"] = tally.span(seconds)
    return {key: value for key, value in found.items() if value is not None}


def _number(value, most, whole=False):
    """A setting as a number from 0 to `most`; None for anything else (a
    flag, a text, a number out of bounds, a fraction where `whole`)."""
    if type(value) not in ((int,) if whole else (int, float)) or not 0 <= value <= most:
        return None
    return value


def _span(minutes):
    return "%d h" % (minutes // 60) if minutes >= 60 and minutes % 60 == 0 \
        else "%d min" % minutes


def rule(app):
    """How long a finished torrent goes on uploading, in one sentence, as
    the client's own settings say it; None when the client cannot be asked
    or answers something that is no such settings."""
    try:
        said = clientmod.as_dict(parts.client(app).get(PREFERENCES))
    except Refused:
        return None
    if type(said.get("max_ratio_enabled")) is not bool \
            or type(said.get("max_seeding_time_enabled")) is not bool:
        return None
    ends = []
    ratio = _number(said.get("max_ratio"), MOST_RATIO)
    if said["max_ratio_enabled"] and ratio is not None:
        ends.append("its ratio reaches %g (what it uploaded, divided by what "
                    "it downloaded)" % ratio)
    for flag, key, text in (
            ("max_seeding_time_enabled", "max_seeding_time", "it has seeded for %s"),
            ("max_inactive_seeding_time_enabled", "max_inactive_seeding_time",
             "nobody has taken anything from it for %s")):
        minutes = _number(said.get(key), MOST_MINUTES, whole=True)
        if said.get(flag) is True and minutes is not None:
            ends.append(text % _span(minutes))
    if not ends:
        return NO_LIMIT
    act = said.get("max_ratio_act")
    return "a finished torrent goes on uploading until %s%s; %s" % (
        ", or ".join(ends), ", whichever comes first" if len(ends) > 1 else "",
        THEN.get(act if type(act) is int else None,
                 "what the client does then is its own setting"))


def view(app, info):
    """{"seeding", "up_limit"} for torrents.transfer; `info` is the client's
    transfer line, whose upload limit is bytes a second and 0 for none."""
    limit = parts.count(info.get("up_rate_limit"))
    if type(info.get("up_rate_limit")) is not int or limit is None or limit < 0:
        cap = None
    else:
        cap = parts.rate(limit) if limit else "none"
    return {"seeding": rule(app), "up_limit": cap}
