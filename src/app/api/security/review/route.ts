import { NextRequest, NextResponse } from "next/server";
import { timingSafeEqual } from "node:crypto";
import { reviewSecuritySignal, type SecuritySignal } from "@/lib/security/signal-review";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

function authorized(req: NextRequest) {
  const expected = process.env.APP_ACCESS_PASSWORD || "";
  const supplied = req.headers.get("x-app-password") || "";
  const a = Buffer.from(expected, "utf8");
  const b = Buffer.from(supplied, "utf8");
  return Boolean(expected && supplied && a.length === b.length && timingSafeEqual(a, b));
}

export async function POST(req: NextRequest) {
  if (!authorized(req)) {
    return NextResponse.json({ error: "Authentication required." }, { status: 401 });
  }
  const declaredLength = Number(req.headers.get("content-length") || 0);
  if (declaredLength > 16_384) {
    return NextResponse.json({ error: "Request too large." }, { status: 413 });
  }

  let body: unknown;
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON." }, { status: 400 });
  }
  if (!body || typeof body !== "object" || Array.isArray(body)) {
    return NextResponse.json({ error: "A signal object is required." }, { status: 400 });
  }

  const signal = body as SecuritySignal;
  if (
    typeof signal.id !== "string" || signal.id.length < 1 || signal.id.length > 120 ||
    typeof signal.category !== "string" || signal.category.length > 80 ||
    typeof signal.summary !== "string" || signal.summary.length > 500 ||
    !signal.source || typeof signal.source !== "object" ||
    typeof signal.source.id !== "string" || signal.source.id.length > 120 ||
    typeof signal.source.integrityVerified !== "boolean" ||
    !["safe", "degraded", "unsafe", "unknown"].includes(signal.source.status) ||
    typeof signal.source.observedAt !== "string" ||
    !["high", "medium", "low"].includes(signal.evidenceConfidence) ||
    typeof signal.reproducible !== "boolean" ||
    typeof signal.independentCorroboration !== "boolean"
  ) {
    return NextResponse.json({ error: "Signal fields are invalid or incomplete." }, { status: 400 });
  }

  const trustedIds = new Set(
    (process.env.TRUSTED_SECURITY_SOURCE_IDS || "")
      .split(",")
      .map(value => value.trim())
      .filter(Boolean)
  );
  const result = reviewSecuritySignal(signal, trustedIds);
  return NextResponse.json(result, {
    headers: { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" }
  });
}
