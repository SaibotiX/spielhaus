# rooms/koreader/app/reader/viewer.py — one open page of the room, as the
# server sees it: a WebSocket that carries KOReader's screen to the page and
# the page's touches and keys to KOReader.
#
# To the page:
#   a binary message for a part of the screen: 18 bytes (the number 1, the
#     rotation, then x, y, w, h of the part and w, h of the whole screen as
#     16 bit numbers, then the part's count as a 32 bit number, all
#     little-endian), then a PNG of the part;
#   a text message {"t": "state", ...} whenever KOReader started, ended or
#     began to take typed text (reader/process.py's status()).
# The page answers every picture with ["a", count] once it is drawn, and
# only then gets the next one, which covers everything that changed in
# between: a slow page gets fewer, larger pictures, never a queue of old ones.
# From the page, each a JSON list:
#   ["d"|"m"|"u", slot, x, y, ms]   a contact goes down, moves, goes up
#   ["k", 1|0, code]                a key goes down or up (SDL's key code)
#   ["t", text]                     typed text
#   ["w", dx, dy]                   the wheel, in notches
#   ["s", width, height]            the size the page would like the screen to have
#   ["i", "touch"|"keys"]           the page is used by touch, or with a keyboard
#   ["do", "start"|"stop"|"restart"]
#   ["a", count]                    the picture with this count is drawn
# Everything from the page is checked here before it becomes a line for the
# bridge (reader/bridge.py builds the lines). A contact the page left down
# when it went away is lifted, so KOReader never keeps a finger on its
# screen. A ping every 25 s keeps Caddy's connection open; 75 s without any
# frame from the page ends the connection.

import json
import struct
import threading
import time

from reader import bridge as bridgemod
from reader import ws

PING_EVERY = 25
IDLE_LIMIT = 75
ACK_WAIT = 5.0                    # a picture nobody answered counts as drawn after this
PART_HEAD = struct.Struct("<BB6HI")


def _whole(value, low, high):
    """`value` as an int within [low, high], or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return max(low, min(high, int(value)))


class Viewer:
    """The loop of one page; run() returns when the page or the room goes."""

    def __init__(self, app, conn, sock):
        self.app = app
        self.conn = conn
        self.sock = sock
        self.screen = app.screen
        self.reader = app.reader
        self.have = 0                 # the count of the last picture sent
        self.sent_at = 0.0            # when it was sent; 0: it was answered
        self.told = -1                # the news count the page was told last
        self.down = {}                # the contacts this page holds down: slot -> (x, y)
        self.done = threading.Event()
        self.seen = time.monotonic()

    # --- to the page ------------------------------------------------------------

    def _due(self):
        """Call with the screen's condition held."""
        if self.told != self.screen.note:
            return True
        if self.sent_at and time.monotonic() - self.sent_at < ACK_WAIT:
            return False
        return self.screen.newer_than(self.have)

    def _send_loop(self):
        screen = self.screen
        last_ping = time.monotonic()
        try:
            while not self.done.is_set():
                with screen.cond:
                    if not self._due():
                        screen.cond.wait(timeout=1.0)
                    tell = self.told != screen.note
                    self.told = screen.note
                    free = not self.sent_at or time.monotonic() - self.sent_at >= ACK_WAIT
                if tell:
                    status = self.reader.status()
                    status["t"] = "state"
                    self.conn.send_text(json.dumps(status, sort_keys=True))
                if free:
                    cut = screen.cut(self.have)
                    if cut is not None:
                        head = PART_HEAD.pack(1, cut.rotation, cut.x, cut.y, cut.w, cut.h,
                                              cut.width, cut.height, cut.serial & 0xFFFFFFFF)
                        self.have, self.sent_at = cut.serial, time.monotonic()
                        self.conn.send_binary(head + cut.png())
                now = time.monotonic()
                if now - self.seen > IDLE_LIMIT:
                    break
                if now - last_ping >= PING_EVERY:
                    last_ping = now
                    self.conn.ping()
        except (ws.Closed, OSError):
            pass
        finally:
            if not self.done.is_set():
                try:
                    self.sock.shutdown(2)     # unblocks the reading thread
                except OSError:
                    pass

    # --- from the page ----------------------------------------------------------

    def _touch(self, what, message):
        width, height = self.screen.size()
        slot = message[1]
        if type(slot) is not int or not 0 <= slot < bridgemod.SLOTS:
            return                    # a slot is one of five, never bent into range
        x = _whole(message[2], 0, max(0, width - 1))
        y = _whole(message[3], 0, max(0, height - 1))
        ms = _whole(message[4], 0, 2 ** 40)
        if None in (x, y, ms) or width == 0:
            return
        if what == "d" and slot in self.down:
            return                    # a second touch on a contact that is down
        if what != "d" and slot not in self.down:
            return                    # a move or a lift without a touch
        if what == "u":
            del self.down[slot]
        else:
            self.down[slot] = (x, y)
        self.reader.send(bridgemod.touch_line(what, slot, x, y, ms))

    def handle(self, kind, data):
        """One message from the page; what is not understood is passed over."""
        if kind != "text":
            return
        try:
            message = json.loads(data)
        except ValueError:
            return
        if not isinstance(message, list) or not message or not isinstance(message[0], str):
            return
        what, count = message[0], len(message)
        if what == "a" and count == 2:
            if message[1] == self.have & 0xFFFFFFFF:
                with self.screen.cond:
                    self.sent_at = 0.0
                    self.screen.cond.notify_all()
        elif what in ("d", "m", "u") and count == 5:
            self._touch(what, message)
        elif what == "k" and count == 3:
            if message[1] in (0, 1) and bridgemod.key_known(message[2]):
                self.reader.send(bridgemod.key_line(message[1], message[2]))
        elif what == "t" and count == 2 and isinstance(message[1], str):
            try:
                self.reader.send(bridgemod.text_line(message[1]))
            except ValueError:
                pass
        elif what == "w" and count == 3:
            dx, dy = _whole(message[1], -5, 5), _whole(message[2], -5, 5)
            if dx is not None and dy is not None and (dx or dy):
                self.reader.send(bridgemod.wheel_line(dx, dy))
        elif what == "s" and count == 3:
            width, height = _whole(message[1], 1, 16384), _whole(message[2], 1, 16384)
            if width is not None and height is not None:
                self.reader.want_size(width, height)
        elif what == "i" and count == 2 and message[1] in ("touch", "keys"):
            self.reader.set_input(message[1] == "touch")
        elif what == "do" and count == 2:
            if message[1] == "start":
                self.reader.start()
            elif message[1] == "stop":
                self.reader.stop("page")
            elif message[1] == "restart":
                self.reader.restart()

    def run(self):
        self.conn.on_frame = lambda: setattr(self, "seen", time.monotonic())
        sender = threading.Thread(target=self._send_loop, name="koreader-page", daemon=True)
        self.reader.viewer_joined()
        sender.start()
        try:
            while True:
                kind, data = self.conn.receive()
                self.handle(kind, data)
        except ws.ProtocolError as error:
            self.conn.close(error.code)
        except (ws.Closed, OSError):
            pass
        finally:
            self.done.set()
            with self.screen.cond:
                self.screen.cond.notify_all()
            for slot, (x, y) in sorted(self.down.items()):   # lift what the page left down, where it was
                self.reader.send(bridgemod.touch_line("u", slot, x, y, 0))
            self.down.clear()
            self.reader.viewer_left()
            self.conn.close(1000)
