# ALWAYS TRUE — Security Review

**Review date:** 2026-12-03  
**Review scope:** TRUE System v1.7.3 import branch, dependency audit, API routes, override policy, persistence, embed, and Scripture loading.  
**Status:** Preview-only review. This is not a penetration-test certification or a guarantee of invulnerability.

## Security invariant

"ALWAYS TRUE" is the name of an application policy contract. It is not a claim that a deployment is always available, malware-proof, free of vulnerabilities, or authorized to change another system. Protected actions must fail closed unless the application verifies the required identity, permission, ownership, and consent.

## Dependency audit

Initial clean install reported **7 advisories: 6 high and 1 critical**.

| Package | Finding | Remediation |
|---|---|---|
| `next` 15.5.9 | Multiple Next.js advisories, including critical aggregate severity | Pinned to 15.5.29 |
| `@vercel/blob` dependency chain | High-severity advisory through `@vercel/oidc` | Pinned to 2.4.0 |
| `postcss` | High-severity source-map disclosure and related advisories | npm override to 8.5.34 |
| `sharp` / libvips | High-severity inherited native-library advisories | Pinned to 0.35.6 via npm override |

**Verified in clean sandbox and CI:** `npm audit` reports **0 vulnerabilities** after explicitly pinning `sharp` 0.35.6 and PostCSS 8.5.34. `npm test`, `npm run check`, and `npm run build` pass. GitHub Actions push run #63 and pull-request run #64 for commit `925b6b2` both completed successfully. The Vercel preview for commit `925b6b2` is **READY**.

## Application findings

### Corrected in this review

- Override API Bearer parsing had an incorrectly escaped whitespace expression; corrected to parse a standard Bearer header.
- Override POST validates the request object and bounds target, reason, actor, and rollback identifier lengths.
- Override authorization uses equal-length comparison followed by `timingSafeEqual`.
- The protected authorization target remains non-overridable.
- Dependency versions and the PostCSS override were updated; the audit now reports zero findings in the sandbox.

### Remaining risks and release blockers

1. **Shared password model:** `APP_ACCESS_PASSWORD` is a single shared credential, not per-user identity. Rotate it if it has ever been exposed. Before multi-user or sensitive-data use, implement individual identities, scoped sessions, revocation, and least privilege.
2. **Coordinator event payloads:** event logging currently persists request payloads. Review and minimize/redact sensitive values, enforce payload size limits, and avoid recording credentials or personal data.
3. **Rate limiting:** no globally consistent rate limiter is evidenced in the reviewed API routes. Add edge or shared-store rate limits and request-size limits for public-facing endpoints.
4. **Journal scalability:** reads enumerate and fetch the full private Blob journal. Add bounded pagination, retention, integrity checks, and concurrency-safe state transitions before production scale.
5. **CSRF and browser origin controls:** validate origin/CSRF protections for cookie-authenticated or browser-driven state changes. Do not rely on CORS alone as authorization.
6. **Embed enrollment:** preview branch now includes DNS TXT challenge enrollment, operator-mediated verification, scoped server-side grants, grant/host revocation, and a narrow cloud request bridge. The public browser asset remains a UI shell; domain proof does not grant access to host users or private APIs. Blob event writes are not transactional, so concurrent grant or enrollment changes can race. A transactional store and independent security review are required before production.
7. **Secrets and logs:** keep all service grants, Blob tokens, and provider keys server-side; redact them from errors, event payloads, and runtime logs.
8. **Dependency reproducibility:** CI currently uses `npm install`; commit and review a lockfile, then use `npm ci` for deterministic installs.
9. **Security testing:** add negative tests for malformed Bearer headers, wrong credentials, unauthorized origins, oversized bodies, unsupported actions, protected targets, revoked grants, and concurrent journal writes. The new cloud registry test covers domain normalization and the initial scope allowlist; full DNS integration, grant lifecycle, origin enforcement, request-size, and concurrency tests remain outstanding.

## Scripture corpus integrity

A build-time installer now retrieves the World English Bible Updated (WEBU) dataset from the documented source repository, verifies a pinned SHA-256 checksum, checks the 31,098-record count, validates edition markers and record fields, rejects duplicate references, checks Genesis/Revelation boundaries, and writes `data/scripture.json` before the Next.js build. The API and UI label the translation as **World English Bible Updated (WEBU)**; it is not mislabeled as WEB Classic.

Source dataset: https://github.com/ringletech/webu-open-bible  
Official translation source: https://ebible.org/find/details.php?id=engwebu  
Dataset-reported license: CC0; the WEBU text is public domain. Preserve the edition label and source attribution.  
Pinned source SHA-256: `9ea9afde1fbcdf521025a56c055c738c87d357bf6874f66f240d583afda94d3f`.

**Verified:** the installer produced 31,098 unique verse records; automated tests assert Genesis 1:1, John 3:16, and Revelation 22:21. Local runtime smoke tests returned HTTP 200 for John 3:16, Genesis 1:1, and keyword search without Blob credentials. The app UI displays the build-time security status via `/api/security` and now includes a Product Orientation section explaining the page, Coordinator, Scripture, and Security panels, plus an actionable status/next-step summary. The layout includes responsive styling for mobile. The installer intentionally fails closed if the source changes unexpectedly; update the checksum only after reviewing the new dataset and edition metadata.

## Security signal triage and false-positive handling

The application now exposes an authenticated POST /api/security/review endpoint and a user-facing Signal Review panel.

The triage engine has four outcomes:

- **CONFIRMED:** only for a fresh source ID on the server-side TRUSTED_SECURITY_SOURCE_IDS allowlist, source integrity marked verified, source status safe, high-confidence evidence, reproducibility, and independent corroboration.
- **FALSE_POSITIVE:** only for a trusted and fresh source, high-confidence signal that does not reproduce, a documented benign explanation, and at least two concrete benign evidence items. This dismisses the alert from active incident treatment; it does not erase the audit trail.
- **REVIEW_REQUIRED:** ambiguous, incomplete, contradictory, or not-yet-reproduced evidence is held for review and is not described as a confirmed attack.
- **SOURCE_UNTRUSTED:** unknown/unlisted, stale, degraded, unsafe, or integrity-unverified sources are excluded from automated threat claims. Their data must not be used as proof that a user or device is compromised.

The endpoint stores no raw submitted signal payload and requires the app access credential. It limits request and field sizes. The UI tells the user what is known, what remains uncertain, and the next proportionate step. The caller cannot make a source trusted merely by selecting safe: the source ID must also be configured server-side.

**Important limitation:** this is evidence-based triage, not a malware scanner or endpoint detector. A user-entered signal is not independently verified just because the form was submitted. Production use requires trusted adapters to populate signals from authenticated sources and populate TRUSTED_SECURITY_SOURCE_IDS only after source enrollment and integrity checks.

## "ALWAYS TRUE" decision behavior

- **ALLOW:** only for a registered, local, non-security preference after policy validation.
- **DENY:** for missing/invalid credentials, unverified ownership, revoked grants, protected targets, malformed inputs, or unsupported actions.
- **REVIEW:** for uncertain dependency applicability, anomalous behavior, incomplete evidence, or possible false positives. A scanner warning is never silently discarded; document the advisory, affected version, reachability/applicability analysis, and evidence for any exception.
- **RECOVER:** preserve audit evidence, revoke compromised credentials, roll back the affected release, and restore from verified backups.

## Release decision

**Do not merge or promote to production yet.** Dependency remediation, override-route correction, Scripture installation, corpus checks, and the build-time security gate have passed sandbox validation. The latest Vercel preview for commit `925b6b2` is READY; signal-triage and product-orientation changes passed the isolated sandbox test, type-check, build, and zero-vulnerability audit. GitHub push and pull-request CI both passed for that commit. Remaining API, persistence, embed-enrollment, and operational reviews are still required. Do not merge or promote to production until those reviews are complete and the owner explicitly approves.


## Cloud embed implementation update

The import branch adds:
- Pending host enrollment with a one-hour DNS TXT challenge.
- DNS resolution and challenge-hash verification before host status becomes verified.
- Operator-authenticated host listing, grant issuance, grant rotation, grant revocation, and host revocation.
- Random scoped Bearer credentials stored as SHA-256 hashes; the raw grant is returned once and must remain in the host backend secret store.
- A cloud execution endpoint with exact host/domain matching, optional exact Origin hostname validation, streaming 8 KB body cap, and a narrow operation allowlist (`runtime.status`, read-only `scripture.lookup`).
- Operator endpoints with constant-time app-password comparison, same-origin checks, and streaming body-size caps.
- A test for public-domain normalization and the allowed scope list.

**Not yet verified:** DNS flow against a real domain controlled by the owner, full grant issue/rotate/revoke integration, external host backend proxy, CORS/iframe behavior, CSP compatibility, distributed rate limiting, transactional persistence, and penetration testing. Blob append-only event storage is explicitly non-transactional and is not suitable as the final concurrency-safe grant registry. The cloud bridge must remain preview-only until these tests and storage changes are complete.
