# rooms/world/app/vocabulary/tongue.py — the room's Japanese, ready to use:
# the tokenizer's dictionary, the two small tables and the handed-in
# dictionaries (app/language, Yomu's logic), opened at the first sentence
# and kept. Opening takes a moment and some memory, so a room that only
# serves cards gathered earlier never pays for it.
#
# The data is not in the repository: init.sh puts the three data files of
# the Yomu plugin, checked against their pinned hashes, into one folder,
# and the dictionaries are handed in into another (tools/handin.sh). Until both are there the room says so in a sentence and has no words.
# The same holds for a file that turns out damaged or unreadable: whatever
# the language modules raise about their files leaves here as NoTongue, with
# a sentence for the player and the error's class in the log. A dictionary
# that cannot be loaded beside others that can is left out and counted there.

import os
import threading

from language import analysis, lexicon, stardict, tokenizer

TOKENIZER_FILE = "ipadic.dat"
PARTS_FILE = "jmdict-pos.dat"
LEVELS_FILE = "word-levels.dat"
DAMAGED = ("One of the room's language files or dictionaries is damaged or cannot be read: "
           "hand them in again.")
# what the language modules raise about the files they read
FILE_ERRORS = (stardict.DictionaryError, lexicon.TableError, tokenizer.IpadicError, OSError)


class NoTongue(Exception):
    """The room cannot read Japanese yet; `sentence` tells the player why."""

    def __init__(self, sentence):
        super().__init__(sentence)
        self.sentence = sentence


class Tongue:
    def __init__(self, data_dir, dict_dir):
        self._data = data_dir
        self._dicts = dict_dir
        self._lock = threading.Lock()       # the analyzer keeps caches: one sentence at a time
        self._analyzer = None

    def missing(self):
        """A sentence about what is not there yet, or None when all is."""
        for name in (TOKENIZER_FILE, PARTS_FILE, LEVELS_FILE):
            if not os.path.isfile(os.path.join(self._data, name)):
                return ("The room cannot cut Japanese sentences into words yet: its language "
                        "files were not handed in.")
        if not os.path.isdir(self._dicts) or not os.listdir(self._dicts):
            return "The room has no dictionaries yet: they were not handed in."
        return None

    def _open(self):
        sentence = self.missing()
        if sentence:
            raise NoTongue(sentence)
        try:
            words = lexicon.Lexicon.open_folder(self._dicts, os.path.join(self._data, PARTS_FILE),
                                                os.path.join(self._data, LEVELS_FILE))
        except lexicon.LexiconError:
            raise NoTongue("None of the dictionaries that were handed in is a word dictionary "
                           "this room can read (it needs JMdict in StarDict form).") from None
        except FILE_ERRORS as error:
            raise self._damaged(error) from None
        try:
            cutter = tokenizer.Tokenizer.open(os.path.join(self._data, TOKENIZER_FILE))
        except FILE_ERRORS as error:
            words.close()
            raise self._damaged(error) from None
        print("world: language data opened: %d dictionaries, %d could not be loaded"
              % (sum(map(len, words.dicts.values())), len(words.failed)), flush=True)
        return analysis.Analyzer(cutter, words)

    @staticmethod
    def _damaged(error):
        print("world: language data error %s" % type(error).__name__, flush=True)
        return NoTongue(DAMAGED)

    def analyze(self, text, ruby=()):
        """The words of one sentence (language.analysis); NoTongue when the
        room has no Japanese yet."""
        with self._lock:
            if self._analyzer is None:
                self._analyzer = self._open()
            try:
                return self._analyzer.analyze(text, ruby=list(ruby))
            except FILE_ERRORS as error:
                raise self._damaged(error) from None
