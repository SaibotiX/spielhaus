# rooms/world/app/ai — how the World room asks Claude for something. The room
# has no way out to the internet and no Claude of its own: a question goes
# to the AI room's job API through a socket file (door), is waited for
# beside the game (runner), and each kind of question is one module that
# says what is asked and what a usable answer looks like (tasks/).
#
# A new use of the AI is a new file in tasks/; nothing else changes.
