import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";

const SOURCE_URL = "https://raw.githubusercontent.com/ringletech/webu-open-bible/main/json/complete-bible.json";
const EXPECTED_SHA256 = "9ea9afde1fbcdf521025a56c055c738c87d357bf6874f66f240d583afda94d3f";
const EXPECTED_VERSES = 31098;

const response = await fetch(SOURCE_URL, { redirect: "error" });
if (!response.ok) throw new Error(`Scripture download failed: HTTP ${response.status}`);
const bytes = Buffer.from(await response.arrayBuffer());
const digest = createHash("sha256").update(bytes).digest("hex");
if (digest !== EXPECTED_SHA256) throw new Error("Scripture corpus checksum mismatch; refusing unverified data.");

const source = JSON.parse(bytes.toString("utf8"));
if (!Array.isArray(source) || source.length !== EXPECTED_VERSES) {
  throw new Error(`Expected ${EXPECTED_VERSES} WEBU verse records; received ${Array.isArray(source) ? source.length : "non-array"}.`);
}
const seen = new Set();
const verses = source.map((row, index) => {
  if (row.translation !== "WEBU" || typeof row.book !== "string" ||
      !Number.isInteger(row.chapter) || row.chapter < 1 ||
      !Number.isInteger(row.verse) || row.verse < 1 ||
      typeof row.text !== "string" || !row.text.trim()) {
    throw new Error(`Invalid WEBU record at index ${index}.`);
  }
  const key = `${row.book}|${row.chapter}|${row.verse}`;
  if (seen.has(key)) throw new Error(`Duplicate Scripture reference: ${key}`);
  seen.add(key);
  return {
    book: row.book,
    book_name: row.book,
    chapter: row.chapter,
    verse: String(row.verse),
    text: row.text
  };
});
if (verses[0].book !== "Genesis" || verses[0].chapter !== 1 || verses[0].verse !== "1" ||
    verses.at(-1).book !== "Revelation" || verses.at(-1).chapter !== 22 || verses.at(-1).verse !== "21") {
  throw new Error("Scripture corpus boundary validation failed.");
}
const output = path.join(process.cwd(), "data", "scripture.json");
await mkdir(path.dirname(output), { recursive: true });
await writeFile(output, JSON.stringify(verses), "utf8");
console.log(`Installed verified WEBU corpus: ${verses.length} verses; SHA-256 ${digest}`);
