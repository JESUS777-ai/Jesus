import { NextRequest, NextResponse } from "next/server";
import { timingSafeEqual } from "node:crypto";
import { createEnrollment, listHosts } from "@/lib/cloud/registry";
export const runtime = "nodejs";
export const dynamic = "force-dynamic";
function admin(req:NextRequest) {
  const expected=process.env.APP_ACCESS_PASSWORD||"", supplied=req.headers.get("x-app-password")||"";
  const a=Buffer.from(expected), b=Buffer.from(supplied);
  if(!expected||!supplied||a.length!==b.length||!timingSafeEqual(a,b)) return false;
  const origin=req.headers.get("origin");
  if(origin) { try { if(new URL(origin).origin!==req.nextUrl.origin) return false; } catch { return false; } }
  return true;
}
export async function GET(req:NextRequest) {
  if(!admin(req)) return NextResponse.json({error:"Unauthorized"},{status:401});
  try { return NextResponse.json({hosts:await listHosts()},{headers:{"Cache-Control":"no-store"}}); }
  catch(e) { return NextResponse.json({error:e instanceof Error?e.message:"Registry unavailable"},{status:503}); }
}
export async function POST(req:NextRequest) {
  if(!admin(req)) return NextResponse.json({error:"Unauthorized"},{status:401});
  const length=Number(req.headers.get("content-length")||0);
  if(length>2048) return NextResponse.json({error:"Request too large"},{status:413});
  try {
    const body=await req.json();
    if(!body||typeof body!=="object"||Array.isArray(body)||typeof body.domain!=="string") return NextResponse.json({error:"Provide a domain string."},{status:400});
    const enrollment=await createEnrollment(body.domain);
    return NextResponse.json({enrollment,instructions:"Add the exact TXT value at the supplied DNS name. Then submit the hostId to /api/enrollment-requests/verify. Enrollment remains pending until DNS proof succeeds."},{status:201});
  } catch(e) { return NextResponse.json({error:e instanceof Error?e.message:"Enrollment failed"},{status:400}); }
}
