# rooms/world/app/pond — the server's side of a pond of the world (the plan
# www/plans/pond) and of what hangs on it: its tree (www/plans/tree) and its
# book (www/plans/book). The pond is fed with cards: the page tells which
# cards the player answered, and the room keeps what becomes of them.
#
#   every so many cards a koi comes to the pond, of a kind drawn by chance
#   a full pond gives its oldest koi to the tree, as a brooch, for good
#   a full tree goes into the book, and a young one grows in its place
#   a day with too few cards costs the pond its rarest koi
#
# Everything is kept in the room's database, so the garden is the same on
# every device and outlives a browser that forgets. The numbers are the
# place's own (its grid.json), read through the atlas: nothing here knows a
# place.
#
#   sites      which ponds the world has, each with its tree and their numbers
#   days       a day of studying, by its name
#   keep       the tables, and what is read of them for the page
#   rules      what becomes of cards that were answered
#   planting   an old tree planted out in its place, and taken back
#   summaries  the one line the AI says about a koi's cards
#   refusals   what it will not do, said for the player
#   ponds      the pond package as the App holds it
#   routes     its API
