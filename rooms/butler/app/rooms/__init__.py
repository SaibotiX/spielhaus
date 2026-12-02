# rooms/butler/app/rooms — one module per room the butler goes to. Each
# names its room (ROOM), says in one line what it does there (DOES), lists
# the environment values it needs (SECRETS), gives a path that answers
# without a login (PING, for `butler rooms`) and its errands (OPS, each
# named "<room>.<verb>"). arr.py is what the three stores share. A module
# passes on only the fields it names, cleaned (core/shape.py); it never
# returns a room's answer whole, a download address or anything from a
# settings endpoint. A room's care errands (delete, replace, move, change:
# what the user can do in the room's own page) live in <room>care.py and
# go through the second look of core/sure.py whenever they cannot be
# undone. No errand hands out a key or touches the settings of a room's
# login, address, indexers, download clients or notifications.
