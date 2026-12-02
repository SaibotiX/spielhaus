# rooms/hub2/app/pdf/__init__.py — the pdf feature: the server side of the
# PDF viewer (www/pdfjs, the vendored PDF.js, with the Pemacs bundle of
# www/pemacs). It has no menu entry: a PDF opens from the file browser.
#   viewer.py  the viewer page and the vendored files (the static hook),
#              their policies, the query check, the pin, annotate_url
#   saves.py   a version from the viewer (Save, blank pages), handed over
#              by the files feature's versions route
#   routes.py  the siblings list of "Insert pages"
#   store.py   the door to files.documents
# Settings fold "PDF": where a PDF of the file browser opens.

from core import feature
from pdf import routes, viewer

FEATURE = feature.Feature(
    name="pdf",
    title="PDF",
    routes=routes.table,
    settings=[viewer.OPEN],
    static=viewer.static,
)
