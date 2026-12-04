'use client';
import { useCallback, useEffect, useState } from "react";

type Host = {hostId:string;domain:string;status:string;grants:{grantId:string;scopes:string[];createdAt:string;revoked:boolean}[]};
type Enrollment = {hostId:string;domain:string;status:string;dnsName:string;dnsType:string;dnsValue:string;expiresAt:string};
export default function CloudHostPanel({password}:{password:string}) {
  const [hosts,setHosts]=useState<Host[]>([]);
  const [domain,setDomain]=useState("");
  const [pending,setPending]=useState<Enrollment|null>(null);
  const [scopes,setScopes]=useState<string[]>(["runtime:status"]);
  const [token,setToken]=useState("");
  const [message,setMessage]=useState("Host registry is not loaded.");
  const [busy,setBusy]=useState(false);
  const call=useCallback(async(path:string,body?:unknown)=>{
    const response=await fetch(path,{method:body?"POST":"GET",headers:{"x-app-password":password,...(body?{"Content-Type":"application/json"}:{})},body:body?JSON.stringify(body):undefined,cache:"no-store"});
    const data=await response.json();
    if(!response.ok) throw new Error(data.error||"Cloud host request failed.");
    return data;
  },[password]);
  const refresh=useCallback(async()=>{if(!password){setMessage("Enter the app access password above to manage hosts.");return;}try{const data=await call("/api/enrollment-requests");setHosts(data.hosts||[]);setMessage("Host registry loaded.");}catch(e){setMessage(e instanceof Error?e.message:"Registry unavailable.");}},[call,password]);
  useEffect(()=>{void refresh();},[refresh]);
  async function run(action:()=>Promise<void>){setBusy(true);setMessage("Working…");try{await action();}catch(e){setMessage(e instanceof Error?e.message:"Request failed.");}finally{setBusy(false);}}
  async function enroll(){await run(async()=>{const data=await call("/api/enrollment-requests",{domain});setPending(data.enrollment);setMessage("Enrollment created. Publish the TXT challenge, wait for DNS propagation, then verify it.");await refresh();});}
  async function verify(hostId:string){await run(async()=>{await call("/api/enrollment-requests/verify",{hostId});setPending(null);setMessage("DNS proof verified. Host is enrolled.");await refresh();});}
  async function issue(hostId:string){await run(async()=>{const data=await call("/api/cloud/grants",{action:"issue",hostId,scopes});setToken(data.token);setMessage("Grant issued once. Copy it directly into the host backend secret store; do not place it in browser code.");await refresh();});}
  async function revoke(hostId:string,grantId:string){await run(async()=>{await call("/api/cloud/grants",{action:"revoke",hostId,grantId});setMessage("Grant revoked.");await refresh();});}
  async function revokeHost(hostId:string){await run(async()=>{await call("/api/cloud/grants",{action:"revoke-host",hostId});setMessage("Host and its grants revoked.");await refresh();});}
  return <section className="panel">
    <h2>Cloud host enrollment</h2>
    <p className="muted">Enroll a domain with DNS proof, then issue narrowly scoped server-side grants. Domain verification does not authorize access to host users or private data.</p>
    <div className="row"><input value={domain} onChange={e=>setDomain(e.target.value)} placeholder="example.com" aria-label="Host domain"/><button type="button" disabled={busy||!password||!domain.trim()} onClick={enroll}>Create enrollment</button></div>
    {pending&&<div className="guide-next"><b>DNS verification required · {pending.domain}</b><p className="muted">Add this TXT record, then select Verify after DNS has propagated.</p><p><b>Name:</b> <code>{pending.dnsName}</code></p><p><b>Type:</b> TXT</p><p><b>Value:</b> <code>{pending.dnsValue}</code></p><p className="muted">Expires: {pending.expiresAt}</p><button type="button" disabled={busy} onClick={()=>verify(pending.hostId)}>Verify DNS ownership</button></div>}
    <div className="row" style={{alignItems:"center",flexWrap:"wrap",gap:12}}>
      <label><input type="checkbox" checked={scopes.includes("runtime:status")} onChange={e=>setScopes(s=>e.target.checked?[...s,"runtime:status"]:s.filter(x=>x!=="runtime:status"))}/> Runtime status</label>
      <label><input type="checkbox" checked={scopes.includes("scripture:read")} onChange={e=>setScopes(s=>e.target.checked?[...s,"scripture:read"]:s.filter(x=>x!=="scripture:read"))}/> Read-only Scripture</label>
    </div>
    <button type="button" disabled={busy||!password} onClick={()=>void refresh()}>Refresh host registry</button>
    <p className="muted" role="status">{message}</p>
    {token&&<div className="guide-next"><b>New grant token — shown once</b><p className="muted">Store in the host backend secret manager. Never paste into a script tag, browser bundle, local storage, or client-visible HTML.</p><textarea readOnly value={token} rows={3} onFocus={e=>e.currentTarget.select()}/><button type="button" onClick={()=>{void navigator.clipboard?.writeText(token);setMessage("Grant copied. Store it in the host backend secret manager.");}}>Copy grant</button><button type="button" onClick={()=>setToken("")}>Hide token</button></div>}
    <div className="words">{hosts.map(host => (<div className="word" key={host.hostId}>
      <b>{host.domain}</b> · {host.status.toUpperCase()} <code>{host.hostId}</code>
      {host.status==="verified"&&<button type="button" disabled={busy} onClick={()=>issue(host.hostId)}>Issue scoped grant</button>}
      {host.status!=="revoked"&&<button type="button" disabled={busy} onClick={()=>revokeHost(host.hostId)}>Revoke host</button>}
      {host.grants.map(grant => (<div key={grant.grantId} className="muted">Grant {grant.grantId} · {grant.scopes.join(", ")} · {grant.revoked ? "REVOKED" : "ACTIVE"} {!grant.revoked ? <button type="button" disabled={busy} onClick={() => revoke(host.hostId,grant.grantId)}>Revoke grant</button> : null}</div>))}
    </div>))}</div>}
    <p className="muted">Initial operations: runtime.status and scripture.lookup only. Registry uses append-only Blob events and is not concurrency-safe; preview use only.</p>
  </section>;
}
