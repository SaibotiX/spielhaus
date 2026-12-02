# rooms/swarm/app/net/peerwire.py — one short call on a peer: the greeting
# of the BitTorrent protocol, then listening to what the peer says it holds.
#
# The prober greets with the torrent's hash, says that it holds nothing
# itself, and reads for a few seconds: the field of bits with the peer's
# pieces, the short word "I have everything" (which most clients send in its
# place), single pieces named afterwards, and the extension greeting. Then
# it hangs up. It asks for no piece and offers none: not one byte of any
# file crosses this connection, in either direction.
#
# Everything read comes from a stranger: a message longer than MAX_MESSAGE
# ends the call, and so do more than MAX_MESSAGES of them; a field of bits
# longer than MAX_FIELD is not kept, the extension greeting is read only
# when small; connecting, greeting and listening each have their deadline,
# and a peer that talks fast is made to share the prober with the others.
# The peer's address is used and forgotten; nothing here writes it
# anywhere.

import asyncio
import struct

from net import bencode

PROTOCOL = b"\x13BitTorrent protocol"
RESERVED = bytes((0, 0, 0, 0, 0, 0x10, 0, 0x04))      # the extension protocol, the fast extension
MAX_MESSAGE = 4 * 1024 * 1024
MAX_FIELD = 2 * 1024 * 1024
MAX_HAVES = 50000
MAX_MESSAGES = 60000                  # a call that brings more messages than this is ended
BITFIELD, HAVE, HAVE_ALL, HAVE_NONE, EXTENDED = 5, 4, 0x0E, 0x0F, 20


class Seen:
    """What one call learned."""

    def __init__(self):
        self.connected = False            # the TCP connection came up
        self.greeted = False              # the peer answered with this torrent's hash
        self.refused = False              # it hung up on the greeting (often: encrypted connections only)
        self.have_all = False
        self.have_none = False
        self.field = b""
        self.haves = []
        self.upload_only = None


async def _skip(reader, count):
    while count:
        chunk = await reader.read(min(count, 65536))
        if not chunk:
            raise asyncio.IncompleteReadError(b"", count)
        count -= len(chunk)


async def _listen(reader, seen, seconds):
    """Read what the peer says it holds into `seen`, for at most `seconds`."""
    loop = asyncio.get_running_loop()
    messages = 0
    async with asyncio.timeout(seconds) as limit:
        while messages < MAX_MESSAGES:
            messages += 1
            if messages % 64 == 0:
                await asyncio.sleep(0)             # a peer that talks fast does not get the prober to itself
            length = struct.unpack("!I", await reader.readexactly(4))[0]
            if length == 0:
                continue
            if length > MAX_MESSAGE:
                return
            kind = (await reader.readexactly(1))[0]
            length -= 1
            if kind == HAVE_ALL:
                seen.have_all = True
                return
            if kind == HAVE_NONE:
                seen.have_none = True
                return
            if kind == BITFIELD and length <= MAX_FIELD and not seen.field:
                seen.field = await reader.readexactly(length)
                # a client that hides being a seed sends the rest piece by piece: listen a little longer
                limit.reschedule(min(limit.when(), loop.time() + 1.5))
            elif kind == HAVE and length == 4 and len(seen.haves) < MAX_HAVES:
                seen.haves.append(struct.unpack("!I", await reader.readexactly(4))[0])
            elif kind == EXTENDED and 1 <= length <= 16384:
                payload = await reader.readexactly(length)
                if payload[0] == 0:
                    try:
                        told = bencode.decode(payload[1:], max_depth=4, max_items=400)
                    except bencode.BadBencode:
                        told = None
                    if isinstance(told, dict) and isinstance(told.get(b"upload_only"), int):
                        seen.upload_only = bool(told[b"upload_only"])
            else:
                await _skip(reader, length)


async def call(address, info_hash, peer_id, connect_seconds=4.0, greet_seconds=5.0, listen_seconds=3.0):
    """Call one peer; always answers a Seen, whatever happened."""
    seen = Seen()
    writer = None
    try:
        async with asyncio.timeout(connect_seconds):
            reader, writer = await asyncio.open_connection(address[0], address[1])
        seen.connected = True
        writer.write(PROTOCOL + RESERVED + info_hash + peer_id)
        try:
            async with asyncio.timeout(greet_seconds):
                greeting = await reader.readexactly(68)
        except (asyncio.IncompleteReadError, ConnectionError):
            seen.refused = True
            return seen
        if greeting[:20] != PROTOCOL or greeting[28:48] != info_hash:
            return seen
        seen.greeted = True
        theirs = greeting[20:28]
        if theirs[7] & 0x04:
            writer.write(struct.pack("!IB", 1, HAVE_NONE))
        if theirs[5] & 0x10:
            hello = bencode.encode({b"m": {}})
            writer.write(struct.pack("!IBB", len(hello) + 2, EXTENDED, 0) + hello)
        await _listen(reader, seen, listen_seconds)
    except (TimeoutError, asyncio.IncompleteReadError, OSError, struct.error):
        pass
    finally:
        if writer is not None:
            writer.close()
            try:
                async with asyncio.timeout(1.0):
                    await writer.wait_closed()
            except (TimeoutError, OSError):
                pass
    return seen
