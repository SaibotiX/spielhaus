# rooms/world/tools/yomu/original.py — runs a Lua script in KOReader's LuaJIT
# with the Yomu plugin on package.path: the original that the World room's
# language modules (rooms/world/app/language) are carried over from, asked
# directly so the port can be compared with it (compare_analysis.py).
#
#   import original
#   text = original.run("rooms/world/tools/yomu/dump_analysis.lua", sentences,
#                       arguments=["/path/to/ipadic.dat"])
#
# Local machine only: the LuaJIT of an unpacked KOReader, the Yomu plugin of
# reader-for-japanese (https://github.com/SaibotiX/reader-for-japanese) and
# the dictionaries are never on the server. Where they are comes from the
# arguments, else from the environment: YOMU_LUAJIT (the file luajit of an
# unpacked KOReader), YOMU_PLUGIN (the folder yomu.koplugin) and YOMU_DICTS
# (a folder of StarDict dictionaries). Nothing is looked for elsewhere. The
# LuaJIT runs in its own folder, where KOReader's modules are found; nothing
# is written there. Standard library only; never mounted into the container.

import os
import subprocess

TIMEOUT = 1800      # seconds


def _place(variable):
    """The path the environment names, or "" when it names none (the caller
    says what is missing)."""
    given = os.environ.get(variable)
    return os.path.abspath(given) if given else ""


def luajit_path():
    """The LuaJIT of an unpacked KOReader."""
    return _place("YOMU_LUAJIT")


def plugin_path():
    """The plugin's folder yomu.koplugin."""
    return _place("YOMU_PLUGIN")


def dicts_path():
    """The folder of StarDict dictionaries."""
    return _place("YOMU_DICTS")

# Run before the script: KOReader's module paths without its loader's
# chatter on stdout, then the plugin's own modules first.
_BOOTSTRAP = ('require("ffi").log = function() end '
              'require("setupkoenv") '
              'package.path = os.getenv("YOMU_PLUGIN") .. "/?.lua;" .. package.path')


class OriginalError(Exception):
    """The LuaJIT or the plugin is missing, or the Lua script failed."""


def run(lua_script_path, input_text, luajit=None, plugin=None, arguments=()):
    """Runs the script with `input_text` on its stdin and returns what it
    wrote to stdout. `arguments` are passed on to the script."""
    luajit = luajit or luajit_path()
    plugin = plugin or plugin_path()
    script = os.path.abspath(lua_script_path)
    if not luajit or not os.path.isfile(luajit):
        raise OriginalError("KOReader's LuaJIT is missing (set YOMU_LUAJIT)")
    if not plugin or not os.path.isdir(os.path.join(plugin, "yomu")):
        raise OriginalError("the Yomu plugin is missing (set YOMU_PLUGIN)")
    luajit, plugin = os.path.abspath(luajit), os.path.abspath(plugin)
    done = subprocess.run(
        [luajit, "-e", _BOOTSTRAP, script, *arguments], input=input_text.encode("utf-8"),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=os.path.dirname(luajit),
        env=dict(os.environ, YOMU_PLUGIN=plugin), timeout=TIMEOUT, check=False)
    if done.returncode != 0:
        message = done.stderr.decode("utf-8", errors="replace").strip()
        raise OriginalError("the Lua script ended with status %d: %s"
                            % (done.returncode, message[-400:]))
    return done.stdout.decode("utf-8", errors="replace")
