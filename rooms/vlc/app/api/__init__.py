# rooms/vlc/app/api — the calls the page makes, each behind the login (or
# the key, for scripts and wire.sh): the shelves (library), one
# film or song (media), playing through VLC (play), and where things were
# left (places). A refusal is {"error": code, "sentence": ...} with a
# sentence written for whoever watches. A file is known by its id; no path
# or file name is ever part of an address.
