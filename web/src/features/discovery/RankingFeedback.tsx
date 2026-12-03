import { useEffect, useState } from 'react';
import { api } from '../../lib/api/http';
import { flushWorkspace } from '../../lib/workspaceSync';

type Label = 'good_match' | 'irrelevant' | 'poor_match';

export function RankingFeedback({ opportunityId }: { opportunityId: string }) {
  const [label, setLabel] = useState<Label | ''>('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(true);
  const [notice, setNotice] = useState('');
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        await flushWorkspace();
        const response = await api(`feedback?opportunityId=${encodeURIComponent(opportunityId)}`);
        const saved = await response.json();
        if (!cancelled && saved) { setLabel(saved.label); setReason(saved.reason ?? ''); setNotice('Your previous feedback is saved.'); }
      } catch (error) {
        if (!cancelled) setNotice(error instanceof Error ? error.message : 'Feedback is unavailable.');
      } finally { if (!cancelled) setBusy(false); }
    })();
    return () => { cancelled = true; };
  }, [opportunityId]);

  return <details className="ranking-feedback">
    <summary>Share match feedback</summary>
    <p className="match-note">Optional and private. Your judgment is not a verified relevance label. Ranking changes only if you enable feedback-adjusted weights in Profile; eligibility rules always apply.</p>
    <form onSubmit={async event => {
      event.preventDefault();
      if (!label || busy) return;
      setBusy(true); setNotice('');
      try {
        await flushWorkspace();
        await api('feedback', { opportunityId, label, reason: reason.trim() || null, confirmed: true });
        setNotice('Feedback saved. It is included in workspace export and deletion.');
      } catch (error) { setNotice(error instanceof Error ? error.message : 'Feedback could not be saved.'); }
      finally { setBusy(false); }
    }}>
      <label>Match assessment
        <select value={label} disabled={busy} required onChange={event => setLabel(event.target.value as Label)}>
          <option value="">Choose an assessment</option>
          <option value="good_match">Good match</option>
          <option value="poor_match">Poor match</option>
          <option value="irrelevant">Irrelevant</option>
        </select>
      </label>
      <label>Reason (optional)
        <textarea value={reason} maxLength={500} rows={2} disabled={busy} onChange={event => setReason(event.target.value)} placeholder="For example, the role or required skills do not match my goal. Avoid personal details." />
      </label>
      <button className="pill pill--light" type="submit" disabled={busy || !label}>{busy ? 'Loading…' : 'Save feedback'}</button>
      {notice && <p role="status" className="match-note">{notice}</p>}
    </form>
  </details>;
}
