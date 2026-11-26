import { useEffect, useState } from 'react';
import { Check } from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import { requestPacket } from '../../lib/portalApi';
import { downloadResume, resumeIdentity } from '../../lib/downloadResume';
import { Modal } from '../Modal';

export function PortalApplyView() {
  const { selectedOpportunity: opportunity, packets, profile, updatePacket, addTrackerItem, trackerItems, setEditorOpen, setView } = useAppStore();
  const packet = packets[opportunity.id];
  const alreadyApplied = trackerItems.some((item) => item.opportunityId === opportunity.id && item.status === 'Applied');
  const [confirm, setConfirm] = useState(false);
  const [message, setMessage] = useState('');
  const [recorded, setRecorded] = useState(false);
  const verified = opportunity.portalVerified && !opportunity.scamSignal;
  const eligible = opportunity.eligible === 'ELIGIBLE';

  useEffect(() => {
    if (packet || !profile.resumeParsed || opportunity.scamSignal) return;
    let mounted = true;
    void requestPacket(opportunity.id).then((result) => { if (mounted) updatePacket(result); })
      .catch((error: Error) => { if (mounted) setMessage(error.message); });
    return () => { mounted = false; };
  }, [opportunity.id, opportunity.scamSignal, packet, profile.resumeParsed, updatePacket]);

  const recordApplication = () => {
    if (!verified || !packet?.profileFactsVerified) return;
    const timestamp = new Date().toISOString();
    updatePacket({ ...packet, approved: true });
    const previous = trackerItems.find((item) => item.opportunityId === opportunity.id);
    addTrackerItem({
      id: opportunity.id, opportunityId: opportunity.id, company: opportunity.company, role: opportunity.role,
      status: 'Applied', timestamp, confirmedAt: timestamp, deadline: opportunity.deadline, deadlineDate: opportunity.deadlineDate,
      notes: previous?.notes, packetSnapshot: { ...packet, approved: true }, resumeProfile: resumeIdentity(profile),
    });
    setConfirm(false);
    setRecorded(true);
    setMessage('Application recorded.');
  };

  return (
    <div className="scene-copy scene-copy--apply">
      <div className="scene-index">02 // Guided Apply &amp; Packet</div>
      <h1>{opportunity.company}<br /><em>{opportunity.role}</em></h1>
      <div className="apply-badges">
        <span className="apply-badge" data-color={eligible && verified ? 'green' : 'amber'}>{opportunity.eligible}{verified && ' · Verified employer'}</span>
        <span className="apply-badge" data-color="blue">{opportunity.matchScore}% match</span>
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
              disabled={!verified || !packet?.profileFactsVerified}>
              {alreadyApplied ? 'View application tracker →' : 'Confirm & mark applied'}
            </button>
          </div>
          {!verified && <p>{opportunity.scamReason || 'The employer link is unverified.'}</p>}
        </section>
      </div>
      {message && <div className="portal-toast" role="status">{message}{recorded && <button className="text-action" onClick={() => setView('app-tracker')}>Open tracker</button>}</div>}
      {confirm && <Modal title="Record application" onClose={() => setConfirm(false)}>
        <p>Confirm that you submitted this application on the employer’s site. InternIQ will save your confirmation and timestamp in the tracker.</p>
        <button className="pill pill--light" onClick={recordApplication}>I submitted this application</button>
      </Modal>}
    </div>
  );
}
