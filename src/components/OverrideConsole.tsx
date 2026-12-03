"use client";
import { useEffect, useState } from "react";

type Target = { name: string; kind: string; protected: boolean };
export function OverrideConsole() {
  const [targets, setTargets] = useState<Target[]>([]);
  const [target, setTarget] = useState("");
  const [kind, setKind] = useState("variable");
  const [value, setValue] = useState('"dark"');
  const [reason, setReason] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");

  async function load() {
    const r = await fetch("/api/overrides", { headers: { Authorization: `Bearer ${password}` } });
    const data = await r.json();
    if (!r.ok) { setMessage(data.error || "Unable to load registry"); return; }
    setTargets(data.targets);
    if (!target && data.targets[0]) { setTarget(data.targets[0].name); setKind(data.targets[0].kind); }
  }
  useEffect(() => { if (password) void load(); }, [password]);

  async function apply() {
    let parsed: unknown;
    try { parsed = JSON.parse(value); } catch { setMessage("Enter a valid JSON value"); return; }
    const r = await fetch("/api/overrides", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${password}` },
      body: JSON.stringify({ target, kind, value: parsed, reason, actor: "global-ui" })
    });
    const data = await r.json();
    setMessage(r.ok ? `Applied ${data.id} to ${target}` : data.error || "Override failed");
    if (r.ok) await load();
  }
  return <section style={{ padding: 20, border: "1px solid #555", borderRadius: 12 }}>
    <h2>Coordinator · Global Override Registry</h2>
    <p>Control explicitly registered application targets. Protected runtime and security boundaries remain locked.</p>
    <label>Application access password <input type="password" value={password} onChange={e=>setPassword(e.target.value)} /></label>
    <button onClick={()=>void load()}>Load registry</button>
    <p><label>Target <select value={target} onChange={e=>{setTarget(e.target.value); const t=targets.find(x=>x.name===e.target.value); if(t)setKind(t.kind);}}>
      {targets.map(t=><option key={t.name} value={t.name}>{t.name}{t.protected?" (protected)":""}</option>)}
    </select></label></p>
    <p><label>Kind <input value={kind} readOnly /></label></p>
    <p><label>New value (JSON) <textarea value={value} onChange={e=>setValue(e.target.value)} rows={3}/></label></p>
    <p><label>Reason <input value={reason} onChange={e=>setReason(e.target.value)} /></label></p>
    <button onClick={()=>void apply()} disabled={!password || !target || !reason.trim()}>Apply override</button>
    <p role="status">{message}</p>
    <h3>Registered targets</h3>
    <ul>{targets.map(t=><li key={t.name}>{t.name} — {t.kind} {t.protected?"· protected":""}</li>)}</ul>
  </section>;
}
