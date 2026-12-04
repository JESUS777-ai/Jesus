import { NextRequest } from "next/server";
import { timingSafeEqual } from "node:crypto";

export function isSameOriginAdmin(req:NextRequest) {
  const expected=process.env.APP_ACCESS_PASSWORD||"", supplied=req.headers.get("x-app-password")||"";
  const a=Buffer.from(expected), b=Buffer.from(supplied);
  if(!expected||!supplied||a.length!==b.length||!timingSafeEqual(a,b)) return false;
  const origin=req.headers.get("origin");
  if(origin) { try { if(new URL(origin).origin!==req.nextUrl.origin) return false; } catch { return false; } }
  return true;
}
export async function readJsonBounded(req:NextRequest,maxBytes:number):Promise<any> {
  const declared=Number(req.headers.get("content-length")||0);
  if(declared>maxBytes) throw new Error("Request body too large.");
  const reader=req.body?.getReader();
  if(!reader) return {};
  const chunks:Uint8Array[]=[]; let size=0;
  while(true) {
    const {done,value}=await reader.read(); if(done) break;
    size+=value.byteLength;
    if(size>maxBytes) { await reader.cancel(); throw new Error("Request body too large."); }
    chunks.push(value);
  }
  const bytes=new Uint8Array(size); let offset=0;
  for(const chunk of chunks) { bytes.set(chunk,offset); offset+=chunk.byteLength; }
  const parsed=JSON.parse(new TextDecoder().decode(bytes));
  if(!parsed||typeof parsed!=="object"||Array.isArray(parsed)) throw new Error("JSON body must be an object.");
  return parsed;
}
