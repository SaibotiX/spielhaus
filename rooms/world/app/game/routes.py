# rooms/world/app/game/routes.py — the part of the API that belongs to the
# world as a whole, whatever games are played in it. Every route takes the
# page's login (or the key, for scripts such as wire.sh) and answers
# JSON; a refusal is {"error": code, "sentence": ...} with a sentence
# written for the player. A game's own routes lie in its package (games/).
#
#   GET  /world/api/state     everything the page needs at its start: the
#                             world's outline, the games, the plans that
#                             bring a part of the settings, the options,
#                             the badges, whether the AI can be asked, what
#                             the games have to say for the player's
#                             chronicles, and the stats
#   PUT  /world/api/options   {"<name>": value, ...}: any of the options
#                             (game/options.py); answers them as they are now
#   GET  /world/api/stats     the numbers kept about the player (game/stats.py)
#   POST /world/api/stats     {"counts": {"<name>": whole number, ...}}: what
#                             the page counted since it last told; answers
#                             the stats as they are now
#
# The one option that is nobody's but the world's is declared here: "ai",
# whether the AI may be used (the games and the radio ask it).

from core.web import CAP_JSON, HttpError, Route, json_response
from game import options as optionsmod
from game import stats as statsmod

AI_OPEN = "The AI room can be asked."
AI_SHUT = "The AI room cannot be reached right now: the games and the radio do without it."


def routes(app):
    app.options.flag("ai", True)

    def state(req):
        open_ = app.runner.available()
        return json_response({
            "atlas": app.atlas.for_page(), "games": list(app.games),
            "plans": app.atlas.bringing("options.js"),
            "options": app.options.all(), "badges": app.badges.all(),
            "ai": {"available": open_, "sentence": AI_OPEN if open_ else AI_SHUT},
            "record": app.record(), "stats": app.stats.all()})

    def put_options(req):
        try:
            app.options.put(req.json())
        except optionsmod.BadOption as error:
            raise HttpError(error.status, error.code, error.sentence)
        return json_response({"options": app.options.all()})

    def get_stats(req):
        return json_response({"stats": app.stats.all()})

    def post_stats(req):
        try:
            app.stats.add(req.json().get("counts"))
        except statsmod.BadCount as error:
            raise HttpError(error.status, error.code, error.sentence)
        return json_response({"stats": app.stats.all()})

    return [
        Route("GET", r"/world/api/state", state, "any"),
        Route("PUT", r"/world/api/options", put_options, "any", CAP_JSON),
        Route("GET", r"/world/api/stats", get_stats, "any"),
        Route("POST", r"/world/api/stats", post_stats, "any", CAP_JSON),
    ]
