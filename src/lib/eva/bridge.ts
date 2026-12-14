import { createHash, createHmac, timingSafeEqual } from "crypto";

export function passphraseMatches(provided: string, expected: string): boolean {
  const left = createHash("sha256").update(provided, "utf8").digest();
  const right = createHash("sha256").update(expected, "utf8").digest();
  return timingSafeEqual(left, right);
}

export function sessionCookieValue(passphrase: string): string {
  const key = createHash("sha256").update("eva-owner-v1:" + passphrase, "utf8").digest();
  return createHmac("sha256", key).update("owner").digest("hex");
}

export function cookieMatches(cookieValue: string, passphrase: string): boolean {
  if (!passphrase || !cookieValue) return false;
  const expected = Buffer.from(sessionCookieValue(passphrase), "utf8");
  const given = Buffer.from(cookieValue, "utf8");
  if (expected.length !== given.length) return false;
  return timingSafeEqual(expected, given);
}

export function readCookie(header: string | null, name: string): string {
  if (!header) return "";
  for (const part of header.split(";")) {
    const trimmed = part.trim();
    const eq = trimmed.indexOf("=");
    if (eq < 0) continue;
    if (trimmed.slice(0, eq) === name) return decodeURIComponent(trimmed.slice(eq + 1));
  }
  return "";
}

export function runtimeChatRequest(
  env: Record<string, string | undefined>,
  body: { message: string; place?: string | null }
):
  | { ok: false; error: string }
  | { ok: true; url: string; body: string; headers: { "content-type": string; authorization: string } } {
  const base = (env.EVA_RUNTIME_URL || "").replace(/\/$/, "");
  const token = env.EVA_RUNTIME_TOKEN || "";
  if (!base || !token) {
    return { ok: false, error: "The Eva runtime is not configured on this server." };
  }
  const payload: { message: string; place?: string } = { message: body.message };
  if (body.place && body.place.trim()) payload.place = body.place.trim();
  const encoded = JSON.stringify(payload);
  return {
    ok: true,
    url: base + "/chat",
    body: encoded,
    headers: {
      "content-type": "application/json",
      authorization: "Bearer " + token,
    },
  };
}

export function clientPayload(upstream: unknown, secrets: string[]): unknown {
  let text = JSON.stringify(upstream);
  for (const secret of secrets) {
    if (secret) text = text.split(secret).join("[redacted]");
  }
  return JSON.parse(text);
}
