# rooms/hub2/app/cal/weekpage.py — the Week page: the title "Week of Mon
# 20 May"; one row with Previous, Today, Next and the date field (a plain
# GET form; core/hub.js submits it when the date is complete); the link
# "Show all hours" or "Show set hours" (?all=1, the date kept); the search
# field; the hour grid of weekhtml.py (seven columns from 800 px, a grid
# that scrolls sideways inside its box below it); the legend of the
# calendars (a hidden one says so); and the links to the calendars, the
# import and the export. Every link to an entry carries this week as
# `back`. Every value passes pages.render; no inline style; the page works
# without a script.

import datetime

from core import pages, timeutil

from cal import weekdata, weekgrid, weekhtml

_NAV = """<div class="weekbar"><nav class="views" aria-label="Move">\
<a class="button" href="{prev}">&larr; Previous</a>\
<a class="button" href="{this}"{current}>Today</a>\
<a class="button" href="{next}">Next &rarr;</a></nav>
<div class="weekrow"><form class="picker" method="get" action="/hub/week" \
data-autosubmit>
<label for="week-day"><span class="sr-only">Go to the week of</span>\
<input id="week-day" type="date" name="d" value="{day}" required></label>\
{hidden}<button type="submit">Go</button></form>
<a class="button hours-toggle" href="{toggle_href}">{toggle}</a></div>
<form class="searchbar" method="get" action="/hub/week/search" \
role="search"><label for="week-q"><span class="sr-only">Search the \
calendar</span><input id="week-q" type="search" name="q" maxlength="200" \
placeholder="Search entries"></label><button type="submit">Search</button>\
</form></div>
"""
_LEGEND = ('<section class="legend" aria-label="Calendars"><ul>{items}</ul>'
           '</section>\n')
_LEGEND_ITEM = ('<li class="{cls}"><span class="dot" aria-hidden="true">'
                '</span> {name}{hidden}</li>')
_TOOLS = ('<p class="week-tools"><a class="button" href="/hub/week/new">'
          'New entry</a> <a class="button" href="/hub/week/calendars">'
          'Calendars</a> <a class="button" href="/hub/week/import">Import'
          '</a> <a class="button" href="/hub/week/export.ics">Export (.ics)'
          '</a></p>\n')
SHOW_ALL = "Show all hours"
SHOW_MINE = "Show set hours"


def _nav(first_day, today, show_all):
    week = datetime.timedelta(days=7)
    current = weekdata.monday(today) == first_day
    hidden = (pages.render('<input type="hidden" name="all" value="1">')
              if show_all else pages.Safe(""))
    return pages.render(
        _NAV, prev=weekdata.week_href(first_day - week, show_all),
        this=weekdata.week_href(today, show_all),
        next=weekdata.week_href(first_day + week, show_all),
        current=pages.Safe(' aria-current="true"') if current
        else pages.Safe(""), day=first_day.isoformat(), hidden=hidden,
        toggle_href=weekdata.week_href(first_day, not show_all),
        toggle=SHOW_MINE if show_all else SHOW_ALL)


def legend_html(app):
    found = weekdata.legend(app)
    if not found:
        return pages.Safe("")
    return pages.render(_LEGEND, items=pages.join(
        pages.render(_LEGEND_ITEM, cls=cls, name=row["name"],
                     hidden=pages.render(' <span class="meta">(hidden)'
                                         '</span>') if row["hidden"]
                     else pages.Safe(""))
        for row, cls in found))


def layout_of(app, first_day, show_all):
    """weekgrid.layout() of the seven days from `first_day`."""
    days = [first_day + datetime.timedelta(days=n) for n in range(7)]
    by_day = weekdata.entries(app, days[0], days[-1])
    start, end = weekdata.hours(app, show_all)
    now = timeutil.utc_now(app.wall_clock)
    return weekgrid.layout(days, by_day, start, end, now=now, tz=app.tz)


def page(app, day, show_all=False):
    """The Week of `day` (a date) as HTML."""
    today = timeutil.today(app.tz, app.wall_clock)
    first_day = weekdata.monday(day)
    layout = layout_of(app, first_day, show_all)
    back = weekdata.week_href(first_day, show_all)
    grid = weekhtml.grid(layout, back, weekdata.day_heads(first_day, today))
    content = pages.join([
        _nav(first_day, today, show_all),
        pages.render('<p class="error" id="week-problem"></p>'),
        pages.render('<div class="week">{g}</div>', g=grid),
        legend_html(app), pages.render(_TOOLS)])
    return pages.layout(weekdata.title(first_day), content, current="cal")
