# Immich Album Sync

![Two album prints connected by arrows. Export moves additions from Immich to Google Photos, and import moves them back.](docs/images/album-exchange.svg)

Pair a user-owned Immich album with an app-created Google Photos album or a regular Apple Photos album on your Mac. The experimental command-line worker can copy new **JPEG photos and MP4 videos** in either direction. You choose when it runs.

[Try a disposable album pair](#try-a-disposable-album-pair) · [Explore the roadmap](PLAN.md) · [Test an Immich webhook](workflow/README.md)

## Follow one photo

Suppose you add `coast.jpg` to your Immich album and run an export. Here’s what happens across three runs.

| Run | Immich album | Google album | Worker action |
| --- | --- | --- | --- |
| **Preview** | 🖼️ `coast.jpg` | Empty | Reports one planned upload. |
| **Apply** | 🖼️ `coast.jpg` | 🖼️ `coast.jpg` | Uploads the file, saves its Google ID, then adds it to the album. |
| **Repeat** | 🖼️ `coast.jpg` | 🖼️ `coast.jpg` | Finds the recorded match. Zero writes. |

The SQLite journal also remembers the photo across album pairs. If a later pair needs the same photo in a second Google album, the worker can attach the existing Google asset.

```mermaid
flowchart TD
    A["Read both albums and the local journal"] --> B{"What does the journal show?"}
    B -->|New eligible photo| C["Upload and record its ID"]
    C --> D["Attach to the destination album"]
    B -->|Known asset needed in another album| D
    B -->|Already in this album| E["Skip"]
    B -->|Removal or uncertain upload| F["Flag for review"]
```

## Provider support

| Connection | Available in the prototype | Planned |
| --- | --- | --- |
| **Immich ↔ Google Photos** | Import, export and two-way additions for app-created Google media and albums. Targets [Immich v3.4.2](https://github.com/immich-app/immich/blob/v3.4.2/open-api/immich-openapi-specs.json). | Google Picker for selecting existing library photos, plus automatic token refresh. |
| **Immich ↔ Apple iCloud Photos** | [Mac companion and testing guide](macos/README.md) for preview, import, export and two-way additions using PhotoKit. | Automatic scheduling and a separately hosted worker. |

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
