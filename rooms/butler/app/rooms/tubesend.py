# rooms/butler/app/rooms/tubesend.py — what the tube errands send to the
# room and how: the check of an address, the five fields of an add, the
# gate that keeps a send back while the site's wall is fresh, one paced
# POST with a long patience, a list of them, and what an add turned into
# in the room's own list. Helpers only: no errand lives here.
#
# MeTube has no login, so what is sent is the fence: an address must be a
# plain http or https address of a site on the web (a name whose last part
# is letters: never a number in any of the ways a number can be written,
# never localhost or a room of the house), and a request carries exactly
# the fields named here, never a folder, a name prefix, download options
# or cookies. A name that resolves to the house itself, or a site that
# sends the downloader there, cannot be seen from here: that is kept out
# by the tunnel's own rules.
#
# The room reads the site while it answers an add, a retry, a follow and a
# check, and a playlist or a channel takes minutes. So these wait two
# minutes for the answer (a list as long as its nine minutes allow), and an
# answer that still did not come is no failure: the errand says that the
# room may yet take it and that it must not be sent again.

import ipaddress
import re
import urllib.parse

from core import client as clientmod
from core.opkit import Refused
from rooms import tubenames as names
from rooms import tubeparts as parts
from rooms import tubewords as words
from rooms.tubenames import URL_CAP, shaped  # the door's own names

QUALITIES = ("best", "2160", "1440", "1080", "720", "480")
URLS_CAP = 25           # addresses in one tube.add, tube.wait or tube.cancel
SEND_SECONDS = 120.0    # how long one add, retry, follow or check may take
BATCH_SECONDS = 540.0   # a list ends within nine minutes; the command waits eleven
LEAST = 30.0            # a list sends nothing more with less time than this left
# A host's parts, and its last one: letters only (or a name in the
# encoding for other alphabets, which starts with letters too). A number
# address can be written 127.1, 0x7f.0.0.1, 0177.0.0.1 or as one number,
# and each of them ends in a part that starts with a digit.
_LABEL = re.compile(r"[a-z0-9_-]{1,63}")
_LAST = re.compile(r"[a-z]{2,63}|xn--[a-z0-9-]{1,59}")

SLOW = {
    "/add": "The tube room has not finished reading that address after %d "
            "seconds (a playlist or a channel takes minutes, and so does a "
            "site that answers slowly). It may still take it, so do not add "
            "it again: `butler tube.list` shows its videos once they are "
            "there, and `butler tube.wait` without urls follows them.",
    "/retry": "The tube room has not finished reading that address again "
              "after %d seconds. It may still take it, so do not retry it "
              "again: `butler tube.list` shows it under \"downloading\" "
              "once it is there.",
    "/subscribe": "The tube room has not finished reading that channel or "
                  "playlist after %d seconds. It may still take it, so do "
                  "not follow it again: `butler tube.following` shows it "
                  "once it is there.",
    "/subscriptions/check": "The tube room is still checking what it "
                            "follows after %d seconds.",
}
STOPPED_LATE = ("The butler ends a list within nine minutes; give the "
                "addresses in “not_tried” to %s in one new call.")
STOPPED_AWAY = ("The tube room stopped answering in the middle of the list, "
                "so the rest was not sent. `butler rooms` says whether it "
                "answers; when it is ready, give the addresses in "
                "“not_tried” to %s in one new call, and when it stays "
                "away, tell the user.")
ALREADY = "already in queue"            # how the room's word for a second add begins
ENDING = ("Nothing was added: the room still lists this address, because the "
          "download that was cancelled a moment ago is still ending (that "
          "takes up to fifteen seconds). Run the same add once more in a "
          "moment; this call was not counted as a try.")
LISTED = ("Nothing was added: the room has this address in its line "
          "already. `butler tube.wait` follows it; this call was not "
          "counted as a try.")
# The room says yes to a page of several videos whose videos are all in
# its line, in no other words than to a new one: what tells is that nothing
# new stands in its lists afterwards.
NOTHING_NEW = ("Nothing was added: the room said yes, and nothing new stands "
               "in its lists for this address. Either all it leads to is "
               "listed there already (a playlist or a channel is listed by "
               "its videos' own addresses: `butler tube.list` shows them, "
               "and `butler tube.wait` without urls follows whatever is on "
               "its way), or it leads to nothing the room saves. This call "
               "was counted as a try.")
GATE = (" %s sends nothing to %s while a download from there failed on "
        "that wall within the last hour (%d more minutes)")
GATE_ANYWAY = "; once the user says the exit was hopped, run it with \"anyway\": true."
ELSEWHERE = (" Only that site is held back: an address on another site "
             "goes out now, in a call without the ones on this site.")


# top-level names that nothing on the web has (reserved for tests and
# private networks): an address under one can only fail, and its failure
# reads like "the tunnel had no name service, retry".
# ".example" is not among them: it is meant for made-up addresses and
# fails like any name that does not exist.
NOT_ON_THE_WEB = ("localhost", "test", "invalid", "local", "internal", "lan",
                  "home", "corp", "onion", "arpa")


def on_the_web(url):
    """True when the address names a site by a name with a dot whose last
    part is letters: not a number in any form, not localhost, not a bare
    name such as a room of the house, not a name under a top-level name
    that is reserved and never on the web. MeTube fetches from inside the
    VPN tunnel's namespace, where the other rooms listen on the loopback.
    And never an address with a user name or a password in it
    ("user@host"): that can be a login, and the room would send it to the
    web and keep it in its list."""
    try:
        split = urllib.parse.urlsplit(url)
        host = (split.hostname or "").rstrip(".").lower()
        login = "@" in split.netloc or split.username is not None \
            or split.password is not None
    except ValueError:
        return False
    labels = host.split(".")
    if login or len(labels) < 2 or labels[-1] in NOT_ON_THE_WEB:
        return False
    if not all(_LABEL.fullmatch(label) for label in labels) \
            or not _LAST.fullmatch(labels[-1]):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def fine(url):
    """True for an address the room may be sent."""
    return shaped(url) and on_the_web(url)


def bad_url(ctx, name, listed=False):
    what = "“url”" if name == "url" else "every address in “%s”" % name
    if listed:
        return Refused("bad_args", "%s of %s must be one http:// or https:// "
                       "address without spaces or quotes, as `butler "
                       "tube.list` shows it, or the \"handle\" of a row that "
                       "has one; see `butler help %s`."
                       % (what, ctx.op.name, ctx.op.name))
    return Refused("bad_args", "%s of %s must be one http:// or https:// "
                   "address of a site on the web (a name, not a number), "
                   "without a user name or a password in it and without "
                   "spaces or quotes; see `butler help %s`."
                   % (what, ctx.op.name, ctx.op.name))


def _checked(ctx, name, url, listed):
    """One address an errand was given, checked. `listed` is for an errand
    that only names an entry of the room's own lists and sends the room
    nothing to fetch (a delete, a cancel, a look): it takes any text of an
    address's shape, since what the door refuses for the web may stand in
    those lists all the same (added on the Tube page), and could then not
    be taken out. It also takes the handle of a row whose address cannot
    be given back as it is shown, and goes on with the address behind it
    (rooms/tubenames.py): one with a blank or a quote in it, a login, or
    more characters than a row shows."""
    behind = names.behind(ctx.app, url) if listed else None
    if behind is None and not (shaped(url) if listed else fine(url)):
        raise bad_url(ctx, name, listed)
    return url if behind is None else behind


def url_arg(ctx, listed=False):
    """The address of “url” (see _checked for `listed`)."""
    return _checked(ctx, "url", ctx.args.text("url", URL_CAP), listed)


def urls_arg(ctx, listed=False):
    """The addresses of “urls”, each checked, each once, in their order."""
    found = []
    for url in ctx.args.items("urls", URLS_CAP):
        url = _checked(ctx, "urls", url, listed)
        if url not in found:
            found.append(url)
    return found


def retry_arg(ctx):
    """The address of “url” for tube.retry: one the room may be sent, or
    the handle of a failed row. The entry behind a handle is not fetched
    again when its address is one the door refuses: the butler has the
    room fetch no such address, whoever put the entry there."""
    url = ctx.args.text("url", URL_CAP)
    behind = names.behind(ctx.app, url)
    if behind is not None and not fine(behind):
        raise Refused("not_sent", words.NO_RETRY, 409)
    if behind is None and not fine(url):
        raise bad_url(ctx, "url")
    return url if behind is None else behind


def steps(row, url):
    """A failed row as it names its next step. The sentences of a failure
    name `butler tube.retry` with the row's url, and tube.retry refuses an
    address the door refuses: for an entry under such a one the row names
    what works (words.NOT_SENT)."""
    if "tube.retry" in str(row.get("what_now") or "") and not fine(url):
        row["what_now"] = words.NOT_SENT
    return row


def row(app, entry, on_way=False):
    """One entry of the room's lists as a list of them shows it
    (rooms/tubeparts.py: row), with a step that works (steps) and with its
    handle when the row cannot show its address as it stands."""
    address = entry.get("url")
    return names.handled(app, steps(parts.row(entry, on_way), address), address)


def one_or_more(ctx, listed=False):
    """The addresses of an errand that takes “url” or “urls”."""
    if ctx.args.has("url") == ctx.args.has("urls"):
        raise Refused("bad_args", "%s takes exactly one of “url” (one "
                      "address) and “urls” (a list of 1 to %d); see `butler "
                      "help %s`." % (ctx.op.name, URLS_CAP, ctx.op.name))
    return [url_arg(ctx, listed)] if ctx.args.has("url") else urls_arg(ctx, listed)


def options(ctx):
    """The four fields of /add and /subscribe besides the address."""
    kind = ctx.args.choice("kind", ("video", "audio"), "video")
    quality = ctx.args.raw("quality")
    if kind == "audio":
        if quality is not None:
            raise Refused("bad_args", "Audio is always saved as m4a in the "
                          "best quality; leave out “quality” with "
                          "\"kind\": \"audio\".")
        return {"download_type": "audio", "quality": "best",
                "format": "m4a", "codec": "auto"}
    if isinstance(quality, int) and not isinstance(quality, bool):
        quality = str(quality)
    if quality is None:
        quality = "best"
    if quality not in QUALITIES:
        raise Refused("bad_args", "“quality” of %s must be one of %s; see "
                      "`butler help %s`." % (ctx.op.name, ", ".join(QUALITIES),
                                            ctx.op.name))
    return {"download_type": "video", "quality": quality,
            "format": "any", "codec": "auto"}


def body(url, fields):
    sent = {"url": url}
    sent.update(fields)
    return sent


def command(urls):
    """The command that follows these addresses, written out when it is
    short and safe to write (each of them an address as a row shows it:
    no login in it, no blank, not longer than a row), else with a
    placeholder."""
    if len(urls) <= 3 and all(names.plain(url) and "\\" not in url for url in urls):
        return "butler tube.wait '{\"urls\": [%s]}'" % ", ".join(
            "\"%s\"" % url for url in urls)
    return "butler tube.wait '{\"urls\": [the same addresses]}'"


def gate(ctx, anyway=None, urls=None):
    """Keep a send back while the wall of a site it goes to is fresh (read
    the room's lists first). `urls` are the addresses the send is about:
    only their sites count, because a wall is one site's word; an errand that
    names no address (None) is held back by any site's wall. `anyway` True
    lets it through, as long as such sends do not end on the wall again and
    again; None is for an errand that has no "anyway"."""
    fresh = parts.walls(ctx.app, urls)
    if not fresh:
        return
    if anyway:
        parts.insist(ctx.app)
        return
    named = ", ".join(sorted(place or "any site" for place in fresh))
    raise Refused("wall", parts.WALL + GATE % (
        ctx.op.name, named, parts.minutes(max(fresh.values())))
        + ("." if anyway is None else GATE_ANYWAY)
        + (ELSEWHERE if urls is not None and "" not in fresh else ""), 503)


def post(app, path, sent, patience=SEND_SECONDS):
    """POST to MeTube at the pace: (True, its message) or (False, the text
    of its refusal). A refusal that is no answer of the room's is raised;
    an answer that did not come in time is the refusal "slow"."""
    def send():
        try:
            value = clientmod.as_dict(parts.client(app).post(
                path, sent, timeout=patience))
        except Refused as refused:
            if refused.error == "timeout" and path in SLOW:
                raise Refused("slow", SLOW[path] % int(patience), 504) from None
            if refused.error != "room_refused":
                raise
            if parts.cause(refused.sentence)[0]:
                return False, refused.sentence
            raise Refused(refused.error, parts.cut(refused.sentence)
                          or "The tube room refused that.", refused.status) from None
        message = value.get("msg") if isinstance(value.get("msg"), str) else None
        if str(value.get("status") or "").lower() == "error":
            return False, message
        return True, message
    return parts.paced(app, send)


def sent(app, path, fields):
    """One paced POST; the room's note, or its refusal raised."""
    taken, said = post(app, path, fields)
    if not taken:
        refused = parts.refusal(said)
        if refused.error == "wall":
            parts.walled(app, fields.get("url") or fields.get("id"))
        raise refused
    return parts.cut(said)


# An add that brought nothing new says so in "did", as every errand does
# that changed nothing: the net under the errands (core/again.py) then
# counts the same answer and says "again" at the third, and such an add
# starts no count of the asker's looks anew.
NOT_ADDED = "nothing: the room took no new download for this address"
NONE_ADDED = "nothing: the room took no new download for any of these addresses"


def declined(row, kept):
    """A row of the room's no to an add (rooms/tubeparts.py: problem), with
    what holds for its entry: the note that the room keeps a failed one
    (`kept`), or, when it kept none, a what_now that names the add itself
    and not tube.retry or tube.delete, which have no entry to name."""
    if kept:
        row["note"] = parts.LEFT
    else:
        row["what_now"] = words.UNKEPT.get(row.get("what_now"), row.get("what_now"))
    return row


def untaken(app, url, said):
    """The sentence for an add the room answered with "already in queue":
    it took nothing new (ENDING for an address tube.cancel has just ended,
    LISTED for one that is simply there). None for any other answer."""
    if not isinstance(said, str) or not said.strip().lower().startswith(ALREADY):
        return None
    return ENDING if parts.cancelled(app, url) else LISTED


def batch(ctx, urls, path, body_of, key, after=None, spent=None, kept=None):
    """One paced POST per address. It stops at the first wall (the rest
    would fail the same way and make it worse), when the room cannot be
    reached or is still reading, and in time to end within nine minutes;
    "not_tried" names what was left. `after(url)` runs for each one the
    room said yes to, and a sentence it gives back is the note of one the
    room took nothing new of (its row then says false); an address for
    which `spent(url)` gives a sentence is not sent at all; `kept(url)`
    says whether the room keeps an entry for an address it refused (the
    row's note then says so)."""
    app = ctx.app
    started = app.clock()
    results, out = [], {}
    for index, url in enumerate(urls):
        why = spent(url) if spent is not None else None
        if why:
            results.append({"url": url, key: False, "cause": "spent",
                            "problem": why})
            continue
        left = started + BATCH_SECONDS - app.clock()
        if index and left < LEAST:
            out["not_tried"] = urls[index:]
            out["stopped"] = STOPPED_LATE % ctx.op.name
            break
        try:
            taken, said = post(app, path, body_of(url),
                               max(LEAST, min(SEND_SECONDS, left)))
        except Refused as refused:
            results.append({"url": url, key: False, "cause": refused.error,
                            "problem": refused.sentence})
            if refused.error == "room_refused":     # this address only
                continue
            # a room that is still reading may yet take this one; a room
            # that is away did not get it
            rest = urls[index + 1:] if refused.error == "slow" else urls[index:]
            if rest:
                out["not_tried"] = rest
            out["stopped"] = (refused.sentence if refused.error == "slow"
                              else STOPPED_AWAY % ctx.op.name)
            break
        row = {"url": url, key: taken}
        nothing = untaken(app, url, said) if taken and path == "/add" else None
        if not taken:
            row.update(parts.problem(said))
            if kept is not None:        # an add: does the room keep an entry of it?
                declined(row, kept(url))
        elif not nothing and after is not None:
            nothing = after(url)
        if isinstance(nothing, str):    # the room said yes and took nothing new
            row.update({key: False, "note": nothing})
        results.append(row)
        if row.get("cause") == "wall":
            parts.walled(app, url)
            out["not_tried"] = urls[index + 1:]
            out["stopped"] = parts.WALL
            break
    answer = {"results": results}
    answer.update(out)
    return answer


def known(lists):
    """Every entry of the room's lists, by address and time: what is there
    before an add."""
    return {"%s|%s" % (entry.get("url"), entry.get("timestamp"))
            for name in parts.PARTS for entry in lists[name]}


def learn(app, url, before):
    """After the room said yes to an add of `url`: read its lists again
    and remember under which addresses it lists what came of it (a short
    link is listed under the site's full address, a playlist under its
    videos' own). (the lists as they are now, the new addresses). No new
    address: the room took nothing new, and nothing is counted here
    (nothing_new() says what that means). A look that fails leaves the add
    counted: the room said yes, and nothing says otherwise."""
    try:
        lists = parts.history(app)
    except Refused:
        parts.wanted(app, url)
        raise
    fresh = []
    for name in parts.PARTS:
        for entry in lists[name]:
            address = entry.get("url")
            if (isinstance(address, str) and address not in fresh
                    and "%s|%s" % (address, entry.get("timestamp")) not in before):
                fresh.append(address)
    if not fresh:
        return lists, fresh
    parts.wanted(app, url)
    if url not in fresh:
        parts.learn(app, url, fresh)
    for address in fresh:
        if address != url:
            parts.wanted(app, address)
    return lists, fresh


def nothing_new(app, url, lists):
    """The sentence for an add the room said yes to while nothing new
    stands in its `lists` (read after the add). The room has it in its
    line already, as given or under the addresses the butler knows it is
    listed by: LISTED (ENDING after a cancel), and no try is counted, as
    for the room's own "already in queue". Else nobody can tell what the
    address led to: that is said as it is, and the call is counted, so
    that such adds cannot go round without end."""
    waiting = parts.by_url(lists["queue"] + lists["pending"])
    if any(name in waiting for name in [url] + parts.listed_as(app, url)):
        return ENDING if parts.cancelled(app, url) else LISTED
    parts.wanted(app, url)
    return NOTHING_NEW
