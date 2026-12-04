import { NextRequest, NextResponse } from "next/server";
import { timingSafeEqual } from "node:crypto";
import { allowedCloudScopes, issueGrant, revokeGrant, revokeHost } from "@/lib/cloud/registry";
export const runtime = "nodejs";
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
  return NextResponse.json({allowedScopes:allowedCloudScopes(),credentialStorage:"server-side-only",tokenDisplay:"once-at-issuance"});
}
export async function POST(req:NextRequest) {
  if(!admin(req)) return NextResponse.json({error:"Unauthorized"},{status:401});
  if(Number(req.headers.get("content-length")||0)>4096) return NextResponse.json({error:"Request too large"},{status:413});
  try {
    const body=await req.json();
    if(!body||typeof body!=="object"||Array.isArray(body)||typeof body.action!=="string"||typeof body.hostId!=="string") return NextResponse.json({error:"Invalid grant request."},{status:400});
    if(body.action==="issue") return NextResponse.json(await issueGrant(body.hostId,body.scopes),{status:201});
    if(body.action==="revoke") {
      if(typeof body.grantId!=="string") return NextResponse.json({error:"grantId is required."},{status:400});
      return NextResponse.json(await revokeGrant(body.hostId,body.grantId));
    }
    if(body.action==="revoke-host") return NextResponse.json(await revokeHost(body.hostId));
    if(body.action==="rotate") {
      if(typeof body.grantId!=="string") return NextResponse.json({error:"grantId is required."},{status:400});
      await revokeGrant(body.hostId,body.grantId);
      return NextResponse.json(await issueGrant(body.hostId,body.scopes),{status:201});
    }
    return NextResponse.json({error:"Unsupported action. Use issue, rotate, revoke, or revoke-host."},{status:400});
  } catch(e) { return NextResponse.json({error:e instanceof Error?e.message:"Grant operation failed"},{status:400}); }
}
