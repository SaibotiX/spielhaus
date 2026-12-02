# rooms/world/app/games — the server's side of the games an encounter can
# start, one package each, under the name its page has in www/games/<name>/.
# A game keeps everything of its own in its package: its rules, its state,
# its routes, its options. What it shares with others it takes from the App
# (the e-books' shelf, the room's Japanese, the way to the AI, the badges).
#
# A game's package offers:
#   NAME           its name: an encounter's "game" in a grid.json
#   LEVELS         the names of its levels of difficulty (an encounter's
#                  "difficulty" is one of them)
#   Game(app)      made once at the room's start; it declares the game's
#                  options (app.options) and answers
#                    routes()   its rows for the API, under /world/api/
#                    sweep()    the hourly clean-up of what it holds in memory
#                    record()   what it has to say for the player's chronicles:
#                               a list of sentences, the present state
#
# A new game is a package here, a folder in www/games/ and its line in the
# GAMES of app/main.py; nothing of another game changes.
