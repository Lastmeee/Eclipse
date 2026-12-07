"""Entry point for Eclipse Linux."""

from __future__ import annotations

import sys

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib  # noqa: E402

from .app import EclipseApp  # noqa: E402


def main() -> int:
    GLib.set_prgname("io.github.lastmeee.Eclipse")
    GLib.set_application_name("Eclipse")
    app = EclipseApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
