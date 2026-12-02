# rooms/swarm/app/net/bencode.py — bencode, the way BitTorrent writes
# numbers, byte strings, lists and dictionaries: read from strangers with
# hard limits, written for the room's own few messages.
#
# decode() refuses instead of guessing: a nesting deeper than `max_depth`,
# more than `max_items` values in all, a number longer than 20 digits, a
# string that claims more bytes than there are, a dictionary key that is no
# string, bytes left over after the value. Every refusal is BadBencode.

class BadBencode(ValueError):
    """Not bencode, or bencode beyond the limits."""


def decode(data, max_depth=6, max_items=4096):
    """The one value `data` holds."""
    state = [0]                                    # values seen so far

    def number(at, end_byte):
        end = data.find(end_byte, at, at + 22)
        text = data[at:end]
        if end < 0 or not text or (text[:1] == b"-" and len(text) == 1):
            raise BadBencode("number")
        digits = text[1:] if text[:1] == b"-" else text
        if not digits.isdigit():
            raise BadBencode("number")
        return int(text), end + 1

    def value(at, depth):
        state[0] += 1
        if state[0] > max_items or at >= len(data):
            raise BadBencode("size")
        lead = data[at:at + 1]
        if lead == b"i":
            return number(at + 1, b"e")
        if lead.isdigit():
            length, at = number(at, b":")
            if length < 0 or at + length > len(data):
                raise BadBencode("string")
            return bytes(data[at:at + length]), at + length
        if depth >= max_depth:
            raise BadBencode("depth")
        if lead == b"l":
            items, at = [], at + 1
            while data[at:at + 1] != b"e":
                item, at = value(at, depth + 1)
                items.append(item)
            return items, at + 1
        if lead == b"d":
            found, at = {}, at + 1
            while data[at:at + 1] != b"e":
                key, at = value(at, depth + 1)
                if not isinstance(key, bytes):
                    raise BadBencode("key")
                found[key], at = value(at, depth + 1)
            return found, at + 1
        raise BadBencode("lead")

    result, end = value(0, 0)
    if end != len(data):
        raise BadBencode("trailing")
    return result


def encode(value):
    """`value` (int, bytes, str, list, dict with bytes or str keys)."""
    if isinstance(value, bool):
        raise TypeError("bool")
    if isinstance(value, int):
        return b"i%de" % value
    if isinstance(value, str):
        value = value.encode("utf-8")
    if isinstance(value, (bytes, bytearray)):
        return b"%d:%s" % (len(value), bytes(value))
    if isinstance(value, (list, tuple)):
        return b"l" + b"".join(encode(item) for item in value) + b"e"
    if isinstance(value, dict):
        pairs = sorted((key.encode("utf-8") if isinstance(key, str) else bytes(key), item)
                       for key, item in value.items())
        return b"d" + b"".join(encode(key) + encode(item) for key, item in pairs) + b"e"
    raise TypeError(type(value).__name__)
