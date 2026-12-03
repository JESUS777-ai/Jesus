import { NextRequest, NextResponse } from "next/server";
import { timingSafeEqual } from "node:crypto";
import { coordinatorOverrides } from "@/lib/overrides/registry";

export const runtime = "nodejs";

function authorized(req: NextRequest) {
  const expected = process.env.APP_ACCESS_PASSWORD;
  const supplied = req.headers.get("authorization")?.replace(/^Bearer\\s+/i, "");
  if (!expected || !supplied) return false;
  const a = Buffer.from(supplied, "utf8");
  const b = Buffer.from(expected, "utf8");
  return a.length === b.length && timingSafeEqual(a, b);
}

export async function GET(req: NextRequest) {
  if (!authorized(req)) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  try {
    return NextResponse.json({ targets: coordinatorOverrides.list(), audit: await coordinatorOverrides.audit(), values: Object.fromEntries(await coordinatorOverrides.state()) });
  } catch (error) {
    return NextResponse.json({ error: error instanceof Error ? error.message : "Storage unavailable" }, { status: 503 });
  }
}

export async function POST(req: NextRequest) {
  if (!authorized(req)) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  try {
    const body = await req.json();
    if (body.action === "rollback") {
      return NextResponse.json(await coordinatorOverrides.rollback(String(body.id), String(body.actor || "operator")));
    }
    const result = await coordinatorOverrides.apply({
      target: String(body.target),
      kind: body.kind,
      value: body.value,
      reason: String(body.reason || ""),
      actor: String(body.actor || "operator")
    });
    return NextResponse.json({ applied: true, ...result });
  } catch (error) {
    return NextResponse.json({ error: error instanceof Error ? error.message : "Invalid request" }, { status: 400 });
  }
}
