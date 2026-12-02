# rooms/vlc/app/engine/build.py — VLC as it lies in the room: the packages of
# Debian's own archive that init.sh unpacked read-only (tools/bundle.sh makes
# their archive), and the surroundings a run of it is given.
#
# VLC is not installed in the image; it lies as a tree of its packages'
# files under one folder (`tree/usr/bin/vlc`, `tree/usr/lib/...`), and finds
# its libraries, its plugins and its scripts through the environment made
# here. That environment holds nothing of the room's: not the page's
# password, not the key. A run gets a home and a cache of its own under the
# room's scratch folder, which is emptied whenever the room starts; the one
# script of the room that runs inside VLC (vlcdata/) is read from the room's
# own read-only code, so nothing VLC does can change it.

import os

FONT = "DejaVu Sans"         # a font of the tree, for subtitles VLC draws itself
# A styled subtitle names fonts of its own, which are hardly ever here. The
# room's two then stand in, in this order: the Latin one, and the Japanese
# one for what the Latin one has no sign for.
_FONTS_CONF = """<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
<dir>%s</dir>
<cachedir>%s</cachedir>
<match target="pattern">
<edit name="family" mode="append_last"><string>DejaVu Sans</string></edit>
<edit name="family" mode="append_last"><string>IPAPGothic</string></edit>
<edit name="family" mode="append_last"><string>IPAGothic</string></edit>
</match>
</fontconfig>
"""


class Build:
    """The unpacked VLC: where its program, its libraries and its data are,
    and which version init.sh says it is."""

    def __init__(self, app_dir):
        self.tree = os.path.join(app_dir, "tree")
        self.program = os.path.join(self.tree, "usr", "bin", "vlc")
        self.libraries = self._libraries()
        self.plugins = os.path.join(self.libraries, "vlc", "plugins")
        self.data = os.path.join(self.tree, "usr", "share", "vlc")
        self.fonts = os.path.join(self.tree, "usr", "share", "fonts")
        self._pin = os.path.join(app_dir, "PIN")

    def _libraries(self):
        """The folder of the machine's kind of libraries (usr/lib/<machine
        triplet>, the one that holds VLC's plugins)."""
        root = os.path.join(self.tree, "usr", "lib")
        try:
            found = sorted(name for name in os.listdir(root)
                           if os.path.isdir(os.path.join(root, name, "vlc", "plugins")))
        except OSError:
            found = []
        return os.path.join(root, found[0] if found else "x86_64-linux-gnu")

    def installed(self):
        return (os.path.isfile(self.program) and os.access(self.program, os.X_OK)
                and os.path.isdir(self.plugins))

    def version(self):
        """The version on the PIN line init.sh wrote, or ""."""
        try:
            with open(self._pin, encoding="utf-8") as handle:
                return handle.read(200).split(" ")[0].strip()
        except (OSError, UnicodeDecodeError):
            return ""


def environment(build, scratch, own_data, tz=""):
    """Everything a run of VLC is told, and nothing else of the room's.
    scratch: a folder the room may write (made here, mode 700); own_data:
    the room's folder with the script that runs inside VLC."""
    home = os.path.join(scratch, "home")
    cache = os.path.join(scratch, "cache")
    for folder in (scratch, home, cache):
        os.makedirs(folder, mode=0o700, exist_ok=True)
    fonts = os.path.join(scratch, "fonts.conf")
    with open(fonts, "w", encoding="utf-8") as handle:
        handle.write(_FONTS_CONF % (build.fonts, os.path.join(cache, "fonts")))
    env = {"PATH": "/usr/bin:/bin", "HOME": home, "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
           "LD_LIBRARY_PATH": build.libraries, "VLC_PLUGIN_PATH": build.plugins,
           "VLC_DATA_PATH": build.data, "XDG_DATA_HOME": own_data, "XDG_CACHE_HOME": cache,
           "XDG_CONFIG_HOME": os.path.join(home, "config"), "FONTCONFIG_FILE": fonts,
           "TMPDIR": scratch}
    if tz:
        env["TZ"] = tz
    return env
