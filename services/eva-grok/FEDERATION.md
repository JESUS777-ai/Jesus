# Eva Federation Layer

This service provides an owner-authorized registry for independently hosted Eva instances.

## Endpoints

All management endpoints require `Authorization: Bearer $EVA_FEDERATION_TOKEN`. If that variable is not set, the service accepts its existing `EVA_SERVICE_TOKEN`.

- `POST /v1/federation/instances`: enroll a known HTTPS destination as pending verification.
- `GET /v1/federation/instances`: list enrolled destinations.
- `POST /v1/federation/instances/{id}/activate`: owner activates a destination after verifying its ownership out of band.
- `POST /v1/federation/instances/{id}/heartbeat`: update an active instance's health.
- `POST /v1/federation/instances/{id}/revoke`: revoke a destination.
- `POST /v1/federation/snapshots/sign`: sign metadata for an already stored artifact; only active instances can be signed.
- `GET /v1/federation/audit`: inspect federation events.
- `GET /v1/federation/public-key`: retrieve the public Ed25519 verification key and SHA-256 fingerprint (public endpoint; contains no secret).

## Required secrets

Set `EVA_FEDERATION_PRIVATE_KEY` to an unencrypted Ed25519 private-key PEM in Railway encrypted variables. Keep the private key only on the source service. The existing `EVA_SERVICE_TOKEN` can authorize federation management; optionally set a distinct `EVA_FEDERATION_TOKEN`. Never put private keys or tokens in source control, snapshots, or prompts. Destinations verify signatures using the public key returned by `/v1/federation/public-key`; compare its fingerprint through a trusted channel before importing.

The registry uses SQLite at `/var/lib/eva/federation.sqlite3` by default; mount persistent storage at `/var/lib/eva` and use one service replica until the store is moved to shared PostgreSQL.

## Enrollment and import protocol

1. An owner supplies a destination's HTTPS endpoint and explicitly authorizes enrollment.
2. Eva registers it as `pending_verification`. Pending instances cannot receive signed manifests.
3. The owner independently verifies destination ownership and control, then calls the activation endpoint. This first version deliberately does not automate remote proof-of-control.
4. An active source can produce a signed metadata manifest containing a genome version, memory revision, SHA-256 artifact digest, and artifact size. The artifact itself stays in an owner-authorized private object store.
5. Destination independently downloads from that store, verifies the digest and signature, checks model compatibility, and requires local owner approval before importing.
6. Revocation disables the registry record. Each destination must also revoke its own local credentials.

## Not implemented yet

This PR provides registry and signed-manifest foundations. It does not perform network discovery, credential sharing, remote code execution, self-installation, model-weight transfer, memory/genome transfer, or autonomous deployment. A destination-side verifier/importer and private artifact transport must be separately implemented and tested before actual synchronization can occur. A registry signature authenticates the manifest; it does not prove that a destination is safe or that a model is compatible.

## Offline destination-side state importer

The CLI `python -m app.federation_import` verifies a signed manifest and artifact SHA-256, then accepts only a ZIP containing root-level `genome.json` and/or `memory.json`. It rejects path traversal, unexpected files, symlinks, malformed JSON, oversized archives, and invalid signatures. Existing state is not overwritten unless the operator supplies `--replace`; replaced files are backed up first.

Example (run on the destination host after transferring the manifest and ZIP through an owner-approved private channel):

```bash
curl https://eva-grok-api-production.up.railway.app/v1/federation/public-key > eva-federation-public-key.json
python -m app.federation_import \
  --manifest ./eva-snapshot-manifest.json \
  --artifact ./eva-state-snapshot.zip \
  --destination /var/lib/eva/state \
  --signature '<manifest signature>' \\\n  --public-key-file ./eva-federation-public.pem
```

Add `--replace` only after reviewing the existing state and backup plan. This importer restores JSON state only. It does not load Qwen weights, LoRA adapters, executable agent code, or start an autonomous process. Model files require a separate compatibility-checked installation procedure.

## Building a state bundle

On the source host, package only the JSON state files you intend to transfer:

```bash
python -m app.federation_export \
  --genome /var/lib/eva/genome.json \
  --memory /var/lib/eva/memory.json \
  --output-dir ./eva-export \
  --source-instance-id eva_0123456789abcdef \
  --genome-version 26 \
  --memory-revision mem-001
```

The exporter produces an unsigned ZIP and manifest. Submit the manifest fields to `POST /v1/federation/snapshots/sign` after the source instance has been enrolled and activated. The service signs canonical manifest JSON with its Ed25519 private key. Store the returned signature alongside the manifest; transfer the ZIP and signed manifest using an owner-approved private channel. The destination verifies with the published public key; the private key is never shared.
