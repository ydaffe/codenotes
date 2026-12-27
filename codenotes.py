#!/usr/bin/env python3
"""codenotes: plain Markdown notes about a codebase, and one small script to search them.

There is no index, no database and nothing to install besides Python 3.9+.
Every command reads the files as they are right now.
"""
import argparse
import sys

__version__ = "0.1.0"


class Problem(Exception):
    """Something the person can fix. Shown as one line, without a traceback."""


# ----------------------------------------------------------------- command line


def build_parser():
    parser = argparse.ArgumentParser(
        prog="codenotes", description="Plain Markdown notes about a codebase, and a small search."
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to a legacy code page
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    try:
        return args.run(args)
    except Problem as problem:
        print(f"codenotes: {problem}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
