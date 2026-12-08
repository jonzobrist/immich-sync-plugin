# Immich workflow handoff probe

Immich v3.4.2 ships a workflow action named **Trigger Webhook**. The bundled plugin posts JSON with the workflow type, trigger, and asset data. The example configures it to signal a receiver on asset creation. Existing album membership changes have no corresponding workflow trigger in this release, so a worker must also inventory paired albums periodically. [Core plugin manifest](https://github.com/immich-app/immich/blob/v3.4.2/packages/plugin-core/manifest.json) · [Action implementation](https://github.com/immich-app/immich/blob/v3.4.2/packages/plugin-core/src/index.ts) · [Trigger definitions](https://github.com/immich-app/immich/blob/v3.4.2/packages/plugin-sdk/src/types.ts)

## Try the handoff

1. On a private test host, run the commands below from the repository root. The Python probe listens on loopback by default. When Immich runs in a container, supply a private address reachable from its microservices worker with `--bind`, or forward a private HTTPS endpoint to the probe.
2. In the test user's Immich Workflows screen, create an **Asset Create** workflow and add **Trigger Webhook**. Choose POST and enter the reachable probe URL ending in `/immich/event`. Set header name to `Authorization` and header value to `Bearer ` followed by the generated token. Use HTTPS when sending outside a private test network. Alternatively, [asset-created.json](asset-created.json) is a disabled create-workflow request body for `POST /api/workflows` with permission `workflow.create`. Replace the URL and header value in a private copy before enabling the workflow. [Create endpoint](https://github.com/immich-app/immich/blob/v3.4.2/server/src/controllers/workflow.controller.ts) · [Request schema](https://github.com/immich-app/immich/blob/v3.4.2/server/src/dtos/workflow.dto.ts)
3. Enable the workflow and add one synthetic photo to the test account. The probe exits after printing `Received an authenticated AssetCreate event.` It discards the payload and performs no transfer. Disable the test workflow afterward.

```sh
export ALBUM_SYNC_PROBE_TOKEN="$(uv run python -c 'import secrets; print(secrets.token_hex(32))')"
uv run python workflow/probe.py
```

The receiver's confirmation establishes delivery. The v3.4.2 action ignores the HTTP response status, so the workflow's run status alone cannot confirm receipt. A production listener should coalesce authenticated events into reconciliation requests for its preconfigured pairs. The worker must read current membership before transferring anything. [Action implementation](https://github.com/immich-app/immich/blob/v3.4.2/packages/plugin-core/src/index.ts) · [HTTP host implementation](https://github.com/immich-app/immich/blob/v3.4.2/server/src/services/workflow-execution.service.ts)
