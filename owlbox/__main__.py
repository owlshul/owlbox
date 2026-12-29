"""CLI entrypoint for `owlbox`."""

from __future__ import annotations

import sys

from owlbox.app import OwlBoxApp


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    app = OwlBoxApp(initial_files=args)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
