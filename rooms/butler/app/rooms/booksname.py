# rooms/butler/app/rooms/booksname.py — is a release's name plainly the
# book? The judge of the books room's pick (rooms/bookspick.py), which
# passes known(), judge() and others() on; nothing here talks to a room.
#
# The books room (Bindery) approves a release whose name merely holds the
# book's title and its author's name, so a parody, a summary, another
# volume or a collection that names both is approved like the book itself;
# it also offers rows that do not hold the title at all, and a row of its
# search says nothing of the release's own author or title (both fields
# are empty). So the butler judges a release by its name alone. A release
# is plainly the book only when
#   - its name holds the book's title (every word that counts of the
#     title's main part, or of the original title's) and the author's
#     surname,
#   - no word of it marks another kind of thing (MARKERS: a summary, a
#     study, a collection, a comic, an audio book; PHRASES: words that
#     only together name a series of comics or of retellings; SERIES_MARKS:
#     words that name such a series in a numbered series name in front of
#     the title; SOUND: a word that holds the word for an audio book, in
#     the languages the indexers bring them in and however it is written
#     together with others) unless the book's own title has that word,
#   - it carries no number that is no year, no Roman numeral and no
#     volume counted in words ("Book Two": another volume, an issue of a
#     series) and no word for another language than
#     the book's (a translation), nor for any language when the room names
#     none for the book,
#   - no other word stands with the title itself: in the same stretch of
#     words, with nothing between them that parts a name (a bracket, a
#     colon, a comma, a dash that does not join two words). A sequel and a
#     parody are named "Title and More"; a publisher or an uploader stands
#     apart, in brackets or behind a dash, and
#   - at most PLAIN of its words are other words at all.
# Other words are neither words of the book's title nor of its author's
# name nor words any release name carries (NOISE: a format, "retail", an
# edition word, a year, a version like "v5.0", a number as long as a
# book number, a word of one or two letters, a common small word). The group at
# the very end of a name ("-GRP") is not counted, nor is a series name
# with the book's number in front of the title ("Series 01 - Title").
#
# Some names need more than the count. A retelling in a numbered series
# is marked by its series name, which the count leaves out (MARKERS holds
# the words of retellings and of collections). A word joined to the
# title's own last word ("Title-Dragons") is no group but another work.
# A code of two letters names a language only alone in brackets or in
# capitals ("[FR]", CODES). A title of a number or of a word of one or two
# letters ("1999") is plain only in a name without any other word. A name
# of more than LONG characters is never plain: no true release is named
# so, and reading one is slow.
#
# Some words that look like a language or a marker are none: an author's
# initials written together ("CS Example" for C. S. Example, not Czech)
# are a part of the author's name where they stand (_capitals), "no DRM"
# is no language, and a trilogy's name with one volume's number behind it
# ("Harbour Trilogy 01 - Title") is that volume's series (_single).
#
# A number, a numeral and another language each make a name not plain on
# their own, whatever the count: a parody named by the title and one more
# word, or a comic from a numbered series of comics, is not the book.
# Word counting has limits: a true release that adds a subtitle right
# behind the title is not plain (books.releases and books.grab are the
# way then).

import re
import unicodedata

from rooms import booksparts as parts
from rooms import bookswords as say

PLAIN = 2                               # more other words than this: not plainly the book
LONG = 300                              # a name of more characters is never plain
SMALL = ("the", "and", "for", "with", "from")
NOISE = frozenset(parts.FORMATS + SMALL + (
    "ebook", "ebooks", "kindle", "retail", "repack", "proper",
    "internal", "readnfo", "dirfix", "nfofix", "drm",
    "edition", "editions", "illustrated", "annotated", "revised", "updated",
    "special", "deluxe", "definitive", "expanded", "enhanced",
    "anniversary", "classic", "classics", "novel"))
MARKERS = frozenset((
    "summary", "summaries", "analysis", "study", "guide", "workbook",
    "companion", "notes", "parody", "collection", "omnibus", "anthology",
    "boxset", "bundle", "sampler", "sample", "excerpt", "extract", "preview",
    "audiobook", "audio", "audible", "unabridged", "abridged", "narrated",
    "comic", "comics", "graphic", "manga", "adaptation", "adapted",
    # a retelling, a shortened or a played version; a book to colour in
    "retold", "retelling", "retellings", "simplified", "graded", "readers",
    "junior", "juvenile", "kids", "condensed", "abridgement", "abridgment",
    "dramatized", "dramatised", "screenplay", "coloring", "colouring",
    # several works in one
    "collected", "stories", "novels", "works", "trilogy", "tetralogy",
    # match words: makers of study aids, and a series of retellings
    "sparknotes", "cliffsnotes", "supersummary", "guides", "bookworms"))
# Words that only together name another kind of thing: a series of comics
# or of retellings, several works in one box, an edition retold for children.
PHRASES = (("classics", "illustrated"), ("great", "illustrated", "classics"),
           ("classic", "starts"), ("easy", "classics"), ("box", "set"),
           ("children", "s", "edition"), ("childrens", "edition"))
# In a numbered series name in front of the title, which the count leaves
# out as the book's own series, these words name a series of retellings
# ("Illustrated Classics 07 - Title"): behind the title they are edition
# words like any other.
SERIES_MARKS = frozenset(("classic", "classics", "illustrated"))
SOUND = (                               # a word that holds one of these is an audio book's
    "audiobook", "audiobuch", "horbuch", "hoerbuch", "lydbok", "lydbog",
    "ljudbok", "aanikirja", "luisterboek", "audiolibro", "audiolivr",
    "horspiel", "hoerspiel", "unabridged", "mp3", "m4b")
# "Book Two", "Volume Three": a volume numbered in words is numbered all
# the same
VOLUME = frozenset(("part", "book", "volume", "vol", "tome"))
COUNT = frozenset((
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"))
LANGUAGES = (                           # the words for one language; two letters only from the room
    ("english", "eng", "en"), ("german", "ger", "deu", "deutsch", "deutsche", "de"),
    ("french", "fre", "fra", "francais", "francaise", "fr"),
    ("spanish", "spa", "espanol", "espanola", "es"),
    ("italian", "ita", "italiano", "italiana", "it"),
    ("dutch", "dut", "nld", "nederlands", "nederlandse", "nl"), ("multi",)) + (
    # the codes of three letters of the languages below are too often a
    # name or a word ("Dan", "Fin", "Pol"), so they are CODES too
    ("portuguese", "portugues", "por", "pt", "br"), ("russian", "rus", "ru"),
    ("polish", "polski", "pol", "pl"), ("swedish", "svenska", "swe", "sv"),
    ("danish", "dansk", "dan", "da"), ("norwegian", "norsk", "nor", "nb", "no"),
    ("finnish", "suomi", "fin", "fi"), ("czech", "cze", "ces", "cs", "cz"),
    ("hungarian", "magyar", "hun", "hu"), ("turkish", "tur", "tr"),
    ("greek", "gre", "ell", "el", "gr"), ("romanian", "rum", "ron", "ro"),
    ("ukrainian", "ukr"), ("japanese", "jpn", "ja", "jp"),
    ("chinese", "chi", "zho", "zh", "cn"), ("korean", "kor", "ko", "kr"),
    ("arabic", "ara", "ar"), ("hebrew", "heb", "he"))
LANGUAGE = {word: group[0] for group in LANGUAGES for word in group}
# The words of LANGUAGES that are too often something else in a name ("de",
# "it", "es"; "Spa Press"): they name a language only where they stand
# alone in brackets or in capitals in a name that is not all capitals.
CODES = frozenset(word for word in LANGUAGE if len(word) == 2) | {"spa"} | frozenset(
    word for group in LANGUAGES[7:] for word in group if len(word) == 3)
DASHES = "-" + chr(0x2013) + chr(0x2014)
_DASH = re.escape(DASHES)
_WORD = re.compile(r"[^\W_]+")
_YEAR = re.compile(r"(?:1[4-9]|20)\d\d")
_EDITION = re.compile(r"\d+(?:st|nd|rd|th)|v\d+")    # "2nd", "v3": an edition, a version
_VERSION = re.compile(r"(?<![^\W_])v\d+(?:\.\d+)+(?![^\W_])")    # "v5.0": how good the copy is
_ROMAN = re.compile(r"(?=[ivx])x{0,3}(?:ix|iv|v?i{0,3})")
_TAG = re.compile(r"(?<=[^\s%s])-([^\W_]+)(?:\.(?:%s))?\s*$"
                  % (_DASH, "|".join(parts.FORMATS)))
CUT = re.compile(r":|;|,\s+or,|\s[%s]\s|[(\[]" % _DASH)   # where a subtitle or a series begins
_APOSTROPHE = re.compile("(?<=\\w)['`\u00b4\u02bc\u2018\u2019](?=\\w)")  # one inside a word
# "[FR]", "(spa)", and two joined by a dash: "[PT-BR]"
_BRACKETED = re.compile(r"[(\[{]\s*([^\W\d_]{2,3})(?:[-_]([^\W\d_]{2,3}))?\s*[)\]}]")
_CAPITALS = re.compile(r"(?<![^\W_])[A-Z]{2,3}(?![^\W_])")        # "FR" as a word of its own
_FORMATS = re.compile(r"multi[\s._-]*formats?")                  # "multi-format" is no language
_NO_DRM = re.compile(r"(?<![^\W_])no[\s._-]*drm(?![^\W_])", re.I)    # ... nor is "NO DRM"
_NEXT = re.compile(r"[\s.]+([^\W\d_]+)")                          # the word right behind one
_COMMA = re.compile(r"([^\W\d_]+)\s*,\s*$")                       # "Surname," right in front
_BEHIND = re.compile(r"([^\W\d_]+)[\s.]+$")                        # "Surname " right in front
# "Trilogy" is three works in one, or the series one of them is from: the
# second when one volume's number stands behind it (_single)
SETS = frozenset(("trilogy", "tetralogy"))
_RANGE = ("and", "to", "through", "thru")
_JOINS = ("and", "or")                  # "Title, and Other Stories" is one name
BOOK_NUMBER = (10, 13)                  # a number of so many digits names an edition


# -- the words of a name ------------------------------------------------------------

def _folded(text):
    """A text in lower case with its accents taken off."""
    return "".join(char for char in unicodedata.normalize("NFKD", text)
                   if not unicodedata.combining(char)).lower()


def words(text):
    """The words of a text in lower case, accents taken off."""
    return _WORD.findall(_folded(text)) if isinstance(text, str) else []


def _joined(text):
    """A text with the apostrophes inside its words taken out ("Anne's" ->
    "Annes"): many a release writes a title or a name so, and the words of
    a name with its apostrophe ("anne", "s") are not the words of that."""
    return _APOSTROPHE.sub("", text) if isinstance(text, str) else text


def _needed(found):
    """The words of a title or a name that must stand in a release's name:
    those that are no small word, or all of them when there is no other."""
    kept = {word for word in found
            if word not in SMALL and (len(word) > 2 or word.isdigit())}
    return kept or set(found)


def _main(text):
    """A title's main part: what stands before a subtitle or a series."""
    if not isinstance(text, str):
        return []
    return words(CUT.split(text.strip(), maxsplit=1)[0]) or words(text)


class Names:
    """What a book's own data says a release of it is called. `also` are
    other spellings of its author's name (rooms/bookskept.py: also): a
    release that names the author by one of them names the author."""

    def __init__(self, book, also=()):
        author = book.get("author") if isinstance(book.get("author"), dict) else {}
        name, sort = author.get("authorName"), author.get("sortName")
        self.words = set()              # every word that says nothing against a release
        for text in (book.get("title"), book.get("originalTitle"), name, sort):
            self.words.update(words(text) + words(_joined(text)))
        # a title is taken both ways: with its apostrophes as they stand
        # and without them
        self.runs = []
        for text in (book.get("title"), book.get("originalTitle")):
            for run in (_main(text), _main(_joined(text))):
                if run and run not in self.runs:
                    self.runs.append(run)
        self.titles = [_needed(run) for run in self.runs]
        self.title = {word for run in self.runs for word in run}
        self.surname, self.surnames = set(), []
        for one, other in ((name, sort), (_joined(name), _joined(sort))):
            last = words(other.split(",")[0]) if isinstance(other, str) and "," in other else []
            self.surnames.append(_needed(last or words(one)[-1:] or words(other)[-1:]))
        self.surname = self.surnames[0]
        for other in also:
            for text in (other, _joined(other)):
                self.words.update(words(text))
                last = _needed(words(text)[-1:])
                if last and last not in self.surnames:
                    self.surnames.append(last)
        spoken = words(book.get("language"))
        self.language = LANGUAGE.get(spoken[0]) if spoken else None
        # the words of the family name, and the given names' first letters
        # written together ("cs" for C. S. Example): a part of the author's
        # name where a release writes them in capitals (_capitals)
        self.family = {word for need in self.surnames for word in need}
        self.initials = set()
        for text in (name, sort) + tuple(also):
            given = [word for word in words(text) if word not in self.family]
            if len(given) > 1:
                self.initials.add("".join(word[0] for word in given))


def known(book, also=()):
    """The names a release of `book` is judged by (others, judge, pick)."""
    return Names(book, also)


def _other(word, names):
    """True for a word of a release's name that counts as an other word."""
    if word in names.words:
        return False
    if word.isdigit():
        return not _YEAR.fullmatch(word) and len(word) not in BOOK_NUMBER
    if _ROMAN.fullmatch(word):
        return True
    if len(word) <= 2 or word in NOISE or _EDITION.fullmatch(word):
        return False
    if word in LANGUAGE and word not in CODES:
        return LANGUAGE[word] != names.language
    return True


def _numbers(word):
    """True for an other word that numbers a volume or an issue: a number
    of up to four digits (a longer one names something else), or a Roman
    numeral of more than one letter (one letter is too often a word)."""
    return len(word) <= 4 if word.isdigit() else (
        len(word) > 1 and bool(_ROMAN.fullmatch(word)))


def _group(text, names):
    """The group at the very end of a name ("-GRP"), as a match; None when
    there is none. A word of the book's own, a marker, a language, a number
    and a numeral are no group, nor is a word that is joined to the last
    word of the title itself: "A.Book-Dragons" names another work."""
    tag = _TAG.search(text.rstrip())
    if not tag:
        return None
    word = tag.group(1)
    before = _WORD.findall(text[max(0, tag.start() - LONG):tag.start()])[-1:]
    if (word in names.words or word in MARKERS or word in LANGUAGE or word.isdigit()
            or _ROMAN.fullmatch(word) or (before and before[0] in names.title)):
        return None
    return tag


def _counted(text, found, names):
    """The words of a name (`found`: its matches in `text`) that are looked
    at for the count, as matches: not the group at its very end, and not a
    series name with the book's number that stands in front of the title."""
    tag = _group(text, names)
    kept = [one for one in found if tag is None or one.start() < tag.start()]
    said = [one.group(0) for one in kept]
    skip = set()
    for run in names.runs:
        for at in range(1, len(said) - len(run) + 1):
            number = kept[at - 1]
            if (said[at:at + len(run)] != run or not number.group(0).isdigit()
                    or len(number.group(0)) > 3 or not any(
                        char in DASHES + ":|])"
                        for char in text[number.end():kept[at].start()])):
                continue
            place = at - 1              # the number, and the series name before it
            while place >= 0:
                skip.add(place)
                if place and any(char in DASHES + ":|(["
                                 for char in text[kept[place - 1].end():kept[place].start()]):
                    break
                place -= 1
    return [one for place, one in enumerate(kept) if place not in skip]


def _parted(gap):
    """True when what stands between two words of a name parts it: a
    bracket, a colon, a comma, a bar, or a dash that does not join the
    two words ("A-B" is one name, "A - B" and "A.-.B" are two parts)."""
    return any(char in ":;,|/()[]{}" for char in gap) or (
        len(gap) > 1 and any(char in DASHES for char in gap))


def _beside(text, kept, names):
    """How many other words stand with the book's title in a release's
    name (`kept`: the matches _counted() left): in the stretch of words
    around the title that nothing parts (_parted). The title stands where
    all of its needed words are; of several such places the one with the
    fewest counts. 0 when the title stands nowhere."""
    said, fewest = [one.group(0) for one in kept], None

    def joined(place):
        """True when nothing parts the word at `place` from the one after
        it; a comma before "and" or "or" parts nothing ("Title, and Other
        Stories" is one name, and no title with a publisher behind it)."""
        gap = text[kept[place].end():kept[place + 1].start()]
        return not _parted(gap) or (gap.strip() == "," and said[place + 1] in _JOINS)
    for need in names.titles:
        for start in range(len(said)):
            if said[start] not in need:
                continue
            end = next((at for at in range(start, len(said))
                        if need <= set(said[start:at + 1])), None)
            if end is None:
                break                   # the title does not stand from here on
            first, last = start, end
            while first and joined(first - 1):
                first -= 1
            while last + 1 < len(said) and joined(last):
                last += 1
            count = len({word for word in said[first:last + 1] if _other(word, names)})
            fewest = count if fewest is None else min(fewest, count)
    return fewest or 0


def _spaces(mark):
    """As many blanks as a match is long: what is read as no word."""
    return " " * len(mark.group(0))


def _coded(title, text, names):
    """The words of CODES that name a language in a release's name (`title`
    as it is written, `text` folded): one that stands alone in brackets,
    or in capitals as a word of its own in a name that is not all
    capitals. A word of the book's own names none."""
    found = {word for pair in _BRACKETED.findall(_NO_DRM.sub(_spaces, text))
             for word in pair if word}
    if title != title.upper():
        found.update(_capitals(_NO_DRM.sub(_spaces, title), names))
    return {word for word in found if word in CODES and word not in names.words}


def _capitals(title, names):
    """The words of two or three capitals that stand as words of their own
    in a release's name as it is written, in lower case, without those
    that are a part of the author's name there: whatever stands right in
    front of the family name or behind it and a comma ("XY Example",
    "Example, XY": a given name stands there, no language), and the given
    names' first letters written together right behind the family name
    ("Example CS" for C. S. Example). A code anywhere else is still one:
    behind another author's name ("Jane Author FR"), behind the title."""
    found = set()
    for one in _CAPITALS.finditer(title):
        word, front = one.group(0).lower(), title[max(0, one.start() - LONG):one.start()]
        near = [_NEXT.match(title, one.end()), _COMMA.search(front)] + (
            [_BEHIND.search(front)] if word in names.initials else [])
        if not any(mark and _folded(mark.group(1)) in names.family for mark in near):
            found.add(word)
    return found


def _volume(after):
    """True when the words behind a series' name begin with one volume's
    number ("01", "Book 1", "Book One") and no second number follows it
    ("1-3", "1 and 2": several volumes in one)."""
    after = after[1:] if after and after[0] in VOLUME else after

    def number(word):
        return word in COUNT or (word.isdigit() and len(word) <= 3)
    if not after or not number(after[0]):
        return False
    rest = after[2:] if after[1:2] and after[1] in _RANGE else after[1:]
    return not (rest and number(rest[0]))


def _single(said):
    """The words of SETS that name, wherever they stand in a name (`said`:
    its words in order), the series a single volume is from: one volume's
    number stands behind each ("Harbour Trilogy 01 - Title", "Title
    (Harbour Trilogy, Book 1)"). Such a name is one book. "The Harbour
    Trilogy" alone, and "Trilogy 1-3", are the three in one."""
    return {word for word in SETS & set(said)
            if all(_volume(said[at + 1:at + 6])
                   for at, one in enumerate(said) if one == word)}


def _slight(need):
    """True for a title whose needed words are all numbers, words of one
    or two letters or small words."""
    return all(word.isdigit() or len(word) <= 2 or word in SMALL for word in need)


def judge(row, names):
    """(how many other words a release's name has, why it is not plainly
    the book: one of the fixed sentences of bookswords, or None when it
    is)."""
    title = row.get("title")
    text = _folded(title) if isinstance(title, str) else ""
    if len(text) > LONG:                # no release is named so; reading it is slow
        return 0, say.LONG_NAME
    for blank in (_VERSION, _FORMATS):
        text = blank.sub(_spaces, text)
    found = list(_WORD.finditer(text))
    if not found:
        return 0, say.NO_NAME
    whole = {one.group(0) for one in found}
    kept = _counted(text, found, names)
    looked = {one.group(0) for one in kept}
    other = {word for word in looked if _other(word, names)}
    count = len(other)
    if not any(need <= whole for need in names.titles):
        return count, say.NO_TITLE
    if names.surname and not any(need <= whole for need in names.surnames):
        return count, say.NO_AUTHOR
    # a marker counts wherever it stands but in the group at the name's
    # very end: also in a series name before the title, which the count of
    # other words leaves out ("Comic Classics 012 - Title")
    tag = _TAG.search(text.rstrip())
    said = [one.group(0) for one in found if tag is None or one.start() < tag.start()]
    single = _single(said)              # a trilogy this is one numbered volume of
    marks = sorted(word for word in set(said) | looked
                   if word in MARKERS and word not in names.words and word not in single)
    marks += [" ".join(phrase) for phrase in PHRASES for at in range(len(said))
              if tuple(said[at:at + len(phrase)]) == phrase
              and not set(phrase) <= names.words]
    # ... and so do the words of a series of retellings in the series name
    # the count left out
    marks += sorted(word for word in set(said) - looked
                    if word in SERIES_MARKS and word not in names.words)
    # the word for an audio book marks wherever it stands, that group
    # included ("-GRPAudiobookMP3")
    marks += sorted(word for word in whole - names.words
                    if any(stem in word for stem in SOUND))
    if marks:
        return count, say.MARKED % marks[0]
    if any(_numbers(word) for word in other) or any(
            first in VOLUME and second in COUNT and not {first, second} <= names.words
            for first, second in zip(said, said[1:])):
        return count, say.NUMBERED
    # a language the name says: another than the book's, or any at all
    # when the room names none for the book (it may be a translation then)
    spoken = sorted(word for word in (other - CODES) | _coded(title, text, names)
                    if word in LANGUAGE and LANGUAGE[word] != names.language)
    if spoken:
        return count, (say.TRANSLATED if names.language else say.SOME_LANGUAGE) % spoken[0]
    beside = _beside(text, kept, names)
    if beside:
        return count, say.LONGER % ("one word" if beside == 1 else "%d words" % beside)
    # a title of a number or of one small word stands in many a name as
    # something else: a year in brackets, a volume, a word of a sentence
    if count and all(_slight(need) for need in names.titles if need <= whole):
        return count, say.SLIGHT
    return count, say.MANY if count > PLAIN else None


def others(row, names):
    """How many other words a release's name has (see the top)."""
    return judge(row, names)[0]
