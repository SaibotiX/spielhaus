# rooms/ai/app/link — the AI room's side of the link to the hub: the two
# commands Claude Code runs in a hub session, `hub` (hubcli: the hub's ops
# over its socket /link/hub.sock) and `hub-pdf` (pdftool: PDF pages read,
# rendered and made with the PDF helper), and the small wrappers the room
# writes into /data/bin at every start (commands). The socket the hub calls
# is core/web.py's; the sessions it starts are terminal/linkroutes.py's. The
# third command, `butler` (butlercli), reaches the house's butler (the room
# rooms/butler, which runs errands in the other rooms) over its socket
# /butler/butler.sock; the relay that lets the butler into this tunnel's
# namespace lives in app/relay and runs in a container of its own.
