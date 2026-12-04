import { NextRequest, NextResponse } from 'next/server';
import { timingSafeEqual } from 'node:crypto';
import { getByReference, searchVerses, getChapter, scriptureAvailable, upsertVerseMeta } from '@/lib/scripture';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

function authorized(r: NextRequest): boolean {
  const expected = process.env.APP_ACCESS_PASSWORD || '';
  const supplied = r.headers.get('x-app-password') || '';
  if (!expected || !supplied) return false;
  const a = Buffer.from(expected);
  const b = Buffer.from(supplied);
  return a.length === b.length && timingSafeEqual(a, b);
}

function missingFields(obj: any, fields: string[]): string[] {
  return fields.filter(f => obj[f] === undefined || obj[f] === null || obj[f] === '');
}

function typeErrors(obj: any, rules: Record<string, string>): string[] {
  const errors: string[] = [];
  for (const [key, expected] of Object.entries(rules)) {
    const val = obj[key];
    if (val === undefined || val === null) continue;
    if (expected === 'string' && typeof val !== 'string') errors.push(`${key} must be a string`);
    if (expected === 'number' && (typeof val !== 'number' || !Number.isFinite(val))) errors.push(`${key} must be a finite number`);
    if (expected === 'object' && (typeof val !== 'object' || Array.isArray(val) || val === null)) errors.push(`${key} must be a plain object`);
  }
  return errors;
}

export async function GET(req: NextRequest) {
  try {
    const p = req.nextUrl.searchParams;
    const ref = p.get('ref');
    const q = p.get('q');
    const book = p.get('book');
    const chapter = p.get('chapter');

    if (!ref && !q && !(book && chapter)) {
      return NextResponse.json({
        error: 'Missing required query parameters.',
        required: 'Provide one of: ref, q, or both book and chapter.',
        received: { ref, q, book, chapter }
      }, { status: 400 });
    }

    if (!scriptureAvailable()) return NextResponse.json({ error: "Scripture corpus is not installed.", code: "SCRIPTURE_CORPUS_MISSING", expectedFile: "data/scripture.json" }, { status: 503 });

    let verses;
    if (ref) verses = await getByReference(ref);
    else if (q) verses = await searchVerses(q, Number(p.get('limit') || 25));
    else {
      const ch = Number(chapter);
      if (!Number.isFinite(ch) || ch < 1) {
        return NextResponse.json({ error: 'chapter must be a positive number.' }, { status: 400 });
      }
      verses = await getChapter(String(book), ch);
    }

    return NextResponse.json({
      translation: 'World English Bible Updated (WEBU)',
      count: verses.length,
      verses,
      dynamic: true,
      ui: 'THE LORD'
    });
  } catch (e: any) {
    console.error('Scripture API error', e);
    return NextResponse.json({ error: 'Scripture lookup failed.', detail: e.message || 'Confirm the database is installed.' }, { status: 500 });
  }
}

export async function POST(req: NextRequest) {
  if (!authorized(req)) {
    return NextResponse.json({ error: 'Unauthorized. Provide x-app-password header.' }, { status: 401 });
  }

  try {
    let body: any;
    try { body = await req.json(); } catch {
      return NextResponse.json({ error: 'Invalid JSON body.' }, { status: 400 });
    }

    const missing = missingFields(body, ['book', 'chapter', 'verse', 'meta']);
    if (missing.length) {
      return NextResponse.json({
        error: 'Missing required fields.',
        missing,
        required: ['book', 'chapter', 'verse', 'meta']
      }, { status: 400 });
    }

    const types = typeErrors(body, { book: 'string', verse: 'string', meta: 'object' });
    if (types.length) {
      return NextResponse.json({ error: 'Invalid field types.', types }, { status: 400 });
    }

    const chapterNum = Number(body.chapter);
    if (!Number.isFinite(chapterNum) || chapterNum < 1) {
      return NextResponse.json({ error: 'chapter must be a positive number.' }, { status: 400 });
    }

    const result = await upsertVerseMeta(String(body.book), chapterNum, String(body.verse), body.meta);
    return NextResponse.json({ ok: true, meta: result, ui: 'THE LORD' });
  } catch (e: any) {
    return NextResponse.json({ error: 'Update failed.', detail: e.message }, { status: 500 });
  }
}
