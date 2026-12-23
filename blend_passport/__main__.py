# SPDX-License-Identifier: GPL-3.0-or-later
"""Command line: python -m blend_passport FILE_OR_FOLDER... [--html PAGE] [--json]"""
import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .messages import LANGUAGES, Message, system_language, text
from .reader import CannotRead, read_blend
from .report import assess, render_html, render_text, to_dict, unreadable


def check(path):
    try:
        return assess(read_blend(path.read_bytes()))
    except CannotRead as error:
        return unreadable(error.message)
    except OSError as error:
        return unreadable(Message("cannot_open", (error.strerror,)))


def _files(paths):
    for path in map(Path, paths):
        yield from sorted(path.rglob("*.blend")) if path.is_dir() else [path]


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="blend-passport",
        description="Tells you which code a .blend file contains, without opening Blender.",
        epilog="Exit code: 0 nothing relevant, 1 medium or high attention, 2 something was not read.")
    parser.add_argument("paths", nargs="+", metavar="FILE_OR_FOLDER")
    parser.add_argument("--html", metavar="PAGE", help="save the report as a web page")
    parser.add_argument("--json", action="store_true", help="print the result for other programs")
    parser.add_argument("--lang", choices=LANGUAGES, default=system_language(), help="report language")
    parser.add_argument("--version", action="version", version=__version__)
    options = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    entries = [(str(path), check(path)) for path in _files(options.paths)]
    if options.json:
        print(json.dumps([to_dict(name, passport) for name, passport in entries], indent=2))
    else:
        print("\n\n".join(render_text(name, passport, options.lang) for name, passport in entries)
              or text("no_files", options.lang))
    if options.html:
        Path(options.html).write_text(render_html(entries, options.lang), encoding="utf-8")
    levels = {passport.level for _, passport in entries}
    if levels & {"high", "medium"}:
        return 1
    return 2 if not entries or levels & {"incomplete", "unreadable"} else 0


if __name__ == "__main__":
    sys.exit(main())
