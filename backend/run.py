"""Backend entry point. Electron spawns this (or the PyInstaller build of it)."""

import argparse
import os
import sys
import threading
from pathlib import Path

import uvicorn

from app.main import create_app


def watch_parent(server: uvicorn.Server) -> None:
    """Exit when Electron goes away: our stdin pipe closes when the parent dies."""

    def run() -> None:
        try:
            while sys.stdin.buffer.read(1024):
                pass
        except Exception:
            pass
        server.should_exit = True
        threading.Timer(3, lambda: os._exit(0)).start()

    threading.Thread(target=run, daemon=True).start()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--data-dir", default=str(Path.home() / ".studapl"))
    p.add_argument("--token", default=os.environ.get("STUDAPL_TOKEN"))
    p.add_argument("--watch-stdin", action="store_true")
    args = p.parse_args()

    app = create_app(Path(args.data_dir), args.token)
    config = uvicorn.Config(
        app, host="127.0.0.1", port=args.port, loop="asyncio", http="h11", log_level="info"
    )
    server = uvicorn.Server(config)
    app.state.server = server
    if args.watch_stdin and sys.stdin is not None:
        watch_parent(server)
    server.run()
    # Skip interpreter finalization: the daemon stdin-watcher thread may be blocked in a
    # read, which makes CPython abort at shutdown ("could not acquire lock for stdin").
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
