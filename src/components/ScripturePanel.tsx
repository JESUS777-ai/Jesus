'use client';
import { useState } from 'react';

type Verse = { book:string; book_name:string; chapter:number; verse:string; text:string };
export default function ScripturePanel() {
  const [query, setQuery] = useState('John 3:16');
  const [verses, setVerses] = useState<Verse[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function lookup(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError('');
    try {
      const isRef = /^[1-3]?\s*[A-Za-z]+\s+\d+(?::[\d]+[a-z]?(?:-[\d]+[a-z]?)?)?$/i.test(query.trim());
      const param = isRef ? `ref=${encodeURIComponent(query)}` : `q=${encodeURIComponent(query)}&limit=40`;
      const res = await fetch(`/api/scripture?${param}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Lookup failed');
      setVerses(data.verses || []);
      if (!(data.verses || []).length) setError('No matching verses found.');
    } catch (err) { setError(err instanceof Error ? err.message : 'Lookup failed'); }
    finally { setBusy(false); }
  }
  return <section className="w-full rounded-2xl border border-white/10 bg-neutral-950 p-4 text-white shadow-xl">
    <div className="mb-3 flex items-center justify-between gap-3"><div><p className="text-xs uppercase tracking-[.2em] text-amber-300">Coordinator Library</p><h2 className="text-xl font-semibold">Holy Scripture</h2><p className="text-xs text-neutral-400">World English Bible Updated (WEBU) · verified full collection</p></div><span className="rounded-full border border-amber-300/30 px-3 py-1 text-xs text-amber-200">Offline text index</span></div>
    <form onSubmit={lookup} className="flex gap-2"><input value={query} onChange={e=>setQuery(e.target.value)} aria-label="Scripture reference or search terms" placeholder="John 3:16 or search words" className="min-w-0 flex-1 rounded-xl border border-white/15 bg-neutral-900 px-3 py-3 text-sm outline-none focus:border-amber-300"/><button disabled={busy || !query.trim()} className="rounded-xl bg-amber-300 px-4 py-3 text-sm font-semibold text-neutral-950 disabled:opacity-50">{busy?'…':'Search'}</button></form>
    {error && <p className="mt-3 text-sm text-amber-200">{error}</p>}
    <div className="mt-4 space-y-3">{verses.map((v,i)=><article key={`${v.book}-${v.chapter}-${v.verse}-${i}`} className="rounded-xl bg-white/5 p-3"><p className="mb-1 text-xs font-semibold text-amber-200">{v.book_name} {v.chapter}:{v.verse}</p><p className="text-sm leading-6 text-neutral-100">{v.text}</p></article>)}</div>
    <p className="mt-4 text-[11px] text-neutral-500">Text: World English Bible Updated (WEBU), public domain (dataset CC0; source text from eBible.org). Keep the edition attribution with redistributed copies.</p>
  </section>;
}
