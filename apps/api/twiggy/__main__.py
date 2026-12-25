"""Starts the server:  python -m twiggy  (add --reload while developing)"""

import argparse
import ctypes
import socket
import sys
from copy import deepcopy

import uvicorn

from .config import API_DIR, load_config


def in_use(host: str, port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1" if host == "0.0.0.0" else host, port)) == 0


def keep_memory_small() -> None:
    """Linux keeps freed memory apart for every thread, and checking a password takes 19 MB of it for a moment.

    After many sign-ins at once the server held on to 390 MB, and a free host stops it at 512 MB. Two shared pools are enough.
    """
    if sys.platform == "linux":
        try:
            ctypes.CDLL(None).mallopt(-8, 2)  # M_ARENA_MAX
        except (AttributeError, OSError):
            pass  # another C library, which doesn't work this way


def main() -> None:
    keep_memory_small()
    # Windows consoles may default to a code page without ₹.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="python -m twiggy")
    parser.add_argument("--reload", action="store_true", help="restart when the code changes")
    args = parser.parse_args()
    config = load_config()
    if in_use(config.host, config.port):
        sys.exit(
            f"Port {config.port} is already in use, most likely by a Twiggy server you started earlier. The website keeps talking to that one, "
            "even if its code is old.\nStop it with Ctrl+C in its terminal (or close all terminals), then run this again."
        )
    # Show our own messages (which model answered, how long it took) next to the server's.
    log_config = deepcopy(uvicorn.config.LOGGING_CONFIG)
    log_config["loggers"]["twiggy"] = {"handlers": ["default"], "level": "INFO", "propagate": False}
    uvicorn.run(
        "twiggy.http.app:create_app", factory=True, host=config.host, port=config.port, reload=args.reload,
        reload_dirs=[str(API_DIR / "twiggy")] if args.reload else None, log_config=log_config,
        timeout_graceful_shutdown=3,  # open live-update streams would otherwise hold up Ctrl+C
    )


if __name__ == "__main__":
    main()
