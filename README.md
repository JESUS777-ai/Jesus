# TRUE System — Operations Coordinator v1.7.3

Standalone Next.js application. This source has been updated to use private Vercel Blob storage for durable, append-only application events and override history.

## Cloud Universal Embed
See [`docs/CLOUD-UNIVERSAL-EMBED.md`](docs/CLOUD-UNIVERSAL-EMBED.md) for the cloud-hosted runtime architecture, supported host integration patterns, enrollment and authorization boundaries, installation template, and production verification checklist. The current browser asset is a UI embed, not a universal auto-installer; each external host must approve and configure its own integration.

## Persistence
- Requires a **private** Vercel Blob store connected to this project and `BLOB_READ_WRITE_TOKEN` (or Vercel's supported OIDC Blob configuration).
- Journal entries are immutable, private JSON blobs under `true-system/journal/`.
- Override state is reconstructed from the journal at request time; verse metadata and coordinator events use the same journal.
- This append-only journal is durable, but it is not a transactional database. Concurrent updates to the same override target can race. Do not use it for high-contention writes or regulated audit requirements without a transactional database and stronger authorization.

## Scripture corpus
The complete World English Bible corpus is **not included**. Add a validated `data/scripture.json` file containing an array of records shaped like:
`{"book":"GEN","book_name":"Genesis","chapter":1,"verse":"1","text":"..."}`.
Until that file is installed, scripture GET requests return HTTP 503 with `SCRIPTURE_CORPUS_MISSING`; the app no longer silently fabricates a one-verse database.

## Required environment
- `APP_ACCESS_PASSWORD`: unique, high-entropy application password.
- `COORDINATOR_SERVICE_GRANT`: unique, high-entropy service grant.
- `BLOB_READ_WRITE_TOKEN`: private Blob store read/write token, or supported Vercel OIDC configuration.
- `AI_GATEWAY_API_KEY`: optional; local fallback is used if absent.

Never put real secrets in `.env.example`, source control, or client code.

## Routes
- `/api/true` — app-scoped contract.
- `/api/identity`, `/api/system`, `/api/services` — identity and service information.
- `/api/coordinator` — requires `x-coordinator-grant`.
- `/api/chat` — requires `x-app-password`.
- `/api/scripture` — GET reads the installed corpus; POST requires `x-app-password`.
- `/api/overrides` — requires Bearer app password; persists allowed local overrides to the private journal.

## Security boundaries
- Only explicitly registered app-owned settings may be changed.
- Authentication, authorization, consent, host ownership, and external platform controls cannot be overridden.
- Universal embed is opt-in and must be installed by an authorized site owner/developer.
- `ALWAYS_TRUE` is a declared application contract label; it does not confer external permissions or prove runtime health.

## Validation
- `npm test` runs policy tests.
- `npm run check` runs the TypeScript compiler.
- `npm run build` runs the Next.js production build.
