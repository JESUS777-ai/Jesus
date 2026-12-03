import { execFileSync } from "node:child_process";
import { readFile, writeFile } from "node:fs/promises";
import { createHash } from "node:crypto";

const auditRaw = execFileSync("npm", ["audit", "--json"], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
const audit = JSON.parse(auditRaw);
const counts = audit.metadata?.vulnerabilities || {};
const total = Number(counts.total ?? 0);
if (total !== 0) {
  throw new Error(`ALWAYS TRUE security gate blocked build: npm audit reports ${total} vulnerabilities.`);
}
const corpus = JSON.parse(await readFile("data/scripture.json", "utf8"));
if (!Array.isArray(corpus) || corpus.length !== 31098) {
  throw new Error("ALWAYS TRUE security gate blocked build: WEBU corpus is missing or incomplete.");
}
const first = corpus[0], last = corpus.at(-1);
if (first?.book !== "Genesis" || first.chapter !== 1 || first.verse !== "1" ||
    last?.book !== "Revelation" || last.chapter !== 22 || last.verse !== "21") {
  throw new Error("ALWAYS TRUE security gate blocked build: Scripture boundaries failed.");
}
const corpusBytes = await readFile("data/scripture.json");
const status = {
  invariant: "ALWAYS_TRUE",
  status: "PASS",
  scope: "build-time checks only",
  dependencyAudit: { status: "PASS", vulnerabilities: counts },
  scripture: {
    status: "PASS",
    translation: "World English Bible Updated (WEBU)",
    verses: corpus.length,
    sha256: createHash("sha256").update(corpusBytes).digest("hex")
  },
  securityLimitations: [
    "This is not a penetration test or malware scan.",
    "A passing dependency audit does not prove application code is vulnerability-free.",
    "Runtime authorization, host ownership, and user consent remain separately enforced."
  ],
  generatedAt: new Date().toISOString()
};
await writeFile("data/security-status.json", JSON.stringify(status, null, 2) + "\n", "utf8");
console.log("ALWAYS TRUE security gate: PASS (zero npm audit findings; WEBU corpus verified)");
