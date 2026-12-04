import { NextRequest, NextResponse } from "next/server";
import { verifyEnrollment } from "@/lib/cloud/registry";
import { isSameOriginAdmin, readJsonBounded } from "@/lib/cloud/http";
export const runtime = "nodejs";
export async function POST(req:NextRequest) {
  if(!isSameOriginAdmin(req)) return NextResponse.json({error:"Unauthorized"},{status:401});
  try {
    const body=await readJsonBounded(req,1024);
    if(typeof body.hostId!=="string") return NextResponse.json({error:"Provide hostId."},{status:400});
    return NextResponse.json(await verifyEnrollment(body.hostId));
  } catch(e) { return NextResponse.json({error:e instanceof Error?e.message:"Verification failed"},{status:400}); }
}
