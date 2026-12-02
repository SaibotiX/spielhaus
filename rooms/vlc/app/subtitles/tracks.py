# rooms/vlc/app/subtitles/tracks.py — which subtitles a film has, and the
# words of one of them for the page to show.
#
# A film's subtitles come from two places: files that lie beside it and
# carry its name (Film.en.srt beside Film.mkv), and tracks inside the film
# itself. All of them can be drawn into the picture by VLC, which costs a
# conversion of the picture. Those that are text can instead be shown by
# the page over a picture that plays as it is: a file's words are read at
# once; the words of a track inside a Matroska film are gathered by going
# through the film (matroska/blocks.py), which takes seconds, so it is done
# by a thread beside the playing, beginning where the film stands, and the
# page asks again for what was found meanwhile.
#
# A track inside a film is offered as text only where the room can be sure
# which track it is: VLC's list of the film's subtitle tracks and the
# film's own list must be equally long. Otherwise it can still be drawn.

import os
import threading
import time

from matroska import blocks, ebml
from matroska import index as indexmod
from matroska.ebml import Bad
from subtitles import texts

JOBS_KEPT = 6                # films' tracks whose words are kept in memory
TEXT, PICTURE = "text", "picture"


class _Job:
    """The words of one track inside a film, as far as they were read."""

    def __init__(self, key):
        self.key = key
        self.lock = threading.Lock()
        self.cues = []
        self.state = "reading"       # then "ready", or "failed"
        self.done = 0.0
        self.used = time.monotonic()


class Subtitles:
    """library: library.shelves.Library; indexes: a function answering a
    film's Matroska index for (ident), or None (media/facts.py keeps them)."""

    def __init__(self, library, indexes):
        self._library = library
        self._indexes = indexes
        self._lock = threading.Lock()
        self._jobs = {}              # key -> _Job

    def offered(self, ident, facts):
        """The subtitles of the film `ident`, files first: [{"n": its
        number here, "label", "language", "kind": "text" (the page can show
        it) or "picture" (only VLC can, by drawing it), "drawn": how VLC is
        told to draw it: {"file": n} or {"track": n}}]."""
        found = self._library.find(ident)
        if found is None:
            return []
        entry = found[1]
        offered = [{"n": n, "label": label or "File", "language": "", "kind": TEXT,
                    "drawn": {"file": n}} for n, (label, _) in enumerate(entry.subtitles)]
        inside = (facts or {}).get("subtitles") or []
        readable = self._readable(ident, len(inside))
        for number, about in enumerate(inside):
            text = readable is not None and readable[number] is not None
            offered.append({"n": len(offered), "label": about.get("title", ""),
                            "language": about.get("language", ""),
                            "kind": TEXT if text else PICTURE, "drawn": {"track": number}})
        return offered

    def _readable(self, ident, count):
        """For each of the film's `count` subtitle tracks the index.Track
        the room can read as text or None; None when the film's own list
        does not match VLC's."""
        if not count:
            return None
        index = self._indexes(ident)
        if index is None:
            return None
        tracks = index.subtitles()
        if len(tracks) != count:
            return None
        return [track if track.codec in indexmod.TEXT and not track.locked else None
                for track in tracks]

    def words(self, ident, number, facts, at=0.0, since=0):
        """The cues of subtitle `number` of the film `ident` (as `offered`
        numbers them), from the `since`-th one found on: {"state": "ready",
        "reading" or "failed", "done": how much of the film was gone
        through (0 to 1), "total": cues found so far, "cues": [[appears,
        goes, text, at the top]]}, or None when there is no such text.
        `at`: the second the film stands at, where a reading begins."""
        found = self._library.find(ident)
        if found is None:
            return None
        entry = found[1]
        if 0 <= number < len(entry.subtitles):
            return self._from_file(ident, entry.subtitles[number][1], since)
        inside = number - len(entry.subtitles)
        count = len((facts or {}).get("subtitles") or [])
        readable = self._readable(ident, count)
        if readable is None or not 0 <= inside < count or readable[inside] is None:
            return None
        return self._from_film(ident, inside, readable[inside], at, since)

    def _from_file(self, ident, parts, since):
        opened = self._library.open_beside(ident, parts)
        if opened is None:
            return None
        handle = opened[0]
        try:
            data = handle.read(texts.FILE_MOST)
        finally:
            handle.close()
        cues = texts.from_file(data, os.path.splitext(parts[-1])[1].lower())
        return {"state": "ready", "done": 1.0, "total": len(cues), "cues": cues[since:]}

    def _from_film(self, ident, inside, track, at, since):
        opened = self._library.open(ident)
        if opened is None:
            return None
        handle, size, changed = opened[0], opened[1], opened[2]
        key = (ident, inside, size, changed)
        with self._lock:
            job = self._jobs.get(key)
            if job is None:
                job = self._jobs[key] = _Job(key)
                threading.Thread(target=self._read, args=(job, handle, size, track, at),
                                 name="vlc-subtitles", daemon=True).start()
                handle = None                    # the thread's now
                for old in sorted(self._jobs.values(), key=lambda j: j.used)[:-JOBS_KEPT]:
                    if old.state != "reading":
                        del self._jobs[old.key]
            job.used = time.monotonic()
        if handle is not None:
            handle.close()
        with job.lock:
            return {"state": job.state, "done": round(job.done, 3), "total": len(job.cues),
                    "cues": job.cues[since:since + texts.CUES_MOST]}

    def _read(self, job, handle, size, track, at):
        """Go through the film for one track's words: from where the film
        stands to its end, then what lies before."""
        form = indexmod.TEXT[track.codec]
        try:
            file = ebml.File(handle, size)
            index = indexmod.read(file)
            entry = index.entry_before(at) if at > 1 else None
            middle = entry[1] if entry is not None else index.first
            span = max(1, index.end - index.first)
            for begin, end, base in ((middle, None, 0), (None, middle, index.end - middle)):
                if begin is None and middle == index.first:
                    break
                for second, lasts, data, place in blocks.read(file, index, track, begin, end):
                    cue = texts.from_block(form, second, lasts, data)
                    with job.lock:
                        if cue is not None and len(job.cues) < texts.CUES_MOST:
                            job.cues.append(cue)
                        job.done = min(1.0, (base + place - (begin or index.first)) / span)
            with job.lock:
                job.state, job.done = "ready", 1.0
        except (Bad, OSError):
            with job.lock:
                job.state = "failed"
        finally:
            handle.close()
