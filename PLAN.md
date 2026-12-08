# Album sync implementation plan

## First release

A user pairs one Immich album with one provider album, selects import, export, or two-way additions, and previews the run. The preview shows the destination account and album, items to upload, existing media to link, unsupported items, and items that need a decision. Applying it records an outcome for every item. Two albums with the same title remain distinct.

For example, pair an Immich “Family weekend” album with a regular Apple Photos album. A picture added on the phone arrives on the Mac via iCloud and becomes eligible for import on the next run. A picture added to the Immich album travels in the other direction. If the Mac sleeps halfway through, the next run resumes from the last confirmed operation.

## Provider contracts

| Path | How it works | Boundary to surface in the UI |
| --- | --- | --- |
| Immich → Google | Create a Google album under the connected OAuth app, upload media, and attach previously uploaded items by ID. | Only app-created albums and media support these management operations. |
| Google → Immich | Use the Picker for an explicit selection, then choose the destination Immich album. For recurring pairs, list visible app-created media in the app-created album. | Picker selection is a snapshot. The user must select again for later additions from their wider library. Never infer the source album or its complete membership from a selection. |
| Immich → Apple | A Swift macOS companion uses PhotoKit change requests to create assets and add them to an authorized writable album. | Show “saved to Photos” on local commit. iCloud propagation can finish later. |
| Apple → Immich | Read the selected regular album in the Mac’s System Photo Library. Request the original asset resource, allowing Photos to fetch cloud-only files. | Surface offline downloads and revoked access as pending or blocked. Pairing depends on the Mac’s library and account. |

Google downloads can differ from uploaded originals, particularly transcoded videos. Track the representation received and expose known metadata or quality loss before import. Start with JPEG photos and MP4 videos. Record results for EXIF dates, orientation, location and video playback. Defer Live Photos, RAW pairs, edits, shared and smart albums until resource grouping and permissions have dedicated tests. [Google API changes](https://developers.google.com/photos/support/updates) · [Google media access](https://developers.google.com/photos/library/guides/access-media-items) · [Apple PhotoKit](https://developer.apple.com/documentation/photokit)

## Architecture

- **Immich workflow plugin.** Provide a workflow action to request reconciliation for an existing pair. Verify the plugin manifest, supported triggers and available host calls against a pinned Immich release before choosing the handoff mechanism. Periodic inventory in the worker also picks up missed changes. [Immich workflow implementation](https://github.com/immich-app/immich/blob/main/server/src/services/workflow-execution.service.ts)
- **Sync worker.** A self-hosted service owns the scheduler, provider connections, transfer queue and local SQLite database. A CLI supports pairing, preview, apply, status and disconnect. The Immich adapter uses the documented API for album membership, asset upload and download with a scoped user key. [Immich API](https://docs.immich.app/api/)
- **Provider adapters.** Each adapter declares capabilities for listing albums and membership, reading bytes, creating albums, uploading and linking assets. Interactive selection is a separate capability. A new adapter passes the same contract tests before the CLI offers its supported modes.
- **Mac companion.** Pair a Mac with the worker using a one-time code. The Mac initiates authenticated HTTPS connections, requests Photos permission locally, and streams resources for jobs scoped to its paired albums. Keep pairing credentials in Keychain. A changed library identity requires re-pairing.
- **Local state.** Store account-scoped album and asset IDs, membership snapshots, completed operations and pending jobs. Keep OAuth tokens and Immich keys in a secret store. Encrypt persisted provider data and temporary media, expire partial transfers, and omit private filenames, signed URLs and tokens from logs. Disconnect stops scheduling and offers to purge the connection’s stored state.

## Reconciliation rules

1. Inventory both ends of one pair under a per-pair lock. Page through all visible items. Mark incomplete listings and expired permissions explicitly. A failed page or limited view cannot establish that an asset was removed.
2. Compare observations with the last confirmed membership and the selected direction. A first run previews the eligible union in two-way mode. Match previously linked provider IDs first. Reuse an asset across multiple albums when identity is established. Treat filenames and timestamps as hints only. Compare byte hashes only for comparable representations.
3. Journal the intended transfer before upload. Record the returned asset ID before attaching it to the album. Retry transient reads and rate limits with backoff and provider retry hints. If a write times out after remote acceptance, reconcile its outcome before retrying. An ambiguous match requires review.
4. Revalidate the destination and relevant membership before applying a stale preview. Advance the baseline only for confirmed operations. A repeated run with unchanged inputs must schedule zero writes.
5. For the first release, an observed removal pauses that membership for review so the next run cannot silently restore it. Renames retain the pairing by ID and remain local. Removing an album or revoking access pauses its pair. Library deletion and automatic membership removal are outside the first release.

## Delivery milestones

| Milestone | Deliverable | Acceptance test |
| --- | --- | --- |
| 1. Prove the integration points | Pin an Immich release, load a minimal workflow action, exercise a handoff to a local worker, and record required API permissions. Use disposable accounts to probe Picker results, app-created album visibility and PhotoKit access to a cloud-only asset. Review Google’s use-case and OAuth requirements for distribution. | Publish the tested versions, supported operations and observed failures. If the workflow host cannot signal the worker, document the limitation and keep scheduled reconciliation usable independently. |
| 2. Build the core | Implement the journal, pair configuration, local CLI and Immich adapter. Use a fake provider to exercise both directions. | One photo in two albums produces one destination asset and two memberships. Restart after upload but before album attachment. The next run completes the missing link and a third run performs zero writes. |
| 3. Deliver Google Photos | Add incremental OAuth scopes, Picker sessions, paginated selection import, resumable upload and app-created album reconciliation. | Import two selected photos into an existing Immich album. Export one photo to a new Google album. Verify a user-added, invisible item cannot trigger removal, and test expired download URLs, revoked grants and quota exhaustion. |
| 4. Deliver Apple Photos | Implement the Mac companion, original-resource downloads and writable album changes. Schedule reconciliation when the companion reconnects. | Add a photo at each end, observe delivery on a second iCloud device, restart the Mac during a transfer, and verify zero duplicate assets. Denied Photos permission must yield a recoverable status. |
| 5. Ship a preview | Package the workflow plugin, worker container and Mac companion. Publish installation, pairing, permissions, state backup and recovery instructions with a supported-version matrix. | A new tester can install on a clean Immich instance, preview both providers, complete each supported direction, restore state and disconnect without losing library assets. |

Run CI with deterministic fixtures for overlapping jobs, partial pages, same-name albums, transformed bytes, transient errors and crash recovery. Keep interactive OAuth and real-device iCloud checks in the release checklist with disposable media. Record any unverified combination in the support matrix. [Google Picker](https://developers.google.com/photos/picker/guides/media-items) · [Google upload guide](https://developers.google.com/photos/library/guides/upload-media) · [Google Photos developer policy](https://developers.google.com/photos/support/api-policy)
