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

from .apple import ApplePhotos, list_albums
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
    commands.add_parser("list-apple-albums", help="list writable albums in the Mac Photos library")
    run = commands.add_parser("sync", help="preview or apply one album pair")
    run.add_argument("--immich-album", required=True, metavar="ID")
    provider = run.add_mutually_exclusive_group(required=True)
    provider.add_argument("--google-album", metavar="ID")
    provider.add_argument("--apple-album", metavar="ID")
    run.add_argument("--apple-library", metavar="ID", help="library ID from list-apple-albums")
    run.add_argument("--direction", choices=("export", "import", "both"), required=True)
    run.add_argument("--state", type=Path, required=True, help="path to a persistent SQLite file")
    run.add_argument("--apply", action="store_true", help="perform the planned transfers")
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        if args.command == "list-apple-albums":
            print(json.dumps(list_albums(), indent=2, ensure_ascii=False))
            return 0
        if args.command == "sync" and bool(args.apple_album) != bool(args.apple_library):
            raise ValueError("Supply --apple-library and --apple-album together")
        if args.command == "sync" and args.apple_album:
            photos = ApplePhotos(args.apple_library, args.apple_album)
        else:
            photos = GooglePhotos(required_env("GOOGLE_ACCOUNT_SUB"), required_env("GOOGLE_ACCESS_TOKEN"))
        if args.command == "create-google-album":
            print(json.dumps({"album_id": photos.create_album(args.title)}))
            return 0
        destination_album = args.apple_album or args.google_album
        immich = Immich(required_env("IMMICH_API_URL"), required_env("IMMICH_API_KEY"))
        with closing(sqlite3.connect(args.state)) as db:
            actions = sync(db, immich, args.immich_album, photos, destination_album,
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
