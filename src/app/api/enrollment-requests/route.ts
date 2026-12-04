import { NextRequest, NextResponse } from "next/server";
import { createEnrollment, listHosts } from "@/lib/cloud/registry";
import { isSameOriginAdmin, readJsonBounded } from "@/lib/cloud/http";
export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export async function GET(req:NextRequest) {
  if(!isSameOriginAdmin(req)) return NextResponse.json({error:"Unauthorized"},{status:401});
  try { return NextResponse.json({hosts:await listHosts()},{headers:{"Cache-Control":"no-store"}}); }
  catch(e) { return NextResponse.json({error:e instanceof Error?e.message:"Registry unavailable"},{status:503}); }
}
export async function POST(req:NextRequest) {
  if(!isSameOriginAdmin(req)) return NextResponse.json({error:"Unauthorized"},{status:401});
  try {
    const body=await readJsonBounded(req,2048);
    if(typeof body.domain!=="string") return NextResponse.json({error:"Provide a domain string."},{status:400});
    const enrollment=await createEnrollment(body.domain);
    return NextResponse.json({enrollment,instructions:"Add the exact TXT value at the supplied DNS name. Then submit the hostId to /api/enrollment-requests/verify. Enrollment remains pending until DNS proof succeeds."},{status:201});
  } catch(e) { return NextResponse.json({error:e instanceof Error?e.message:"Enrollment failed"},{status:400}); }
}
