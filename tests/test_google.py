import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

from album_sync.google import API, USERINFO, GooglePhotos, GooglePhotosError, _MediaRedirects


class GooglePhotosTests(unittest.TestCase):
    def setUp(self):
        self.replies = [{"sub": "1234"}]
        self.calls = []
        opener = self.enterContext(patch("album_sync.google.build_opener")).return_value
        opener.open.side_effect = self.respond
        self.google = GooglePhotos("1234", "token")

    def respond(self, req, timeout):
        data = req.data.read() if hasattr(req.data, "read") else req.data
        if req.get_header("Content-type") == "application/json" and data:
            data = json.loads(data)
        self.calls.append((req, data))
        value = self.replies.pop(0)
        if isinstance(value, Exception):
            raise value
        raw = value if isinstance(value, bytes) else json.dumps(value).encode()
        stream = io.BytesIO(raw)
        stream.headers = {"Content-Length": str(len(raw))}
        return stream

    def test_token_is_bound_to_account(self):
        req, _ = self.calls[0]
        self.assertEqual(req.full_url, USERINFO)
        self.assertEqual(req.get_header("Authorization"), "Bearer token")
        self.assertEqual(self.google.endpoint_id, "google-photos:1234")
        self.replies.append({"sub": "different"})
        with self.assertRaisesRegex(GooglePhotosError, "different account"):
            GooglePhotos("1234", "rotated-token")

    def test_lists_all_pages_including_after_empty_page(self):
        self.replies.extend([
            {"nextPageToken": "more"},
            {"mediaItems": [{"id": "p1", "filename": "lake.jpg"}]},
        ])
        self.assertEqual(self.google.list_members("album"), {"p1": "lake.jpg"})
        req, body = self.calls[1]
        self.assertEqual(req.full_url, API + "/mediaItems:search")
        self.assertEqual(body, {"albumId": "album", "pageSize": 100})
        self.assertEqual(self.calls[2][1]["pageToken"], "more")

    def test_pagination_errors_never_return_partial_members(self):
        self.replies.extend([{"nextPageToken": "repeated"}] * 2)
        with self.assertRaisesRegex(GooglePhotosError, "pagination"):
            self.google.list_members("album")
        self.replies.extend([
            {"mediaItems": [{"id": "p1", "filename": "lake.jpg"}], "nextPageToken": "next"},
            HTTPError("hidden", 429, "rate limited", {}, None),
        ])
        with self.assertRaisesRegex(GooglePhotosError, "HTTP 429"):
            self.google.list_members("album")

    def test_upload_attach_and_create_album(self):
        self.replies.extend([
            {"id": "album"}, b"token-1",
            {"newMediaItemResults": [{
                "uploadToken": "token-1", "status": {"message": "Success"}, "mediaItem": {"id": "p1"},
            }]}, b"",
        ])
        album = self.google.create_album("New Album")
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "source"
            file.write_bytes(b"photo bytes")
            asset = self.google.upload(file, "photo.jpg", "job")
        self.google.attach(album, asset)
        create, upload, batch, attach = self.calls[1:]
        self.assertEqual(create[1], {"album": {"title": "New Album"}})
        self.assertEqual(upload[0].get_header("X-goog-upload-content-type"), "image/jpeg")
        self.assertEqual(upload[0].get_header("Content-length"), "11")
        self.assertEqual(upload[1], b"photo bytes")
        self.assertEqual(batch[0].full_url, API + "/mediaItems:batchCreate")
        self.assertEqual(batch[1]["newMediaItems"][0]["simpleMediaItem"],
                         {"uploadToken": "token-1", "fileName": "photo.jpg"})
        self.assertEqual(attach[0].full_url, API + "/albums/album:batchAddMediaItems")
        self.assertEqual(attach[1], {"mediaItemIds": ["p1"]})

    def test_per_item_upload_error(self):
        self.replies.extend([b"T", {"newMediaItemResults": [{"uploadToken": "T", "status": {"code": 3}}]}])
        with tempfile.NamedTemporaryFile() as source:
            with self.assertRaisesRegex(GooglePhotosError, "confirm media creation"):
                self.google.upload(source.name, "photo.jpg", "job")

    def test_media_requests_use_fresh_url_and_no_bearer(self):
        base = "https://lh3.googleusercontent.com/path"
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "download"
            for mime, suffix in (("image/jpeg", "=d"), ("video/mp4", "=dv")):
                self.replies.extend([
                    {"mimeType": mime, "baseUrl": base,
                     "mediaMetadata": {"video": {"status": "READY"}, "creationTime": "2021-01-01T00:00:00Z"}},
                    b"media bytes",
                ])
                self.google.download("asset", target)
                self.assertEqual(self.calls[-2][0].full_url, API + "/mediaItems/asset")
                self.assertEqual(self.calls[-1][0].full_url, base + suffix)
                self.assertIsNone(self.calls[-1][0].get_header("Authorization"))
                self.assertEqual(target.read_bytes(), b"media bytes")
                self.assertEqual(int(target.stat().st_mtime), 1609459200)

    def test_processing_video_is_deferred(self):
        self.replies.append({"mimeType": "video/mp4", "mediaMetadata": {"video": {"status": "PROCESSING"}}})
        with self.assertRaisesRegex(GooglePhotosError, "not ready"):
            self.google.download("video", "unused")

    def test_redirects_only_follow_google_media_hosts(self):
        handler = _MediaRedirects()
        req = Request("https://lh3.googleusercontent.com/movie=dv")
        cdn = "https://example.googlevideo.com/video"
        self.assertEqual(handler.redirect_request(req, None, 302, "", {}, cdn).full_url, cdn)
        self.assertIsNone(handler.redirect_request(req, None, 302, "", {}, "https://example.com"))
        self.assertIsNone(handler.redirect_request(Request(USERINFO), None, 302, "", {}, cdn))
