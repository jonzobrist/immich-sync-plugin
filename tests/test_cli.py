"""Exercise the CLI, real adapters and on-disk journal with scripted HTTP responses."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from album_sync.__main__ import main


class Response(io.BytesIO):
    headers = {}


def reply(value):
    return Response(value if isinstance(value, bytes) else json.dumps(value).encode())


class CLITest(unittest.TestCase):
    def test_preview_apply_repeat(self):
        linked = []
        writes = []

        def google(request, timeout):
            path = request.full_url.split("/")[-1]
            if path == "userinfo":
                return reply({"sub": "test"})
            if path == "mediaItems:search":
                return reply({"mediaItems": [{"id": i, "filename": "sample.jpg"} for i in linked]})
            writes.append(path)
            if path == "uploads":
                self.assertEqual(request.data.read(), b"fixture")
                return reply(b"token")
            if path == "mediaItems:batchCreate":
                return reply({"newMediaItemResults": [{"uploadToken": "token", "mediaItem": {"id": "g"}}]})
            self.assertEqual(path, "b:batchAddMediaItems")
            linked.extend(json.loads(request.data)["mediaItemIds"])
            return reply({})

        def immich(request, timeout):
            path = request.full_url.split("/")[-1]
            return reply({"me": {"id": "test"}, "a": {"id": "a", "assetCount": 1,
                          "albumUsers": [{"role": "owner", "user": {"id": "test"}}]},
                          "metadata": {"assets": {"items": [{"id": "i", "originalFileName": "sample.jpg"}]}},
                          "original": b"fixture"}[path])

        self.enterContext(patch("album_sync.google.build_opener")).return_value.open.side_effect = google
        self.enterContext(patch("album_sync.immich.build_opener")).return_value.open.side_effect = immich
        self.enterContext(patch.dict("os.environ", GOOGLE_ACCOUNT_SUB="test", GOOGLE_ACCESS_TOKEN="fixture",
                                     IMMICH_API_URL="https://example.test/api", IMMICH_API_KEY="fixture"))
        directory = self.enterContext(tempfile.TemporaryDirectory())
        args = ["sync", "--immich-album", "a", "--google-album", "b", "--direction", "both",
                "--state", str(Path(directory) / "state.sqlite3")]
        for flags, statuses in [([], ["planned"]), (["--apply"], ["done"]), (["--apply"], [])]:
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(args + flags), 0)
            self.assertEqual([a["status"] for a in json.loads(output.getvalue())["actions"]], statuses)
            if not flags:
                self.assertEqual(writes, [])
        self.assertEqual(writes, ["uploads", "mediaItems:batchCreate", "b:batchAddMediaItems"])
