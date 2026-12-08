# Sync an Immich album with iCloud Photos

Run the worker on the Mac where you use Photos. It talks directly to your Immich server over HTTPS and to the System Photo Library through a local Swift companion. Apple Photos handles delivery between the Mac and iCloud. No Apple ID password or Google token goes into the worker.

## Prepare the Mac

1. Open Photos, check that this is your System Photo Library, and enable iCloud Photos for that library if you want changes on other devices. Create a disposable **regular album** in Photos and another in Immich. Start with one ordinary JPEG in each.
2. From the checkout on a Mac with Xcode Command Line Tools and uv, run the following commands. The build creates a locally signed companion. The first album listing requests Photos access. Grant full access when prompted.

```sh
uv sync --locked
macos/build.sh
uv run python -m album_sync list-apple-albums
```

3. Copy the returned `library` ID and the `id` of the desired album. Use the IDs exactly as printed. Identical album names are allowed. Set `IMMICH_API_URL` and `IMMICH_API_KEY` for your test server as described in the [project setup](../README.md#try-a-disposable-album-pair). For two-way transfers enable `user.read`, `album.read`, `asset.read`, `asset.download`, `asset.upload` and `albumAsset.create`.
4. Set the three shell variables below to the chosen IDs and preview both directions.

```sh
uv run python -m album_sync sync \
  --immich-album "$IMMICH_ALBUM_ID" \
  --apple-library "$APPLE_LIBRARY_ID" --apple-album "$APPLE_ALBUM_ID" \
  --direction both --state ./apple-sync.sqlite3
```

5. Confirm the planned transfers, repeat with `--apply`, and inspect both albums. A completed export means the Mac photo library accepted the change. Verify iCloud delivery separately on another device. Run again with the same state file and check for an empty actions list.

## What to test

- Select `import` for Photos → Immich or `export` for Immich → Photos. The companion requests the single original JPEG or MP4 resource, including cloud-only originals when the Mac has network access. Live Photos, RAW, HEIC and multi-resource edits are outside this prototype and appear as unsupported when importing.
- Try an interrupted transfer with disposable media. The journal can resume an attachment after the destination asset ID was recorded. If upload acceptance is uncertain, the worker reports the item for review.
- Denying Photos access should stop inventory before transfers. If you switch the System Photo Library, list albums again and check your pairing. IDs are local to the Mac. Keep the journal on that Mac and run again manually after it wakes.

The tests use a simulated Photos library for sync behavior. Full Photos permission, cloud-only original downloads and propagation to another iCloud device require a signed-in Mac.
