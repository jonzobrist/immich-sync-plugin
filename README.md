# Immich Album Sync

A planned community plugin for exchanging selected Immich albums with Google Photos and Apple iCloud Photos. Pair an album, preview the transfers, and choose which direction additions should travel.

**Project status:** Design stage. The first release will target ordinary, user-owned albums. There is no installable plugin yet.

| Provider | Into Immich | From Immich |
| --- | --- | --- |
| Google Photos | Import media selected in Google’s Picker into a chosen Immich album. Recurring reads can cover app-created media in app-created albums. | Upload to a paired album created by the integration. |
| Apple iCloud Photos | Import from a selected Photos album through an authorized Mac with iCloud Photos enabled. | Add media to a writable Photos album on that Mac. Apple Photos handles iCloud synchronization. |

Read the [implementation plan](PLAN.md) for the architecture, provider constraints, delivery milestones, and acceptance tests. Contributors can start with the compatibility experiments in milestone 1 and share results in a GitHub issue using synthetic photos.

Licensed under the [MIT License](LICENSE).
