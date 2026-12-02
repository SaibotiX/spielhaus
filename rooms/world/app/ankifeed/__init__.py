# rooms/world/app/ankifeed — the server's side of Card Feed, the app on the
# player's phone that shows their flashcards one after the other, a question
# and a few seconds later its answer (www/apps/ankifeed). The cards are the
# Anki room's: the page reads them there, with the player's login in that
# room, and this server asks no other room. What it does for the feed:
#
#   it keeps how far the feed has come in each deck, so that it goes on
#   from there on every device
#   when the player lets it, it has the AI rewrite the cards the feed is
#   about to show as short pairs of a question and an answer, a few cards at
#   a time, and keeps those pairs, so that a card is asked about once
#   it has the AI write notes on a deck from a sample of its cards (how
#   cards of that deck are best turned into pairs), and keeps those too
#
# Nothing of a card's own text is kept or logged: what the page hands in
# goes to the AI and is gone. What is kept is what came back.
#
#   keep       the tables, and what is read of them
#   pairs      the pairs of cards: which are there, and making the missing ones
#   guides     the notes on a deck
#   refusals   what it will not do, said for the player
#   feeds      the package as the App holds it, with the options it declares
#   routes     its API
