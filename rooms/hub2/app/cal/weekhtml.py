# rooms/hub2/app/cal/weekhtml.py — the HTML of the Week's hour grid,
# rendered from the layout dict of weekgrid.layout() and the column
# headings of weekdata.day_heads():
#
#   <div class="g-grid g-n7">
#     <div class="g-hours g-rows{R}">  one <span class="g-r{4h}"> per hour
#     <div class="g-col">  per day: the heading (the day's name and "+",
#       the add page on that date), the all-day band (three entries, the
#       rest folded under "+N more"), <div class="g-day g-rows{R}"
#       data-date data-first data-rows data-new> with every timed entry as
#       one link, and the entries that found no lane as plain links under
#       the column (ul.g-overflow); the data attributes are what
#       www/cal/week.js reads for the drags; the page works without it
#     <div class="g-corner">  last, the empty corner above the hour column
#
# Every timed entry is `<a class="g-item g-r{row} g-l{length} g-x{lane}
# g-w{lanes} cal-c<id>[ cut-start][ cut-end]" data-move data-day
# data-start data-end>` holding its time, its title, its place and a grip
# at its foot (the drag that changes its end). The classes are placed by
# the static www/cal/grid.css and looked at by www/cal/week.css; no inline
# style. Every link to an entry carries the Week as `back`, and the first
# row of a UID on the page carries pages.item_anchor, so a save returns to
# it. Every value passes pages.render.

from core import pages

_ITEM = ('<a class="g-item g-r{row} g-l{length} g-x{lane} g-w{lanes} '
         '{cls}{cuts}"{anchor} href="{href}" title="{tip}" data-move="{move}" '
         'data-day="{day}" data-start="{start}" data-end="{end}">'
         '<span class="g-time">{time}</span> <span class="g-title">{summary}'
         '</span>{place}<span class="g-grip" aria-hidden="true"></span></a>')
_BAND_ROW = ('<li class="{cls}"><a class="g-bandlink"{anchor} href="{href}">'
             '<span class="g-title">{summary}</span>{words}</a></li>')
_HEAD = ('<div class="g-head"><h2><span class="dayhead"{cur}>{label}</span>'
         '<a class="addon" href="{new_href}" aria-label="Add on {long}" '
         'title="Add on {long}">+</a></h2></div>')
_COL = '<div class="g-col{today}">{head}{band}{day}{more}</div>'
_HOURS = '<div class="g-hours g-rows{rows}" aria-hidden="true">{spans}</div>'
_DAY = ('<div class="g-day g-rows{rows}{today}" data-date="{date}" '
        'data-first="{first}" data-rows="{rows}" data-new="{new}">'
        '{links}{now}</div>')
UNTITLED = "(no title)"
BAND_SHOWN = 3


def _num(value):
    return int(value)


def _row_id(entry, seen):
    """` id="i-..."` for the first row of a UID on the page."""
    uid = entry.get("uid")
    if not uid:
        return pages.Safe("")
    mine = pages.item_anchor(uid)
    if mine in seen:
        return pages.Safe("")
    seen.add(mine)
    return pages.render(' id="{i}"', i=mine)


def time_text(item):
    """"09:00–10:30", "from 04:30" when it begins before the visible
    hours, "until 23:30" when it ends after them."""
    entry = item["entry"]
    start, end = entry.get("start_time") or "", entry.get("end_time") or ""
    if item.get("cut_start") and item.get("cut_end"):
        return "%s–%s" % (start, end)
    if item.get("cut_start") and start:
        return "from " + start
    if item.get("cut_end") and end:
        return "until " + end
    return "%s–%s" % (start, end) if start and end else start


def _cuts(item):
    found = ""
    if item.get("cut_start"):
        found += " cut-start"
    if item.get("cut_end"):
        found += " cut-end"
    return found


def item_link(item, back, seen):
    """One placed entry as its link."""
    entry = item["entry"]
    when = time_text(item)
    summary = entry.get("summary") or UNTITLED
    place = (pages.render(' <span class="g-place">{w}</span>',
                          w=entry["location"]) if entry.get("location")
             else pages.Safe(""))
    return pages.render(
        _ITEM, row=_num(item["row"]), length=_num(item["length"]),
        lane=_num(item["lane"]), lanes=_num(item["lanes"]),
        cls=entry.get("cls") or "cal-none", cuts=_cuts(item),
        anchor=_row_id(entry, seen), href=pages.with_back(entry["href"], back),
        tip=("%s %s" % (when, summary)).strip(), time=when, summary=summary,
        place=place, move=entry.get("move") or "",
        day=entry.get("occurrence") or entry.get("date") or "",
        start=entry.get("start_time") or "", end=entry.get("end_time") or "")


def _band_words(entry):
    """"from 14:00" on the first day of an entry of several days, "until
    10:00" on its last; nothing for a whole-day entry or a middle day."""
    first, last = entry.get("first"), entry.get("last")
    if first and not last and entry.get("start_time"):
        return "from " + entry["start_time"]
    if last and not first and entry.get("end_time"):
        return "until " + entry["end_time"]
    return ""


def _band_row(entry, back, seen):
    words = _band_words(entry)
    return pages.render(
        _BAND_ROW, cls=entry.get("cls") or "cal-none",
        anchor=_row_id(entry, seen),
        href=pages.with_back(entry["href"], back),
        summary=entry.get("summary") or UNTITLED,
        words=pages.render(' <span class="g-words">{w}</span>', w=words)
        if words else pages.Safe(""))


def _band(band, back, seen):
    """The whole-day entries of a day: three, the rest folded."""
    if not band:
        return pages.Safe("")
    rows = [_band_row(entry, back, seen) for entry in band[:BAND_SHOWN]]
    rest = band[BAND_SHOWN:]
    if rest:
        rows.append(pages.render(
            '<li class="g-bandmore"><details><summary>+{n} more</summary>'
            '<ul>{r}</ul></details></li>', n=len(rest), r=pages.join(
                _band_row(entry, back, seen) for entry in rest)))
    return pages.render('<ul class="g-band">{r}</ul>', r=pages.join(rows))


def _overflow(over, back, seen):
    """The timed entries that found no lane, one plain link each."""
    if not over:
        return pages.Safe("")
    return pages.render('<ul class="g-overflow">{r}</ul>', r=pages.join(
        pages.render('<li class="{c}"><a href="{h}"{a}>{t} {s}</a></li>',
                     c=entry.get("cls") or "cal-none",
                     h=pages.with_back(entry["href"], back),
                     a=_row_id(entry, seen), t=entry.get("start_time") or "",
                     s=entry.get("summary") or UNTITLED)
        for entry in over))


def _head(info, back):
    today = bool(info.get("is_today"))
    return pages.render(
        _HEAD, label=info["label"], long=info.get("long") or info["label"],
        new_href=pages.with_back(info["new_href"], back),
        cur=pages.Safe(' aria-current="date"') if today else pages.Safe(""))


def _column(day, layout, back, seen, heads, now_row):
    date = day["date"]
    info = (heads or {}).get(date) or {}
    today = bool(info.get("is_today", day.get("today")))
    rows = _num(layout["rows"])
    band_all = day.get("band_all")
    band = _band(band_all if band_all is not None else day.get("band") or [],
                 back, seen)
    links = [item_link(item, back, seen) for item in day.get("items") or []]
    now = pages.Safe("")
    if today and now_row is not None:
        now = pages.render('<div class="g-now g-r{n}"></div>', n=_num(now_row))
    new = info.get("new_href") or ""
    column = pages.render(
        _DAY, rows=rows, today=" today" if today else "", date=date,
        first="%02d:00" % _num(layout["start_hour"]),
        new=pages.with_back(new, back) if new else "",
        links=pages.join(links), now=now)
    head = _head(info, back) if info else pages.Safe("")
    return pages.render(_COL, today=" today" if today else "", head=head,
                        band=band, day=column,
                        more=_overflow(day.get("overflow") or [], back, seen))


def grid(layout, back, heads, now_row=None):
    """The whole grid: the hour column and one column per day of
    `layout["days"]`. `heads` maps a date to its heading (label, long,
    new_href, is_today); `now_row` the now line's row (default: the
    layout's)."""
    seen = set()
    if now_row is None:
        now_row = layout.get("now_row")
    hours = pages.join(
        pages.render('<span class="g-r{r}">{t}</span>', r=4 * i, t=text)
        for i, text in enumerate(layout["hours"]))
    cols = pages.join(_column(day, layout, back, seen, heads, now_row)
                      for day in layout["days"])
    return pages.render(
        '<div class="g-grid g-n{n}">{h}{c}<div class="g-corner" '
        'aria-hidden="true"></div></div>', n=len(layout["days"]),
        h=pages.render(_HOURS, rows=_num(layout["rows"]), spans=hours),
        c=cols)
