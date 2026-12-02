# rooms/vlc/app/api/library.py — what the house has to play.
#
#   GET /vlc/api/library            the shelves (series, movies, tube,
#                                   music) with how many files each holds,
#                                   whether VLC itself is there, and what
#                                   was begun and not finished
#   GET /vlc/api/library/<shelf>    one shelf: its folders and files

from core.web import HttpError, Route, json_response

SHELF = r"/vlc/api/library/(?P<shelf>[a-z]{1,16})"
NOTHING = ("There is nothing in the house's library yet. What the Movies, Series, Tube and Music "
           "rooms bring in shows up here.")
NO_SHELF = "The house has no such shelf."
NO_VLC = ("VLC itself was not handed in to this room yet, so only what your browser plays by "
          "itself can be played (rooms/vlc/tools/bundle.sh, then rooms/vlc/tools/handin.sh).")


def routes(app):
    def shelves(req):
        found = app.library.shelves()
        recent = []
        for ident in app.places.recent():
            known = app.library.find(ident)
            place = app.places.of(ident)
            if known is None or place is None:
                continue
            shelf, entry = known
            recent.append({"id": entry.id, "title": entry.title, "kind": entry.kind,
                           "shelf": shelf.id, "picture": entry.picture is not None,
                           "second": place["second"], "length": place["length"]})
        installed = app.build.installed()
        return json_response({
            "shelves": found, "recent": recent,
            "vlc": {"installed": installed, "version": app.build.version() if installed else ""},
            "sentence": "" if any(shelf["files"] for shelf in found) else NOTHING,
            "note": "" if installed else NO_VLC})

    def shelf(req):
        found = app.library.shelf(req.params["shelf"])
        if found is None:
            raise HttpError(404, "no_shelf", NO_SHELF)
        found.look()
        return json_response(found.catalogue())

    return [
        Route("GET", r"/vlc/api/library", shelves, "any"),
        Route("GET", SHELF, shelf, "any"),
    ]
