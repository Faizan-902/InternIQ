import { useEffect, useState } from 'react';
import { Check } from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import { requestPacket, recordDecision } from '../../lib/portalApi';
import { downloadResume } from '../../lib/downloadResume';
import { Modal } from '../Modal';

export function PortalApplyView() {
  const { selectedOpportunity: opportunity, packets, profile, updatePacket, trackerItems, setEditorOpen, setView } = useAppStore();
  const packet = packets[opportunity.id];
  const alreadyApplied = trackerItems.some((item) => item.opportunityId === opportunity.id && item.status === 'Applied');
  const [confirm, setConfirm] = useState(false);
  const [message, setMessage] = useState('');
  const [recorded, setRecorded] = useState(false);
  const verified = opportunity.portalVerified && !opportunity.scamSignal;
  const eligible = opportunity.eligible === 'ELIGIBLE';

  useEffect(() => {
    if (packet || !profile.resumeParsed || opportunity.scamSignal || !eligible) return;
    let mounted = true;
    void requestPacket(opportunity.id).then((result) => { if (mounted) updatePacket(result); })
      .catch((error: Error) => { if (mounted) setMessage(error.message); });
    return () => { mounted = false; };
  }, [eligible, opportunity.id, opportunity.scamSignal, packet, profile.resumeParsed, updatePacket]);

  const recordApplication = async () => {
    if (!eligible || !verified || !packet?.profileFactsVerified) return;
    try {
      const record = await recordDecision(opportunity.id, 'Applied', packet);
      if (record.packetSnapshot) updatePacket(record.packetSnapshot);
      setConfirm(false); setRecorded(true); setMessage('Application recorded after verification.');
    } catch (error) { setMessage((error as Error).message); }
  };

  return (
    <div className="scene-copy scene-copy--apply">
      <div className="scene-index">02 // Guided Apply &amp; Packet</div>
      <h1>{opportunity.company}<br /><em>{opportunity.role}</em></h1>
      <div className="apply-badges">
        <span className="apply-badge" data-color={eligible && verified ? 'green' : 'amber'}>{opportunity.eligible}{verified && ' · Source link checked'}</span>
        <span className="apply-badge" data-color="blue">{opportunity.scoreAvailable === false ? 'Needs review' : `${opportunity.matchScore}% match`}</span>
      </div>
      <div className="apply-details">
        <section>
          <h2>01 Verified eligibility</h2>
          <details>
            <summary>{eligible ? <><Check aria-hidden="true" /> Stated eligibility requirements met</> : 'Review stated eligibility requirements'}</summary>
            <ul>{opportunity.eligibilityReasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
          </details>
        </section>
        <section>
          <h2>02 Application packet</h2>
          {!!packet?.claims?.length && <details><summary>Claim audit</summary><ul>{packet.claims.map((claim, index) => <li key={index}>{claim.claim_text} — {claim.status === 'supported' ? 'Supported by confirmed profile' : 'Needs correction'}{claim.supporting_fact_ids.length > 0 && ` (evidence: ${claim.supporting_fact_ids.join(', ')})`}</li>)}</ul></details>}
          <div className="apply-actions">
            <button type="button" className="pill" disabled={!packet?.profileFactsVerified}
              onClick={() => {
                if (packet) void downloadResume(profile, packet, opportunity.company, opportunity.role)
                  .catch(() => setMessage('The PDF could not be generated. Try again.'));
              }}>Download resume.pdf</button>
            <button type="button" className="pill" disabled={!packet?.profileFactsVerified} onClick={async () => {
              if (!packet) return;
              try { await navigator.clipboard.writeText(packet.coverLetter); setMessage('Cover letter copied.'); }
              catch { setMessage('Clipboard is unavailable. Open Edit draft to copy the text.'); }
            }}>Copy cover letter</button>
          </div>
          <button className="text-action" onClick={() => profile.resumeParsed ? setEditorOpen(true) : setView('app-profile')}>
            {profile.resumeParsed ? 'Edit draft' : 'Upload a résumé to prepare this packet'}
          </button>
        </section>
        <section>
          <h2>03 Human-controlled submission</h2>
          <div className="apply-actions">
            {verified && <a className="pill pill--light" href={opportunity.applyUrl} target="_blank" rel="noopener noreferrer">Apply on official portal ↗</a>}
            <button type="button" className="pill" onClick={() => alreadyApplied ? setView('app-tracker') : setConfirm(true)}
              disabled={!eligible || !verified || !packet?.profileFactsVerified}>
              {alreadyApplied ? 'View application tracker →' : 'Confirm & mark applied'}
            </button>
          </div>
          {!verified && <p>{opportunity.scamReason || 'The employer link is unverified.'}</p>}
        </section>
      </div>
      {packet?.generationMetadata && <p className="match-note">Generation: {String(packet.generationMetadata.backend || 'deterministic')}{packet.generationMetadata.backend === 'deterministic' && ' (profile-grounded template; no hosted LLM)'}.</p>}
      {message && <div className="portal-toast" role="status">{message}{recorded && <button className="text-action" onClick={() => setView('app-tracker')}>Open tracker</button>}</div>}
      {confirm && <Modal title="Record application" onClose={() => setConfirm(false)}>
        <p>Confirm that you submitted this application on the employer’s site. InternIQ will save your confirmation and timestamp in the tracker.</p>
        <button className="pill pill--light" onClick={() => void recordApplication()}>I submitted this application</button>
      </Modal>}
    </div>
  );
}
