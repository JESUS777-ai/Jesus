import { createHash, randomBytes, randomUUID } from "node:crypto";
import { isIP } from "node:net";
import { resolveTxt } from "node:dns/promises";
import { get, list, put } from "@vercel/blob";

type EventType = "enrollment_pending" | "host_verified" | "host_revoked" | "grant_issued" | "grant_revoked" | "cloud_request";
type CloudEvent = { id:string; type:EventType; createdAt:string; data:Record<string,unknown> };
const PREFIX = "true-system/cloud-registry/";
const CHALLENGE_PREFIX = "_true-system-verification.";
const ALLOWED_SCOPES = new Set(["runtime:status", "scripture:read"]);
const MAX_BODY_BYTES = 16 * 1024;
const CHALLENGE_TTL_MS = 60 * 60 * 1000;

function requireStorage() {
  if (!process.env.BLOB_READ_WRITE_TOKEN) throw new Error("Cloud registry storage is not configured.");
}
function digest(value:string) { return createHash("sha256").update(value).digest("hex"); }
export function normalizeHostDomain(input:string) {
  if (typeof input !== "string" || input.length > 253) throw new Error("Invalid domain.");
  const candidate = input.trim().toLowerCase().replace(/\\.$/, "");
  if (!candidate || candidate.includes("://") || candidate.includes("/") || candidate.includes("@") || candidate.includes(":") || isIP(candidate)) throw new Error("Enter a public domain name without a scheme or path.");
  const labels = candidate.split(".");
  if (labels.length < 2 || labels.some(label => !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label))) throw new Error("Invalid public domain name.");
  if (candidate === "localhost" || candidate.endsWith(".localhost") || candidate.endsWith(".local")) throw new Error("Local domains cannot enroll.");
  return candidate;
}
async function append(type:EventType, data:Record<string,unknown>) {
  requireStorage();
  const event:CloudEvent = {id:randomUUID(),type,createdAt:new Date().toISOString(),data};
  const path = PREFIX + event.createdAt.replace(/[:.]/g,"-") + "-" + event.id + ".json";
  await put(path, JSON.stringify(event), {access:"private",addRandomSuffix:false,allowOverwrite:false,contentType:"application/json"});
  return event;
}
async function allEvents():Promise<CloudEvent[]> {
  requireStorage();
  const blobs:any[] = [];
  let cursor:string|undefined;
  do {
    const page = await list({prefix:PREFIX,cursor,limit:500});
    blobs.push(...page.blobs);
    cursor = page.hasMore ? page.cursor : undefined;
  } while(cursor);
  const events = await Promise.all(blobs.map(async blob => {
    const response = await get(blob.pathname,{access:"private"});
    if (!response || response.statusCode !== 200 || !response.stream) throw new Error("Cloud registry entry unavailable.");
    const raw = await new Response(response.stream).text();
    const value = JSON.parse(raw);
    if (!value || typeof value.id !== "string" || typeof value.type !== "string" || typeof value.createdAt !== "string" || !value.data || typeof value.data !== "object") throw new Error("Cloud registry entry failed validation.");
    return value as CloudEvent;
  }));
  return events.sort((a,b)=>a.createdAt.localeCompare(b.createdAt)||a.id.localeCompare(b.id));
}
function domainId(domain:string) { return "host_" + digest(domain).slice(0,24); }
export function allowedCloudScopes() { return [...ALLOWED_SCOPES]; }
export async function createEnrollment(domainInput:string) {
  const domain=normalizeHostDomain(domainInput), hostId=domainId(domain);
  const challenge=randomBytes(24).toString("hex");
  const expiresAt=new Date(Date.now()+CHALLENGE_TTL_MS).toISOString();
  await append("enrollment_pending",{hostId,domain,challengeHash:digest(challenge),expiresAt});
  return {hostId,domain,status:"pending" as const,dnsName:CHALLENGE_PREFIX+domain,dnsType:"TXT" as const,dnsValue:"true-system-verification="+challenge,expiresAt};
}
export async function verifyEnrollment(hostId:string) {
  if (!/^host_[a-f0-9]{24}$/.test(hostId)) throw new Error("Invalid host identifier.");
  const events=await allEvents();
  const pending=[...events].reverse().find(e=>e.type==="enrollment_pending"&&e.data.hostId===hostId);
  if (!pending) throw new Error("No pending enrollment exists.");
  const domain=String(pending.data.domain||"");
  if (new Date(String(pending.data.expiresAt)).getTime() < Date.now()) throw new Error("Enrollment challenge expired; create a new request.");
  if (events.some(e=>e.type==="host_revoked"&&e.data.hostId===hostId)) throw new Error("This host is revoked. A new owner review is required.");
  const records=await resolveTxt(CHALLENGE_PREFIX+domain);
  const expectedHash=String(pending.data.challengeHash||"");
  const matched=records.flat().some(value=>value.startsWith("true-system-verification=")&&digest(value.slice("true-system-verification=".length))===expectedHash);
  if (!matched) throw new Error("DNS challenge not found or does not match.");
  await append("host_verified",{hostId,domain,verifiedAt:new Date().toISOString(),challengeEventId:pending.id});
  return {hostId,domain,status:"verified" as const};
}
export async function listHosts() {
  const events=await allEvents();
  const byHost=new Map<string,any>();
  for (const event of events) {
    const id=String(event.data.hostId||""); if (!id) continue;
    const prev=byHost.get(id)||{hostId:id,domain:event.data.domain,status:"pending",grants:[]};
    if (event.type==="enrollment_pending") { prev.domain=event.data.domain; if(prev.status!=="verified") prev.status="pending"; }
    if (event.type==="host_verified") prev.status="verified";
    if (event.type==="host_revoked") prev.status="revoked";
    if (event.type==="grant_issued") prev.grants.push({grantId:event.data.grantId,scopes:event.data.scopes,createdAt:event.createdAt,revoked:false});
    if (event.type==="grant_revoked") { const grant=prev.grants.find((g:any)=>g.grantId===event.data.grantId); if(grant) grant.revoked=true; }
    byHost.set(id,prev);
  }
  return [...byHost.values()];
}
export async function issueGrant(hostId:string, scopesInput:unknown) {
  if (!Array.isArray(scopesInput)||scopesInput.length<1||scopesInput.length>ALLOWED_SCOPES.size||scopesInput.some(s=>typeof s!=="string"||!ALLOWED_SCOPES.has(s))||new Set(scopesInput).size!==scopesInput.length) throw new Error("Requested scopes are invalid.");
  const host=(await listHosts()).find(h=>h.hostId===hostId);
  if (!host || host.status!=="verified") throw new Error("Only a currently verified host can receive a grant.");
  const token="trueg_"+randomBytes(32).toString("base64url");
  const grantId="grant_"+randomUUID();
  const expiresAt=new Date(Date.now()+30*24*60*60*1000).toISOString();
  await append("grant_issued",{hostId,grantId,tokenHash:digest(token),scopes:scopesInput,issuedAt:new Date().toISOString(),expiresAt});
  return {grantId,hostId,scopes:scopesInput,expiresAt,token,warning:"Store this token only in the host's server-side secret store. It is shown once and must never be placed in browser code."};
}
export async function revokeGrant(hostId:string,grantId:string) {
  const events=await allEvents();
  const issued=events.find(e=>e.type==="grant_issued"&&e.data.hostId===hostId&&e.data.grantId===grantId);
  if (!issued) throw new Error("Grant not found for this host.");
  if (events.some(e=>e.type==="grant_revoked"&&e.data.grantId===grantId)) return {grantId,revoked:true};
  await append("grant_revoked",{hostId,grantId,revokedAt:new Date().toISOString()});
  return {grantId,revoked:true};
}
export async function revokeHost(hostId:string) {
  const host=(await listHosts()).find(h=>h.hostId===hostId);
  if (!host) throw new Error("Host not found.");
  await append("host_revoked",{hostId,domain:host.domain,revokedAt:new Date().toISOString()});
  const events=await allEvents();
  const active=events.filter(e=>e.type==="grant_issued"&&e.data.hostId===hostId&&!events.some(r=>r.type==="grant_revoked"&&r.data.grantId===e.data.grantId));
  for (const grant of active) await append("grant_revoked",{hostId,grantId:grant.data.grantId,revokedAt:new Date().toISOString(),reason:"host_revoked"});
  return {hostId,revoked:true};
}
export async function authorizeCloudRequest(token:string, hostHeader:string, origin:string|null, requiredScope:string) {
  if (!token || token.length>160 || !token.startsWith("trueg_")) return null;
  const domain=normalizeHostDomain(hostHeader);
  if (origin) {
    let originHost:string;
    try { const parsed=new URL(origin); if(parsed.protocol!=="https:" || parsed.port) return null; originHost=parsed.hostname.toLowerCase(); }
    catch { return null; }
    if (originHost!==domain) return null;
  }
  const events=await allEvents(), tokenHash=digest(token);
  const grant=events.find(e=>e.type==="grant_issued"&&e.data.tokenHash===tokenHash);
  if (!grant || grant.data.hostId!==domainId(domain) || !Array.isArray(grant.data.scopes) || !grant.data.scopes.includes(requiredScope)) return null;
  const hostEvents=events.filter(e=>e.data.hostId===grant.data.hostId);
  const verified=hostEvents.some(e=>e.type==="host_verified");
  const revoked=hostEvents.some(e=>e.type==="host_revoked");
  const grantRevoked=events.some(e=>e.type==="grant_revoked"&&e.data.grantId===grant.data.grantId);
  if (!verified || revoked || grantRevoked || new Date(String(grant.data.expiresAt||0)).getTime()<=Date.now()) return null;
  return {hostId:grant.data.hostId as string,domain,grantId:grant.data.grantId as string,scopes:grant.data.scopes as string[]};
}
export async function auditCloudRequest(data:{hostId:string;grantId:string;operation:string;requestId:string}) {
  await append("cloud_request",data);
}
