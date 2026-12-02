# rooms/hub2/app/cal/parsed.py — what reading a calendar file gives
# (ParseResult, see importer.py) and how its bytes become text.


class ParseResult:
    def __init__(self):
        self.entries = []
        self.refused = []
        self.lines = []
        self.calendar_names = []
        self.kind = ""

    def add(self, entry, line, calendar_name=""):
        self.entries.append(entry)
        self.lines.append(line)
        self.calendar_names.append(calendar_name)

    def refuse(self, line, sentence):
        self.refused.append((line, sentence))


def decode(data):
    """UTF-8 (with or without a byte-order mark), else Windows-1252; None
    for anything that is not text."""
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252")
    except UnicodeDecodeError:
        return None
