"""Receive one authenticated Immich AssetCreate event for a compatibility check."""

import argparse
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer


class Probe(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/immich/event":
            return self.send_error(404)
        expected = self.server.authorization
        supplied = self.headers.get("Authorization", "").encode("latin-1")
        if not hmac.compare_digest(supplied, expected):
            return self.send_error(401)
        try:
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= 1_048_576:
                return self.send_error(413)
            payload = json.loads(self.rfile.read(size))
            if payload["type"] != "AssetV1" or payload["trigger"] != "AssetCreate":
                return self.send_error(422)
            asset_id = payload["data"]["asset"]["id"]
            if not isinstance(asset_id, str) or not asset_id:
                return self.send_error(422)
        except (KeyError, TypeError, ValueError, RecursionError):
            return self.send_error(400)
        self.send_response(204)
        self.end_headers()
        self.server.received = True

    def log_message(self, *_):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    token = os.environ.get("ALBUM_SYNC_PROBE_TOKEN", "")
    if not token.isascii() or not token.isalnum() or len(token) < 32:
        parser.error("Set ALBUM_SYNC_PROBE_TOKEN to at least 32 ASCII letters or digits.")
    with HTTPServer((args.bind, args.port), Probe) as server:
        server.received = False
        server.authorization = f"Bearer {token}".encode("ascii")
        print(f"Listening on {args.bind}:{server.server_port}", flush=True)
        while not server.received:
            server.handle_request()
    print("Received an authenticated AssetCreate event.")


if __name__ == "__main__":
    main()
