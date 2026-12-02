# rooms/swarm/app/net/addr.py — the fence around every address a stranger
# hands the prober: only addresses of the open internet are ever written to.
#
# A node of the DHT answers with the addresses of other nodes and of peers,
# and nothing stops it from naming an address inside a private network: the
# VPN provider's own, the house's bridge, the loopback on which the room's
# own page and the Manga room listen. The prober would then knock there on a
# stranger's word. So every address passes global_v4() before it is used,
# and whatever does not pass is dropped without a word.

import socket
import struct

# (first address, last address) of every block that is not the open
# internet (RFC 6890 and the multicast and reserved ranges above them)
_BLOCKS = tuple((struct.unpack("!I", socket.inet_aton(first))[0], struct.unpack("!I", socket.inet_aton(last))[0])
                for first, last in (
    ("0.0.0.0", "0.255.255.255"), ("10.0.0.0", "10.255.255.255"), ("100.64.0.0", "100.127.255.255"),
    ("127.0.0.0", "127.255.255.255"), ("169.254.0.0", "169.254.255.255"), ("172.16.0.0", "172.31.255.255"),
    ("192.0.0.0", "192.0.0.255"), ("192.0.2.0", "192.0.2.255"), ("192.88.99.0", "192.88.99.255"),
    ("192.168.0.0", "192.168.255.255"), ("198.18.0.0", "198.19.255.255"), ("198.51.100.0", "198.51.100.255"),
    ("203.0.113.0", "203.0.113.255"), ("224.0.0.0", "255.255.255.255")))


def global_v4(packed):
    """True for four bytes that are an address of the open internet."""
    if len(packed) != 4:
        return False
    number = struct.unpack("!I", packed)[0]
    return not any(first <= number <= last for first, last in _BLOCKS)


def global_text(text):
    """The same for an address written out (a looked-up name's answer)."""
    try:
        return global_v4(socket.inet_aton(text)) and text.count(".") == 3
    except OSError:
        return False


def peers(values, limit=200):
    """[(address, port)] of a DHT answer's `values` (six bytes each)."""
    found = []
    for item in values if isinstance(values, list) else ():
        if isinstance(item, bytes) and len(item) == 6 and global_v4(item[:4]):
            port = struct.unpack("!H", item[4:])[0]
            if port:
                found.append((socket.inet_ntoa(item[:4]), port))
                if len(found) >= limit:
                    break
    return found


def nodes(blob, limit=64):
    """[(node id, (address, port))] of a DHT answer's `nodes` (26 bytes each)."""
    found = []
    if not isinstance(blob, bytes) or len(blob) % 26:
        return found
    for at in range(0, min(len(blob), 26 * limit), 26):
        packed = blob[at + 20:at + 24]
        port = struct.unpack("!H", blob[at + 24:at + 26])[0]
        if port and global_v4(packed):
            found.append((blob[at:at + 20], (socket.inet_ntoa(packed), port)))
    return found
