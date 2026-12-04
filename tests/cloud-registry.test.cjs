const assert = require("node:assert/strict");
const { normalizeHostDomain, allowedCloudScopes } = require("./build-cloud/registry.js");
assert.equal(normalizeHostDomain("Example.COM."), "example.com");
assert.throws(() => normalizeHostDomain("https://example.com"), /public domain/);
assert.throws(() => normalizeHostDomain("localhost"), /public domain/);
assert.throws(() => normalizeHostDomain("127.0.0.1"), /public domain/);
assert.deepEqual(allowedCloudScopes().sort(), ["runtime:status", "scripture:read"]);
console.log("cloud registry validation tests passed");
