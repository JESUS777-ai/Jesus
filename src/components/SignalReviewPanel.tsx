'use client';
import { useState } from 'react';

type ReviewResult = {
  decision: 'CONFIRMED' | 'FALSE_POSITIVE' | 'REVIEW_REQUIRED' | 'SOURCE_UNTRUSTED';
  reason: string;
  nextStep: string;
  userMessage: string;
  source: { trusted: boolean; fresh: boolean; status: string };
  audit: { rawPayloadStored: boolean; automatedSuppression: boolean; requiresHumanReview: boolean };
};

export default function SignalReviewPanel({ password }: { password: string }) {
  const [sourceId, setSourceId] = useState('');
  const [summary, setSummary] = useState('');
  const [sourceStatus, setSourceStatus] = useState('unknown');
  const [confidence, setConfidence] = useState('medium');
  const [reproducible, setReproducible] = useState('unknown');
  const [corroborated, setCorroborated] = useState(false);
  const [benignExplanation, setBenignExplanation] = useState('');
  const [benignEvidence1, setBenignEvidence1] = useState('');
  const [benignEvidence2, setBenignEvidence2] = useState('');
  const [result, setResult] = useState<ReviewResult | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function review(event: React.FormEvent) {
    event.preventDefault();
    setError('');
    setResult(null);
    if (!password) {
      setError('Enter your app access password in Coordinator chat before reviewing a signal.');
      return;
    }
    if (!sourceId.trim() || !summary.trim() || reproducible === 'unknown') {
      setError('Enter a source ID and finding summary, and select whether the finding reproduces.');
      return;
    }
    setBusy(true);
    try {
      const response = await fetch('/api/security/review', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'x-app-password': password },
        body: JSON.stringify({
          id: `ui-${Date.now()}`,
          category: 'user-submitted-signal',
          summary: summary.trim(),
          source: {
            id: sourceId.trim(),
            integrityVerified: true,
            observedAt: new Date().toISOString(),
            status: sourceStatus
          },
          evidenceConfidence: confidence,
          reproducible: reproducible === 'yes',
          independentCorroboration: corroborated,
          benignExplanation,
          benignEvidence: [benignEvidence1, benignEvidence2].filter(value => value.trim())
        })
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Review request failed.');
      setResult(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to review this signal.');
    } finally {
      setBusy(false);
    }
  }

  return <section className="panel">
    <h2>ALWAYS TRUE · Signal review</h2>
    <p className="muted">Review a warning without assuming it is true. Only server-approved source IDs can qualify as trusted. Untrusted or unsafe sources are excluded from threat claims.</p>
    <form onSubmit={review}>
      <label className="muted">Source ID</label>
      <input value={sourceId} onChange={e => setSourceId(e.target.value)} placeholder="e.g. approved-edr" maxLength={120}/>
      <label className="muted">What did the alert say?</label>
      <textarea value={summary} onChange={e => setSummary(e.target.value)} placeholder="Describe the warning without adding passwords or private information." maxLength={500} rows={3}/>
      <div className="row">
        <div style={{flex:1}}>
          <label className="muted">Source condition</label>
          <select value={sourceStatus} onChange={e => setSourceStatus(e.target.value)}>
            <option value="unknown">Unknown / not checked</option>
            <option value="unsafe">Unsafe / compromised</option>
            <option value="degraded">Degraded / unreliable</option>
            <option value="safe">Safe (still requires server trust)</option>
          </select>
        </div>
        <div style={{flex:1}}>
          <label className="muted">Evidence confidence</label>
          <select value={confidence} onChange={e => setConfidence(e.target.value)}>
            <option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
          </select>
        </div>
      </div>
      <div className="row">
        <div style={{flex:1}}>
          <label className="muted">Can the alert be reproduced?</label>
          <select value={reproducible} onChange={e => setReproducible(e.target.value)}>
            <option value="unknown">Not tested</option><option value="yes">Yes</option><option value="no">No</option>
          </select>
        </div>
        <label className="muted" style={{flex:1,display:'flex',alignItems:'center',gap:8}}>
          <input type="checkbox" checked={corroborated} onChange={e => setCorroborated(e.target.checked)}/> Independently corroborated
        </label>
      </div>
      <label className="muted">Benign explanation (for possible false positives)</label>
      <input value={benignExplanation} onChange={e => setBenignExplanation(e.target.value)} placeholder="What legitimate activity may explain this?"/>
      <label className="muted">Benign evidence 1</label>
      <input value={benignEvidence1} onChange={e => setBenignEvidence1(e.target.value)} placeholder="Specific evidence, not a guess"/>
      <label className="muted">Benign evidence 2</label>
      <input value={benignEvidence2} onChange={e => setBenignEvidence2(e.target.value)} placeholder="Independent supporting evidence"/>
      <button disabled={busy || !password}>{busy ? 'Reviewing…' : 'Review signal'}</button>
    </form>
    {error && <p className="pending">{error}</p>}
    {result && <div className="result">
      <h3>{result.decision.replaceAll('_', ' ')}</h3>
      <p>{result.userMessage}</p>
      <p><b>Why:</b> {result.reason}</p>
      <p><b>Next step:</b> {result.nextStep}</p>
      <p className="muted">Source trusted: {result.source.trusted ? 'yes' : 'no'} · Source fresh: {result.source.fresh ? 'yes' : 'no'} · Raw submitted payload stored: no</p>
    </div>}
  </section>;
}
