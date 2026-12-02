# rooms/hub2/app/cal/weekgrid.py — the week grid's numbers: where every
# entry of the shown days sits in the hour grid, as plain data that
# weekhtml.py turns into markup, and the text of the static style sheet
# www/cal/grid.css whose fixed classes place it (no inline style).
#
# layout() takes the local dates shown, the entries of each date (dicts
# with all_day, start_time and end_time "HH:MM", first and last) and the
# user's day ("HH:MM" from and until, prefs.window) and answers the
# window, the hour labels, the now line's row and per day the all-day
# band and the placed items. One row is a quarter hour. The window runs
# from the user's day start to its end, widened to the earliest start and
# latest end of the shown entries and rounded to full hours, at least two
# hours and never more than the day's twenty-four. The band holds
# whole-day entries and entries of several days: three listed, the rest
# folded. Every timed item is at least two rows long. Items whose rows
# overlap form a cluster; each takes the lowest free lane by start time,
# every item of a cluster gets the cluster's lane count, at most four, and
# the rest go to the day's overflow (plain links under the column). An
# item beyond the window's edge is cut there (cut_start, cut_end). The
# same input always gives the same answer; nothing here reads a database.
#
# css_text() is the whole of www/cal/grid.css; tools/make-grid-css.py
# writes it, and the served file must equal it.

from core import timeutil

ROW_MINUTES = 15                 # one grid row is a quarter hour
DAY_MINUTES = 24 * 60
MAX_ROWS = DAY_MINUTES // ROW_MINUTES          # 96
MIN_ROWS = 8                     # the window is at least two hours
MIN_ITEM_ROWS = 2                # a timed item is at least two rows
MAX_LANES = 4
COLUMNS = 12                     # a day column is twelve lane columns
BAND_SHOWN = 3                   # whole-day entries listed before "+N more"
DEFAULT_MINUTES = 30             # a timed entry without a usable end
ROW_HEIGHT = "0.75rem"
CSS_NAME = "grid.css"


def minutes(text):
    """Minutes after midnight of "HH:MM"; None for anything else."""
    if not text or len(text) != 5 or text[2] != ":":
        return None
    hours, mins = text[:2], text[3:]
    if not (hours.isdigit() and mins.isdigit()):
        return None
    value = int(hours) * 60 + int(mins)
    return value if int(hours) < 24 and int(mins) < 60 else None


def _hhmm(value):
    return "%02d:%02d" % divmod(value, 60)


def _iso(day):
    return day if isinstance(day, str) else day.isoformat()


def in_band(entry):
    """True for a whole-day entry and one of several days."""
    if entry.get("all_day") or minutes(entry.get("start_time")) is None:
        return True
    return not (entry.get("first", True) and entry.get("last", True))


def span(entry):
    """(start, end) of a timed entry in minutes after local midnight; an
    end at midnight is the day's end."""
    start = minutes(entry.get("start_time"))
    end = minutes(entry.get("end_time"))
    if end is None:
        return start, start + DEFAULT_MINUTES
    if end <= start:                 # until midnight, or the repeated hour
        end = DAY_MINUTES if end == 0 else start + DEFAULT_MINUTES
    return start, end


def window(day_start, day_end, spans):
    """(first, last) minute of the visible hours: the user's day widened
    by the spans, rounded to full hours, two to twenty-four hours long."""
    low = minutes(day_start)
    high = minutes(day_end)
    if low is None:
        low = 0
    if high is None or high <= low:
        high = DAY_MINUTES
    for start, end in spans:
        low = min(low, start)
        high = max(high, end)
    low = low // 60 * 60
    high = min(DAY_MINUTES, -(-high // 60) * 60)
    if high - low < MIN_ROWS * ROW_MINUTES:
        high = min(DAY_MINUTES, low + MIN_ROWS * ROW_MINUTES)
        low = high - MIN_ROWS * ROW_MINUTES
    return low, high


def place(entry, low, high):
    """The item dict of a timed entry in the window low..high (minutes):
    its first row, its length in rows and the cut flags; no lane yet."""
    start, end = span(entry)
    rows = (high - low) // ROW_MINUTES
    cut_start, cut_end = start < low, end > high
    row = (max(start, low) - low) // ROW_MINUTES
    row = min(row, rows - 1)
    stop = -(-(min(end, high) - low) // ROW_MINUTES)
    length = min(max(stop - row, MIN_ITEM_ROWS), rows - row)
    return {"entry": entry, "row": row, "length": max(1, length),
            "lane": 0, "lanes": 1, "cut_start": cut_start,
            "cut_end": cut_end}


def assign_lanes(items):
    """Lanes for the timed items of one day, in place: clusters of
    overlapping rows, the lowest free lane by start time, the cluster's
    lane count on each, at most four. Returns (placed, overflow)."""
    ordered = sorted(enumerate(items),
                     key=lambda pair: (pair[1]["row"], -pair[1]["length"],
                                       pair[0]))
    placed, overflow, cluster, ends, cluster_end = [], [], [], [], -1

    def close():
        for item in cluster:
            item["lanes"] = len(ends)

    for _index, item in ordered:
        if item["row"] >= cluster_end:
            close()
            cluster, ends = [], []
        cluster_end = max(cluster_end, item["row"] + item["length"])
        free = [n for n, end in enumerate(ends) if end <= item["row"]]
        if free:
            lane = free[0]
        elif len(ends) < MAX_LANES:
            lane = len(ends)
            ends.append(0)
        else:
            overflow.append(item["entry"])
            continue
        ends[lane] = item["row"] + item["length"]
        item["lane"] = lane
        cluster.append(item)
        placed.append(item)
    close()
    placed.sort(key=lambda item: (item["row"], item["lane"]))
    return placed, overflow


def layout(days, entries_by_day, day_start, day_end, now=None, tz=None):
    """The grid of the dates `days` (dates or YYYY-MM-DD texts), their
    entries in `entries_by_day` (keyed by date or its text), the user's
    day as "HH:MM" and `now` (an aware datetime) in the zone `tz`."""
    shown = []
    for day in days:
        key = _iso(day)
        found = entries_by_day.get(day)
        if found is None:
            found = entries_by_day.get(key, [])
        shown.append((key, list(found)))
    spans = [span(e) for _key, found in shown for e in found
             if not in_band(e)]
    low, high = window(day_start, day_end, spans)
    rows = (high - low) // ROW_MINUTES
    local = timeutil.utc_to_local(now, tz) if now is not None and \
        tz is not None else now
    today = local.date().isoformat() if local is not None else None
    now_row = None
    out_days = []
    for key, found in shown:
        band = [e for e in found if in_band(e)]
        timed = [place(e, low, high) for e in found if not in_band(e)]
        items, overflow = assign_lanes(timed)
        if key == today:
            minute = local.hour * 60 + local.minute
            if low <= minute < high:
                now_row = (minute - low) // ROW_MINUTES
        out_days.append({"date": key, "today": key == today,
                         "band": band[:BAND_SHOWN], "band_all": band,
                         "band_more": max(0, len(band) - BAND_SHOWN),
                         "items": items, "overflow": overflow})
    return {"start_hour": low // 60, "end_hour": high // 60, "rows": rows,
            "hours": [_hhmm(m) for m in range(low, high, 60)],
            "now_row": now_row, "days": out_days}


def css_text():
    """The whole of www/cal/grid.css: the generated placement classes."""
    lines = [
        "/* rooms/hub2/www/cal/grid.css — the week grid's placement classes.",
        "   GENERATED by rooms/hub2/tools/make-grid-css.py from the",
        "   constants of app/cal/weekgrid.py; do not edit by hand. One row",
        "   is a quarter hour, a day column twelve lane columns:",
        "   g-rows{R}  a column of R rows (8 to 96);",
        "   g-r{N}     an item's first row is row N (0 to 95);",
        "   g-l{N}     it is N rows long (1 to 96);",
        "   g-w{K} g-x{I}  lane I of K lanes side by side (K 1 to 4).",
        "   Everything else of the grid's look is in week.css. */",
        ":root { --g-row: %s; }" % ROW_HEIGHT,
    ]
    for count in range(MIN_ROWS, MAX_ROWS + 1):
        lines.append(".g-rows%d { grid-template-rows: repeat(%d, var(--g-row)); }"
                     % (count, count))
    for row in range(MAX_ROWS):
        lines.append(".g-r%d { grid-row-start: %d; }" % (row, row + 1))
    for length in range(1, MAX_ROWS + 1):
        lines.append(".g-l%d { grid-row-end: span %d; }" % (length, length))
    for lanes in range(1, MAX_LANES + 1):
        width = COLUMNS // lanes
        for lane in range(lanes):
            lines.append(".g-w%d.g-x%d { grid-column: %d / span %d; }"
                         % (lanes, lane, lane * width + 1, width))
    return "\n".join(lines) + "\n"
