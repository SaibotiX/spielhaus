# rooms/ai/app/link/pdftool.py — the `hub-pdf` command: PDF pages read,
# searched, rendered and made for Claude Code in a hub session (run by the
# wrapper bin/hub-pdf as `python3 -I /app/link/pdftool.py`; the wrapper names
# the PDF helper's folder in HUB_PDF_PYLIB, since -I ignores PYTHONPATH).
#
#   hub-pdf info FILE                    {"pages": [{page, width, height, rotation}]}
#   hub-pdf text FILE [--page N]         {"pages": [{page, lines: [{text, l, t, w, h}]}]}
#   hub-pdf find FILE TERM [--page N]    {"hits": [{page, l, t, w, h, text}]}
#   hub-pdf render FILE --page N --out PNG [--width 1400]
#   hub-pdf append FILE --html IN.html --out NEW.pdf   pages laid out from
#                                        simple HTML, the last page's size
#   hub-pdf make --html IN.html --out NEW.pdf          a new A4 PDF from HTML
#
# Pages count from 1. Every l, t, w, h is a fraction 0..1 (4 decimals) of
# the UNROTATED page's crop box, origin top-left, y down: the hub viewer's
# box geometry. The PDF helper reports positions on the page as shown
# (rotated); the page's derotation matrix turns them back (rect_fractions).
# width and height in `info` are the unrotated crop box in points. The
# geometry is pure functions; the pymupdf calls are kept thin around them.
# Without the PDF helper: one sentence on stderr, exit 2. Output files are
# written beside their place and renamed over it.

import argparse
import io
import json
import os
import secrets
import sys

NO_HELPER = "Fetch the PDF helper in the AI room's Settings first."
A4 = (595.0, 842.0)
MARGIN = 36.0
HTML_MAX = 2 * 1024 * 1024
STORY_PAGES_MAX = 500
HITS_MAX = 1000
WIDTH_DEFAULT, WIDTH_MIN, WIDTH_MAX = 1400, 100, 4000


class Stop(Exception):
    """One sentence for stderr and the exit code."""

    def __init__(self, sentence, code=1):
        super().__init__(sentence)
        self.sentence = sentence
        self.code = code


# -- geometry (pure) ---------------------------------------------------------------------

def apply(matrix, x, y):
    """The point (x, y) through the matrix (a, b, c, d, e, f)."""
    a, b, c, d, e, f = matrix
    return a * x + c * y + e, b * x + d * y + f


def derotation_for(rotation, width, height):
    """The matrix that takes a point of the page as shown (turned by
    `rotation` degrees clockwise) back to the unrotated page of `width` x
    `height`; the same as the PDF helper's page.derotation_matrix."""
    rotation %= 360
    if rotation == 90:
        return (0.0, -1.0, 1.0, 0.0, 0.0, float(height))
    if rotation == 180:
        return (-1.0, 0.0, 0.0, -1.0, float(width), float(height))
    if rotation == 270:
        return (0.0, 1.0, -1.0, 0.0, float(width), 0.0)
    return (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def unrotated_size(shown_width, shown_height, rotation):
    """(width, height) of the unrotated page from the size as shown."""
    if rotation % 180 == 90:
        return float(shown_height), float(shown_width)
    return float(shown_width), float(shown_height)


def fraction(value):
    return round(min(1.0, max(0.0, value)), 4)


def rect_fractions(rect, matrix, width, height):
    """{l, t, w, h} of the unrotated page for the rectangle (x0, y0, x1, y1)
    given as shown."""
    x0, y0, x1, y1 = rect
    points = [apply(matrix, x, y) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    if width <= 0 or height <= 0:
        return {"l": 0.0, "t": 0.0, "w": 0.0, "h": 0.0}
    left, top = fraction(min(xs) / width), fraction(min(ys) / height)
    right, bottom = fraction(max(xs) / width), fraction(max(ys) / height)
    return {"l": left, "t": top, "w": round(right - left, 4), "h": round(bottom - top, 4)}


def line_text(line):
    return "".join(span.get("text", "") for span in line.get("spans", []))


def text_lines(blocks, matrix, width, height):
    """[{text, l, t, w, h}] of the text lines of a page's get_text("dict")
    blocks (image blocks and empty lines left out)."""
    out = []
    for block in blocks:
        if block.get("type", 0) != 0:
            continue
        for line in block.get("lines", []):
            text = line_text(line).strip()
            if text:
                item = {"text": text}
                item.update(rect_fractions(line["bbox"], matrix, width, height))
                out.append(item)
    return out


def page_indexes(count, page):
    """0-based indexes: every page, or the one page N (1-based)."""
    if page is None:
        return list(range(count))
    if not 1 <= page <= count:
        raise Stop("There is no page %d: the PDF has %d page(s)." % (page, count))
    return [page - 1]


def margin_for(width, height):
    return min(MARGIN, width / 8.0, height / 8.0)


# -- files -------------------------------------------------------------------------------

def write_bytes(path, data):
    folder = os.path.dirname(path) or "."
    tmp = os.path.join(folder, ".%s.%s.part" % (os.path.basename(path), secrets.token_hex(6)))
    try:
        handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(tmp, path)
    except OSError:
        raise Stop("The file could not be written to %s." % path)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def read_html(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read(HTML_MAX + 1)
    except (OSError, UnicodeDecodeError):
        raise Stop("The HTML file %s cannot be read (UTF-8 text)." % path)
    if len(text) > HTML_MAX:
        raise Stop("The HTML file is larger than 2 MB.")
    return text


# -- the PDF helper (thin) ---------------------------------------------------------------------

def load_helper(env):
    folder = env.get("HUB_PDF_PYLIB", "")
    if folder and os.path.isdir(folder) and folder not in sys.path:
        sys.path.append(folder)
    try:
        import pymupdf
    except ImportError:
        raise Stop(NO_HELPER, 2)
    return pymupdf


def open_pdf(pymupdf, path):
    try:
        doc = pymupdf.open(path)
    except Exception:  # any failure to open is the same answer
        raise Stop("%s cannot be opened as a PDF." % path)
    if not doc.is_pdf or doc.needs_pass:
        raise Stop("%s is not a PDF that can be read." % path)
    return doc


def geometry(page):
    """(derotation matrix, unrotated width, unrotated height) of a page."""
    width, height = unrotated_size(page.rect.width, page.rect.height, page.rotation)
    return tuple(page.derotation_matrix), width, height


def story_pdf(pymupdf, html, width, height):
    """The bytes of a PDF of pages `width` x `height` laid out from HTML."""
    story = pymupdf.Story(html=html)
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    margin = margin_for(width, height)
    box = pymupdf.Rect(0, 0, width, height)
    where = pymupdf.Rect(margin, margin, width - margin, height - margin)
    more, pages = 1, 0
    while more:
        if pages >= STORY_PAGES_MAX:
            raise Stop("The HTML makes more than 500 pages.")
        device = writer.begin_page(box)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
        pages += 1
    writer.close()
    return buffer.getvalue()


def do_info(pymupdf, args):
    doc = open_pdf(pymupdf, args.file)
    pages = []
    for index in range(len(doc)):
        page = doc[index]
        _, width, height = geometry(page)
        pages.append({"page": index + 1, "width": round(width, 2),
                      "height": round(height, 2), "rotation": page.rotation})
    return {"pages": pages}


def do_text(pymupdf, args):
    doc = open_pdf(pymupdf, args.file)
    pages = []
    for index in page_indexes(len(doc), args.page):
        page = doc[index]
        matrix, width, height = geometry(page)
        pages.append({"page": index + 1, "lines": text_lines(
            page.get_text("dict")["blocks"], matrix, width, height)})
    return {"pages": pages}


def do_find(pymupdf, args):
    if not args.term.strip():
        raise Stop("TERM is empty.")
    doc = open_pdf(pymupdf, args.file)
    hits = []
    for index in page_indexes(len(doc), args.page):
        page = doc[index]
        matrix, width, height = geometry(page)
        for rect in page.search_for(args.term):
            hit = {"page": index + 1}
            hit.update(rect_fractions(tuple(rect), matrix, width, height))
            hit["text"] = " ".join(page.get_textbox(rect).split())[:500] or args.term
            hits.append(hit)
            if len(hits) >= HITS_MAX:
                return {"hits": hits, "more": True}
    return {"hits": hits}


def do_render(pymupdf, args):
    if not WIDTH_MIN <= args.width <= WIDTH_MAX:
        raise Stop("--width is %d to %d pixels." % (WIDTH_MIN, WIDTH_MAX))
    doc = open_pdf(pymupdf, args.file)
    page = doc[page_indexes(len(doc), args.page)[0]]
    zoom = args.width / float(page.rect.width)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    write_bytes(args.out, pix.tobytes("png"))
    return {"out": args.out, "width": pix.width, "height": pix.height}


def do_append(pymupdf, args):
    html = read_html(args.html)
    doc = open_pdf(pymupdf, args.file)
    if len(doc) == 0:
        raise Stop("The PDF has no pages to append to.")
    last = doc[len(doc) - 1].rect
    added = pymupdf.open("pdf", story_pdf(pymupdf, html, last.width, last.height))
    doc.insert_pdf(added)
    write_bytes(args.out, doc.tobytes(garbage=3, deflate=True))
    return {"out": args.out, "pages": len(doc), "added": len(added)}


def do_make(pymupdf, args):
    html = read_html(args.html)
    made = pymupdf.open("pdf", story_pdf(pymupdf, html, A4[0], A4[1]))
    write_bytes(args.out, made.tobytes(garbage=3, deflate=True))
    return {"out": args.out, "pages": len(made)}


# -- the command line ----------------------------------------------------------------------------

class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Stop("%s (hub-pdf --help lists the commands)." % message, 2)


def parser():
    top = Parser(prog="hub-pdf", description="PDF pages for the hub: positions "
                 "are fractions of the unrotated page, pages count from 1.")
    commands = top.add_subparsers(dest="command", required=True, parser_class=Parser)
    info = commands.add_parser("info", help="pages, sizes, rotation")
    info.add_argument("file")
    text = commands.add_parser("text", help="text lines with their boxes")
    text.add_argument("file")
    text.add_argument("--page", type=int)
    find = commands.add_parser("find", help="where a word or phrase is")
    find.add_argument("file")
    find.add_argument("term")
    find.add_argument("--page", type=int)
    render = commands.add_parser("render", help="one page as a PNG")
    render.add_argument("file")
    render.add_argument("--page", type=int, required=True)
    render.add_argument("--out", required=True)
    render.add_argument("--width", type=int, default=WIDTH_DEFAULT)
    append = commands.add_parser("append", help="pages from HTML after the last")
    append.add_argument("file")
    append.add_argument("--html", required=True)
    append.add_argument("--out", required=True)
    make = commands.add_parser("make", help="a new A4 PDF from HTML")
    make.add_argument("--html", required=True)
    make.add_argument("--out", required=True)
    return top


DOES = {"info": do_info, "text": do_text, "find": do_find, "render": do_render,
        "append": do_append, "make": do_make}


def main(argv=None, env=None, stdout=None, stderr=None):
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    stdout, stderr = stdout or sys.stdout, stderr or sys.stderr
    try:
        args = parser().parse_args(argv)
        result = DOES[args.command](load_helper(env), args)
    except Stop as stop:
        stderr.write(stop.sentence + "\n")
        return stop.code
    stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
