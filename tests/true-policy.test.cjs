const assert = require("node:assert/strict");
const { TRUE } = require("./build/policy.js");

for (const target of ["ui.theme", "ui.fontScale", "scripture.defaultTranslation"]) {
  assert.equal(TRUE({target, scope:"coordinator-app", owner:"coordinator"}).decision,
    "ALLOW_REGISTERED_LOCAL_OVERRIDE");
}
for (const target of ["security.authorization", "host.ownership", "authentication", "consent"]) {
  assert.equal(TRUE({target, scope:"coordinator-app", owner:"coordinator"}).decision,
    "REQUIRE_HOST_AUTHORIZATION");
}
assert.equal(TRUE({target:"ui.theme", scope:"external-host", owner:"external-host"}).decision,
  "REQUIRE_HOST_AUTHORIZATION");
console.log("TRUE policy tests: PASS");
