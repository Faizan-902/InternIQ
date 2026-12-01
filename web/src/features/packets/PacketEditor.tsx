import { useEffect, useState } from 'react';
import { Modal } from '../../components/Modal';
import { resumeIdentity } from '../../lib/downloadResume';
import { recordDecision } from '../../lib/api/tracker';
import { requestPacket, submitRunDecision } from '../../lib/api/packets';
import { useAppStore } from '../../store/useAppStore';

export function PortalStudioView({ modal = false, onClose }: { modal?: boolean; onClose?: () => void }) {
  const {
    selectedOpportunity: opportunity,
    profile,
    packets,
    activeRunId,
    updatePacket,
    addTrackerItem,
    trackerItems,
    setView,
  } = useAppStore();
  const existing = packets[opportunity.id];
  const [bullets, setBullets] = useState(existing?.tailoredBullets.join('\n') ?? '');
  const [letter, setLetter] = useState(existing?.coverLetter ?? '');
  const confirmedProfile = Boolean(profile.profileConfirmed || profile.factsConfirmed);
  const [working, setWorking] = useState(!existing && profile.resumeParsed && confirmedProfile);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    if (existing || !profile.resumeParsed || !confirmedProfile) return;
    let mounted = true;
    void requestPacket(opportunity.id)
      .then((packet) => {
        if (!mounted) return;
        setBullets(packet.tailoredBullets.join('\n'));
        setLetter(packet.coverLetter);
        updatePacket(packet);
      })
      .catch((err: Error) => {
        if (mounted) setError(err.message);
      })
      .finally(() => {
        if (mounted) setWorking(false);
      });
    return () => {
      mounted = false;
    };
  }, [confirmedProfile, existing, opportunity.id, profile.resumeParsed, updatePacket]);

  const runId = existing?.runId || activeRunId;

  const save = async (approve: boolean) => {
    setWorking(true);
    setError('');
    setNotice('');
    try {
      const packet = await requestPacket(opportunity.id, {
        tailoredBullets: bullets.split('\n').map((line) => line.trim()).filter(Boolean),
        coverLetter: letter,
      });
      updatePacket({ ...packet, approved: false });

      if (!approve) {
        setNotice(`Draft v${packet.version ?? 1} re-verified. Explicit approval is required before saving to tracker.`);
        if (modal) onClose?.();
        return;
      }

      if (!packet.profileFactsVerified) {
        setError(
          `Review unsupported edits before approval: ${packet.audit?.slice(0, 3).join(' · ') || 'The draft lacks verified evidence.'}`,
        );
        return;
      }

      if (runId) {
        await submitRunDecision({
          runId,
          opportunityId: opportunity.id,
          decision: 'approve',
          action: 'save_draft',
          packetVersion: packet.version,
        });
      }

      if (packet.verificationToken) {
        const record = await recordDecision(opportunity.id, 'Packet Approved', packet);
        if (record.packetSnapshot) updatePacket(record.packetSnapshot);
      } else {
        updatePacket({ ...packet, approved: true });
        if (!trackerItems.some((item) => item.opportunityId === opportunity.id)) {
          const timestamp = new Date().toISOString();
          addTrackerItem({
            id: opportunity.id,
            opportunityId: opportunity.id,
            company: opportunity.company,
            role: opportunity.role,
            status: 'Packet Approved',
            timestamp,
            confirmedAt: timestamp,
            deadline: opportunity.deadline,
            deadlineDate: opportunity.deadlineDate,
            packetSnapshot: { ...packet, approved: true },
            resumeProfile: resumeIdentity(profile),
          });
        }
      }

      onClose?.();
      setView('app-apply');
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setWorking(false);
    }
  };

  const rejectPacket = async () => {
    setWorking(true);
    setError('');
    setNotice('');
    try {
      if (runId) {
        await submitRunDecision({
          runId,
          opportunityId: opportunity.id,
          decision: 'reject',
          action: 'save_draft',
          packetVersion: existing?.version,
        });
      }
      if (existing) updatePacket({ ...existing, approved: false });
      setNotice('Packet rejected. No application event was recorded.');
      onClose?.();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setWorking(false);
    }
  };

  const readyForDraft = profile.resumeParsed && confirmedProfile;

  const content = (
    <div className="packet-editor">
      <p>
        {opportunity.company} · {opportunity.role}
        {existing?.version ? ` · Packet v${existing.version}` : ''}
        {runId ? ` · Run ${runId.slice(0, 8)}` : ''}
      </p>
      {!readyForDraft ? (
        <>
          <p>
            {!profile.resumeParsed
              ? 'Upload and confirm your résumé profile before preparing a tailored packet.'
              : 'Your extracted profile edits are unconfirmed. Confirm your profile & constraints before drafting.'}
          </p>
          <button
            className="pill pill--light"
            onClick={() => {
              onClose?.();
              setView('app-profile');
            }}
          >
            Open &amp; confirm profile
          </button>
        </>
      ) : (
        <>
          <label>
            Tailored résumé bullets
            <textarea
              rows={7}
              value={bullets}
              onChange={(event) => setBullets(event.target.value)}
              disabled={working}
            />
          </label>
          <label>
            Cover letter draft
            <textarea
              rows={9}
              value={letter}
              onChange={(event) => setLetter(event.target.value)}
              disabled={working}
            />
          </label>
          {existing?.generationMetadata && (
            <p className="match-note">
              Generation: {String(existing.generationMetadata.backend || 'deterministic')}
              {existing.generationMetadata.backend === 'deterministic' && ' (profile-grounded template; no hosted LLM)'}.
            </p>
          )}
          {!!existing?.audit?.length && (
            <details>
              <summary>Claim audit</summary>
              <ul>
                {existing.audit.map((note, index) => (
                  <li key={index}>{note}</li>
                ))}
              </ul>
            </details>
          )}
          {error && (
            <p className="upload-error" role="alert">
              {error}
            </p>
          )}
          {notice && (
            <p className="portal-toast" role="status">
              {notice}
            </p>
          )}
          <div className="portal-inline-actions">
            <button
              className="pill"
              disabled={working || !letter.trim()}
              onClick={() => void save(false)}
            >
              Save &amp; re-verify
            </button>
            <button
              className="pill"
              disabled={working}
              onClick={() => void rejectPacket()}
            >
              Reject packet
            </button>
            <button
              className="pill pill--light"
              disabled={working || !letter.trim() || opportunity.scamSignal || opportunity.eligible !== 'ELIGIBLE'}
              onClick={() => void save(true)}
            >
              {working ? 'Verifying & resuming…' : 'Approve & record'}
            </button>
          </div>
        </>
      )}
    </div>
  );

  if (modal && onClose) {
    return (
      <Modal title="Edit application packet" onClose={onClose} drawer>
        {content}
      </Modal>
    );
  }
  return (
    <div className="scene-copy portal-content">
      <div className="scene-index">03 // Profile-grounded studio</div>
      <h1>
        Packet <em>studio.</em>
      </h1>
      {content}
    </div>
  );
}
