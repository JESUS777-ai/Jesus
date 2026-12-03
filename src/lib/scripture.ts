import fs from "node:fs";
import path from "node:path";
import { appendJournal, readJournal } from "@/lib/persistence";

export type ScriptureVerse = {
  book: string; book_name: string; chapter: number; verse: string; text: string; meta?: Record<string,unknown>;
};

function corpus(): ScriptureVerse[] {
  const file = path.join(process.cwd(), "data", "scripture.json");
  if (!fs.existsSync(file)) return [];
  const parsed = JSON.parse(fs.readFileSync(file, "utf8"));
  if (!Array.isArray(parsed)) throw new Error("data/scripture.json must contain an array of verse records.");
  return parsed as ScriptureVerse[];
}

export function scriptureAvailable() { return corpus().length > 0; }

async function metadataMap() {
  if (!process.env.BLOB_READ_WRITE_TOKEN) return new Map<string, Record<string,unknown>>();
  const rows = await readJournal("verse_meta");
  const map = new Map<string, Record<string,unknown>>();
  for (const row of rows) {
    const d = row.data as any;
    const key = `${d.book}|${d.chapter}|${d.verse}`;
    map.set(key, {...(map.get(key)||{}), ...(d.meta||{})});
  }
  return map;
}

export async function getByReference(ref:string): Promise<ScriptureVerse[]> {
  const m = ref.trim().match(/^([1-3]?\s*[A-Za-z]+)\s+(\d+)(?::(\d+[a-z]?(?:-\d+[a-z]?)?))?$/i);
  if (!m) return [];
  const book = m[1].replace(/\s+/g," ").toLowerCase();
  const chapter = Number(m[2]), verse = m[3];
  const rows = corpus().filter(v=>v.book_name.toLowerCase()===book || v.book.toLowerCase()===book)
    .filter(v=>v.chapter===chapter && (!verse || v.verse===verse));
  const meta = await metadataMap();
  return rows.map(v=>({...v,meta:meta.get(`${v.book}|${v.chapter}|${v.verse}`)||{}}));
}

export async function searchVerses(q:string, limit=25): Promise<ScriptureVerse[]> {
  const terms=q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!terms.length) return [];
  const safe=Math.max(1,Math.min(100,limit));
  const meta=await metadataMap();
  return corpus().filter(v=>terms.every(t=>v.text.toLowerCase().includes(t)))
    .slice(0,safe).map(v=>({...v,meta:meta.get(`${v.book}|${v.chapter}|${v.verse}`)||{}}));
}

export async function getChapter(book:string, chapter:number): Promise<ScriptureVerse[]> {
  const meta=await metadataMap();
  return corpus().filter(v=>v.book.toLowerCase()===book.toLowerCase() && v.chapter===chapter)
    .map(v=>({...v,meta:meta.get(`${v.book}|${v.chapter}|${v.verse}`)||{}}));
}

export async function upsertVerseMeta(book:string,chapter:number,verse:string,metaPatch:Record<string,unknown>) {
  const metaRows=await metadataMap();
  const key=`${book}|${chapter}|${verse}`;
  const merged={...(metaRows.get(key)||{}),...metaPatch,updatedBy:"Operations Coordinator",ts:new Date().toISOString()};
  await appendJournal("verse_meta",{book,chapter,verse,meta:merged});
  return merged;
}

export async function logCoordinatorEvent(service:string,action:string,payload:unknown) {
  await appendJournal("coordinator_event",{service,action,payload});
}
