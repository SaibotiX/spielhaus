# rooms/butler/app/rooms/tubewords.py — the tube room's sentences for a
# download that failed, in the house's words (rooms/tubeparts.py passes
# them on and tells which one fits a downloader's text). Only words:
# nothing here reads a row or talks to a room, and no sentence carries a
# title, a name or an address.
#
# Each sentence is for one cause, and the causes are told apart on purpose:
#   wall         the usual video site's bot wall or rate limit against the
#                house's exit; asking more makes it worse, so the butler
#                sends nothing for an hour and the house hops to another
#                exit (rooms/tube/probe.sh reads the same wall)
#   blocked      another site that lets no VPN or data-center address in at
#                all. Nothing else is held back for it, and no retry
#                through the same exit helps
#   unavailable  the site says the video is gone
#   reader       the house's downloader cannot read the site's page
#   other        anything else: the downloader's own words, or (SILENT)
#                that the room has none, when its downloader ended with a
#                failure and no message

RETRIES = 3             # how often one address is tried again (a retry, or an add anew)

WALL = ("The site refuses the VPN tunnel's exit right now (its bot wall or a "
        "rate limit); nothing is wrong with the address, and adding or "
        "retrying more makes it worse. The house hops to another exit by "
        "itself while the Tube page is open in the user's browser and then "
        "fetches the failed ones again; on the server `bin/spielhaus relay "
        "hop` does it at once. Never a sign-in, never cookies.")
# A name that could not be looked up is one of two things, and the
# downloader's words often do not tell which: a name that does not exist,
# or a tunnel without a name service for a moment. The sentence says both,
# and what one retry shows; words that say outright that the name service
# answered and knows no such name are their own cause (NO_SUCH_NAME). A
# retry of such a one is not refused: the downloader's words are not proof
# enough for that.
NO_NAME_SERVICE = ("The site's name could not be looked up. Either the name "
                   "does not exist (a slip in the address: check it first; "
                   "such a name fails the same way every time), or the VPN "
                   "tunnel had no name service at that moment (some seconds "
                   "while its exit changes). One `butler tube.retry` with "
                   "its url tells which: when it fails with the same words "
                   "again, the name is wrong and no further try helps (one "
                   "address at most %d times)." % RETRIES)
NO_SUCH_NAME = ("The name service answered and knows no site by this name: "
                "almost certainly a slip in the address. Check it; `butler "
                "tube.delete` takes the failed entry out, and `butler "
                "tube.add` fetches the right address. Only when the address "
                "is surely right is one `butler tube.retry` worth it (one "
                "address at most %d times)." % RETRIES)
UNAVAILABLE = ("The site says the video is not available (removed, private, "
               "or not shown in the exit's country), or it has no page at "
               "this address at all (it answered 404: then check the address "
               "first); fetching it again does not help, another upload of "
               "the same thing is the way.")
BLOCKED = ("This site refuses the house's exit: it lets no address of a VPN "
           "service or a data center in, as the downloader itself says. "
           "Nothing is wrong with the address or with the house's "
           "downloader, and it is not the wall of the usual video site: "
           "other sites go on working, and nothing else is held back. "
           "Fetching it again through the same exit fails the same "
           "way. Tell the user: another exit may be let in (on the server "
           "`bin/spielhaus relay hop` changes it; `butler tube.add` then "
           "fetches the address anew), and a site that refuses every such "
           "address stays closed to the house. Look for the same thing on "
           "another site meanwhile. Never a sign-in, never cookies.")
READER = ("The house's downloader cannot read this page: its reader for "
          "that site fails (the site changed, or the house's downloader is "
          "older than the change). Fetching it again, or another address of "
          "the same site, fails the same way; nothing is wrong with the "
          "house's exit. Tell the user that the house's downloader has to "
          "be updated for that site, and look for the same thing on "
          "another site meanwhile.")
OTHER = ("The downloader's own words are in “problem”; `butler tube.retry` "
         "with its url fetches it again (one address at most %d times). "
         "When it fails the same way, tell the user what the problem says."
         % RETRIES)
NO_WORDS = "the room gives no reason: its downloader ended without a message"
SILENT = ("The room gives no reason for this failure: its downloader ended "
          "without a message. Often the site then gave it no video or sound "
          "it could take (not in the quality asked for, or none at all). "
          "`butler tube.retry` with its url fetches it again (one address at "
          "most %d times). When it fails the same way, tell the user that "
          "the room gives no reason; its log on the server says more "
          "(`bin/spielhaus logs tube`)." % RETRIES)
STILL_WALL = ("The site still refuses the VPN tunnel's exit: %d sends that "
              "went out with \"anyway\" ended on its wall within an hour. "
              "Nothing more is sent for the next %d minutes, with or "
              "without \"anyway\". Tell the user that the hop did not "
              "help; on the server `bin/spielhaus relay status` shows where "
              "the exit is. Never a sign-in, never cookies.")
# The room's no to an add of which it kept no entry: the sentences above
# name `butler tube.retry` and `butler tube.delete` for "its" entry, and
# there is none (such a step is refused as unknown, and nothing is counted
# against "at most 3 times"), so these name the add itself.
OTHER_ADD = ("The downloader's own words are in “problem”. The room kept no "
             "entry for this address, so `butler tube.retry` has nothing to "
             "fetch again: the same `butler tube.add` tries it once more. "
             "When it is refused the same way, tell the user what the "
             "problem says.")
SILENT_ADD = ("The room gives no reason for this refusal: its downloader "
              "ended without a message. Often the site then gave it no video "
              "or sound it could take (not in the quality asked for, or none "
              "at all). The room kept no entry for this address: the same "
              "`butler tube.add` tries it once more. When it is refused the "
              "same way, tell the user that the room gives no reason; its "
              "log on the server says more (`bin/spielhaus logs tube`).")
NO_NAME_ADD = ("The site's name could not be looked up. Either the name does "
               "not exist (a slip in the address: check it first; such a "
               "name fails the same way every time), or the VPN tunnel had "
               "no name service at that moment (some seconds while its exit "
               "changes). The room kept no entry for this address: the same "
               "`butler tube.add` once more tells which. When it fails with "
               "the same words again, the name is wrong and no further try "
               "helps.")
NO_SUCH_ADD = ("The name service answered and knows no site by this name: "
               "almost certainly a slip in the address. Check it and give "
               "`butler tube.add` the right one; the room kept no entry for "
               "this address.")
UNKEPT = {OTHER: OTHER_ADD, SILENT: SILENT_ADD, NO_NAME_SERVICE: NO_NAME_ADD,
          NO_SUCH_NAME: NO_SUCH_ADD}
# A failed entry under an address the butler's door refuses (typed on the
# Tube page: a number, a name that is never on the web, a login inside it).
# The sentences above name `butler tube.retry` with its url, and tube.retry
# refuses such an address, so its row names what works instead.
NOT_SENT = ("The downloader's own words are in “problem”. The butler does "
            "not fetch this one again: its address is one the butler never "
            "has the room fetch (a number or a name that is not on the web, "
            "or one with a login, a blank or a quote in it), so `butler "
            "tube.retry` and `butler tube.add` refuse it. `butler "
            "tube.delete` with this row's url (its \"handle\" where the row "
            "has one) takes the failed entry out (two calls); only the user "
            "can start it again, on the Tube page. Tell the user what the "
            "problem says.")
# ... and what tube.retry answers when it is asked for such an entry all
# the same (by the row's handle, or by a page the room lists under such an
# address), and what its sweep says of the ones it left alone.
NO_RETRY = ("Nothing was sent, and no try was counted: this entry stands "
            "under an address the butler never has the room fetch (a number "
            "or a name that is not on the web, or one with a login, a blank "
            "or a quote in it). `butler tube.delete` takes the failed entry "
            "out (two calls); only the user can start it again, on the Tube "
            "page.")
NOT_SWEPT = ("These failed entries stand under an address the butler never "
             "has the room fetch, so no errand fetches them again; each one's "
             "row in `butler tube.list` says what takes it out.")
LEFT = ("The room keeps a failed entry for this address all the same: "
        "`butler tube.list` shows it under \"done\", and `butler "
        "tube.delete` with its url takes that entry out (two calls).")
