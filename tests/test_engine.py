from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from album_sync.engine import sync


class Provider:
    def __init__(self, endpoint, albums):
        self.endpoint_id = endpoint
        self.albums = albums
        self.uploads = {}
        self.attaches = []
        self.fail_attach = False
        self.fail_upload = False

    def list_members(self, album):
        return self.albums[album].copy()

    def download(self, asset, target):
        target.write_bytes(asset.encode())

    def upload(self, source, filename, operation):
        assert source.read_bytes()
        asset = f"upload-{len(self.uploads)}"
        self.uploads[asset] = filename
        if self.fail_upload:
            raise TimeoutError()
        return asset

    def attach(self, album, asset):
        self.attaches.append((album, asset))
        if self.fail_attach:
            raise TimeoutError()
        self.albums[album][asset] = self.uploads[asset]


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "state.sqlite"
        self.db = sqlite3.connect(self.path)
        self.addCleanup(lambda: self.db.close())
        self.left = Provider("left", {"a": {"1": "family.JPG"}, "b": {"1": "family.JPG"}})
        self.right = Provider("right", {"x": {}, "y": {}})

    def reconcile(self, first="a", second="x", direction="export", apply=True):
        return sync(self.db, self.left, first, self.right, second, direction, apply)

    def test_preview_and_reuse(self):
        self.assertEqual(self.reconcile(apply=False)[0]["action"], "upload")
        self.assertEqual(self.right.uploads, {})
        self.assertEqual(self.reconcile()[0]["status"], "done")
        self.assertEqual(self.reconcile("b", "y")[0]["action"], "attach")
        self.assertEqual(len(self.right.uploads), 1)
        self.assertEqual(len(self.right.attaches), 2)
        self.assertEqual(self.reconcile(), [])

    def test_concurrent_pairs_share_one_remote_asset(self):
        def run(pair):
            db = sqlite3.connect(self.path)
            try:
                first, second = pair
                return sync(db, self.left, first, self.right, second, "export", True)
            finally:
                db.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, [("a", "x"), ("b", "y")]))
        self.assertEqual(sorted(rows[0]["action"] for rows in results), ["attach", "upload"])
        self.assertEqual(len(self.right.uploads), 1)
        self.assertEqual(len(self.right.attaches), 2)

    def test_resume_attachment_after_reopening(self):
        self.right.fail_attach = True
        self.assertEqual(self.reconcile()[0]["reason"], "attachment_unconfirmed")
        self.db.close()
        self.db = sqlite3.connect(self.path)
        self.right.fail_attach = False
        self.assertEqual(self.reconcile()[0]["action"], "attach")
        self.assertEqual(self.reconcile(), [])
        self.assertEqual(len(self.right.uploads), 1)

    def test_ambiguous_upload_is_not_repeated_across_pairs(self):
        self.right.fail_upload = True
        self.assertEqual(self.reconcile()[0]["status"], "review")
        self.assertEqual(self.reconcile("b", "y")[0]["reason"], "unconfirmed_upload")
        self.assertEqual(len(self.right.uploads), 1)
        self.assertEqual(self.right.attaches, [])

    def test_two_way_uses_ids_and_reviews_removal(self):
        self.right.albums["x"]["2"] = "family.JPG"
        self.assertEqual([row["action"] for row in self.reconcile(direction="both")],
                         ["upload", "upload"])
        self.assertEqual(self.reconcile(direction="both"), [])
        del self.right.albums["x"]["upload-0"]
        rows = self.reconcile(direction="both")
        self.assertEqual([row["reason"] for row in rows], ["membership_removed"])
        self.assertEqual(self.reconcile(), rows)
        self.assertEqual(len(self.right.attaches), 1)

    def test_import_only_and_unsupported(self):
        self.right.albums["x"] = {"1": "video.mp4", "2": "still.raw"}
        rows = self.reconcile(direction="import")
        self.assertEqual([row["status"] for row in rows], ["done", "unsupported"])
        self.assertEqual(self.right.uploads, {})

    def test_incomplete_inventory_aborts_before_writes(self):
        with self.assertRaises(KeyError):
            self.reconcile(second="unavailable")
        self.assertEqual(self.db.execute("SELECT count(*) FROM sync_seen").fetchone()[0], 0)
        self.assertFalse(self.right.uploads)


if __name__ == "__main__":
    unittest.main()
