# rooms/butler/app/rooms/serieswords.py — sentences of the series room's
# help (rooms/series.py, which passes them on): the states a status names,
# what "season" and "episodes" mean in every errand, and the long help of
# series.status and series.releases. Only words: nothing here reads a row
# or talks to a room, and no sentence carries a name or an address.

from core import shape

STATES = ("States: have, partly, importing, downloading, queued, getting_info "
          "(a torrent whose description the torrent client has not been "
          "given by anyone yet; nothing of it can be downloaded until "
          "somebody has it), paused, waiting, grabbed, searching, stuck, "
          "wanted, not_released (no wanted episode has aired yet), "
          "not_wanted (the room looks for nothing of it: it was unwanted; "
          "series.add wants it again). have means everything the room "
          "looks for is there: a season of which single episodes were "
          "wanted says have once those are in, and its note and "
          "\"not_wanted_episodes\" name the aired episodes of it that "
          "nobody wanted.")
# A series the database numbers by the year (seasons 1987, 1988 ...) is
# asked for by those numbers, so the help says how such seasons are called.
SEASON = ("season: one season only (0 is the specials; a series its database "
          "numbers by the year has seasons like 1987, as series.find's "
          "\"season_numbers\" and series.status show): everything in the "
          "answer is about that season, which the answer names.")
EPISODES = ("episodes: with season, only these episodes of it, like [2, 3]: "
            "the errand looks at, follows and changes nothing else.")

# ---- series.status ---------------------------------------------------------

COUNTS = ("\"have\" counts the episodes with a file, \"wanted\" those and "
          "the wanted ones that have aired; \"seasons\" does so per season, "
          "\"missing\" names aired wanted episodes without a file (S01E03). "
          "A series not wanted as a whole wants nothing: its seasons say "
          "monitored false, and \"wanted\" is only what is there (= \"have\"). "
          "An episode the series database gives no air date has aired when "
          "the series has ended (it is wanted, searched and counted like any "
          "other); of a series that still runs it has not, and the hint says "
          "that no date is known.")
DOWNLOADS = ("\"downloads\" has one row per download (a season pack names "
             "its \"episodes\"; a row with \"seen\" was found in the "
             "download client itself while the room's own list had lost "
             "it; one with \"not_wanted\" is of something the room no "
             "longer looks for, and its note names the stop), the same "
             "rows series.queue shows.")
HISTORY = ("\"history\" holds the newest six events and, behind them, "
           "every older failed download, one line per download. "
           "\"download\" is one download's own word (the same on its "
           "grab, its failure, its import and its row in "
           "\"downloads\"), \"posted\" the day its release was posted: "
           "one name is posted more than once, and these two tell the "
           "posts apart. \"history_note\" says how many downloads "
           "failed in all when older grabs are left out.")
BLOCKED = ("\"blocked\" counts the releases on the room's blocklist "
           "(series.blocklist), post by post: two posts with one name "
           "count twice, and \"names\" then says how many names they "
           "share. Each is one post that the room does not "
           "take again; another post with the same name is another "
           "release to it, and \"same_name\" says so when one is on "
           "its way. \"lost\" is a grab that came to nothing without a "
           "failure, \"next_airs\" when the next wanted episode airs "
           "(state not_released). Times are UTC.")

# ---- series.releases -------------------------------------------------------

RELEASES = (
    "season: 0 is the specials. episode: one episode; the answer "
    "is then \"releases\", as in movies.releases.",
    "Without episode the whole season, sorted by what a row is "
    "for: \"packs\" (whole-season releases, up to 8), \"episodes\" "
    "(for each missing episode up to 3 releases, each with "
    "\"covers\": S01E05), \"nothing_for\" (missing episodes "
    "nobody offers), \"other\" (up to 5 rows the room's fields "
    "do not place), \"found\" (all rows), \"note\" (how to choose).",
    "A season's list leaves a row out for one of four reasons, and says "
    "how many of each: \"not_missing\" (the row brings only episodes of "
    "the season that are in the library already or not wanted; the note "
    "names them), \"not_out\" (it brings an episode that is wanted but "
    "not out yet as the room counts; the note says so), \"elsewhere\" "
    "(it is for another season, or for an "
    "episode the series does not list), and the rest of \"found\" less "
    "\"shown\" (more rows than the list shows for a pack or an episode).",
    "Every row has a handle in \"release\" for series.grab and "
    "\"ok\": false with \"why_not\" for those the room would not "
    "take by itself. disk_free is the room left on the disk: the "
    "house pauses downloads " + shape.PAUSES + ", and a Usenet "
    "download needs about twice its size while it is unpacked.",
    "A row counts for what it brings: one listed for an episode "
    "that is a pack, or holds other episodes too, says so in "
    "\"covers\"; a row of another season is left out. A row with "
    "\"doubt\" may be a release of another series of the same "
    "name: its name lacks the year this series is told by.",
    "replace: true lists them for what has its file already (an "
    "episode, or the season's episodes that are there); "
    "series.replace then takes one in their place.")
