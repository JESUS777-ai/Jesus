import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const verses = JSON.parse(await readFile(new URL("../data/scripture.json", import.meta.url), "utf8"));
assert.equal(verses.length, 31098, "WEBU corpus must contain 31,098 verses");
const get = (book, chapter, verse) => verses.find(v => v.book === book && v.chapter === chapter && v.verse === String(verse));
assert.match(get("Genesis", 1, 1)?.text || "", /In the beginning/i, "Genesis 1:1 must be present");
assert.match(get("John", 3, 16)?.text || "", /For God so loved the world/i, "John 3:16 must be present");
assert.ok(get("Revelation", 22, 21), "Revelation 22:21 must be present");
console.log("WEBU corpus tests: PASS (31,098 verses; Genesis 1:1; John 3:16; Revelation 22:21)");
