# rooms/world/app/pond/days.py — a day of studying, by its name: the date it
# began on, written 2030-05-20. Which moment belongs to which day is not
# decided here: the room that holds the cards says so (a day there begins at
# an hour of the player's choosing), and this room only counts in days.

import datetime
import re

_DAY = re.compile(r"2[0-9]{3}-[0-9]{2}-[0-9]{2}")


def is_day(value):
    """Is `value` a day's name (of this millennium)?"""
    if not isinstance(value, str) or not _DAY.fullmatch(value):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def shifted(day, days):
    """The day `days` after `day` (before it, for a number below 0)."""
    return (datetime.date.fromisoformat(day) + datetime.timedelta(days=days)).isoformat()


def apart(first, last):
    """How many days `last` lies after `first`."""
    return (datetime.date.fromisoformat(last) - datetime.date.fromisoformat(first)).days
