const fs = require("node:fs");
const assert = require("node:assert/strict");

const persistence = fs.readFileSync("src/lib/persistence.ts", "utf8");
const scripture = fs.readFileSync("src/lib/scripture.ts", "utf8");
const overrides = fs.readFileSync("src/lib/overrides/registry.ts", "utf8");

assert.match(persistence, /access:\s*"private"/);
assert.match(persistence, /addRandomSuffix:\s*false/);
assert.match(persistence, /allowOverwrite:\s*false/);
assert.match(persistence, /get\(blob\.pathname,\s*\{\s*access:\s*"private"\s*\}\)/);
assert.match(overrides, /appendJournal\("override"/);
assert.match(overrides, /readJournal\("override"\)/);
assert.match(scripture, /SCRIPTURE_CORPUS_MISSING|scripture\.json/);
assert.doesNotMatch(scripture, /INSERT OR IGNORE INTO verses/);
console.log("Persistence and missing-corpus contract tests: PASS");
