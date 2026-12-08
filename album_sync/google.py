"""Google Photos Library API adapter for media and albums created by this app."""

import json
import os
import shutil
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


API = "https://photoslibrary.googleapis.com/v1"
USERINFO = "https://openidconnect.googleapis.com/v1/userinfo"
MIME_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".mp4": "video/mp4"}


class GooglePhotosError(RuntimeError):
    """Actionable API failure with credentials and media URLs omitted."""


def _is_media_url(url):
    parts = urlsplit(url)
    return (parts.scheme == "https" and not parts.username and not parts.password
            and parts.port in (None, 443)
            and (parts.hostname or "").endswith((".googleusercontent.com", ".googlevideo.com")))


class _MediaRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.get_method() == "GET" and _is_media_url(req.full_url) and _is_media_url(newurl):
            return super().redirect_request(req, fp, code, msg, headers, newurl)
        return None


def _string(data, field):
    value = data.get(field) if isinstance(data, dict) else None
    if not isinstance(value, str) or not value:
        raise GooglePhotosError(f"Google response is missing {field}")
    return value


class GooglePhotos:
    def __init__(self, account_id, access_token):
        if not account_id or not access_token:
            raise ValueError("Google account subject and access token are required")
        self._token = access_token
        self._opener = build_opener(_MediaRedirects())
        user = self._json(USERINFO)
        if _string(user, "sub") != account_id:
            raise GooglePhotosError("Google access token belongs to a different account")
        self.endpoint_id = f"google-photos:{account_id}"

    def _open(self, request, *, authenticated=True):
        if authenticated:
            request.add_unredirected_header("Authorization", f"Bearer {self._token}")
        try:
            return self._opener.open(request, timeout=120)
        except HTTPError as error:
            error.close()
            raise GooglePhotosError(f"Google request failed with HTTP {error.code}") from None
        except (URLError, HTTPException, OSError):
            raise GooglePhotosError("Google request failed during transfer") from None

    def _json(self, url, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(url, data=data, headers={"Content-Type": "application/json"})
        with self._open(request) as response:
            body = response.read()
        try:
            result = json.loads(body) if body else {}
        except ValueError:
            raise GooglePhotosError("Invalid JSON response from Google") from None
        if not isinstance(result, dict):
            raise GooglePhotosError("Expected an object in Google's response")
        return result

    def create_album(self, title):
        if not title.strip() or len(title) > 500:
            raise ValueError("Google album titles must contain 1 to 500 characters")
        return _string(self._json(f"{API}/albums", {"album": {"title": title}}), "id")

    def list_members(self, album_id):
        if not album_id:
            raise ValueError("A Google album ID is required")
        payload = {"albumId": album_id, "pageSize": 100}
        members = {}
        seen_pages = set()
        while True:
            page = self._json(f"{API}/mediaItems:search", payload)
            items = page.get("mediaItems", [])
            if not isinstance(items, list):
                raise GooglePhotosError("Invalid Google album inventory")
            for item in items:
                members[_string(item, "id")] = _string(item, "filename")
            token = page.get("nextPageToken")
            if token is None or token == "":
                return members
            if not isinstance(token, str) or token in seen_pages:
                raise GooglePhotosError("Invalid Google album pagination token")
            seen_pages.add(token)
            payload["pageToken"] = token

    def download(self, asset_id, target_path):
        item = self._json(f"{API}/mediaItems/{quote(asset_id, safe='')}")
        mime = _string(item, "mimeType")
        if mime not in MIME_TYPES.values():
            raise GooglePhotosError("Only JPEG photos and MP4 videos are supported")
        video = mime == "video/mp4"
        if video and item.get("mediaMetadata", {}).get("video", {}).get("status") != "READY":
            raise GooglePhotosError("Google video is not ready to download")
        base = _string(item, "baseUrl")
        if not _is_media_url(base):
            raise GooglePhotosError("Unexpected Google Photos media URL")
        request = Request(base + ("=dv" if video else "=d"))
        with self._open(request, authenticated=False) as source, open(target_path, "wb") as target:
            shutil.copyfileobj(source, target)
            length = source.headers.get("Content-Length")
            if target.tell() == 0 or (length is not None and target.tell() != int(length)):
                raise GooglePhotosError("Google media download was incomplete")
        created = item.get("mediaMetadata", {}).get("creationTime")
        if created:
            try:
                timestamp = datetime.fromisoformat(created.replace("Z", "+00:00"))
            except ValueError:
                raise GooglePhotosError("Invalid Google media creation time") from None
            if timestamp.tzinfo is None:
                raise GooglePhotosError("Invalid Google media creation time")
            os.utime(target_path, (timestamp.timestamp(), timestamp.timestamp()))

    def upload(self, source_path, filename, operation_id):
        # Google provides no operation-ID field for batchCreate. The caller journals
        # ambiguous creates and reconciles them before making another write.
        mime = MIME_TYPES.get(Path(filename).suffix.lower())
        if mime is None:
            raise GooglePhotosError("Only JPEG photos and MP4 videos are supported")
        with open(source_path, "rb") as source:
            headers = {
                "Content-Type": "application/octet-stream",
                "Content-Length": str(os.fstat(source.fileno()).st_size),
                "X-Goog-Upload-Protocol": "raw",
                "X-Goog-Upload-Content-Type": mime,
            }
            with self._open(Request(f"{API}/uploads", data=source, headers=headers)) as response:
                token = response.read().decode().strip()
        if not token:
            raise GooglePhotosError("Google did not return an upload token")
        item = {"simpleMediaItem": {"fileName": filename, "uploadToken": token}}
        result = self._json(f"{API}/mediaItems:batchCreate", {"newMediaItems": [item]})
        results = result.get("newMediaItemResults")
        if not isinstance(results, list) or len(results) != 1:
            raise GooglePhotosError("Google did not confirm media creation")
        created = results[0]
        if not isinstance(created, dict) or created.get("uploadToken") != token:
            raise GooglePhotosError("Google did not confirm media creation")
        if created.get("status", {}).get("code", 0) != 0:
            raise GooglePhotosError("Google did not confirm media creation")
        return _string(created.get("mediaItem"), "id")

    def attach(self, album_id, asset_id):
        self._json(f"{API}/albums/{quote(album_id, safe='')}:batchAddMediaItems",
                   {"mediaItemIds": [asset_id]})
