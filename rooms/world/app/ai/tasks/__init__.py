# rooms/world/app/ai/tasks — the questions the World room puts to Claude, one
# module each. A task says: KIND (a name for the AI room's own log), MODEL
# and EFFORT, SECONDS (how long the game waits before it goes on without an
# answer), SYSTEM (the fixed instructions), SCHEMA (the shape the answer
# must have), prompt(...) (the one thing asked this time) and check(data)
# (what code can verify of the answer; it answers the usable result or
# raises BadAnswer).


class BadAnswer(Exception):
    """Claude answered, but not with something the game can use."""
