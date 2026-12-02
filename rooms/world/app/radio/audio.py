# rooms/world/app/radio/audio.py — a song's bytes for the page's player: the
# radio's use of media/stream.py, which sends a file whole or in the parts a
# browser asks for, a few at a time. Here are only the radio's own numbers
# and words.

from media import stream

AT_A_TIME = 6

BUSY = "The radio is playing in too many places at once. Close one and try again."
GONE = "This song is no longer in the house's music."
BEYOND = "The song is shorter than that."


class Audio:
    def __init__(self, library):
        self._library = library
        self._sender = stream.Sender(AT_A_TIME, BUSY, ("no_song", GONE), BEYOND)

    def answer(self, song_id, range_header):
        """The Response for one song, whole or in part."""
        return self._sender.answer(lambda: self._library.open(song_id), range_header)
