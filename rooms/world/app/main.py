# rooms/world/app/main.py — the World room's start: the environment, the App
# that every request sees, and the server on port 8094 of the plain network
# (Caddy passes /world/... through as spielhaus-world:8094).
#
# The room is a small 2D world to walk through, drawn in the page
# (rooms/world/www); each place of it is a game. This program serves the
# page, keeps what the player chose and won, and runs the server's side of
# each game (GAMES below; app/games). A screen of the world shows the
# house's films (app/films), and a pond of the world lives by the cards the
# player answered (app/pond). Beside the game it runs a radio (app/radio):
# the house's music, played in the page; and for the phone's feed of cards
# it keeps what the AI made of them (app/ankifeed).
#
# Started in the container as `python3 -B -E -s /app/main.py`. The
# environment is read once: WORLD_DATA (required: the room's own folder),
# WORLD_PASSWORD and WORLD_API_KEY (required: the room refuses to start when
# one is empty), WORLD_LANGUAGE (the folder with the tokenizer's dictionary
# and the two word tables, read-only), WORLD_DICT (the handed-in
# dictionaries, read-only), WORLD_EBOOKS (the library's books, read-only),
# WORLD_MUSIC (the library's music, read-only: what the radio plays),
# WORLD_SERIES, WORLD_MOVIES and WORLD_TUBE (the library's films, read-only:
# what a screen of the world shows),
# WORLD_AI_DOOR (the socket file of the AI room's job API; when it is not
# there, the game does without the AI), WORLD_BUTLER_DOOR (the socket file
# on which the butler takes the radio's errands; when it is not there, the
# radio plays what the house has and fetches nothing) and TZ. The house's
# reader, the KOReader room, knows the folder of WORLD_EBOOKS as "books"
# (Settings.reader_books). The two secrets are
# then removed from the process environment. There is no request log: the log
# holds states, counts and error classes only, never a book's name or a
# word the player typed.

import os
import random
import sys
import threading
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOM_DIR = os.path.dirname(APP_DIR)
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from ai import door as doormod
from ai import runner as runnermod
from ankifeed import feeds as feedsmod
from ankifeed import routes as feedroutes
from core import auth as authmod
from core import codehash, coreroutes, static, web
from core import store as storemod
from ebooks import shelf as shelfmod
from films import routes as filmroutes
from films import shelves as shelvesmod
from game import atlas as atlasmod
from game import badges as badgesmod
from game import options as optionsmod
from game import routes as gameroutes
from game import stats as statsmod
from games import reading as readinggame
from games import vocabulary as vocabularygame
from pond import ponds as pondsmod
from pond import routes as pondroutes
from radio import audio as audiomod
from radio import butler as butlermod
from radio import library as librarymod
from radio import routes as radioroutes
from radio import wishes as wishesmod
from vocabulary import gatherer as gatherermod
from vocabulary import knowledge as knowledgemod
from vocabulary import tongue as tonguemod

PORT = 8094
SWEEP_SECONDS = 3600
SECRETS = ("WORLD_PASSWORD", "WORLD_API_KEY")
# The games an encounter can start, in the order the settings show them. A
# game is a package of app/games and a folder of www/games under one name.
GAMES = (vocabularygame, readinggame)


class ConfigError(Exception):
    """The environment is unusable; the message names a variable only."""


class Settings:
    """The environment, read once."""

    REQUIRED = ("WORLD_DATA", "WORLD_PASSWORD", "WORLD_API_KEY")

    def __init__(self, data_dir, password, api_key, language_dir="/language", dict_dir="/dict",
                 ebooks_dir="/library/books", music_dir="/library/music", ai_door="",
                 butler_door="", reader_books="books", film_dirs=None):
        self.data_dir = data_dir
        self.password = password
        self.api_key = api_key
        self.language_dir = language_dir
        self.dict_dir = dict_dir
        self.ebooks_dir = ebooks_dir
        self.music_dir = music_dir
        self.ai_door = ai_door
        self.butler_door = butler_door
        self.reader_books = reader_books
        # kind of film -> the folder of the library it lies in
        self.film_dirs = dict(film_dirs or {})

    @classmethod
    def from_env(cls, env):
        for name in cls.REQUIRED:
            if not env.get(name, ""):
                raise ConfigError("%s is empty" % name)
        return cls(env["WORLD_DATA"], env["WORLD_PASSWORD"], env["WORLD_API_KEY"],
                   language_dir=env.get("WORLD_LANGUAGE", "/language"),
                   dict_dir=env.get("WORLD_DICT", "/dict"),
                   ebooks_dir=env.get("WORLD_EBOOKS", "/library/books"),
                   music_dir=env.get("WORLD_MUSIC", "/library/music"),
                   ai_door=env.get("WORLD_AI_DOOR", ""),
                   butler_door=env.get("WORLD_BUTLER_DOOR", ""),
                   film_dirs={"series": env.get("WORLD_SERIES", "/library/tv"),
                              "movies": env.get("WORLD_MOVIES", "/library/movies"),
                              "tube": env.get("WORLD_TUBE", "/library/tube")})


class App:
    """Everything a request needs."""

    def __init__(self, settings, www_dir=os.path.join(ROOM_DIR, "www"), tongue=None,
                 chance=random.random):
        # tongue: the room's Japanese; a caller may hand in a small stand-in.
        # chance(): a number in [0, 1), for whatever is drawn by lot; a
        # caller may hand in one that rolls no dice
        self.settings = settings
        os.makedirs(settings.data_dir, mode=0o700, exist_ok=True)
        self.store = storemod.Store(os.path.join(settings.data_dir, "room.db"))
        self.auth = authmod.Auth(self.store, settings.password, settings.api_key)
        self.auth.forget_sessions_if_rotated()
        self.auth.prune()
        self.files = static.Files(www_dir)
        # the games the server can deal for, each with its levels of
        # difficulty; a game without its page would only show as a hole
        self.atlas = atlasmod.Atlas(self.files, {game.NAME: game.LEVELS for game in GAMES})
        for game in GAMES:
            for part in ("game.js", "options.js"):
                if "games/%s/%s" % (game.NAME, part) not in self.files.paths():
                    raise atlasmod.BadWorld("the game %s has no www/games/%s/%s"
                                            % (game.NAME, game.NAME, part))
        self.options = optionsmod.Options(self.store)
        self.badges = badgesmod.Badges(self.store, self.atlas)
        self.stats = statsmod.Stats(self.store)
        self.shelf = shelfmod.Shelf(self.store, settings.ebooks_dir)
        self.tongue = tongue or tonguemod.Tongue(settings.language_dir, settings.dict_dir)
        self.knowledge = knowledgemod.Knowledge(self.store)
        self.gatherer = gatherermod.Gatherer(self.store, self.shelf, self.tongue, self.knowledge)
        self.runner = runnermod.Runner(doormod.Door(settings.ai_door))
        self.routes = []
        for module in (coreroutes, static, gameroutes):
            self.routes.extend(module.routes(self))
        # each game brings its options and its rows of the API
        self.games = {game.NAME: game.Game(self) for game in GAMES}
        for game in self.games.values():
            self.routes.extend(game.routes())
        # the house's films, for the screens of the world
        self.films = shelvesmod.Films(settings.film_dirs)
        self.routes.extend(filmroutes.routes(self))
        # the ponds of the world, which live by the cards the player answered
        self.ponds = pondsmod.Ponds(self.store, self.atlas, self.runner, self.options.ai, chance)
        self.routes.extend(pondroutes.routes(self))
        # the phone's feed of cards: how far it has come, and what the AI made
        # of the cards and of a deck
        self.feeds = feedsmod.Feeds(self.store, self.runner, self.options)
        self.routes.extend(feedroutes.routes(self))
        # the radio, beside the game: the house's music, a song's bytes, and
        # the wishes, which use the room's way to Claude and whether the
        # player lets the AI be used
        self.library = librarymod.Library(settings.music_dir)
        self.audio = audiomod.Audio(self.library)
        self.wishes = wishesmod.Wishes(self.library, self.runner,
                                       butlermod.Butler(settings.butler_door), self.options.ai)
        self.code = codehash.code_hash(APP_DIR, www_dir)
        self.routes.extend(radioroutes.routes(self))

    def record(self):
        """What the games have to say for the player's chronicles, as it is now."""
        return [line for game in self.games.values() for line in game.record()]

    def sweep(self):
        self.auth.prune()
        for game in self.games.values():
            game.sweep()
        self.ponds.sweep()
        self.feeds.sweep()
        self.wishes.sweep()

    def close(self):
        self.store.close()


def _every(seconds, step):
    while True:
        time.sleep(seconds)
        try:
            step()
        except Exception as error:  # the sweep must go on; logged by class
            web.log_error_class(error)


def main():
    web.install_hooks()
    os.umask(0o077)
    try:
        settings = Settings.from_env(os.environ)
        for name in SECRETS:
            os.environ.pop(name, None)
        app = App(settings)
    except (ConfigError, static.BadName, atlasmod.BadWorld) as error:
        print("world: refusing to start: %s" % error, flush=True)
        sys.exit(1)
    print("world: started code=%s grids=%d" % (app.code[:12], len(app.atlas.grids)), flush=True)
    threading.Thread(target=_every, args=(SWEEP_SECONDS, app.sweep), name="world-sweep",
                     daemon=True).start()
    server = web.make_server(app, "0.0.0.0", PORT)
    print("world: listening on port %d" % server.server_address[1], flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
