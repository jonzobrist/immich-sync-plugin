"""Immich v3.4.2 adapter for user-owned albums."""
import json
import mimetypes
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class _NoRedirect(HTTPRedirectHandler):
    # Forwarding a custom x-api-key header could reveal it to another server.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Immich:
    def __init__(self, base_url, api_key):
        self.base_url = base_url.rstrip("/")
        url = urlsplit(self.base_url)
        loopback = url.hostname in {"localhost", "127.0.0.1", "::1"}
        if (not url.hostname or url.username is not None or url.password is not None
                or url.query or url.fragment or not url.path.endswith("/api")
                or not (url.scheme == "https" or (loopback and url.scheme == "http"))):
            raise ValueError("Use an HTTPS Immich API URL ending in /api (HTTP is allowed on loopback)")
        self._api_key = api_key
        self._opener = build_opener(_NoRedirect)
        self.user_id = self._json("/users/me")["id"]
        self.endpoint_id = f"immich:{self.base_url}:{self.user_id}"

    def _request(self, path, method="GET", data=None, headers=None):
        request = Request(self.base_url + path, data=data, method=method,
                          headers={"x-api-key": self._api_key, **(headers or {})})
        try:
            return self._opener.open(request, timeout=120)
        except HTTPError as exc:
            exc.close()
            raise RuntimeError(f"Immich {method} returned HTTP {exc.code}") from None

    def _json(self, path, method="GET", payload=None):
        data = None if payload is None else json.dumps(payload).encode()
        with self._request(path, method, data, {"Content-Type": "application/json"}) as response:
            return json.load(response)

    def list_members(self, album_id):
        info = self._json("/albums/" + quote(album_id, safe=""))
        if info["id"] != album_id or not any(
            entry["role"] == "owner" and entry["user"]["id"] == self.user_id
            for entry in info["albumUsers"]
        ):
            raise ValueError("Choose an album owned by the connected Immich user")
        request = {"filter": {"albumIds": {"any": [album_id]}}, "size": 250}
        members = {}
        seen_cursors = set()
        while True:
            page = self._json("/search/metadata", "POST", request)["assets"]
            for item in page["items"]:
                members[item["id"]] = item["originalFileName"]
            cursor = page.get("nextCursor")
            if not cursor:
                break
            if cursor in seen_cursors:
                raise ValueError("Immich returned a repeated album cursor")
            seen_cursors.add(cursor)
            request["cursor"] = cursor
        if len(members) != info["assetCount"]:
            raise ValueError("Incomplete Immich album inventory. Check asset visibility and retry")
        return members

    def download(self, asset_id, target_path):
        with self._request("/assets/" + quote(asset_id, safe="") + "/original") as response:
            with open(target_path, "wb") as output:
                shutil.copyfileobj(response, output)
                expected = response.headers.get("Content-Length")
                if expected is not None and output.tell() != int(expected):
                    raise ValueError("Incomplete Immich download")

    def upload(self, source_path, filename, operation_id):
        path = Path(source_path)
        filename = Path(filename.replace("\\", "/")).name
        if not filename or any(ord(c) < 32 or ord(c) == 127 for c in filename):
            raise ValueError("Invalid media filename")
        timestamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
        boundary = uuid.uuid4().hex
        fields = {"fileCreatedAt": timestamp, "fileModifiedAt": timestamp, "filename": filename}
        prefix = "".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
            for name, value in fields.items()
        )
        mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        header_name = filename.replace('"', "%22")
        prefix += (f'--{boundary}\r\nContent-Disposition: form-data; name="assetData"; '
                   f'filename="{header_name}"\r\nContent-Type: {mime}\r\n\r\n')
        start = prefix.encode()
        end = f"\r\n--{boundary}--\r\n".encode()

        def body():
            yield start
            with path.open("rb") as source:
                while chunk := source.read(1024 * 1024):
                    yield chunk
            yield end

        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}",
                   "Content-Length": str(len(start) + path.stat().st_size + len(end))}
        with self._request("/assets", "POST", body(), headers) as response:
            result = json.load(response)
        if result["status"] not in {"created", "duplicate"} or not result["id"]:
            raise ValueError("Immich did not confirm the uploaded asset")
        return result["id"]

    def attach(self, album_id, asset_id):
        result = self._json("/albums/" + quote(album_id, safe="") + "/assets",
                            "PUT", {"ids": [asset_id]})
        if (len(result) != 1 or result[0]["id"] != asset_id or
                not (result[0]["success"] or result[0].get("error") == "duplicate")):
            raise ValueError("Immich did not confirm the album membership")
