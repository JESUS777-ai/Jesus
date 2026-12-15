# Eva Federation Layer

This service provides an owner-authorized registry for independently hosted Eva instances.

## Endpoints

All endpoints require `Authorization: Bearer $EVA_FEDERATION_TOKEN`.

- `POST /v1/federation/instances`: enroll a known HTTPS destination as pending verification.
- `GET /v1/federation/instances`: list enrolled destinations.
- `POST /v1/federation/instances/{id}/heartbeat`: update a known instance's health.
- `POST /v1/federation/instances/{id}/revoke`: revoke a destination.
- `POST /v1/federation/snapshots/sign`: sign metadata for an already stored artifact.
- `GET /v1/federation/audit`: inspect federation events.

## Required secrets

Set `EVA_FEDERATION_TOKEN` and `EVA_FEDERATION_SIGNING_KEY` as separate 32+ character encrypted service variables. Do not reuse client bridge tokens or place secrets in source control.

The registry uses SQLite at `/var/lib/eva/federation.sqlite3` by default; mount persistent storage at `/var/lib/eva` and use one service replica until the store is moved to shared PostgreSQL.

## Enrollment and import protocol

1. An owner supplies a destination's HTTPS endpoint and explicitly authorizes enrollment.
2. Eva registers it as `pending_verification`. Pending instances are not treated as active peers.
3. The destination proves ownership through a separately provisioned credential and health check before any future activation workflow.
4. Eva exports a signed metadata manifest containing a genome version, memory revision, SHA-256 artifact digest, and artifact size. The artifact itself stays in an owner-authorized private object store.
5. Destination independently downloads from that store, verifies the digest and signature, checks model compatibility, and requires local owner approval before importing.
6. Revocation disables the registry record. Each destination must also revoke its own local credentials.

This first version intentionally does not perform network discovery, credential sharing, remote code execution, self-installation, model-weight distribution, or autonomous deployment. It creates the registry and signed-manifest foundation only. Add a separately reviewed destination-side importer before enabling actual synchronization.
