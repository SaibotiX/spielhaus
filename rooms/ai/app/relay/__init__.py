# rooms/ai/app/relay — the relay the butler reaches this namespace's rooms
# through (relay.py). It runs as its own small container beside the AI room
# (the service ai-relay), never inside it: the socket files it listens on
# are not mounted into the AI room.
