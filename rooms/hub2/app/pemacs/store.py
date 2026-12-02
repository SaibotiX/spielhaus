# rooms/hub2/app/pemacs/store.py — the one door from the pemacs feature to
# the files feature: files.documents.get, to know that a document exists.
# The import happens on the first call, not when the package loads, so the
# load order of the features never matters; a stand-in can be handed in
# by replacing documents().


def documents():
    """The files feature's storage module."""
    from files import documents as module
    return module
