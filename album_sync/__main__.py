"""Command-line entry point for one explicitly selected album pair."""
import argparse
from contextlib import closing
from http.client import HTTPException
import json
import os
from pathlib import Path
import sqlite3
import sys
from urllib.error import URLError

from .engine import sync
from .google import GooglePhotos
from .immich import Immich


def required_env(name):
    value = os.environ.get(name)
    if not value:
        raise ValueError(f"Set {name} before connecting")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(prog="uv run python -m album_sync")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-google-album", help="create a Google Photos album")
    create.add_argument("title")
    run = commands.add_parser("sync", help="preview or apply one album pair")
    run.add_argument("--immich-album", required=True, metavar="ID")
    run.add_argument("--google-album", required=True, metavar="ID")
    run.add_argument("--direction", choices=("export", "import", "both"), required=True)
    run.add_argument("--state", type=Path, required=True, help="path to a persistent SQLite file")
    run.add_argument("--apply", action="store_true", help="perform the planned transfers")
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        google = GooglePhotos(required_env("GOOGLE_ACCOUNT_SUB"), required_env("GOOGLE_ACCESS_TOKEN"))
        if args.command == "create-google-album":
            print(json.dumps({"album_id": google.create_album(args.title)}))
            return 0
        immich = Immich(required_env("IMMICH_API_URL"), required_env("IMMICH_API_KEY"))
        with closing(sqlite3.connect(args.state)) as db:
            actions = sync(db, immich, args.immich_album, google, args.google_album,
                           args.direction, apply=args.apply)
        print(json.dumps({"mode": "apply" if args.apply else "preview", "actions": actions}, indent=2))
        return 2 if any(item["status"] in {"error", "review", "unsupported"} for item in actions) else 0
    except (URLError, HTTPException, OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (KeyError, TypeError, IndexError):
        print("Unexpected provider response. Check the server version and album access.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
