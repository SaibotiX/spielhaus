# rooms/swarm/app/keeper — what keeps the room within its bounds: the valve
# that lets the crawler run or holds it (valve.py), the breaker that holds
# it when the server itself is in trouble (breaker.py), the storage cap
# with its generations and archives (cap.py, archive.py, merge.py), the
# list of what happened (events.py) and the loop that ties them together
# (keeper.py).
