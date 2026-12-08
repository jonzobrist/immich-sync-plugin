import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from album_sync.__main__ import main
from album_sync.apple import ApplePhotos
from test_engine import Provider


class ApplePhotosTests(unittest.TestCase):
    def setUp(self):
        self.bridge = self.enterContext(patch("album_sync.apple._command"))
        self.env = self.enterContext(patch.dict("os.environ", {
            "IMMICH_API_URL": "https://immich.test/api", "IMMICH_API_KEY": "test"}, clear=True))

    def call(self, args):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(args), 0)
        return json.loads(output.getvalue())

    def test_album_discovery_and_two_way_sync(self):
        left = Provider("immich:test", {"a": {"i": "from-immich.jpg"}})
        self.enterContext(patch("album_sync.__main__.Immich", return_value=left))
        root = self.enterContext(tempfile.TemporaryDirectory())
        members = {"p": "from-photos.mp4"}

        def bridge(op, *args):
            if op == "albums":
                return {"library": "library", "albums": [{"id": "mac", "title": "Test"}]}
            self.assertEqual(args[:2], ("library", "mac"))
            if op == "members":
                return dict(members)
            if op == "download":
                self.assertEqual(args[2], "p")
                Path(args[3]).write_bytes(b"test video")
            elif op == "upload":
                self.assertEqual(Path(args[2]).read_bytes(), b"i")
                self.assertEqual(args[3], "from-immich.jpg")
                return {"id": "new"}
            elif op == "attach":
                members[args[2]] = "from-immich.jpg"
            else:
                self.fail(op)
            return {"ok": True}

        self.bridge.side_effect = bridge
        self.assertEqual(self.call(["list-apple-albums"])["library"], "library")
        args = ["sync", "--immich-album", "a", "--apple-library", "library", "--apple-album",
                "mac", "--direction", "both", "--state", str(Path(root) / "state.sqlite3")]
        self.assertEqual([a["status"] for a in self.call(args)["actions"]], ["planned", "planned"])
        self.assertEqual([a["status"] for a in self.call(args + ["--apply"])["actions"]], ["done", "done"])
        self.assertEqual(self.call(args + ["--apply"])["actions"], [])
        self.assertEqual(len(left.uploads), 1)

    def test_denied_permission_aborts_before_transfer(self):
        self.bridge.side_effect = RuntimeError("Photos access denied")
        left = self.enterContext(patch("album_sync.__main__.Immich")).return_value
        left.list_members.return_value = {"1": "example.jpg"}
        left.endpoint_id = "immich:test"
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            code = main(["sync", "--immich-album", "a", "--apple-library", "lib",
                         "--apple-album", "b", "--state", ":memory:", "--direction", "export", "--apply"])
        self.assertEqual(code, 1)
        self.assertIn("Photos access denied", errors.getvalue())
        left.download.assert_not_called()
        self.bridge.assert_called_once_with("members", "lib", "b")

    def test_rejects_mismatched_album(self):
        with self.assertRaises(ValueError):
            ApplePhotos("library", "one").attach("two", "asset")
        self.bridge.assert_not_called()
