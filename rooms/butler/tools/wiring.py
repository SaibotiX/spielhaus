#!/usr/bin/env python3
# rooms/butler/tools/wiring.py — checks how the butler's own modules fit
# together, without running an errand: the mistakes that the lint does not
# see and that only show when an errand happens to walk that line (a call
# that lost an argument crashes only when it is reached).
#
#   python3 rooms/butler/tools/wiring.py
#
# Three looks at every module under app/core and app/rooms:
#   names  a name that is read and bound nowhere in its file (a missing
#          import). Rough on purpose: it does not follow scopes, so a name
#          bound anywhere in the file counts as bound.
#   parts  `alias.name` for an alias imported from core or rooms, and
#          `from rooms.x import name`: the module must have that name (one
#          that moved to another file and is no longer passed on). A local
#          variable that carries a module's name reads as that module here:
#          give it another name.
#   calls  a call that can be resolved without running the code must fit
#          the function's signature (how many arguments, which keywords):
#            alias.func(...)        alias an imported butler module
#            func(...)              a name imported from a butler module,
#                                   or a function of the same file
#            app.<part>.<method>()  the parts of the app (tally, net,
#                                   handles, sure ...), by the class of
#                                   that part in an App built over an
#                                   empty scratch folder
#          A call with *args or **kwargs is left alone.
# And one look that runs after those three, when the modules are no longer
# needed as they stand:
#   first  every module must import when it is the first one asked for. Two
#          modules that import each other can load in one order and fail in
#          another ("partially initialized module ... has no attribute"):
#          the butler's start keeps to an order that works, so nothing
#          else sees it.
#
# Prints `file:line: <what>` for every finding and one last line,
# "wiring: ok (<n> files, <m> calls checked)" (exit 0) or "wiring: <k>
# findings" (exit 1). It imports the butler's modules and builds an App
# with no room's values over a temporary folder (removed at the end), so
# it runs on a local machine or the host checkout, with its interpreter
# flags (-I -S -B -W error::DeprecationWarning, added by a re-exec when
# they are missing; -B leaves no bytecode behind). Standard library only;
# never mounted into the container.

import ast
import builtins
import importlib
import inspect
import os
import shutil
import sys
import tempfile

FLAGS = ["-I", "-S", "-B", "-W", "error::DeprecationWarning"]
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(os.path.dirname(HERE), "app")
PACKAGES = ("core", "rooms")


def reexec_with_flags():
    """Restarts this interpreter with the flags above when they are missing."""
    if (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and "error::DeprecationWarning" in sys.warnoptions):
        return
    os.execv(sys.executable, [sys.executable, *FLAGS, os.path.abspath(__file__), *sys.argv[1:]])


def modules():
    """(package, file name, path, parsed tree) of every module to look at."""
    for package in PACKAGES:
        folder = os.path.join(APP, package)
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".py") or name == "__init__.py":
                continue
            path = os.path.join(folder, name)
            with open(path, encoding="utf-8") as handle:
                yield package, name, path, ast.parse(handle.read(), path)


def bound(tree):
    """Every name a file binds anywhere, and the builtins."""
    names = set(dir(builtins)) | {"__file__", "__name__", "__doc__"}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add((alias.asname or alias.name).split(".")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            if not isinstance(node, ast.Lambda):
                names.add(node.name)
            if not isinstance(node, ast.ClassDef):
                args = node.args
                for arg in args.posonlyargs + args.args + args.kwonlyargs:
                    names.add(arg.arg)
                for arg in (args.vararg, args.kwarg):
                    if arg:
                        names.add(arg.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            names.update(node.names)
    return names


def check_names(short, tree, found):
    have = bound(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id not in have:
            found.append("%s:%d: %s is read and never bound" % (short, node.lineno, node.id))


def check_parts(short, tree, found):
    alias = {}
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom) or not node.module:
            continue
        if node.module in PACKAGES:
            for one in node.names:
                alias[one.asname or one.name] = "%s.%s" % (node.module, one.name)
        elif node.module.split(".")[0] in PACKAGES:
            module = importlib.import_module(node.module)
            for one in node.names:
                if not hasattr(module, one.name):
                    found.append("%s:%d: %s has no %s" % (short, node.lineno, node.module, one.name))
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id in alias and isinstance(node.ctx, ast.Load)):
            module = importlib.import_module(alias[node.value.id])
            if not hasattr(module, node.attr):
                found.append("%s:%d: %s has no %s" % (
                    short, node.lineno, alias[node.value.id], node.attr))


def chain(node):
    """['ctx', 'app', 'tally', 'close'] for ctx.app.tally.close, or None."""
    names = []
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    return [node.id] + names[::-1]


def fits(func, node, short, found, method=False):
    """1 when the call was checked; a finding when it does not fit."""
    if any(isinstance(arg, ast.Starred) for arg in node.args) or any(
            key.arg is None for key in node.keywords):
        return 0
    try:
        signature = inspect.signature(func)
    except (TypeError, ValueError):
        return 0
    params = list(signature.parameters.values())
    if method and params and params[0].name in ("self", "cls"):
        signature = signature.replace(parameters=params[1:])
    try:
        signature.bind(*[None] * len(node.args), **{key.arg: None for key in node.keywords})
    except TypeError as error:
        found.append("%s:%d: %s(...) %s" % (
            short, node.lineno, getattr(func, "__qualname__", func), error))
    return 1


def own(thing):
    return str(getattr(thing, "__module__", "")).split(".")[0] in PACKAGES


def check_calls(short, package, name, tree, parts, found):
    module = importlib.import_module("%s.%s" % (package, name[:-3]))
    nested = {node.name for node in ast.walk(tree)          # a nested name shadows
              if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node not in tree.body}
    checked = 0
    for node in ast.walk(tree):
        names = chain(node.func) if isinstance(node, ast.Call) else None
        if not names:
            continue
        target = None
        if len(names) == 1 and names[0] not in nested:
            target = getattr(module, names[0], None)
        elif len(names) == 2 and inspect.ismodule(getattr(module, names[0], None)):
            target = getattr(getattr(module, names[0]), names[1], None)
        elif len(names) >= 3 and names[-3] == "app" and names[-2] in parts:
            method = getattr(type(parts[names[-2]]), names[-1], None)
            if inspect.isfunction(method):
                checked += fits(method, node, short, found, method=True)
            continue
        if inspect.isfunction(target) and own(target):
            checked += fits(target, node, short, found)
        elif inspect.isclass(target) and own(target) \
                and inspect.isfunction(target.__dict__.get("__init__")):
            checked += fits(target.__init__, node, short, found, method=True)
    return checked


def check_first(found):
    """Imports every module anew as the first one of the butler's (see the
    head of this file). The modules loaded before are let go, so this look
    comes last."""
    names = ["%s.%s" % (package, name[:-3]) for package, name, _path, _tree in modules()]
    for name in names:
        for loaded in [key for key in sys.modules if key.split(".")[0] in PACKAGES]:
            del sys.modules[loaded]
        try:
            importlib.import_module(name)
        except Exception as error:     # whatever a module raises while it loads
            found.append("app/%s.py: does not import as the first module: %s: %s" % (
                name.replace(".", "/"), type(error).__name__, str(error)[:160]))


def main():
    reexec_with_flags()
    sys.path.insert(0, APP)
    import main as butler_main
    scratch = tempfile.mkdtemp(prefix="butler-wiring.")
    try:
        app = butler_main.App(butler_main.Settings(scratch, scratch, scratch, scratch, {}))
        parts = {name: getattr(app, name) for name in dir(app)
                 if not name.startswith("_") and not callable(getattr(app, name))
                 and own(type(getattr(app, name)))}
        found, files, calls = [], 0, 0
        for package, name, _path, tree in modules():
            short = "app/%s/%s" % (package, name)
            files += 1
            check_names(short, tree, found)
            check_parts(short, tree, found)
            calls += check_calls(short, package, name, tree, parts, found)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    check_first(found)
    for line in found:
        print(line)
    if found:
        print("wiring: %d findings" % len(found))
        return 1
    print("wiring: ok (%d files, %d calls checked)" % (files, calls))
    return 0


if __name__ == "__main__":
    sys.exit(main())
