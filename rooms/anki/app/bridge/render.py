# rooms/anki/app/bridge/render.py — a card's two sides as the page gets
# them: the HTML Anki's own templates make, with a play button where a sound
# is named and a box where the answer is typed. It follows what Anki's own
# reviewer in the desktop program does before it shows a card (the answer
# box, the play buttons), so that a deck looks and works here as it does
# there.
#
# The HTML is the deck's own and may hold scripts. It is never put into one
# of the room's pages: the page hands it to a frame that is shut off from
# the room (www/frame/boot.js), and only there is it shown.

import html
import re

from anki.sound import AV_REF_RE, SoundOrVideoTag

TYPE_RE = re.compile(r"\[\[type:(.+?)\]\]")

# The play button: a circle with a triangle, drawn here. A click says
# "play:q:0" (the first sound of the question) to the frame's own script.
# Only its hooks follow the desktop program, because other code looks for
# them: the classes replay-button and playImage (Anki's reviewer style and
# many decks' own style size and colour the button by them), soundLink and
# the pycmd('play:...') call (www/frame/boot.js finds the button by them).
PLAY = ("<a class=\"replay-button soundLink\" href=\"#\" onclick=\"pycmd('%s'); return false;\">"
        "<svg class=\"playImage\" viewBox=\"0 0 64 64\"><circle cx=\"32\" cy=\"32\" r=\"30\"/>"
        "<path d=\"M25 18L47 32L25 46Z\"/></svg></a>")


def play_icons(text):
    return AV_REF_RE.sub(lambda found: PLAY % found.group(1), text)


def sounds(tags):
    """A side's sounds as the page plays them: a file of the collection's
    media, or words for the browser's own voice."""
    out = []
    for tag in tags:
        if isinstance(tag, SoundOrVideoTag):
            out.append({"kind": "file", "file": tag.filename})
        else:
            out.append({"kind": "speech", "text": tag.field_text, "lang": tag.lang,
                        "speed": tag.speed})
    return out


def _style(font, size):
    family = html.escape(str(font).replace("'", "").replace('"', ""), quote=True)
    return "font-family: '%s'; font-size: %dpx" % (family, int(size) if str(size).isdigit() else 20)


class Typing:
    """What a card's question says about typing the answer: which field
    holds the right one, and how the two are compared."""

    def __init__(self, col, card, question):
        self.col = col
        self.asked = False
        self.correct = None
        self.combining = True
        self.ignore_case = False
        self.cloze = None
        self.field = ""
        self.style = _style("Arial", 20)
        found = TYPE_RE.search(question)
        if found is None:
            return
        self.asked = True
        # a field's name holds no colon: what stands before the last one
        # says how to compare
        modifiers, _, self.field = found.group(1).rpartition(":")
        for modifier in modifiers.split(":"):
            if modifier == "cloze":
                self.cloze = card.ord + 1
            elif modifier == "nc":
                self.combining = False
            elif modifier == "ci":
                self.ignore_case = True
        for field in card.note_type()["flds"]:
            if field["name"] == self.field:
                self.correct = card.note()[field["name"]]
                if self.cloze:
                    self.correct = col.extract_cloze_for_typing(self.correct, self.cloze) or None
                self.style = _style(field["font"], field["size"])
                break

    def question(self, text):
        if not self.asked:
            return text
        if self.correct:
            # the id typeans and the call _typeAnsPress() are what Anki's
            # reviewer script and the frame (www/frame/boot.js) look for
            box = ("<div style=\"text-align: center\"><input type=\"text\" id=\"typeans\""
                   " onkeypress=\"_typeAnsPress();\" style=\"%s\"></div>" % self.style)
            return TYPE_RE.sub(lambda found: box, text)
        if self.correct is None:
            warning = (self.col.tr.studying_please_run_toolsempty_cards() if self.cloze
                       else self.col.tr.studying_type_answer_unknown_field(val=self.field))
            return TYPE_RE.sub(lambda found: html.escape(warning), text)
        return TYPE_RE.sub("", text)             # the field is empty: nothing to type

    def answer(self, text, typed):
        if not self.correct:
            return TYPE_RE.sub("", text)
        whole = text
        text = text.replace("<hr id=answer>", "")
        had_rule = len(text) != len(whole)
        if had_rule and not TYPE_RE.search(text):
            return whole
        compared = self.col.compare_answer(self.correct, typed, self.combining, self.ignore_case)
        shown = "<div style=\"%s\">%s</div>" % (self.style, compared)
        if had_rule:
            # the line between question and answer falls before the comparison
            shown = "<hr id=answer>" + shown
        return TYPE_RE.sub(lambda found: shown, text)


def sides(col, card, typed=""):
    """Both sides of a card, the sounds of each, and whether the question
    asks for a typed answer (the answer side then depends on `typed`)."""
    out = card.render_output()
    question = play_icons(out.question_and_style())
    typing = Typing(col, card, question)
    return {"question": typing.question(question),
            "answer": typing.answer(play_icons(out.answer_and_style()), typed),
            "typing": bool(typing.asked and typing.correct),
            "ord": card.ord,
            "sounds": {"q": sounds(out.question_av_tags), "a": sounds(out.answer_av_tags)}}
