# rooms/world/app/games/reading/sittings.py — one sitting of the reading
# game from the keeper's task to its end: read at least so many sentences of
# the chosen book in the reader, close the book, answer the keeper's
# questions about what was read.
#
# The book is read in the house's reader (the KOReader room), which the page
# shows in a window; this room never opens the book itself. The page tells
# the server what the reader says: which book is open, where the stretch
# begins and ends that was read, and its text. The server counts the
# sentences in that text, which is the game's rule and the same for every
# reader, and keeps the place per book (marks.py).
#
# A stretch always ends with the end of a page, so the count is "at least":
# whoever reaches the number in the middle of a page reads that page to its
# end, and the next sitting begins with a new page.
#
# When the book is closed with enough read, the stretch's text goes to
# Claude for a few questions (ai/tasks/reading_questions.py); the player
# answers in their own words, and Claude marks the answers
# (reading_verdict.py). Half the marks or more is a win: the stretch counts,
# a badge goes into the chronicles. With less, the same pages are there to be read
# again. When the AI may not be used or does not answer, the reading counts
# as it is, and the keeper says so.
#
# A sitting lives in memory only: it ends some minutes after its result, or
# after half a day with the book open. The text of the book is kept only
# while the questions are open, the answers only as long as the sitting;
# neither ever reaches the log or the database.

import secrets
import threading
import time

from ai.tasks import reading_questions, reading_verdict
from games.reading import sentences

LEVELS = {
    "easy": {"sentences": 50, "questions": 3},
    "medium": {"sentences": 100, "questions": 4},
    "hard": {"sentences": 200, "questions": 5},
}
POINTS = {"right": 1.0, "partly": 0.5, "wrong": 0.0}
PASS_SHARE = 0.5             # of the points that can be had
LIVE_SITTINGS = 8
SITTING_SECONDS = 12 * 3600  # a book may lie open for an evening
DONE_SECONDS = 600           # a result can be asked for again this long
ASK_MAX = 40000              # characters of the stretch that go to the AI
POSITION_MAX = 600
ANSWER_MAX = 600

NO_BOOK = "Choose a book to read in the phone's settings first."
BOOK_GONE = ("The book you chose to read is no longer in the library. Choose another one in the phone's"
             " settings.")
OTHER_BOOK = "The reader has another book open than the one this task is for."
UNASKED = {
    "off": ("The AI may not be used (see the phone's settings), so there are no questions: your reading counts"
            " as it is."),
    "shut": "The AI room cannot be reached, so there are no questions: your reading counts as it is.",
    "slow": "The AI took too long, so there are no questions: your reading counts as it is.",
    "no_login": "The AI room is not logged in to Claude, so there are no questions: your reading counts as it is.",
    "no_claude": "The AI room has no Claude Code yet, so there are no questions: your reading counts as it is.",
}
UNASKED_OTHER = "The AI could not be asked, so there are no questions: your reading counts as it is."
UNMARKED = "The AI could not mark your answers, so your reading counts as it is."


class Refused(Exception):
    """The sitting cannot go on as asked: `status`, a `code` and a
    `sentence` for the player."""

    def __init__(self, status, code, sentence):
        super().__init__(code)
        self.status = status
        self.code = code
        self.sentence = sentence


class _Sitting:
    def __init__(self, encounter, level, ebook, reader_path, started):
        self.encounter = encounter
        self.level = level
        self.ebook = ebook
        self.reader_path = reader_path
        self.started = started
        self.state = "reading"    # reading, asking, questions, judging, done
        self.passage = ""         # the stretch's text, while questions are open
        self.asking = None        # the question to the AI that is under way
        self.questions = []       # [{"question", "answer"}]
        self.answers = []
        self.result = None


def _position(value):
    """A reader's position as it may be kept: a short text without spaces."""
    return (isinstance(value, str) and len(value) <= POSITION_MAX
            and all("!" <= char <= "~" for char in value))


class Sittings:
    """reader_path(ebook): the book's file as the reader knows it. `clock`
    can be replaced, so that a caller can run it without the real clock."""

    def __init__(self, app, marks, reader_path, clock=time.monotonic):
        self._app = app
        self._marks = marks
        self._reader_path = reader_path
        self._clock = clock
        self._lock = threading.Lock()
        self._sittings = {}

    def sweep(self):
        with self._lock:
            now = self._clock()
            for sitting_id in [key for key, sitting in self._sittings.items()
                               if now - sitting.started > SITTING_SECONDS]:
                del self._sittings[sitting_id]

    def _ai(self):
        """None when the AI can be asked, else why not: "off" or "shut"."""
        if not self._app.options.ai():
            return "off"
        return None if self._app.runner.available() else "shut"

    # --- the task -----------------------------------------------------------

    def start(self, encounter_id):
        """Begin a sitting with an encounter: its id, the book, the task and
        how far the stretch under way has come."""
        app = self._app
        about = app.atlas.encounters.get(encounter_id)
        if about is None or about["game"] != "reading":
            raise Refused(404, "no_encounter", "Nobody waits there with a book.")
        ebook = app.options.get("reading_ebook")
        if not ebook:
            raise Refused(409, "no_book", NO_BOOK)
        row = app.shelf.get(ebook)
        if row is None:
            raise Refused(409, "no_book", BOOK_GONE)
        level = LEVELS[about["difficulty"]]
        sitting = _Sitting(encounter_id, level, ebook, self._reader_path(ebook), self._clock())
        self.sweep()
        with self._lock:
            if len(self._sittings) >= LIVE_SITTINGS:
                raise Refused(409, "busy", "Too many books lie open. Close one first.")
            sitting_id = secrets.token_hex(8)
            self._sittings[sitting_id] = sitting
        mark = self._marks.get(ebook)
        return {"sitting": sitting_id,
                "book": {"id": ebook, "title": row["title"], "author": row["author"],
                         "reader": sitting.reader_path},
                "goal": level["sentences"], "mark": mark["mark"], "far": mark["far"],
                "sentences": mark["sentences"],
                "questions": level["questions"] if self._ai() is None else 0}

    def _get(self, sitting_id, state=None):
        sitting = self._sittings.get(sitting_id)
        if sitting is None:
            raise Refused(404, "no_sitting", "This sitting is over: the room was restarted or "
                          "the book lay open too long. Walk up to the keeper again.")
        if state is not None and sitting.state != state:
            raise Refused(409, "wrong_moment", "That cannot be done at this point of the sitting.")
        return sitting

    def _read(self, sitting, told):
        """Note what the reader says: the stretch from `mark` to `end` and
        its text. Answers the number of sentences in it."""
        if told["book"] != sitting.reader_path:
            raise Refused(409, "other_book", OTHER_BOOK)
        if not (_position(told["mark"]) and told["mark"] and _position(told["end"])):
            raise Refused(400, "bad_request", "A position is a short text without spaces.")
        counted = sentences.count(told["text"])
        self._marks.note(sitting.ebook, told["mark"], told["end"], counted,
                         told["page"], told["pages"])
        return counted

    def pages(self, sitting_id, told):
        """The reader shows a new page: {"sentences", "goal", "reached"}."""
        with self._lock:
            sitting = self._get(sitting_id, "reading")
            counted = self._read(sitting, told)
        goal = sitting.level["sentences"]
        return {"sentences": counted, "goal": goal, "reached": counted >= goal}

    # --- the end ------------------------------------------------------------

    def close(self, sitting_id, told):
        """The book is closed. With too little read the sitting is over and
        the place is kept; with enough, the questions are asked for (or,
        without the AI, the reading counts at once). Answers the sitting as
        get() does, or {"state": "unfinished", "sentences", "goal"}."""
        with self._lock:
            sitting = self._get(sitting_id, "reading")
            counted = self._read(sitting, told)
            goal = sitting.level["sentences"]
            if counted < goal:
                del self._sittings[sitting_id]
                return {"state": "unfinished", "sentences": counted, "goal": goal}
            why_not = self._ai()
            if why_not is not None:
                self._finish(sitting, True, trouble=UNASKED[why_not])
            else:
                passage = told["text"][-ASK_MAX:]
                if len(told["text"]) > ASK_MAX and "\n" in passage:
                    passage = passage[passage.index("\n") + 1:]       # no cut-off first line
                sitting.passage = passage
                sitting.asking = self._app.runner.ask(reading_questions, passage,
                                                      sitting.level["questions"])
                sitting.state = "asking"
            return self._look(sitting)

    def get(self, sitting_id):
        """The sitting as it stands: {"state": "asking"}, {"state":
        "questions", "questions": [...]}, {"state": "judging"} or, at its
        end, {"state": "done", "won", "asked", "trouble"?, "marks"?,
        "badge", "badges", "record"}."""
        with self._lock:
            return self._look(self._get(sitting_id))

    def answers(self, sitting_id, given):
        """The player's answers, one text for each question."""
        with self._lock:
            sitting = self._get(sitting_id)
            self._look(sitting)       # the questions may just have come in
            if sitting.state != "questions":
                raise Refused(409, "wrong_moment", "There are no questions to answer right now.")
            if len(given) != len(sitting.questions):
                raise Refused(400, "bad_request", "Give one answer for each question.")
            sitting.answers = [" ".join(answer.split())[:ANSWER_MAX] for answer in given]
            sitting.asking = self._app.runner.ask(reading_verdict, sitting.passage,
                                                  sitting.questions, sitting.answers)
            sitting.state = "judging"
            return self._look(sitting)

    def _look(self, sitting):
        """Move the sitting on when the AI has answered; what the page is
        told about it. Call with the lock held."""
        asking = sitting.asking
        if sitting.state == "asking" and not asking.pending():
            if asking.answer is None:
                self._finish(sitting, True, trouble=UNASKED.get(asking.failed, UNASKED_OTHER))
            else:
                sitting.questions = asking.answer["questions"][:sitting.level["questions"]]
                sitting.state = "questions"
        elif sitting.state == "judging" and not asking.pending():
            marks = asking.answer["marks"] if asking.answer is not None else []
            if len(marks) != len(sitting.questions):
                self._finish(sitting, True, trouble=UNMARKED)
            else:
                points = sum(POINTS[mark["verdict"]] for mark in marks)
                won = points >= PASS_SHARE * len(marks)
                self._finish(sitting, won, marks=[
                    {"question": asked["question"], "expected": asked["answer"],
                     "answer": answer, "verdict": mark["verdict"], "note": mark["note"]}
                    for asked, answer, mark in zip(sitting.questions, sitting.answers, marks)])
        if sitting.state == "questions":
            return {"state": "questions",
                    "questions": [asked["question"] for asked in sitting.questions]}
        if sitting.state == "done":
            return sitting.result
        return {"state": sitting.state}

    def _finish(self, sitting, won, trouble=None, marks=None):
        """The sitting's end. A win counts the stretch and may bring a badge."""
        app = self._app
        badge = None
        counted = self._marks.get(sitting.ebook)["sentences"]
        if won:
            self._marks.credit(sitting.ebook)
            if app.badges.award(sitting.encounter, 0):
                badge = app.atlas.encounters[sitting.encounter]["badge"]
        sitting.passage, sitting.asking, sitting.answers, sitting.questions = "", None, [], []
        sitting.state = "done"
        sitting.started = self._clock() - SITTING_SECONDS + DONE_SECONDS
        sitting.result = {"state": "done", "won": won, "asked": marks is not None,
                          "sentences": counted, "badge": badge, "badges": app.badges.all(),
                          "record": app.record()}
        if trouble is not None:
            sitting.result["trouble"] = trouble
        if marks is not None:
            sitting.result["marks"] = marks
        print("world: reading done won=%d asked=%d sentences=%d"
              % (won, marks is not None, counted), flush=True)
