# Defensive security hardening

This change hardens the authenticated chat API boundary. It does not claim to stop every attack or provide a global security perimeter.

## Controls in this change

- Reject chat request bodies larger than 64 KiB, including chunked bodies without a trustworthy Content-Length.
- Require a JSON object with 1–30 messages.
- Allow only user and assistant roles; reject system/developer/tool role injection.
- Require non-empty message content and cap each message at 12,000 characters.
- Keep responses non-cacheable and set basic response headers.
- Explicitly treat user and imported content as untrusted in the model instruction boundary.
- Preserve constant-time app-password comparison.

## Remaining production work

- No distributed rate limiter is implemented here. A process-local counter is not a reliable global control on serverless infrastructure. Add a shared, atomic rate-limit store before exposing the endpoint broadly.
- The cloud execution endpoint still needs a shared rate limit keyed by host/grant and abuse monitoring.
- CSP must be designed with the actual app and embed requirements; do not apply a blanket frame restriction that breaks the documented external iframe adapter.
- Run an independent security review and authorized penetration test before treating the service as production-hardened.
- External websites and church resources are not protected unless their owners explicitly integrate and authorize the service.

## Verification

CI and a preview deployment are required before merge. A successful build is not a penetration test.
