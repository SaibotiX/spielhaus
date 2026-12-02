# rooms/butler/app/rooms/musicaddwords.py — the sentences of music.add
# (rooms/musicadd.py, which passes them on): what a call says while the
# room is still reading, what it left behind when it came to nothing, and
# what an artist with a very long or a very short album list is told. Only
# words: nothing here reads a row or talks to a room, and no sentence
# carries a title, a name or an address.

from rooms.musicparts import KEEP_FOLDER

COUNTED = (" The butler counts these calls: the third in a row, or one made "
           "two and a half minutes after the first, is told to stop.")
STILL_READING = ("The room has the album (id %d) and is still reading its "
                 "tracks from its music database. Run `butler music.add "
                 "'%s'` once more: it looks for up to a minute and %s when "
                 "the tracks are there." + COUNTED)
THEN = {True: "starts the search",      # by the add's "search"; without it the same call
        False: "wants the album without a search of the room's own, as asked"}
STILL_LISTING = ("The room has the artist (id %d) and is still reading its "
                 "albums from its music database. Run the same music.add "
                 "once more: it looks for up to a minute and wants the "
                 "albums when they are there." + COUNTED)
NO_ALBUMS = ("The room has read this artist and lists no album for it: its "
             "music database gave none, or only kinds the house's metadata "
             "profile leaves out of an artist's list (as a rule singles, EPs "
             "and live records). `butler music.find` with \"kind\": "
             "\"album\" gives an album's id, and `music.add` with that id "
             "adds the one album whatever its kind. `butler music.delete "
             "'{\"artist\": %d}'` takes the artist out again when nothing of "
             "it is wanted (two calls; with \"keep_folder\": true added "
             "once a file was moved into its folder, so that the folder "
             "stays).")
LEFT_ARTIST = (" If artist %d was added only for this try (the room has no "
               "file of it and wants no other album of it), `butler "
               "music.delete '{\"artist\": %d}'` takes it out of the room "
               "again (two calls). " + KEEP_FOLDER)
LEFT_ALBUM = (" `butler music.delete '{\"album\": %d}'` takes the album out "
              "of the room again (two calls); left there, the room reads it "
              "again by itself at its next look at the artist.")
LEFT_ONE = (" If album %d was added only for this try, `butler music.delete "
            "'{\"album\": %d}'` takes it out of the room again (two calls; "
            "only that album's own files go, whatever else lies in the "
            "folder stays).")
STAYS = (" Left in the room, the album stays wanted and the room takes a "
         "newly posted release by itself.")
# an artist with more albums than one answer of the room holds (a composer,
# a label)
TOO_MANY = ("The room lists more albums for this artist than the butler can "
            "read in one answer (a composer or a label can have thousands), "
            "so its albums cannot be listed, nor wanted all at once. "
            "%(left)s One album goes by itself: `butler music.find` with "
            "\"kind\": \"album\" and words of its name gives its id, "
            "`music.add` with that id wants it, and the \"album\" number "
            "of that answer is the album for music.status, music.wait and "
            "music.delete.")
# ... and only for an artist the room itself has no file of (rooms/musicadd.py:
# half: an artist with a file is the user's and is never named for a delete)
TAKE_OUT = (" If the artist was added only for a try (the room has no file "
            "of it), `butler music.delete '{\"artist\": %d}'` takes it out "
            "of the room without that list (two calls). " + KEEP_FOLDER)
UNCHANGED = "Nothing was changed."
OPENED = ("the artist had come along with a single album: the room now reads "
          "all its albums")
ALONE_NOTE = ("This artist came into the room along with an album, so the "
              "room lists only the albums that were added one by one, not "
              "its whole catalogue. Another album of it: `butler music.find` "
              "with \"kind\": \"album\" gives its id for music.add. The "
              "whole list: `butler music.add` with \"artist\" (the "
              "artist's id from music.find) makes the room read all its "
              "albums; nothing more is wanted by that.")
ADDED_BARE = ("The artist was added to the room (id %d) and no album of it "
              "is wanted.")
NONE_WANTED = "No album was wanted by this call."
# an artist that came along with one album, opened by this call, whose list
# is then too long: the opening is told and set back here, else
# music.albums would be refused from then on
SHUT_AGAIN = ("The artist had come along with a single album. The butler "
              "had the room read all its albums (in this call or one before "
              "it) and, the list being too long, has now "
              "set the artist back to the albums that were added one by "
              "one: the room drops the others again by itself in some "
              "minutes, and until then `butler music.albums` of it is "
              "refused like this call. " + NONE_WANTED)
STAYS_OPEN = ("The artist had come along with a single album, and the butler "
              "had the room read all its albums. That could not be set "
              "back just now (the room did not take it), so `butler "
              "music.albums` of it is refused meanwhile, like this call; "
              "the next call that meets the list tries to set it back "
              "again. " + NONE_WANTED)
NOTHING_YET = ("Nothing is wanted yet: `butler music.albums` lists the "
               "artist's albums, `music.add` with an album wants one.")
NOTHING_MORE = ("Nothing more is wanted by this call (what was wanted of the "
                "artist before still is): `butler music.albums` lists its "
                "albums with their state, `music.add` with an album wants "
                "one.")
LEFT_SOMEWHERE = (" `butler music.list` shows the artists with their "
                  "tracks: one with tracks 0/0 (no file, and no track of it "
                  "wanted) that an earlier try left behind goes with `butler "
                  "music.delete` and its \"artist\" id (two calls); the "
                  "first call says how many albums the room lists for it "
                  "and how many of them it wants. " + KEEP_FOLDER)
