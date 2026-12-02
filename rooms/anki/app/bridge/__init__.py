# rooms/anki/app/bridge — the code that runs INSIDE the engine: Anki's own
# Python (the one the official build ships) with Anki's own library. The
# room's program starts main.py there and talks to it in messages
# (frames.py). Only the files of this folder may import `anki`; the room's
# program imports nothing from here but frames.py.
