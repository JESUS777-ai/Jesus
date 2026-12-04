import {NextRequest,NextResponse} from 'next/server';
import { timingSafeEqual } from 'node:crypto';
import { logCoordinatorEvent, upsertVerseMeta } from '@/lib/scripture';
export const runtime='nodejs';

function missingFields(obj: any, fields: string[]): string[] {
  return fields.filter(f => obj[f] === undefined || obj[f] === null || (typeof obj[f] === 'string' && obj[f].trim() === ''));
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

export async function POST(req:NextRequest){
  const expected=process.env.COORDINATOR_SERVICE_GRANT||'';
  const supplied=req.headers.get('x-coordinator-grant')||'';
  const expectedBytes = Buffer.from(expected, 'utf8');
  const suppliedBytes = Buffer.from(supplied, 'utf8');
  if(!expected || !supplied || expectedBytes.length !== suppliedBytes.length || !timingSafeEqual(expectedBytes, suppliedBytes))
    return NextResponse.json({ok:false,error:'A verified service grant is required.'},{status:403});

  let body:any;
  try{body=await req.json()}catch{return NextResponse.json({ok:false,error:'Invalid JSON request.'},{status:400})}

  const missing = missingFields(body, ['service', 'action']);
  if (missing.length) {
    return NextResponse.json({
      ok: false,
      error: 'Missing required fields.',
      missing,
      required: ['service', 'action']
    }, { status: 400 });
  }

  const types = typeErrors(body, { service: 'string', action: 'string' });
  if (types.length) {
    return NextResponse.json({ ok: false, error: 'Invalid field types.', types }, { status: 400 });
  }

  // Only explicitly supported service/action pairs may reach the coordinator.
  const allowedActions: Record<string, Set<string>> = {
    scripture: new Set(["annotate"])
  };
  if (!allowedActions[body.service]?.has(body.action)) {
    return NextResponse.json(
      { ok: false, error: "Unsupported service/action pair." },
      { status: 400 }
    );
  }

  // Validate the action payload completely before recording or mutating state.
  let dynamicApplied = null;
  let annotateError = null;

  if (body.service === 'scripture' && body.action === 'annotate') {
    if (!body.payload || typeof body.payload !== 'object' || Array.isArray(body.payload)) {
      annotateError = 'payload must be a plain object for scripture annotate';
    } else {
      const pMissing = missingFields(body.payload, ['book', 'chapter', 'verse']);
      if (pMissing.length) {
        annotateError = `payload missing fields: ${pMissing.join(', ')}`;
      } else {
        const pTypes = typeErrors(body.payload, { book: 'string', verse: 'string' });
        if (pTypes.length) {
          annotateError = `payload type errors: ${pTypes.join('; ')}`;
        } else {
          const chapterNum = Number(body.payload.chapter);
          if (!Number.isFinite(chapterNum) || chapterNum < 1) {
            annotateError = 'payload.chapter must be a positive number';
          } else {
            const meta = body.payload.meta;
            if (meta !== undefined && (typeof meta !== 'object' || Array.isArray(meta) || meta === null)) {
              annotateError = 'payload.meta must be a plain object when provided';
            } else {
              dynamicApplied = await upsertVerseMeta(
                String(body.payload.book),
                chapterNum,
                String(body.payload.verse),
                meta || { note: body.action }
              );
            }
          }
        }
      }
    }
  }

  if (annotateError) {
    return NextResponse.json({ ok: false, error: annotateError }, { status: 400 });
  }

  try { await logCoordinatorEvent(body.service, body.action, body); } catch (error) {
    return NextResponse.json({ ok:false, error: error instanceof Error ? error.message : "Durable storage unavailable" }, { status:503 });
  }

  return NextResponse.json({
    ok: true,
    system: 'TRUE',
    systemInvariant: 'ALWAYS_TRUE',
    function: 'Operations Coordinator',
    service: body.service,
    action: body.action,
    result: 'Request accepted by the Coordinator function within TRUE. The requested supported operation was processed within this application.',
    dynamicApplied,
    annotateError,
    next: 'Connect an explicitly configured, authorized adapter to execute service-specific work.',
    globalMutation: 'not-performed'
  });
}
