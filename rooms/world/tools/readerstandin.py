# rooms/world/tools/readerstandin.py — a stand-in for the KOReader room in a
# trial on a local machine (tools/trial.py --reader): what the reading game asks
# of the house's reader, answered by a few lines of Python instead of
# KOReader.
#
# It offers, on the trial's own port and so under the same origin as the
# World room's page, exactly what the game uses (www/games/reading/reader/
# koreader.js has the two calls in full):
#   GET  /koreader/              a page that shows the open book's text, a
#                                few sentences at a time, with a button back
#                                and a button forward; it may be framed by
#                                the World room's page
#   GET  /koreader/api/reading   what that page shows, and the stretch from
#                                a position to the end of the furthest page
#   POST /koreader/api/open      open a book of the trial's --ebooks folder
# and, for its own page, GET /koreader/standin.js and POST
# /koreader/api/turn. A position is "/s.<n>", the number of a sentence in
# the book. There is no login: the trial listens on this machine only.
#
# It is a stand-in and nothing more: it proves the World room's side
# against the calls as they are written down, not against KOReader. The
# real reader is tried with the KOReader room's own trial.

import os
import re

from core.web import HttpError, Response, Route, json_response
from ebooks import epub
from vocabulary import items as itemsmod

PAGE_SENTENCES = 7               # sentences on one page of the stand-in
POSITION = re.compile(r"/s\.(\d{1,7})")
POLICY = ("default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'self'; "
          "base-uri 'none'")

_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reader (stand-in)</title>
<link rel="stylesheet" href="/world/www/world.css">
</head>
<body class="wd-plain">
<main class="wd-sheet" id="rsSheet">
<p class="wd-muted">A stand-in for the KOReader room, for this trial only.</p>
<p id="rsWhere" class="wd-muted"></p>
<div id="rsText" lang="ja"></div>
<p><button id="rsBack" type="button" class="wd-button">&larr; Back</button>
<button id="rsForward" type="button" class="wd-button wd-main">Forward &rarr;</button></p>
</main>
<script src="/koreader/standin.js"></script>
</body>
</html>
"""

_SCRIPT = """// the stand-in reader's page: shows what the stand-in has open
(function () {
  "use strict";
  var where = document.getElementById("rsWhere");
  var text = document.getElementById("rsText");
  function show(now) {
    where.textContent = now.book ? "Page " + now.page + " of " + now.pages : "No book is open.";
    text.replaceChildren();
    (now.lines || []).forEach(function (line) {
      var p = document.createElement("p");
      p.textContent = line;
      text.append(p);
    });
  }
  function turn(by) {
    fetch("/koreader/api/turn", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({by: by})}).then(function (answer) { return answer.json(); }).then(show);
  }
  document.getElementById("rsBack").addEventListener("click", function () { turn(-1); });
  document.getElementById("rsForward").addEventListener("click", function () { turn(1); });
  window.addEventListener("keydown", function (event) {
    if (event.key === "PageDown") { turn(1); } else if (event.key === "PageUp") { turn(-1); }
  });
  turn(0);
  window.setInterval(function () { turn(0); }, 1500);     // another book may have been opened
}());
"""


class Reader:
    """The book that is open, and the page of it that is shown."""

    def __init__(self, books_dir, name="books"):
        self._root = books_dir
        self._name = name
        self.book = ""               # the open book as the reader names it: "<name>/<path>"
        self.sentences = []
        self.page = 0                # counted from 0

    def open(self, book):
        """Open the book at `book` ("<name>/<path inside the books folder>");
        False when there is no such book."""
        head, _, path = book.partition("/")
        full = os.path.realpath(os.path.join(self._root, path))
        if (head != self._name or not path
                or not full.startswith(os.path.realpath(self._root) + os.sep)
                or not os.path.isfile(full)):
            return False
        try:
            opened = epub.Epub(full)
        except epub.BadEbook:
            return False
        try:
            self.sentences = [text for chapter in range(opened.chapters)
                              for paragraph in opened.paragraphs(chapter)
                              for text, _ in itemsmod.sentences(paragraph)]
        finally:
            opened.close()
        self.book, self.page = book, 0
        return True

    def pages(self):
        return max(1, -(-len(self.sentences) // PAGE_SENTENCES))

    def turn(self, by):
        self.page = max(0, min(self.pages() - 1, self.page + by))

    def shown(self):
        """(first sentence, one past the last) of the page shown."""
        first = self.page * PAGE_SENTENCES
        return first, min(len(self.sentences), first + PAGE_SENTENCES)

    def _place(self, position):
        """A position as a sentence's number, or None when it is none here."""
        found = POSITION.fullmatch(position)
        if found is None or int(found.group(1)) > len(self.sentences):
            return None
        return int(found.group(1))

    def reading(self, start_from, far, with_text):
        if not self.book:
            return {"state": "running", "book": ""}
        first, last = self.shown()
        answer = {"state": "running", "book": self.book, "page": self.page + 1,
                  "pages": self.pages(), "start": "/s.%d" % first}
        begin = first
        if start_from:
            begin = self._place(start_from)
            if begin is None:
                begin, answer["lost"] = first, True
        end = max(last, self._place(far) or 0, begin)
        answer["end"] = "/s.%d" % end
        if with_text:
            answer["text"] = "\n".join(self.sentences[begin:end])
        return answer


def routes(reader):
    def page(req):
        return Response(200, _PAGE.encode("utf-8"), [
            ("Content-Type", "text/html; charset=utf-8"), ("Content-Security-Policy", POLICY),
            ("Cache-Control", "no-store")])

    def script(req):
        return Response(200, _SCRIPT.encode("utf-8"), [
            ("Content-Type", "text/javascript; charset=utf-8"), ("Cache-Control", "no-store")])

    def reading(req):
        one = lambda name: (req.query.get(name) or [""])[0]
        return json_response(reader.reading(one("from"), one("far"), one("text") != "no"))

    def open_(req):
        book = req.json().get("book")
        if not isinstance(book, str) or not reader.open(book):
            raise HttpError(404)
        return json_response({"ok": True})

    def turn(req):
        by = req.json().get("by")
        reader.turn(by if by in (-1, 0, 1) else 0)
        first, last = reader.shown()
        return json_response({"book": reader.book, "page": reader.page + 1,
                              "pages": reader.pages(), "lines": reader.sentences[first:last]})

    return [
        Route("GET", r"/koreader/", page, "none"),
        Route("GET", r"/koreader/standin\.js", script, "none"),
        Route("GET", r"/koreader/api/reading", reading, "none"),
        Route("POST", r"/koreader/api/open", open_, "none", 4096),
        Route("POST", r"/koreader/api/turn", turn, "none", 4096),
    ]
