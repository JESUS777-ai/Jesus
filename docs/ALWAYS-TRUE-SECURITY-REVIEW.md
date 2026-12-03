# ALWAYS TRUE — Security Review

**Review date:** 2026-12-03  
**Review scope:** TRUE System v1.7.3 import branch, dependency audit, API routes, override policy, persistence, embed, and Scripture loading.  
**Status:** Preview-only review. This document is not a penetration-test certification or a guarantee of invulnerability.

## Security invariant

"ALWAYS TRUE" is the name of an application policy contract. It is not a claim that a deployment is always available, malware-proof, free of vulnerabilities, or authorized to change another system. Protected actions must fail closed unless the application verifies the required identity, permission, ownership, and consent.

## Dependency audit

Initial clean install reported **7 advisories: 6 high and 1 critical**.

| Package | Finding | Remediation tested |
|---|---|---|
| `next` 15.5.9 | Multiple Next.js advisories, including critical aggregate severity | Pinned to 15.5.29 |
| `@vercel/blob` dependency chain | High-severity advisory through `@vercel/oidc` | Pinned to 2.4.0 |
| `postcss` | High-severity source-map disclosure and related advisories | Added npm override to 8.5.34 |
| `sharp` / libvips | High-severity inherited native-library advisories | Resolved by compatible dependency-tree update during `npm audit fix` |

**Sandbox verification after remediation:** `npm audit` reported **0 vulnerabilities**. `npm test`, `npm run check`, and `npm run build` all passed against the updated dependency tree. These results must be repeated by CI after the changes are committed; they do not yet certify the Vercel preview.

## Application findings

### Corrected in this review

- Override API Bearer parsing used an incorrectly escaped whitespace expression. Corrected to parse a standard Bearer header.
- Override POST now validates the request object and bounds target, reason, actor, and rollback identifier lengths.
- Override authorization continues to use equal-length comparison followed by `timingSafeEqual`.
- Protected authorization target remains non-overridable.

### Remaining risks and release blockers

1. **Shared password model:** `APP_ACCESS_PASSWORD` is a single shared credential, not per-user identity. Rotate it if it has ever been exposed. Before multi-user or sensitive-data use, implement individual identities, scoped sessions, revocation, and least privilege.
2. **Coordinator event payloads:** event logging currently persists request payloads. Review and minimize/redact sensitive values, enforce payload size limits, and avoid recording credentials or personal data.
3. **Rate limiting:** no globally consistent rate limiter is evidenced in the reviewed API routes. Add edge or shared-store rate limits and request-size limits for public-facing endpoints.
4. **Journal scalability:** reads enumerate and fetch the full private Blob journal. Add bounded pagination, retention, integrity checks, and concurrency-safe state transitions before production scale.
5. **CSRF and browser origin controls:** validate origin/CSRF protections for cookie-authenticated or browser-driven state changes. Do not rely on CORS alone as authorization.
6. **Embed enrollment:** the current embed is a UI shell. Domain ownership is unverified until a real proof flow completes; no universal or silent installation is authorized.
7. **Secrets and logs:** keep all service grants, Blob tokens, and provider keys server-side; redact them from errors, event payloads, and runtime logs.
8. **Dependency reproducibility:** commit a lockfile and use `npm ci` in CI once the generated lockfile has been reviewed and committed.
9. **Security testing:** add negative tests for malformed Bearer headers, wrong credentials, unauthorized origins, oversized bodies, unsupported actions, protected targets, revoked grants, and concurrent journal writes.

## Scripture corpus integrity

The repository currently contains only `data/README.txt`; it does **not** contain `data/scripture.json`. Scripture lookup therefore correctly returns `SCRIPTURE_CORPUS_MISSING`. Do not label Scripture as installed or complete until the complete selected translation is added and validated.

Corpus acceptance requirements:
- Record translation name, edition, source URL, license/public-domain notice, retrieval date, and SHA-256 checksum.
- Preserve source wording and punctuation; never silently rewrite verse text.
- Validate canonical book order, chapter and verse references, unique verse keys, non-empty text, UTF-8 decoding, and expected verse count against the chosen edition's own metadata.
- Add known-reference tests (for example Genesis 1:1 and John 3:16), boundary tests, duplicate detection, and a full-corpus count test.
- Return the exact translation and edition in API responses. Do not mix WEB Classic and WEB Updated records under one label.
- Keep user annotations separate from canonical verse text.

## "ALWAYS TRUE" decision behavior

- **ALLOW:** only for a registered, local, non-security preference after policy validation.
- **DENY:** for missing/invalid credentials, unverified ownership, revoked grants, protected targets, malformed inputs, or unsupported actions.
- **REVIEW:** for uncertain dependency applicability, anomalous behavior, incomplete evidence, or possible false positives. A scanner warning is never silently discarded; document the advisory, affected version, reachability/applicability analysis, and evidence for any exception.
- **RECOVER:** preserve audit evidence, revoke compromised credentials, roll back the affected release, and restore from verified backups.

## Release decision

**Do not merge or promote to production yet.** Dependency remediation and the override-route correction are ready for CI verification. Complete the remaining API, persistence, embed-enrollment, corpus-integrity, and operational reviews before production approval.
