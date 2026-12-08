# Immich Album Sync

An experimental command-line worker for copying additions between a selected Immich album and a Google Photos album. Preview the changes, choose import, export, or both, then apply. The worker supports JPEG and MP4. It never deletes library assets.

| Integration | Current implementation |
| --- | --- |
| Immich | Reads a user-owned album, downloads originals, uploads media and attaches existing assets. Targets the [v3.4.2 API schema](https://github.com/immich-app/immich/blob/v3.4.2/open-api/immich-openapi-specs.json). |
| Google Photos | Creates an album and exchanges app-created media. Google Picker import from the wider library and automatic token refresh are planned. |
| Apple iCloud Photos | Planned macOS PhotoKit companion. See the [implementation plan](PLAN.md). |
| Immich workflows | Includes a [webhook configuration and diagnostic receiver](workflow/README.md). Run the worker manually for now. |

## Try a disposable album pair

Use uv on Linux or macOS. Run `uv sync --locked` to prepare the Python 3.11+ environment. Run the commands from the repository root. The automated checks use synthetic data and simulated provider responses. Live provider compatibility is still being evaluated.

1. Create a test Immich album and obtain its ID from the album URL. Set `IMMICH_API_URL` to your HTTPS server URL ending in `/api` and supply `IMMICH_API_KEY` through your environment. Reading requires `user.read`, `album.read` and `asset.read`. Export also needs `asset.download`. Import needs `asset.upload` and `albumAsset.create`.
2. Enable the Photos Library API in a Google Cloud project. Obtain a user OAuth access token for your test account and set `GOOGLE_ACCESS_TOKEN`. Set `GOOGLE_ACCOUNT_SUB` to its OpenID Connect subject. Request `openid` and `https://www.googleapis.com/auth/photoslibrary.readonly.appcreateddata` for sync. Creating albums and exporting require `https://www.googleapis.com/auth/photoslibrary.appendonly`. Reuse the same OAuth project and account on later runs. [Google setup](https://developers.google.com/photos/overview/configure-your-app)
3. Use an existing album created by that OAuth app, or run `uv run python -m album_sync create-google-album "Sync test"` once and save the returned album ID.
4. Put one disposable JPEG in the Immich album. Set the shell variables `IMMICH_ALBUM_ID` and `GOOGLE_ALBUM_ID`, then preview the export.

```sh
uv run python -m album_sync sync \
  --immich-album "$IMMICH_ALBUM_ID" --google-album "$GOOGLE_ALBUM_ID" \
  --direction export --state ./sync.sqlite3
```

Add `--apply` to perform the transfer. Repeat with the same state file and an unchanged pair should return an empty actions list. Use `--direction import` for Google → Immich or `--direction both` for additions from either side. Exit status 0 means success, 1 means the command failed, and 2 means the report contains an item requiring attention.

Keep the SQLite file across runs and pairs. It associates provider IDs, records completed uploads before album attachment, and prevents automatic replay of uncertain uploads. An interrupted attachment can be retried. A removal or ambiguous upload is reported for review. This prototype has no interactive review-resolution command. Use encrypted local storage for the journal and temporary media (`TMPDIR`), which the prototype writes as ordinary local files.

Google exposes only media created by the OAuth app through the Library API. A photo added from the wider library may therefore be invisible to the worker. Downloaded images omit location metadata and downloaded videos are transcoded. Keep originals if fidelity matters. [Google media access](https://developers.google.com/photos/library/guides/access-media-items)

## Development

Run `uv run python -m unittest discover -s tests -v` from the checkout. The [roadmap](PLAN.md) describes the Google Picker flow, Mac companion and live acceptance tests.

Licensed under the [MIT License](LICENSE).
