import { NextRequest, NextResponse } from "next/server";
import { timingSafeEqual } from "node:crypto";
import { verifyEnrollment } from "@/lib/cloud/registry";
export const runtime = "nodejs";
function admin(req:NextRequest) {
  const expected=process.env.APP_ACCESS_PASSWORD||"", supplied=req.headers.get("x-app-password")||"";
  const a=Buffer.from(expected), b=Buffer.from(supplied);
  if(!expected||!supplied||a.length!==b.length||!timingSafeEqual(a,b)) return false;
  const origin=req.headers.get("origin");
  if(origin) { try { if(new URL(origin).origin!==req.nextUrl.origin) return false; } catch { return false; } }
  return true;
}
export async function POST(req:NextRequest) {
  if(!admin(req)) return NextResponse.json({error:"Unauthorized"},{status:401});
  if(Number(req.headers.get("content-length")||0)>1024) return NextResponse.json({error:"Request too large"},{status:413});
  try {
    const body=await req.json();
    if(!body||typeof body!=="object"||Array.isArray(body)||typeof body.hostId!=="string") return NextResponse.json({error:"Provide hostId."},{status:400});
    return NextResponse.json(await verifyEnrollment(body.hostId));
  } catch(e) { return NextResponse.json({error:e instanceof Error?e.message:"Verification failed"},{status:400}); }
}
