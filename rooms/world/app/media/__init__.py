# rooms/world/app/media — the files of the library that the page plays
# itself: the music the radio plays and the films a screen shows. `files`
# says which files of a folder there are, under which names, and opens one
# without ever following a link; `stream` sends a file's bytes to a player
# that asks for it in parts. What a song or a film is called and how they
# are grouped is the business of whoever lists them (radio/library.py,
# films/shelves.py): nothing here knows either.
