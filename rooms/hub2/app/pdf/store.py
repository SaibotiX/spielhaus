# rooms/hub2/app/pdf/store.py — the one door from the pdf feature to the
# stored documents of the files feature (files.documents: get, versions,
# file_for, receive, discard, add_version, siblings, NotFound,
# UploadRefused). The import happens on the first call, not when the
# package loads: the files feature links its PDFs with pdf.viewer, so a
# module-level import each way would be a cycle; a stand-in can be
# handed in by replacing documents().


def documents():
    """The files feature's storage module."""
    from files import documents as module
    return module
