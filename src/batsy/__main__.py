"""Executable module entrypoint for Batsy."""

import os
from pathlib import Path
import sys

# Ensure src directory is in sys.path
src_dir = str(Path(__file__).resolve().parent.parent)
if src_dir not in sys.path:
    sys.path.insert(0, src_dir)

# Ensure LD_PRELOAD is active for Gtk4LayerShell on PyGObject
if "LD_PRELOAD" not in os.environ or "libgtk4-layer-shell" not in os.environ["LD_PRELOAD"]:
    for candidate in (
        "/usr/lib/libgtk4-layer-shell.so",
        "/usr/lib64/libgtk4-layer-shell.so",
        "/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so.0",
        "/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so",
        "/usr/lib/aarch64-linux-gnu/libgtk4-layer-shell.so.0",
        "/usr/lib/aarch64-linux-gnu/libgtk4-layer-shell.so",
    ):
        if os.path.exists(candidate):
            env = dict(os.environ)
            env["LD_PRELOAD"] = candidate
            env["PYTHONPATH"] = f"{src_dir}:{env.get('PYTHONPATH', '')}".rstrip(":")
            # Re-exec with LD_PRELOAD and preserved PYTHONPATH
            try:
                os.execve(sys.executable, [sys.executable, "-m", "batsy"] + sys.argv[1:], env)
            except Exception:
                pass

from batsy.app import main

if __name__ == "__main__":
    sys.exit(main())
