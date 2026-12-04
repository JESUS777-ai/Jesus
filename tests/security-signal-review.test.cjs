const assert = require("node:assert/strict");
const { reviewSecuritySignal } = require("./build-security/signal-review.js");
const now = Date.now();
const fresh = new Date(now - 60_000).toISOString();
const source = { id: "approved-edr", integrityVerified: true, observedAt: fresh, status: "safe" };
const trusted = new Set(["approved-edr"]);
const base = {
  id: "signal-1",
  category: "endpoint",
  summary: "Test signal",
  source,
  evidenceConfidence: "high",
  reproducible: true,
  independentCorroboration: true
};

assert.equal(reviewSecuritySignal(base, trusted, now).decision, "CONFIRMED");
assert.equal(
  reviewSecuritySignal({
    ...base,
    reproducible: false,
    independentCorroboration: false,
    benignExplanation: "Expected behavior from a signed updater.",
    benignEvidence: ["Signed updater hash matches vendor release.", "Change matches approved maintenance window."]
  }, trusted, now).decision,
  "FALSE_POSITIVE"
);
assert.equal(
  reviewSecuritySignal({ ...base, source: { ...source, status: "unsafe" } }, trusted, now).decision,
  "SOURCE_UNTRUSTED"
);
assert.equal(
  reviewSecuritySignal({ ...base, source: { ...source, id: "unlisted-source" } }, trusted, now).decision,
  "SOURCE_UNTRUSTED"
);
assert.equal(
  reviewSecuritySignal({ ...base, source: { ...source, observedAt: new Date(now - 48 * 60 * 60 * 1000).toISOString() } }, trusted, now).decision,
  "SOURCE_UNTRUSTED"
);
assert.equal(
  reviewSecuritySignal({ ...base, evidenceConfidence: "medium" }, trusted, now).decision,
  "REVIEW_REQUIRED"
);
assert.equal(
  reviewSecuritySignal({ ...base, reproducible: false }, trusted, now).decision,
  "REVIEW_REQUIRED"
);
console.log("Security signal review tests: PASS");
