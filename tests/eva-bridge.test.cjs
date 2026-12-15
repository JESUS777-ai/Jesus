const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const {
  passphraseMatches,
  sessionCookieValue,
  cookieMatches,
  runtimeChatRequest,
  clientPayload,
} = require("./build-eva/bridge.js");

const token = "runtime-token-not-for-the-browser";
const request = runtimeChatRequest(
  { EVA_RUNTIME_URL: "http://eva-grok-api.railway.internal/", EVA_RUNTIME_TOKEN: token },
  { message: "hello", place: "the lake" }
);
assert.equal(request.ok, true);
assert.equal(request.url, "http://eva-grok-api.railway.internal/v1/client/chat");
assert.equal(request.headers.authorization, "Bearer " + token);
assert.equal(JSON.parse(request.body).message, "hello");
assert.equal(JSON.parse(request.body).place, undefined);
assert.equal(request.body.includes(token), false);


const publicHttp = runtimeChatRequest(
  { EVA_RUNTIME_URL: "http://example.com", EVA_RUNTIME_TOKEN: token },
  { message: "hello" }
);
assert.equal(publicHttp.ok, false);

const publicHttps = runtimeChatRequest(
  { EVA_RUNTIME_URL: "https://eva.example.com", EVA_RUNTIME_TOKEN: token },
  { message: "hello" }
);
assert.equal(publicHttps.ok, true);
assert.equal(publicHttps.url, "https://eva.example.com/v1/client/chat");
\nconst missing = runtimeChatRequest({}, { message: "hello" });
assert.equal(missing.ok, false);

const scrubbed = clientPayload({ reply: "saw " + token, step_index: 2 }, [token]);
assert.equal(JSON.stringify(scrubbed).includes(token), false);
assert.equal(scrubbed.reply, "saw [redacted]");

assert.equal(passphraseMatches("correct horse", "correct horse"), true);
assert.equal(passphraseMatches("nope", "correct horse"), false);
const cookie = sessionCookieValue("correct horse");
assert.equal(cookie.includes("correct horse"), false);
assert.equal(cookieMatches(cookie, "correct horse"), true);
assert.equal(cookieMatches(cookie, "other"), false);
assert.equal(cookieMatches("", "correct horse"), false);

const root = join(__dirname, "..");
const page = readFileSync(join(root, "src/app/eva/page.tsx"), "utf8");
const route = readFileSync(join(root, "src/app/api/eva/route.ts"), "utf8");
assert.equal(page.includes("EVA_RUNTIME_TOKEN"), false);
assert.equal(page.includes("EVA_OWNER_PASSPHRASE"), false);
assert.equal(page.toLowerCase().includes("geolocation"), false);
assert.equal(page.toLowerCase().includes("analytics"), false);
assert.equal(route.includes("runtimeChatRequest"), true);
assert.equal(route.includes("clientPayload"), true);
assert.equal(route.includes("httpOnly: true"), true);
assert.equal(route.includes("token:"), false);

console.log("eva bridge tests: PASS");
