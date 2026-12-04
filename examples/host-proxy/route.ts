import {NextRequest,NextResponse} from "next/server";
import {callTrueCloud} from "../../src/lib/cloud/server-connector";
/** Copy into the HOST app. Add real session authentication and per-user authorization before forwarding. */
export async function POST(req:NextRequest){
 const origin=req.headers.get("origin");if(origin&&origin!==req.nextUrl.origin)return NextResponse.json({error:"Origin rejected."},{status:403});
 const length=Number(req.headers.get("content-length")||0);if(length>8192)return NextResponse.json({error:"Request too large."},{status:413});
 const body=await req.json();if(!body||!["runtime.status","scripture.lookup"].includes(body.operation))return NextResponse.json({error:"Operation not allowed."},{status:400});
 // TODO: authenticate the host's current user/session and authorize this operation.
 try{return NextResponse.json(await callTrueCloud(body.operation,body.query));}catch{return NextResponse.json({error:"TRUE System connector unavailable."},{status:503});}
}
