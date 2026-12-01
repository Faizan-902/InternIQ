import { useEffect, useState } from 'react';
import { Check } from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import { recordDecision, requestPacket, submitRunDecision } from '../../lib/portalApi';
import { downloadResume, resumeIdentity, triggerTextDownload } from '../../lib/downloadResume';
import { exportDeadlineIcs, exportPacketJson, exportPacketMarkdown } from '../../lib/reminders';
import { Modal } from '../Modal';

export function PortalApplyView() {
  const {
    selectedOpportunity: opportunity,
    packets,
    activeRunId,
    profile,
    updatePacket,
    addTrackerItem,
    trackerItems,
    setEditorOpen,
    setView,
  } = useAppStore();
  const packet = packets[opportunity.id];
  const runId = packet?.runId || activeRunId;
  const alreadyApplied = trackerItems.some(
    (item) => item.opportunityId === opportunity.id && item.status === 'Applied',
  );
  const [confirm, setConfirm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState('');
  const [recorded, setRecorded] = useState(false);
  const verified = !opportunity.scamSignal && Boolean(opportunity.applyUrl) && (opportunity.sourceChecked ?? opportunity.portalVerified);
  const eligible = opportunity.eligible === 'ELIGIBLE';
  const confirmedProfile = Boolean(profile.profileConfirmed || profile.factsConfirmed);
  const legitimacyLabel = opportunity.portalVerified
    ? 'Practice catalog · Illustrative'
    : verified
      ? 'Source checked · Employer legitimacy not guaranteed'
      : 'Unverified source';

  useEffect(() => {
    if (packet || !profile.resumeParsed || !confirmedProfile || opportunity.scamSignal || !eligible) return;
    let mounted = true;
    void requestPacket(opportunity.id)
      .then((result) => {
        if (mounted) updatePacket(result);
      })
      .catch((err: Error) => {
        if (mounted) setMessage(err.message);
      });
    return () => {
      mounted = false;
    };
  }, [confirmedProfile, eligible, opportunity.id, opportunity.scamSignal, packet, profile.resumeParsed, updatePacket]);

  const recordApplication = async () => {
    if (!eligible || !verified || !packet?.profileFactsVerified || !confirmedProfile) return;
    setSubmitting(true);
    setMessage('');
    try {
      if (runId) {
        await submitRunDecision({
          runId,
          opportunityId: opportunity.id,
          decision: 'approve',
          action: 'update_tracker',
          packetVersion: packet.version,
        });
      }
      if (packet.verificationToken) {
        const record = await recordDecision(opportunity.id, 'Applied', packet);
        if (record.packetSnapshot) updatePacket(record.packetSnapshot);
      } else {
        const timestamp = new Date().toISOString();
        updatePacket({ ...packet, approved: true });
        const previous = trackerItems.find((item) => item.opportunityId === opportunity.id);
        addTrackerItem({
          id: opportunity.id,
          opportunityId: opportunity.id,
          company: opportunity.company,
          role: opportunity.role,
          status: 'Applied',
          timestamp,
          confirmedAt: timestamp,
          deadline: opportunity.deadline,
          deadlineDate: opportunity.deadlineDate,
          notes: previous?.notes,
          packetSnapshot: { ...packet, approved: true },
          resumeProfile: resumeIdentity(profile),
        });
      }
      setConfirm(false);
      setRecorded(true);
      setMessage('Application recorded after verification.');
    } catch (err) {
      setMessage((err as Error).message);
      setConfirm(false);
    } finally {
      setSubmitting(false);
    }
  };

  const rejectApplication = async () => {
    setSubmitting(true);
    setMessage('');
    try {
      if (runId) {
        await submitRunDecision({
          runId,
          opportunityId: opportunity.id,
          decision: 'reject',
          action: 'save_draft',
          packetVersion: packet?.version,
        });
      }
      if (packet) updatePacket({ ...packet, approved: false });
      setMessage('Opportunity rejected. No application event was recorded.');
    } catch (err) {
      setMessage((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="scene-copy scene-copy--apply">
      <div className="scene-index">02 // Guided Apply &amp; Packet</div>
      <h1>
        {opportunity.company}
        <br />
        <em>{opportunity.role}</em>
      </h1>
      <div className="apply-badges">
        <span className="apply-badge" data-color={eligible && verified ? 'green' : 'amber'}>
          {opportunity.eligible} · {legitimacyLabel}
        </span>
        <span className="apply-badge" data-color="blue">
          {opportunity.scoreAvailable === false ? 'Needs review' : `${opportunity.matchScore}% match`}
        </span>
        {packet?.version && (
          <span className="apply-badge" data-color="blue">
            Packet v{packet.version}
          </span>
        )}
      </div>
      {(opportunity.source || opportunity.sourceRecordId || opportunity.retrievedAt) && (
        <p className="match-note">
          Provenance: source {opportunity.source || 'catalog'}
          {opportunity.sourceRecordId ? ` · record ${opportunity.sourceRecordId}` : ''}
          {opportunity.retrievedAt ? ` · retrieved ${opportunity.retrievedAt}` : ''}
          {!opportunity.employerLegitimacyGuaranteed && ' · Verify employer legitimacy directly on the official portal.'}
        </p>
      )}
      <div className="apply-details">
        <section>
          <h2>01 Verified eligibility</h2>
          <details>
            <summary>
              {eligible ? (
                <>
                  <Check aria-hidden="true" /> Stated eligibility requirements met
                </>
              ) : (
                'Review stated eligibility requirements'
              )}
            </summary>
            <ul>
              {opportunity.eligibilityReasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          </details>
        </section>
        <section>
          <h2>02 Application packet</h2>
          {!!packet?.claims?.length && (
            <details>
              <summary>Claim audit</summary>
              <ul>
                {packet.claims.map((claim, index) => (
                  <li key={index}>
                    {claim.claim_text} —{' '}
                    {claim.status === 'supported' ? 'Supported by confirmed profile' : 'Needs correction'}
                    {claim.supporting_fact_ids.length > 0 && ` (evidence: ${claim.supporting_fact_ids.join(', ')})`}
                  </li>
                ))}
              </ul>
            </details>
          )}
          <div className="apply-actions">
            <button
              type="button"
              className="pill"
              disabled={!packet?.profileFactsVerified || !confirmedProfile}
              onClick={() => {
                if (packet) {
                  void downloadResume(profile, packet, opportunity.company, opportunity.role).catch(() =>
                    setMessage('The PDF could not be generated. Try again.'),
                  );
                }
              }}
            >
              Download resume.pdf
            </button>
            <button
              type="button"
              className="pill"
              disabled={!packet?.profileFactsVerified || !confirmedProfile}
              onClick={async () => {
                if (!packet) return;
                try {
                  await navigator.clipboard.writeText(packet.coverLetter);
                  setMessage('Cover letter copied.');
                } catch {
                  setMessage('Clipboard is unavailable. Open Edit draft to copy the text.');
                }
              }}
            >
              Copy cover letter
            </button>
            <button
              type="button"
              className="pill"
              disabled={!packet?.profileFactsVerified || !confirmedProfile}
              onClick={() => {
                if (!packet) return;
                const slug = opportunity.company.replace(/[^a-z0-9]+/gi, '-') || 'InternIQ';
                triggerTextDownload(
                  `${slug}-packet.md`,
                  exportPacketMarkdown(resumeIdentity(profile), packet, opportunity),
                  'text/markdown',
                );
              }}
            >
              Export packet (.md)
            </button>
            <button
              type="button"
              className="pill"
              disabled={!packet?.profileFactsVerified || !confirmedProfile}
              onClick={() => {
                if (!packet) return;
                const slug = opportunity.company.replace(/[^a-z0-9]+/gi, '-') || 'InternIQ';
                triggerTextDownload(
                  `${slug}-packet.json`,
                  exportPacketJson(resumeIdentity(profile), packet, opportunity),
                  'application/json',
                );
              }}
            >
              Export packet (.json)
            </button>
            {(() => {
              const ics = exportDeadlineIcs([
                {
                  id: opportunity.id,
                  company: opportunity.company,
                  role: opportunity.role,
                  deadlineDate: opportunity.deadlineDate,
                  applyUrl: opportunity.applyUrl,
                },
              ]);
              return ics ? (
                <button
                  type="button"
                  className="pill"
                  onClick={() => {
                    const slug = opportunity.company.replace(/[^a-z0-9]+/gi, '-') || 'InternIQ';
                    triggerTextDownload(`${slug}-deadline.ics`, ics, 'text/calendar');
                    setMessage('Deadline calendar reminder (.ics) downloaded.');
                  }}
                >
                  Add deadline reminder (.ics)
                </button>
              ) : null;
            })()}
          </div>
          <button
            className="text-action"
            onClick={() =>
              profile.resumeParsed && confirmedProfile ? setEditorOpen(true) : setView('app-profile')
            }
          >
            {profile.resumeParsed && confirmedProfile
              ? 'Edit draft'
              : 'Confirm your profile before editing this packet'}
          </button>
        </section>
        <section>
          <h2>03 Human-controlled submission</h2>
          <div className="apply-actions">
            {verified && (
              <a
                className="pill pill--light"
                href={opportunity.applyUrl}
                target="_blank"
                rel="noopener noreferrer"
              >
                Apply on official portal ↗
              </a>
            )}
            <button
              type="button"
              className="pill"
              disabled={submitting}
              onClick={() => void rejectApplication()}
            >
              Reject
            </button>
            <button
              type="button"
              className="pill"
              onClick={() => (alreadyApplied ? setView('app-tracker') : setConfirm(true))}
              disabled={!eligible || !verified || !packet?.profileFactsVerified || !confirmedProfile || submitting}
            >
              {alreadyApplied ? 'View application tracker →' : 'Confirm & mark applied'}
            </button>
          </div>
          {!verified && <p>{opportunity.scamReason || 'The employer link is unverified.'}</p>}
        </section>
      </div>
      {packet?.generationMetadata && (
        <p className="match-note">
          Generation: {String(packet.generationMetadata.backend || 'deterministic')}
          {packet.generationMetadata.backend === 'deterministic' && ' (profile-grounded template; no hosted LLM)'}.
        </p>
      )}
      {message && (
        <div className="portal-toast" role="status">
          {message}
          {recorded && (
            <button className="text-action" onClick={() => setView('app-tracker')}>
              Open tracker
            </button>
          )}
        </div>
      )}
      {confirm && (
        <Modal title="Record application" onClose={() => setConfirm(false)}>
          <p>
            Confirm that you submitted this application on the employer’s site. InternIQ will save
            your confirmation and timestamp in the tracker.
          </p>
          <button
            className="pill pill--light"
            disabled={submitting}
            onClick={() => void recordApplication()}
          >
            {submitting ? 'Recording decision…' : 'I submitted this application'}
          </button>
        </Modal>
      )}
    </div>
  );
}
