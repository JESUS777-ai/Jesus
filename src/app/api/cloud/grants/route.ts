import { NextRequest, NextResponse } from "next/server";
import { allowedCloudScopes, issueGrant, revokeGrant, revokeHost } from "@/lib/cloud/registry";
import { isSameOriginAdmin, readJsonBounded } from "@/lib/cloud/http";
export const runtime = "nodejs";
export async function GET(req:NextRequest) {
  if(!isSameOriginAdmin(req)) return NextResponse.json({error:"Unauthorized"},{status:401});
  return NextResponse.json({allowedScopes:allowedCloudScopes(),credentialStorage:"server-side-only",tokenDisplay:"once-at-issuance"});
}
export async function POST(req:NextRequest) {
  if(!isSameOriginAdmin(req)) return NextResponse.json({error:"Unauthorized"},{status:401});
  try {
    const body=await readJsonBounded(req,4096);
    if(typeof body.action!=="string"||typeof body.hostId!=="string") return NextResponse.json({error:"Invalid grant request."},{status:400});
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
