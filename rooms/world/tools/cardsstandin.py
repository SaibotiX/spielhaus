# rooms/world/tools/cardsstandin.py — a stand-in for the Anki room in a trial
# on a local machine (tools/trial.py --cards): what a place where cards are done
# asks of the house's flashcards, answered by a few lines of Python instead
# of Anki.
#
# It offers, on the trial's own port and so under the same origin as the
# World room's page, exactly what that page asks of the Anki room (www/rooms/
# anki.js has the four calls in full):
#   GET /anki/                     a page with one made-up card at a time: its
#                                  question, a button that shows the answer
#                                  and the four answers; it may be framed by
#                                  the World room's page
#   GET /anki/api/studied          the answers given, by number and by day
#   GET /anki/api/studied/cards    cards as a line of text per side
#   GET /anki/api/lent/decks       its decks: two, one with two decks inside
#                                  it, and a third of cards that are long,
#                                  in other languages, or without text
#   GET /anki/api/lent/cards       a deck's cards in order, twenty at a time
# and, for its own page, GET /anki/standin.js, GET /anki/api/standin/card,
# POST /anki/api/standin/answer and POST /anki/api/standin/day. The last one
# lets a day pass: every answer from then on, and "today", lie a day later,
# so what a day without cards costs a pond can be tried without waiting for
# the night. A day begins at four in the morning, as Anki's does. There is
# no login: the trial listens on this machine only.
#
# It is a stand-in and nothing more: it proves the World room's side
# against the calls as they are written down, not against Anki. The real
# cards are tried with the Anki room's own trial, both behind one address.

import datetime
import threading
import time

from core.web import HttpError, Response, Route, json_response

ROLLOVER = 4                     # the hour a day of studying begins at
PAGE = 500
POLICY = ("default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'self'; "
          "base-uri 'none'")
DECK = (
    ("The capital of Japan", "Tokyo"), ("The capital of Peru", "Lima"),
    ("The capital of Kenya", "Nairobi"), ("The capital of Norway", "Oslo"),
    ("The capital of Canada", "Ottawa"), ("The capital of Egypt", "Cairo"),
    ("The capital of Chile", "Santiago"), ("The capital of Greece", "Athens"),
    ("The capital of Vietnam", "Hanoi"), ("The capital of Portugal", "Lisbon"),
    ("The capital of Ghana", "Accra"), ("The capital of Mongolia", "Ulaanbaatar"),
    ("The largest planet", "Jupiter"), ("The planet nearest the sun", "Mercury"),
    ("The red planet", "Mars"), ("The planet with the widest rings", "Saturn"),
    ("Water freezes at (Celsius)", "0 degrees"), ("Water boils at (Celsius)", "100 degrees"),
    ("The metal that is liquid at room temperature", "Mercury"),
    ("The gas plants take from the air", "Carbon dioxide"),
)
# Cards that are not answered at the stand-in's page and are only read (the
# phone's feed): longer ones, some that pack several facts, some in Japanese,
# and one without text on its front.
MIXED = (
    ("Photosynthesis: where in the cell does it happen, what goes in, and what comes out?",
     "In the chloroplasts. In: light, water and carbon dioxide. Out: glucose and oxygen. The "
     "light reactions run in the thylakoid membranes, the Calvin cycle in the stroma."),
    ("The three common states of matter, and what turns one into another",
     "1. Solid: heat melts it into a liquid. 2. Liquid: heat boils it into a gas, cold freezes "
     "it into a solid. 3. Gas: cold condenses it into a liquid."),
    ("食べる", "たべる: to eat (ichidan verb). 毎朝パンを食べる。 I eat bread every morning."),
    ("猫", "ねこ: cat"),
    ("", "A picture of the water cycle"),
    ("What is a mitochondrion?",
     "An organelle with a double membrane that supplies ATP through cellular respiration: the "
     "powerhouse of the cell. It has its own DNA and its own ribosomes."),
    ("The number of days in a leap year", "366 (February has 29 days)"),
)
# The decks: (number, name, the deck it lies in or 0, its own cards, as
# places in DECK + MIXED). A card's number is its place there plus one.
DECKS = (
    (11, "Geography", 0, range(0, 12)),
    (20, "Science", 0, ()),
    (21, "Planets", 20, range(12, 16)),
    (22, "Matter", 20, range(16, 20)),
    (30, "Mixed", 0, range(20, 20 + len(MIXED))),
)
LENT_PAGE = 20                   # cards one answer of /anki/api/lent/cards holds

_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cards (stand-in)</title>
<link rel="stylesheet" href="/world/www/world.css">
</head>
<body class="wd-plain">
<main class="wd-sheet">
<p class="wd-muted">A stand-in for the Anki room, for this trial only.</p>
<p id="csWhere" class="wd-muted"></p>
<h2 id="csQuestion"></h2>
<p id="csAnswer" hidden></p>
<p><button id="csShow" type="button" class="wd-button wd-main">Show the answer</button></p>
<p id="csEases" hidden>
<button type="button" class="wd-button" data-ease="1">Again</button>
<button type="button" class="wd-button" data-ease="2">Hard</button>
<button type="button" class="wd-button" data-ease="3">Good</button>
<button type="button" class="wd-button" data-ease="4">Easy</button></p>
<p><button id="csDay" type="button" class="wd-button wd-quiet">Let a day pass</button></p>
</main>
<script src="/anki/standin.js"></script>
</body>
</html>
"""

_SCRIPT = """// the stand-in's page: one card at a time
(function () {
  "use strict";
  var card = null;
  var byId = function (id) { return document.getElementById(id); };
  function show(now) {
    card = now.card;
    byId("csWhere").textContent = "Today is " + now.today + ". Answered today: " + now.done + ".";
    byId("csQuestion").textContent = now.question;
    byId("csAnswer").textContent = now.answer;
    byId("csAnswer").hidden = true;
    byId("csEases").hidden = true;
    byId("csShow").hidden = false;
  }
  function call(method, path, body) {
    return fetch(path, {method: method, headers: {"Content-Type": "application/json"},
      body: body ? JSON.stringify(body) : undefined}).then(function (answer) { return answer.json(); }).then(show);
  }
  function turn() {
    byId("csAnswer").hidden = false;
    byId("csEases").hidden = false;
    byId("csShow").hidden = true;
  }
  byId("csShow").addEventListener("click", turn);
  document.querySelectorAll("[data-ease]").forEach(function (button) {
    button.addEventListener("click", function () {
      call("POST", "/anki/api/standin/answer", {card: card, ease: Number(button.dataset.ease)});
    });
  });
  byId("csDay").addEventListener("click", function () { call("POST", "/anki/api/standin/day", {}); });
  window.addEventListener("keydown", function (event) {
    var shown = !byId("csEases").hidden;
    if (!shown && (event.key === " " || event.key === "Enter")) { turn(); event.preventDefault(); }
    else if (shown && "1234".indexOf(event.key) >= 0 && event.key !== "") {
      call("POST", "/anki/api/standin/answer", {card: card, ease: Number(event.key)});
    }
  });
  call("GET", "/anki/api/standin/card");
}());
"""


class Cards:
    """The made-up deck, the answers given, and how many days have passed."""

    def __init__(self, clock=time.time):
        self._clock = clock
        self._lock = threading.Lock()
        self.reviews = []            # {"id", "card", "ease", "day"}, oldest first
        self.days = 0                # days that were let pass
        self.next = 0                # the card that is shown

    def _now(self):
        return self._clock() + self.days * 86400

    @staticmethod
    def day_of(seconds):
        moment = datetime.datetime.fromtimestamp(seconds) - datetime.timedelta(hours=ROLLOVER)
        return moment.date().isoformat()

    def today(self):
        return self.day_of(self._now())

    def shown(self):
        number = self.next % len(DECK)
        today = self.today()
        return {"card": number + 1, "question": DECK[number][0], "answer": DECK[number][1],
                "today": today, "done": sum(1 for review in self.reviews if review["day"] == today)}

    def answer(self, card, ease):
        with self._lock:
            now = self._now()
            last = self.reviews[-1]["id"] if self.reviews else 0
            self.reviews.append({"id": max(int(now * 1000), last + 1), "card": card, "ease": ease,
                                 "day": self.day_of(now)})
            self.next += 1

    def pass_day(self):
        with self._lock:
            self.days += 1

    def studied(self, after, since):
        today = self.today()
        with self._lock:
            found = [review for review in self.reviews
                     if (after is None or review["id"] > after)
                     and review["day"] >= (since or (today if after is None else ""))]
        return {"today": today, "reviews": found[:PAGE], "more": len(found) > PAGE}

    @staticmethod
    def cards(numbers):
        return {"cards": [{"card": number, "question": DECK[number - 1][0],
                           "answer": DECK[number - 1][1]}
                          for number in numbers if 0 < number <= len(DECK)]}

    @staticmethod
    def _inside(deck):
        """`deck` and the decks inside it, as they are listed: their rows."""
        return [row for row in DECKS if row[0] == deck or row[2] == deck]

    @classmethod
    def lent_decks(cls):
        def node(row):
            return {"id": row[0], "name": row[1],
                    "cards": sum(len(inner[3]) for inner in cls._inside(row[0])),
                    "children": [node(inner) for inner in DECKS if inner[2] == row[0]]}
        return {"decks": [node(row) for row in DECKS if row[2] == 0]}

    @classmethod
    def lent_cards(cls, deck, start):
        """The cards of `deck` and of the decks inside it from the `start`-th
        on, or None for a deck there is not."""
        rows = cls._inside(deck)
        if not rows:
            return None
        every = DECK + MIXED
        places = [(place, row[0]) for row in rows for place in row[3]]
        return {"deck": deck, "total": len(places), "from": start,
                "cards": [{"card": place + 1, "deck": home, "question": every[place][0],
                           "answer": every[place][1]}
                          for place, home in places[start:start + LENT_PAGE]]}


def routes(cards):
    def page(req):
        return Response(200, _PAGE.encode("utf-8"), [
            ("Content-Type", "text/html; charset=utf-8"), ("Content-Security-Policy", POLICY),
            ("Cache-Control", "no-store")])

    def script(req):
        return Response(200, _SCRIPT.encode("utf-8"), [
            ("Content-Type", "text/javascript; charset=utf-8"), ("Cache-Control", "no-store")])

    def one(req, name):
        return (req.query.get(name) or [""])[0]

    def studied(req):
        after = one(req, "after")
        if after and not after.isdigit():
            raise HttpError(400)
        return json_response(cards.studied(int(after) if after else None, one(req, "from")))

    def named(req):
        numbers = one(req, "cards").split(",")
        if not all(number.isdigit() for number in numbers):
            raise HttpError(400)
        return json_response(cards.cards([int(number) for number in numbers]))

    def answer(req):
        body = req.json()
        if type(body.get("card")) is not int or body.get("ease") not in (1, 2, 3, 4):
            raise HttpError(400)
        cards.answer(body["card"], body["ease"])
        return json_response(cards.shown())

    def day(req):
        cards.pass_day()
        return json_response(cards.shown())

    def lent(req):
        deck, start = one(req, "deck"), one(req, "from") or "0"
        if not (deck.isdigit() and start.isdigit()):
            raise HttpError(400)
        found = cards.lent_cards(int(deck), int(start))
        if found is None:
            return json_response({"error": "no_deck", "sentence": "There is no such deck."}, 404)
        return json_response(found)

    return [
        Route("GET", r"/anki/", page, "none"),
        Route("GET", r"/anki/login", page, "none"),
        Route("GET", r"/anki/standin\.js", script, "none"),
        Route("GET", r"/anki/api/studied", studied, "none"),
        Route("GET", r"/anki/api/studied/cards", named, "none"),
        Route("GET", r"/anki/api/lent/decks", lambda req: json_response(cards.lent_decks()), "none"),
        Route("GET", r"/anki/api/lent/cards", lent, "none"),
        Route("GET", r"/anki/api/standin/card", lambda req: json_response(cards.shown()), "none"),
        Route("POST", r"/anki/api/standin/answer", answer, "none", 4096),
        Route("POST", r"/anki/api/standin/day", day, "none", 4096),
    ]
