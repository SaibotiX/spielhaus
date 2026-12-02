# rooms/vlc/app/engine/command.py — the words VLC is started with. This is
# the one place that knows VLC's options; everything else of the room says
# what it wants as a Plan.
#
# A run reads one film and writes it out again in a form the room can take
# apart: the picture into one pipe, the sound into another, each as a
# Matroska stream with one track. Matroska, because of everything VLC can
# write it is the one that keeps the moment of every picture and every
# piece of sound on one common clock; and two streams, because a single one
# for both makes VLC wait for all tracks at its start by guesswork, and a
# track that comes late is left out. The picture is either passed on as the
# film holds it or converted to H.264; the sound is always made AAC, which
# every browser plays.
#
# A film can hold several sound tracks and several subtitles. Left to
# itself, VLC sends every track of a film into its output at once
# ("sout-all"): which sound then reaches the pipe is chance, and every
# subtitle is drawn over the other. So a run is told to take one track of
# each kind as VLC does when it plays (--no-sout-all), and which sound that
# is, by its number, always.
#
# VLC has two readers for a Matroska film, and neither does everything
# (media/plans.py says which run gets which). Beside its second reader
# (--demux=avformat) a run of an AV1 film is also told
# to pass every picture and piece of sound through as that reader hands it
# over (--packetizer=copy, `plain`): VLC's own gathering of AV1 pictures
# waits for a mark between two pictures that a Matroska film does not
# carry, and hands a whole second's pictures over as one. For every other
# kind VLC's own gathering stays: it reckons the order in which H.264 and
# H.265 pictures are decoded, without which VLC's wrapping refuses some.
#
# A sound track or a subtitle track is named to VLC by the number VLC
# itself gave it when it was asked about the film (its "id": the tracks of
# a film on a disc are not numbered in the order they are listed), where
# the run reads the film the way that asking did; by its place among the
# film's tracks where the run reads with the second reader, which numbers
# them anew.
#
# Named at its start, VLC takes a track only if it would take it by itself
# too. It lists tracks it never takes unasked: every sound track but the
# first of most MP4 and MOV films (the programs that write them mark the
# others as switched off), the second-screen sound of a film on a disc.
# Asked for one of those, VLC brings no sound at all. A choice made while VLC runs is
# always taken. So a run that names another sound track than the first, or
# a subtitle, by VLC's number is started held (`held`): the room's script
# inside VLC (vlcdata/, spielhaus_take.lua) makes the choice and lets the
# film go. Such a run reads nothing ahead while it is held (file-caching=0;
# left to itself VLC reads a second of film before it stands still, and the
# chosen sound would begin that second late), and one that begins in the
# middle of a film is sent to its place once more after a choice the script
# had to make. A run with the film's first sound is started unheld.
#
# A converted picture is made smaller by one factor for its width and its
# height (scale), worked out here from the film's own size. Told a largest
# height alone, VLC shrinks the height and leaves the width, and says in the
# stream that its pixels are no longer square: a film of 1920 by 1080 would
# come out as 1920 by 720. The two limits stay in the words for a film whose size
# is not known.
#
# Nothing that came from a film or from a page is ever part of these words:
# the film is an open file known by its number, the pipes are numbers, and
# every other value is one of the room's own (a number of seconds, a track
# counted from zero, a height from the list below).

from engine.build import FONT

COPY, CONVERT, SOUND = "copy", "convert", "sound"
# a converted picture: its largest height -> (x264's preset, its quality
# (lower is finer), the most kilobits a second it may take)
STEPS = {360: ("veryfast", 24, 1000), 480: ("veryfast", 23, 1800),
         720: ("veryfast", 23, 3500), 1080: ("veryfast", 22, 7000)}
KEY_EVERY = 96               # pictures between two a film can be entered at
SOUND_KBIT, MUSIC_KBIT = 192, 256
RATE_MOST = 48000

_QUIET = ["--ignore-config", "--no-media-library", "--no-one-instance-when-started-from-file",
          "--no-interact", "--no-stats", "--no-osd", "--no-video-title-show", "--no-color",
          "--quiet", "--no-metadata-network-access", "--no-auto-preparse",
          "--no-sub-autodetect-file", "--no-mkv-preload-local-dir", "--avcodec-hw=none",
          "--aout=adummy", "--vout=vdummy", "--freetype-font=" + FONT]
_STREAM = ["--no-sout-avformat-reset-ts", "--sout-mux-caching=1", "--no-sout-all"]
_PLAIN = ["-I", "dummy"]
# a run that is started held, for the room's script to choose its tracks
_HELD = ["-I", "luaintf", "--lua-intf", "spielhaus_take", "--start-paused", "--file-caching=0"]
# Each stream is written out every tenth of a second of film. Left to
# itself the wrapping gathers a second of sound before it writes any, and
# the sound then reaches the room seconds of film behind its picture.
_MUX = "mux=avformat{mux=matroska,options={cluster_time_limit=100}}"
_PICTURE_MUX = _SOUND_MUX = _MUX


class Plan:
    """What a run is to do.

    mode: COPY (the picture as the film holds it), CONVERT (the picture
    made H.264) or SOUND (a file of sound alone); start: the second of the
    film the run's first picture (or sound) is believed to lie at; exact:
    whether that is known; seek: the second VLC is told to begin at (it
    then goes back to the picture before it that a film can be entered
    at; `start` unless given); reader: "avformat" lets VLC read the film
    with its second reader (see `words`; media/plans.py says for which runs);
    audio: which sound track, counted
    from zero, or None for the first; drawn: a subtitle VLC draws
    into the picture (CONVERT only): ("track", counted from zero) or
    ("file", number of the open file), or None; height: the largest height
    of a converted picture (a key of STEPS); size: (width, height) of the
    film's own picture, or None when it is not known; picture, sound:
    whether the film has them; rate: the sound's samples a second; own: the
    film's own sound track (matroska/index.Track) when the room hands that
    sound to the browser itself and VLC brings none (engine/session.py), else
    None; before: the film is in a wrapping (MP4, MOV) that VLC enters at the
    picture before the moment asked for, which engine/timeline.py reckons
    with."""

    def __init__(self, mode, start=0.0, exact=True, reader="", audio=None, drawn=None,
                 height=720, picture=True, sound=True, rate=48000, seek=None, size=None, own=None,
                 plain=False, audio_id=None, before=False):
        self.mode = mode
        self.start = max(0.0, float(start))
        self.seek = self.start if seek is None else max(0.0, float(seek))
        self.exact = exact
        self.reader = reader
        self.plain = plain and reader == "avformat"
        self.audio = audio
        self.audio_id = audio_id
        self.drawn = drawn if mode == CONVERT else None
        self.height = height if height in STEPS else 720
        self.size = size
        self.picture = picture and mode != SOUND
        self.sound = sound
        self.rate = rate
        self.own = own if sound else None
        self.before = bool(before)


def _pipe(number):
    return "/proc/self/fd/%d" % number


def _sound(plan, kbit):
    words = "acodec=mp4a,ab=%d,channels=2" % kbit
    if not 8000 <= plan.rate <= RATE_MOST:
        words += ",samplerate=%d" % RATE_MOST
    return words


def _out(mux, number):
    return "std{access=file,%s,dst=%s}" % (mux, _pipe(number))


def _size(plan):
    """The words that make a converted picture no larger than the plan's
    height allows (and no wider than a picture of 16 by 9 of that height)."""
    high = plan.height
    wide = (high * 16 + 8) // 9
    words = "maxwidth=%d,maxheight=%d" % (wide, high)
    width, height = plan.size if plan.size else (0, 0)
    if width > 0 and height > 0:
        factor = min(high / height, wide / width)
        if factor < 1:
            words = "scale=%.5f,%s" % (factor, words)
    return words


def chain(plan, picture_pipe, sound_pipe):
    """VLC's "stream output" for `plan`: where the picture and the sound go."""
    picture = _out(_PICTURE_MUX, picture_pipe)
    sound = _out(_SOUND_MUX, sound_pipe)
    from_vlc = plan.sound and plan.own is None       # the sound comes out of this run
    if plan.mode == SOUND:
        return "#transcode{%s}:%s" % (_sound(plan, MUSIC_KBIT), sound)
    if plan.mode == CONVERT:
        preset, quality, most = STEPS[plan.height]
        words = ("vcodec=h264,venc=x264{preset=%s,crf=%d,vbv-maxrate=%d,vbv-bufsize=%d,keyint=%d,"
                 "bframes=0,lookahead=10},%s"
                 % (preset, quality, most, 2 * most, KEY_EVERY, _size(plan)))
        if from_vlc:
            words += "," + _sound(plan, SOUND_KBIT)
        if plan.drawn is not None:
            words += ",soverlay"
        parts = "dst=%s,select=video" % picture
        if from_vlc:
            parts += ",dst=%s,select=audio" % sound
        return "#transcode{%s}:duplicate{%s}" % (words, parts)
    parts = "dst=%s,select=video" % picture
    if from_vlc:
        parts += ',dst="transcode{%s}:%s",select=audio' % (_sound(plan, SOUND_KBIT), sound)
    return "#duplicate{%s}" % parts


def held(plan):
    """Whether a run is started held, for the room's script inside VLC to
    choose its tracks: it names another sound track than the film's first,
    or a subtitle, by VLC's own number."""
    from_vlc = plan.sound and plan.own is None
    return bool((from_vlc and plan.audio_id is not None and (plan.audio or 0) > 0)
                or (plan.drawn is not None and plan.drawn[0] == "id"))


def words(build, plan, film, picture_pipe, sound_pipe):
    """The whole command for a run: `film`, `picture_pipe` and `sound_pipe`
    are the numbers of the open files it inherits."""
    command = [build.program] + (_HELD if held(plan) else _PLAIN) + _QUIET + _STREAM
    if plan.seek > 0:
        command.append("--start-time=%.3f" % plan.seek)
    if plan.reader == "avformat":
        command.append("--demux=avformat")
    if plan.plain:
        command.append("--packetizer=copy")
    from_vlc = plan.sound and plan.own is None
    if from_vlc and plan.audio_id is not None:
        command.append("--audio-track-id=%d" % plan.audio_id)
    elif from_vlc:
        command.append("--audio-track=%d" % (plan.audio or 0))
    if plan.drawn is None:
        command.append("--no-sout-spu")
    elif plan.drawn[0] == "track":
        command.append("--sub-track=%d" % plan.drawn[1])
    elif plan.drawn[0] == "id":
        command.append("--sub-track-id=%d" % plan.drawn[1])
    else:
        command.append("--sub-file=%s" % _pipe(plan.drawn[1]))
    if not plan.picture:
        command.append("--no-sout-video")
    if not from_vlc:
        command.append("--no-sout-audio")
    return command + ["fd://%d" % film, "--sout", chain(plan, picture_pipe, sound_pipe), "vlc://quit"]


def asking(build, film, picture_pipe):
    """The command for asking what a film holds: the room's script inside
    VLC writes what VLC knows to the standard output (vlcdata/), and the
    picture's own description comes through the pipe."""
    sink = "#duplicate{dst=%s,select=video}" % _out("mux=avformat{mux=matroska}", picture_pipe)
    # paused from the start: VLC opens the film and reads its beginning, which is
    # all the answer needs; unheld, it would be through a short film before the
    # script has looked twice
    return ([build.program, "-I", "luaintf", "--lua-intf", "spielhaus"] + _QUIET + _STREAM
            + ["--start-paused", "--no-sout-spu", "--no-sout-audio", "fd://%d" % film, "--sout", sink])
