import io
import json
from email.parser import BytesParser
from email.policy import default
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from album_sync.immich import Immich


class Response(io.BytesIO):
    headers = {}


class ImmichTest(unittest.TestCase):
    def setUp(self):
        self.opener = self.enterContext(patch("album_sync.immich.build_opener")).return_value
        self.responses({"id": "user1"})
        self.provider = Immich("https://example.test/api", "test-key")
        self.album = {"id": "album1", "assetCount": 2, "albumUsers": [
            {"role": "owner", "user": {"id": "user1"}}]}

    def responses(self, *responses):
        self.opener.open.side_effect = [
            Response(json.dumps(value).encode()) for value in responses]

    def test_cursor_inventory(self):
        self.responses(self.album,
                       {"assets": {"items": [{"id": "1", "originalFileName": "a.jpg"}],
                                   "nextCursor": "next"}},
                       {"assets": {"items": [{"id": "2", "originalFileName": "b.mp4"}],
                                   "nextCursor": None}})
        self.assertEqual(self.provider.list_members("album1"), {"1": "a.jpg", "2": "b.mp4"})
        request = self.opener.open.call_args.args[0]
        self.assertEqual(json.loads(request.data),
                         {"filter": {"albumIds": {"any": ["album1"]}}, "size": 250, "cursor": "next"})
        self.assertEqual(request.full_url, "https://example.test/api/search/metadata")

    def test_incomplete_listing(self):
        self.responses(self.album, {"assets": {"items": [], "nextCursor": None}})
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.provider.list_members("album1")

    def test_upload_duplicate_and_attach(self):
        self.responses({"status": "duplicate", "id": "existing"},
                       [{"id": "existing", "success": False, "error": "duplicate"}])
        with TemporaryDirectory() as directory:
            path = Path(directory) / "media"
            path.write_bytes(b"synthetic-media")
            asset = self.provider.upload(path, "image.jpg", "op")
            request = self.opener.open.call_args.args[0]
            raw = b"".join(request.data)
            self.assertEqual(int(request.get_header("Content-length")), len(raw))
            contents = BytesParser(policy=default).parsebytes(
                b"Content-Type: " + request.get_header("Content-type").encode() + b"\r\n\r\n" + raw)
            fields = {part.get_param("name", header="Content-Disposition"): part
                      for part in contents.iter_parts()}
            self.assertEqual(set(fields), {"assetData", "fileCreatedAt", "fileModifiedAt", "filename"})
            self.assertEqual(fields["assetData"].get_payload(decode=True), b"synthetic-media")
            self.assertEqual(fields["assetData"].get_filename(), "image.jpg")
        self.provider.attach("album1", asset)
        self.assertEqual(self.opener.open.call_args.args[0].method, "PUT")

    def test_rejects_insecure_nonlocal_server(self):
        with self.assertRaises(ValueError):
            Immich("http://example.test/api", "private")
