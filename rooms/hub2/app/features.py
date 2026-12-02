# rooms/hub2/app/features.py — the ordered list of the hub's features.
# The App migrates, starts and routes them in this order, and the shell
# links their stylesheets and scripts in this order; core comes first.
# Each package is imported here by name (never dynamically), so adding a
# feature means adding its import and its FEATURE to the list.

import ai
import cal
import core
import dump
import files
import pdf
import pemacs

FEATURES = (
    core.FEATURE,
    cal.FEATURE,
    files.FEATURE,
    pdf.FEATURE,
    pemacs.FEATURE,
    dump.FEATURE,
    ai.FEATURE,
)
