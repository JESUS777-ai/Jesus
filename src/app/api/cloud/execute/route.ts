import { NextRequest, NextResponse } from "next/server";
import { randomUUID } from "node:crypto";
import { authorizeCloudRequest, auditCloudRequest } from "@/lib/cloud/registry";
import { getByReference, searchVerses, getChapter, scriptureAvailable } from "@/lib/scripture";
export const runtime = "nodejs";
export const dynamic = "force-dynamic";
const MAX_BODY=8*1024;
async function readLimited(req:NextRequest) {
  const declared=Number(req.headers.get("content-length")||0);
  if(declared>MAX_BODY) throw new Error("Request body exceeds 8 KB.");
  const reader=req.body?.getReader();
  if(!reader) return {};
  const chunks:Uint8Array[]=[]; let size=0;
  while(true) {
    const {done,value}=await reader.read(); if(done) break;
    size+=value.byteLength; if(size>MAX_BODY) { await reader.cancel(); throw new Error("Request body exceeds 8 KB."); }
    chunks.push(value);
  }
  const bytes=new Uint8Array(size); let offset=0;
  for(const chunk of chunks) { bytes.set(chunk,offset); offset+=chunk.byteLength; }
  const raw=new TextDecoder().decode(bytes);
  const parsed=JSON.parse(raw);
  if(!parsed||typeof parsed!=="object"||Array.isArray(parsed)) throw new Error("JSON body must be an object.");
  return parsed;
}
export async function GET() {
  return NextResponse.json({service:"TRUE System Cloud Gateway",status:"available",authentication:"scoped-host-grant-required",supportedOperations:["runtime.status","scripture.lookup"],maxRequestBytes:MAX_BODY},{headers:{"Cache-Control":"no-store"}});
}
export async function POST(req:NextRequest) {
  const requestId=randomUUID();
  const auth=(req.headers.get("authorization")||"").match(/^Bearer (trueg_[A-Za-z0-9_-]{20,})$/);
  const host=req.headers.get("x-true-host")||"";
  if(!auth) return NextResponse.json({error:"A scoped host grant is required.",requestId},{status:401});
  let body:any;
  try { body=await readLimited(req); } catch(e) { return NextResponse.json({error:e instanceof Error?e.message:"Invalid request body",requestId},{status:400}); }
  if(typeof body.operation!=="string") return NextResponse.json({error:"operation is required.",requestId},{status:400});
  const scope=body.operation==="runtime.status"?"runtime:status":body.operation==="scripture.lookup"?"scripture:read":"";
  if(!scope) return NextResponse.json({error:"Unsupported operation."},{status:400});
  let principal;
  try { principal=await authorizeCloudRequest(auth[1],host,req.headers.get("origin"),scope); }
  catch { return NextResponse.json({error:"Cloud authorization service unavailable."},{status:503}); }
  if(!principal) return NextResponse.json({error:"Host, origin, grant, or scope is not authorized.",requestId},{status:403});
  try {
    let result:any;
    if(body.operation==="runtime.status") {
      result={service:"TRUE System",status:"available",policy:"application-scoped",externalMutation:false};
    } else {
      if(!scriptureAvailable()) return NextResponse.json({error:"Scripture corpus unavailable.",requestId},{status:503});
      const q=body.query;
      if(!q||typeof q!=="object"||Array.isArray(q)) return NextResponse.json({error:"query must be an object.",requestId},{status:400});
      if(typeof q.ref==="string"&&q.ref.length<=160) result={translation:"World English Bible Updated (WEBU)",verses:await getByReference(q.ref)};
      else if(typeof q.search==="string"&&q.search.trim().length>0&&q.search.length<=200) result={translation:"World English Bible Updated (WEBU)",verses:await searchVerses(q.search,Math.min(25,Math.max(1,Number(q.limit)||10)))};
      else if(typeof q.book==="string"&&q.book.length<=80&&Number.isInteger(q.chapter)&&q.chapter>0) result={translation:"World English Bible Updated (WEBU)",verses:await getChapter(q.book,q.chapter)};
      else return NextResponse.json({error:"Provide a valid ref, search, or book/chapter query.",requestId},{status:400});
    }
    await auditCloudRequest({hostId:principal.hostId,grantId:principal.grantId,operation:body.operation,requestId});
    return NextResponse.json({ok:true,requestId,host:principal.domain,operation:body.operation,result},{headers:{"Cache-Control":"no-store"}});
  } catch {
    return NextResponse.json({error:"Cloud operation failed.",requestId},{status:503});
  }
}
