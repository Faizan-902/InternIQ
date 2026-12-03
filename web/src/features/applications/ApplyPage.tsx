import { useEffect, useState } from 'react';
import { Check } from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import { requestPacket, submitRunDecision } from '../../lib/api/packets';
import { downloadResume, resumeIdentity, triggerTextDownload } from '../../lib/downloadResume';
import { exportDeadlineIcs, exportPacketJson, exportPacketMarkdown } from '../../lib/reminders';
import { Modal } from '../../components/Modal';
import { PreparationPanel } from '../preparation/PreparationPanel';

export function ApplyPage() {
  const {
    selectedOpportunity: opportunity,
    packets,
    profile,
    updatePacket,
    trackerItems,
    setEditorOpen,
    setView,
  } = useAppStore();
  const packet = packets[opportunity.id];
  const runId = packet?.runId;
  const alreadyApplied = trackerItems.some(
    (item) => item.opportunityId === opportunity.id && item.status === 'Applied',
  );
  const [confirm, setConfirm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState('');
  const [recorded, setRecorded] = useState(false);
  const [availability, setAvailability] = useState<{ status: 'active' | 'closed' | 'unknown'; checkedAt?: string; reason?: string }>({
    status: opportunity.availabilityStatus ?? 'unknown',
    checkedAt: opportunity.lastCheckedAt,
  });
  const [checkingLive, setCheckingLive] = useState(false);
  const verified =
    !opportunity.scamSignal &&
    Boolean(opportunity.applyUrl) &&
    availability.status !== 'closed' &&
    (opportunity.sourceChecked ?? opportunity.portalVerified);

  const recheckLiveListing = async () => {
    if (!opportunity.applyUrl) return;
    setCheckingLive(true);
    try {
      const res = await fetch('/api/sources/check', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url: opportunity.canonicalUrl || opportunity.applyUrl,
          source: opportunity.source,
          sourceRecordId: opportunity.sourceRecordId,
          sourceTarget: opportunity.sourceTarget,
        }),
      });
      if (!res.ok) throw new Error('Listing availability could not be checked. Retry later.');
      const data = (await res.json()) as { status: 'active' | 'closed' | 'unknown'; checkedAt: string; reason: string };
      setAvailability(data);
    } catch {
      setAvailability({ status: 'unknown', checkedAt: new Date().toISOString(), reason: 'Listing verification was unavailable. No closure or active status was inferred.' });
    } finally {
      setCheckingLive(false);
    }
  };
  const eligible = opportunity.eligible === 'ELIGIBLE';
  const confirmedProfile = Boolean(profile.profileConfirmed ?? profile.factsConfirmed);
  const legitimacyLabel = opportunity.portalVerified
    ? 'Practice catalog · Illustrative'
    : verified
      ? opportunity.source === 'csv' || opportunity.source === 'url'
        ? 'Imported listing · Live availability unverified'
        : 'Source retrieved · Employer legitimacy not guaranteed'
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
      const audited = await requestPacket(opportunity.id, {
        tailoredBullets: packet.tailoredBullets,
        coverLetter: packet.coverLetter,
      });
      updatePacket(audited);
      if (!audited.profileFactsVerified) throw Error('Unsupported claims block confirmation. Review the claim audit.');
      let syncedRecord = null;
      if (audited.runId) {
        const decisionResult = await submitRunDecision({
          runId: audited.runId,
          opportunityId: opportunity.id,
          decision: 'approve',
          action: 'update_tracker',
          packetVersion: audited.version,
        });
        syncedRecord = decisionResult.trackerRecord ?? null;
      }
      if (!syncedRecord) throw new Error('The workflow did not confirm an application record. Reload the review before retrying.');
      const record = syncedRecord;
      if (record.packetSnapshot) {
        updatePacket({ ...record.packetSnapshot, runId: undefined });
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

  const deadlineIcs = exportDeadlineIcs([
    {
      id: opportunity.id,
      company: opportunity.company,
      role: opportunity.role,
      deadlineDate: opportunity.deadlineDate,
      applyUrl: opportunity.applyUrl,
    },
  ]);

  return (
    <div className="scene-copy scene-copy--apply">
      <div className="scene-index">02 // Guided Apply &amp; Packet</div>
      <h1>
        {opportunity.company}
        <br />
        <em>{opportunity.role}</em>
      </h1>
      {opportunity.source === 'himalayas' && <p>Source — <a href="https://himalayas.app/" target="_blank" rel="noopener noreferrer">Himalayas</a></p>}
      <div className="apply-badges">
        <span className="apply-badge" data-color={eligible && verified ? 'green' : 'amber'}>
          {opportunity.eligible === 'UNKNOWN' ? 'Eligibility needs review' : opportunity.eligible === 'INELIGIBLE' ? 'Ineligible' : 'Eligible'} · {legitimacyLabel}
        </span>
        <span className="apply-badge" data-color="blue">
          {opportunity.scoreAvailable === false ? 'Unranked' : `${opportunity.matchScore}% match`}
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
          <h2>01 Eligibility check</h2>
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
            {deadlineIcs && (
              <button
                type="button"
                className="pill"
                onClick={() => {
                  const slug = opportunity.company.replace(/[^a-z0-9]+/gi, '-') || 'InternIQ';
                  triggerTextDownload(`${slug}-deadline.ics`, deadlineIcs, 'text/calendar');
                  setMessage('Deadline calendar reminder (.ics) downloaded.');
                }}
              >
                Add deadline reminder (.ics)
              </button>
            )}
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
                Open application link ↗
              </a>
            )}
            <button
              type="button"
              className="pill"
              disabled={checkingLive || !opportunity.applyUrl}
              onClick={() => void recheckLiveListing()}
            >
              {checkingLive ? 'Checking availability…' : 'Verify live link'}
            </button>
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
          {availability.reason && (
            <p className="match-note" role="status">
              Availability ({availability.status}): {availability.reason}
              {availability.checkedAt ? ` · Checked ${availability.checkedAt}` : ''}
            </p>
          )}
          {!verified && <p>{availability.status === 'closed' ? 'This listing appears closed or removed on the employer ATS.' : opportunity.scamReason || 'The employer link is unverified.'}</p>}
        </section>
      </div>
      <PreparationPanel opportunityId={opportunity.id} />
      {packet?.generationMetadata && (
        <p className="match-note">
          Generation: {String(packet.generationMetadata.backend || 'deterministic')}
          {packet.generationMetadata.backend === 'deterministic' && ' (profile-grounded template; no hosted LLM)'}.
        </p>
      )}
      {packet?.sourceVerification && (
        <div className="match-note">
          <p>Source check: {packet.sourceVerification.reason} · {packet.sourceVerification.checkedAt}</p>
          {packet.sourceVerification.domainBindingVerified && <p>The careers page links back to this ATS posting. Employer identity remains unverified.</p>}
          {!!packet.sourceVerification.domainVerificationEvidence?.length && (
            <details>
              <summary>Source observations</summary>
              <ul>{packet.sourceVerification.domainVerificationEvidence.map((item, index) => <li key={index}>{item}</li>)}</ul>
            </details>
          )}
          {packet.sourceVerification.resolvedCanonicalUrl && <p><a href={packet.sourceVerification.resolvedCanonicalUrl} target="_blank" rel="noopener noreferrer">Review the source-provided posting</a></p>}
        </div>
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
