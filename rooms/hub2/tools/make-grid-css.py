#!/usr/bin/env python3
"""rooms/hub2/tools/make-grid-css.py: writes rooms/hub2/www/cal/grid.css,
the fixed placement classes of the week grid, from the constants of
rooms/hub2/app/cal/weekgrid.py (weekgrid.css_text()).

Run on a local machine after changing those constants, never mounted; the
file it writes is committed and served as a static file, and the served
file must equal this output:
  python3 rooms/hub2/tools/make-grid-css.py
Standard library only; the output is deterministic.
"""
import os
import sys

HUB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HUB, "app"))

from cal import weekgrid


def main():
    target = os.path.join(HUB, "www", "cal", weekgrid.CSS_NAME)
    text = weekgrid.css_text()
    with open(target, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print("make-grid-css: wrote www/cal/%s (%d lines)"
          % (weekgrid.CSS_NAME, text.count("\n")))


if __name__ == "__main__":
    main()
