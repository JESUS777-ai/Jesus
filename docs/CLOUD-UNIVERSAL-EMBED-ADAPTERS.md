# TRUE System Universal Embed adapters (1–5)

These adapters are integration surfaces, not permission shortcuts. Each host opts in, retains its own identity and authorization, and owns the authenticated browser-to-server proxy.

## 1. Script embed

The versioned asset is `/universal-embed/true-embed.js`. It renders an isolated Shadow DOM control and calls only the host-owned same-origin proxy.

```html
<script defer src="https://YOUR-TRUE-SYSTEM.example/universal-embed/true-embed.js" data-label="TRUE UI" data-mode="floating" data-proxy="/api/true-system/proxy"></script>
```

The host must implement `POST /api/true-system/proxy`, authenticate its own user/session, apply CSRF and rate limits, and forward only allowed operations using the server connector. No cloud token belongs in browser code.

## 2. Iframe embed

Use `TrueIframeEmbed` or an iframe with a fixed HTTPS TRUE System origin. The host adapter validates `event.origin`, `event.source`, message channel, version, and message type. Never use `*` as a privileged `postMessage` target. The iframe is a presentation surface; cloud requests still go through the host backend.

## 3. Framework SDK

Import `createTrueClient` from `src/lib/cloud/true-sdk.ts` in browser code. It calls the host's same-origin proxy and intentionally has no option for a cloud grant. Server code should use `callTrueCloud` from `src/lib/cloud/server-connector.ts`.

## 4. Extension / plugin

The Manifest V3 example in `integrations/extension` is restricted to a named approved host. Replace placeholders with exact domains that have opted in. The content script mounts an iframe and contains no credentials. Store review, signing, CSP, and compatibility checks remain necessary.

## 5. Server-to-server connector

Set these variables only in the host backend's secret configuration: `TRUE_SYSTEM_CLOUD_ENDPOINT`, `TRUE_SYSTEM_HOST_GRANT`, and `TRUE_SYSTEM_VERIFIED_HOST`. Then call `callTrueCloud("runtime.status")` or `callTrueCloud("scripture.lookup", {ref:"John 3:16"})`. Never expose these values to browser code.

## Host backend proxy contract

The host's proxy authenticates its own user, validates CSRF/origin, applies per-user authorization and rate limits, and only then calls the server connector. A sample route is in `examples/host-proxy/route.ts`; its authentication hook is intentionally a TODO and must be completed by the host application.

## Security and release gates

- Current gateway operations are runtime status and read-only Scripture only.
- Domain proof alone does not authorize host users or private data.
- Browser-facing proxies require host-owned authentication, CSRF/origin controls, request limits, rate limits, and per-user authorization.
- Iframe messaging is not backend authentication.
- Extension placeholders must be replaced with exact approved domains; never request broad all-sites permissions.
- Blob-backed registry is append-only and non-transactional; replace with a transactional store before production.
- These templates do not prove arbitrary hosts are connected or that an extension has been published.
