# rooms/world/app/ankifeed/refusals.py — what the feed's package will not do,
# said so that the page can show it: a status for the answer, a code for
# the page's script and a sentence for the player.


class Refused(Exception):
    def __init__(self, status, code, sentence):
        super().__init__(code)
        self.status = status
        self.code = code
        self.sentence = sentence
