import { NextRequest, NextResponse } from "next/server";
import { cookieMatches, readCookie } from "@/lib/eva/bridge";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const COOKIE = "eva_owner";

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const passphrase = process.env.EVA_OWNER_PASSPHRASE || "";
  const cookie = readCookie(request.headers.get("cookie"), COOKIE);
  if (!passphrase || !cookieMatches(cookie, passphrase)) {
    return NextResponse.json({ error: "This page is locked." }, { status: 401, headers: { "Cache-Control": "no-store" } });
  }
  const { id } = await context.params;
  if (!/^[0-9a-f]{32}$/.test(id)) {
    return NextResponse.json({ error: "Invalid message ID." }, { status: 400 });
  }
  const base = (process.env.EVA_RUNTIME_URL || "").trim().replace(/\/$/, "");
  const token = process.env.EVA_RUNTIME_TOKEN || "";
  if (!base || !token) {
    return NextResponse.json({ error: "Eva runtime is not configured." }, { status: 503 });
  }
  try {
    const url = new URL(base);
    const privateHttp = url.protocol === "http:" && url.hostname.endsWith(".railway.internal");
    if (url.protocol !== "https:" && !privateHttp) {
      return NextResponse.json({ error: "Eva runtime must use HTTPS or Railway private networking." }, { status: 503 });
    }
    const response = await fetch(`${base}/v1/client/inbox/${id}/ack`, {
      method: "POST",
      headers: { authorization: `Bearer ${token}`, accept: "application/json" },
      cache: "no-store",
      signal: AbortSignal.timeout(15_000),
    });
    const body = await response.json().catch(() => ({ error: "Invalid Eva response." }));
    return NextResponse.json(body, { status: response.status, headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ error: "Eva runtime unavailable." }, { status: 502, headers: { "Cache-Control": "no-store" } });
  }
}
