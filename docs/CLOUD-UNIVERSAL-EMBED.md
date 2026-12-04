# TRUE System Cloud Embed Architecture

**Target release:** TRUE System v1.7.3  
**Status:** Architecture and integration contract; not a claim that every external host is already connected.

## Goal

Run one centrally hosted TRUE System runtime and make its interface available inside multiple independently authorized web applications. Host applications keep their own identity, data, security controls, and authorization model.

The embed is a client-side entry point. Shared processing, policy evaluation, and durable application state remain on the TRUE System cloud service.

## Reference architecture

```text
Host web application
  └─ authorized embed slot / approved extension / plugin / SDK
       └─ TRUE Universal Embed (versioned browser asset)
            └─ HTTPS cloud gateway
                 ├─ host enrollment and verification
                 ├─ scoped session / grant validation
                 ├─ TRUE policy evaluation
                 ├─ Coordinator service
                 ├─ persistence layer
                 └─ audit and health telemetry
```

## Supported integration patterns

1. **Script embed:** a site owner or developer adds the versioned script to an approved page.
2. **Iframe embed:** the host creates an iframe to isolate the UI and communicate through a narrowly scoped `postMessage` contract with strict origin checks.
3. **Framework SDK:** a React/Next.js or other framework adapter mounts the UI in a host-owned component.
4. **Extension or plugin:** a platform-specific integration uses the host platform's published extension API.
5. **Server-to-server connector:** a host backend calls documented cloud APIs using a scoped credential; secrets remain on the server.

There is no universal browser mechanism that can install code into arbitrary third-party websites. Unsupported hosts need a supported integration surface or a separately approved extension.

## Host enrollment and trust

- Enrollment begins as `pending`.
- Domain ownership must be demonstrated through a challenge controlled by the domain owner (for example, a DNS TXT record or a host-served verification file).
- A successful challenge proves control of that domain at verification time; it does not grant broad access to the host's users, data, or internal APIs.
- Each host receives only the minimum scopes required for the features it enables.
- Credentials are issued and validated server-side. Never place service grants, API keys, or long-lived secrets in browser code.
- Host owners can revoke an integration. Revocation must invalidate or deny subsequent cloud requests.
- Cross-origin communication must validate the exact expected origin and message schema. Do not use wildcard trust for privileged messages.

## Runtime responsibilities

The cloud service is responsible for shared policy decisions, Coordinator execution, durable state, and audit records. The browser asset is responsible for rendering, accessibility, local presentation state, and forwarding permitted requests to the cloud gateway.

The cloud gateway must authenticate the host and user/session where applicable, authorize each operation against registered scopes, enforce rate and request-size limits, reject expired/revoked/malformed/unverified grants, avoid logging credentials, and expose health without secret values.

The embed must fail closed for privileged operations when the cloud service is unreachable or authorization cannot be confirmed. A visual shell may remain available in a clearly disconnected state.

## Policy and authorization boundary

TRUE policy evaluation may govern TRUE System-owned settings and registered operations. It must not bypass a host application's authentication, authorization, consent, ownership checks, CSP, sandboxing, or other security controls. It must not silently inject itself into unrelated sites or take control of external applications.

The existing `ALWAYS_TRUE` identity label is descriptive product metadata. It is not proof of domain verification, runtime health, ownership, or permission.

## Installation example

The following is a template. Replace the origin with the verified deployment origin and use only after the host owner approves the integration:

```html
<script
  src="https://YOUR-TRUE-SYSTEM-DOMAIN/universal-embed/true-embed.js"
  data-endpoint="https://YOUR-TRUE-SYSTEM-DOMAIN"
  data-label="TRUE UI"
  data-mode="floating"
  defer
></script>
```

The current browser asset reads `data-endpoint`, `data-label`, and `data-mode`. The default endpoint in the asset must be checked against the actual deployment before release.

## Release and verification checklist

- [ ] Confirm the actual production origin and TLS certificate.
- [ ] Publish immutable, versioned embed assets.
- [ ] Implement and test host enrollment and domain challenge verification.
- [ ] Implement scoped grant issuance, rotation, and revocation.
- [ ] Add exact-origin checks for iframe messaging.
- [ ] Test duplicate script loading and `destroy()` cleanup.
- [ ] Test restrictive Content Security Policy and sandbox configurations.
- [ ] Test verified, pending, revoked, malformed, and unsupported hosts.
- [ ] Confirm all secrets remain server-side.
- [ ] Add health checks, structured audit events, and privacy-safe telemetry.
- [ ] Run TypeScript checks, unit tests, and the production build.
- [ ] Deploy a preview and obtain host-owner approval before production rollout.

## Current implementation notes

The v1.7.3 source includes `public/universal-embed/true-embed.js`, which renders a small Shadow DOM-isolated floating UI and exposes a local `window.TRUE_UI` object. It is not, by itself, a complete multi-host cloud gateway: host enrollment, scoped grant lifecycle, and the full cloud request bridge must be implemented and verified before claiming cross-application production support.

The private Vercel Blob append-only journal is durable but not transactional; concurrent updates to the same override target can race.

## Implemented preview integration (v1.7.3 branch)

The branch now includes a first server-side enrollment and cloud-gateway implementation:

- `POST /api/enrollment-requests` creates a pending enrollment for a public domain. It returns a one-hour DNS TXT challenge at `_true-system-verification.<domain>`.
- `POST /api/enrollment-requests/verify` resolves the TXT record and marks the host verified only when the challenge matches. Verification is initiated by an operator authenticated with the app access password.
- `GET /api/enrollment-requests` lists registered hosts and grant metadata for an authenticated operator.
- `GET /api/cloud/grants` lists the allowed scope names. `POST /api/cloud/grants` issues, rotates, revokes a grant, or revokes a host. Grant tokens are random, stored only as SHA-256 hashes, and displayed once at issuance.
- `GET /api/cloud/execute` reports non-sensitive gateway capabilities. `POST /api/cloud/execute` accepts a scoped Bearer grant and an `X-True-Host` domain. If an Origin header is present, its hostname must exactly match the enrolled host.
- The initial allowlist is intentionally narrow: `runtime:status` and read-only `scripture:read`. Arbitrary Coordinator actions, external mutations, and host-private data access are not exposed.
- Operator endpoints require `x-app-password`, compare credentials in constant time, reject cross-origin browser submissions, and parse request bodies with streaming size limits. Cloud execution has an 8 KB streaming request limit.
- DNS verification is proof of domain control only. It does not automatically authorize host users, host APIs, or other data.

### Host-side server connector example

Keep the issued token in the host backend's secret manager. A server route owned by the host application can call the gateway:

```ts
const response = await fetch("https://YOUR-TRUE-SYSTEM-DOMAIN/api/cloud/execute", {
  method: "POST",
  headers: {
    "Authorization": `Bearer ${process.env.TRUE_SYSTEM_HOST_GRANT}`,
    "X-True-Host": "verified-host.example",
    "Content-Type": "application/json"
  },
  body: JSON.stringify({ operation: "runtime.status" })
});
```

Do not copy the grant into a script tag, browser bundle, local storage, or client-visible HTML. Browser embeds must call the host's own authenticated backend proxy; the host backend then calls TRUE System.

### Preview limitations

This is an initial integration, not production certification. The registry uses private Vercel Blob append-only event records. Blob writes are durable but not transactional, so simultaneous grant rotation/revocation or host enrollment changes can race. A transactional database or atomic compare-and-swap store is required before production use. Global rate limiting, operational alerting, token expiry/rotation policy, CSP/iframe adapter tests, and an independently reviewed threat model remain release gates. The public browser asset remains a UI shell and does not receive server grants or claim an external connection merely because it loaded.
