"""Local PhotoKit bridge for the signed-in Mac user's System Photo Library."""
import json
import os
from pathlib import Path
import subprocess
import sys


BRIDGE = (Path(__file__).resolve().parents[1] / "macos" / "build" /
          "Immich Album Sync.app" / "Contents" / "MacOS" / "photos-bridge")


def _command(*args):
    if sys.platform != "darwin":
        raise RuntimeError("Apple Photos sync runs on the Mac that hosts your System Photo Library.")
    if not BRIDGE.is_file():
        raise RuntimeError("Build the Photos companion with macos/build.sh first.")
    # Photos needs the Mac login session, but never needs provider credentials.
    env = {k: v for k, v in os.environ.items() if k in {"HOME", "PATH", "TMPDIR", "LANG", "USER"}}
    result = subprocess.run([BRIDGE, *args], capture_output=True, env=env, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace").strip() or "Photos companion exited unexpectedly.")
    data = json.loads(result.stdout)
    if not isinstance(data, dict):
        raise ValueError("Invalid response from Photos companion")
    return data


def list_albums():
    return _command("albums")


class ApplePhotos:
    def __init__(self, library_id, album_id):
        if not library_id or not album_id:
            raise ValueError("Both Apple library and album IDs are required")
        self.library_id = library_id
        self.album_id = album_id
        self.endpoint_id = "apple-photos:" + library_id

    def list_members(self, album_id):
        if album_id != self.album_id:
            raise ValueError("Unexpected Photos album")
        return _command("members", self.library_id, self.album_id)

    def download(self, asset_id, target_path):
        _command("download", self.library_id, self.album_id, asset_id, str(target_path))

    def upload(self, source_path, filename, operation_id):
        return _command("upload", self.library_id, self.album_id, str(source_path), filename)["id"]

    def attach(self, album_id, asset_id):
        if album_id != self.album_id:
            raise ValueError("Unexpected Photos album")
        _command("attach", self.library_id, album_id, asset_id)
