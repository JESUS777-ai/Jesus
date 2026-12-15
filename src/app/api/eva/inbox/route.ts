import { NextRequest, NextResponse } from "next/server";
import { cookieMatches, readCookie } from "@/lib/eva/bridge";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const COOKIE = "eva_owner";

function authorized(request: NextRequest): boolean {
  const passphrase = process.env.EVA_OWNER_PASSPHRASE || "";
  if (!passphrase) return false;
  return cookieMatches(readCookie(request.headers.get("cookie"), COOKIE), passphrase);
}

function upstreamConfig() {
  const base = (process.env.EVA_RUNTIME_URL || "").trim().replace(/\/$/, "");
  const token = process.env.EVA_RUNTIME_TOKEN || "";
  if (!base || !token) return null;
  try {
    const url = new URL(base);
    const privateHttp = url.protocol === "http:" && url.hostname.endsWith(".railway.internal");
    if (url.protocol !== "https:" && !privateHttp) return null;
    return { base, token };
  } catch {
    return null;
  }
}

export async function GET(request: NextRequest) {
  if (!authorized(request)) {
    return NextResponse.json({ error: "This page is locked." }, { status: 401, headers: { "Cache-Control": "no-store" } });
  }
  const config = upstreamConfig();
  if (!config) {
    return NextResponse.json({ error: "Eva runtime is not configured." }, { status: 503, headers: { "Cache-Control": "no-store" } });
  }
  const raw = Number(request.nextUrl.searchParams.get("limit") || 20);
  const limit = Number.isFinite(raw) ? Math.max(1, Math.min(100, Math.trunc(raw))) : 20;
  try {
    const response = await fetch(`${config.base}/v1/client/inbox?limit=${limit}`, {
      headers: { authorization: `Bearer ${config.token}`, accept: "application/json" },
      cache: "no-store",
      signal: AbortSignal.timeout(15_000),
    });
    const body = await response.json().catch(() => ({ error: "Invalid Eva response." }));
    return NextResponse.json(body, { status: response.status, headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ error: "Eva runtime unavailable." }, { status: 502, headers: { "Cache-Control": "no-store" } });
  }
}
