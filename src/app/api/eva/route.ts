import { NextRequest, NextResponse } from "next/server";
import {
  clientPayload,
  cookieMatches,
  passphraseMatches,
  readCookie,
  runtimeChatRequest,
  sessionCookieValue,
} from "@/lib/eva/bridge";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const COOKIE = "eva_owner";

function locked() {
  return NextResponse.json({ error: "This page is locked." }, { status: 401, headers: { "Cache-Control": "no-store" } });
}

function ownerPassphrase(): string {
  return process.env.EVA_OWNER_PASSPHRASE || "";
}

function cookieOptions() {
  return {
    httpOnly: true,
    sameSite: "lax" as const,
    path: "/",
    secure: process.env.NODE_ENV === "production",
    maxAge: 60 * 60 * 12,
  };
}

export async function GET(request: NextRequest) {
  const passphrase = ownerPassphrase();
  if (!passphrase) return locked();
  const cookie = readCookie(request.headers.get("cookie"), COOKIE);
  if (!cookieMatches(cookie, passphrase)) return locked();
  return NextResponse.json({ ok: true }, { headers: { "Cache-Control": "no-store" } });
}

export async function POST(request: NextRequest) {
  const passphrase = ownerPassphrase();
  let body: { passphrase?: unknown; message?: unknown; place?: unknown };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "bad request" }, { status: 400 });
  }
  if (typeof body.passphrase === "string" && body.message == null) {
    if (!passphrase || !passphraseMatches(body.passphrase, passphrase)) {
      return NextResponse.json({ error: "The passphrase was not accepted." }, { status: 401 });
    }
    const response = NextResponse.json({ ok: true }, { headers: { "Cache-Control": "no-store" } });
    response.cookies.set(COOKIE, sessionCookieValue(passphrase), cookieOptions());
    return response;
  }
  if (!passphrase) return locked();
  const cookie = readCookie(request.headers.get("cookie"), COOKIE);
  if (!cookieMatches(cookie, passphrase)) return locked();
  if (typeof body.message !== "string" || !body.message.trim()) {
    return NextResponse.json({ error: "message is empty" }, { status: 400 });
  }
  const place = typeof body.place === "string" ? body.place : undefined;
  const built = runtimeChatRequest(process.env, { message: body.message.trim(), place });
  if (built.ok === false) return NextResponse.json({ error: built.error }, { status: 503 });
  let upstream: Response;
  try {
    upstream = await fetch(built.url, {
      method: "POST",
      headers: built.headers,
      body: built.body,
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ error: "Eva runtime unavailable." }, { status: 502 });
  }
  let parsed: unknown;
  try {
    parsed = await upstream.json();
  } catch {
    return NextResponse.json({ error: "Eva runtime unavailable." }, { status: 502 });
  }
  const secrets = [
    process.env.EVA_RUNTIME_TOKEN || "",
    process.env.OPENAI_API_KEY || "",
    process.env.XAI_API_KEY || "",\n    process.env.QWEN_API_KEY || "",
    passphrase,
  ];
  const payload = clientPayload(parsed, secrets);
  return NextResponse.json(payload, { status: upstream.status, headers: { "Cache-Control": "no-store" } });
}
