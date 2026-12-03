import { NextResponse } from "next/server";
import { readFile } from "node:fs/promises";
import path from "node:path";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const file = path.join(process.cwd(), "data", "security-status.json");
    const status = JSON.parse(await readFile(file, "utf8"));
    return NextResponse.json(status, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({
      invariant: "ALWAYS_TRUE",
      status: "REVIEW_REQUIRED",
      error: "Build-time security report is unavailable."
    }, { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}
