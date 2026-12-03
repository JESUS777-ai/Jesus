import { put, list, get } from "@vercel/blob";
import { randomUUID } from "node:crypto";

export type JournalEntry = {
  id: string;
  type: "override" | "verse_meta" | "coordinator_event";
  createdAt: string;
  data: Record<string, unknown>;
};

const PREFIX = "true-system/journal/";

export async function appendJournal(
  type: JournalEntry["type"],
  data: Record<string, unknown>
): Promise<JournalEntry> {
  if (!process.env.BLOB_READ_WRITE_TOKEN) {
    throw new Error("Durable storage is not configured: BLOB_READ_WRITE_TOKEN is missing.");
  }
  const entry: JournalEntry = {
    id: randomUUID(),
    type,
    createdAt: new Date().toISOString(),
    data
  };
  const key = `${PREFIX}${entry.createdAt.replace(/[:.]/g, "-")}-${entry.id}.json`;
  await put(key, JSON.stringify(entry), {
    access: "private",
    addRandomSuffix: false,
    allowOverwrite: false,
    contentType: "application/json"
  });
  return entry;
}

export async function readJournal(type?: JournalEntry["type"]): Promise<JournalEntry[]> {
  if (!process.env.BLOB_READ_WRITE_TOKEN) {
    throw new Error("Durable storage is not configured: BLOB_READ_WRITE_TOKEN is missing.");
  }
  const blobs = [];
  let cursor: string | undefined;
  do {
    const page = await list({ prefix: PREFIX, cursor, limit: 1000 });
    blobs.push(...page.blobs);
    cursor = page.hasMore ? page.cursor : undefined;
  } while (cursor);

  const entries = await Promise.all(blobs.map(async blob => {
    const response = await get(blob.pathname, { access: "private" });
    if (!response || response.statusCode !== 200 || !response.stream) {
      throw new Error("Could not read a durable journal entry.");
    }
    const body = await new Response(response.stream).text();
    return JSON.parse(body) as JournalEntry;
  }));
  return entries
    .filter(entry => !type || entry.type === type)
    .sort((a,b) => a.createdAt.localeCompare(b.createdAt) || a.id.localeCompare(b.id));
}
