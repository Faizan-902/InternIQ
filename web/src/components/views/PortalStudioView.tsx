import { useEffect, useState } from 'react';
import { Modal } from '../Modal';
import { requestPacket, recordDecision } from '../../lib/portalApi';
import { useAppStore } from '../../store/useAppStore';

export function PortalStudioView({ modal = false, onClose }: { modal?: boolean; onClose?: () => void }) {
  const { selectedOpportunity: opportunity, profile, packets, updatePacket, setView } = useAppStore();
  const existing = packets[opportunity.id];
  const [bullets, setBullets] = useState(existing?.tailoredBullets.join('\n') ?? '');
  const [letter, setLetter] = useState(existing?.coverLetter ?? '');
  const [working, setWorking] = useState(!existing && profile.resumeParsed);
  const [error, setError] = useState('');

  useEffect(() => {
    if (existing || !profile.resumeParsed) return;
    let mounted = true;
    void requestPacket(opportunity.id).then((packet) => {
      if (!mounted) return;
      setBullets(packet.tailoredBullets.join('\n'));
      setLetter(packet.coverLetter);
      setWorking(false);
      updatePacket(packet);
    }).catch((error: Error) => { if (mounted) setError(error.message); })
      .finally(() => { if (mounted) setWorking(false); });
    return () => { mounted = false; };
  }, [existing, opportunity.id, profile.resumeParsed, updatePacket]);

  const save = async (approve: boolean) => {
    setWorking(true);
    setError('');
    try {
      const packet = await requestPacket(opportunity.id, {
        tailoredBullets: bullets.split('\n').map((line) => line.trim()).filter(Boolean),
        coverLetter: letter,
      });
      const approved = approve && packet.profileFactsVerified;
      updatePacket(packet);
      if (approve && !approved) {
        setError(`Review unsupported edits before approval: ${packet.audit?.slice(0, 3).join(' · ') || 'The draft lacks verified evidence.'}`);
        return;
      }
      if (approved) {
        const record = await recordDecision(opportunity.id, 'Packet Approved', packet);
        if (record.packetSnapshot) updatePacket(record.packetSnapshot);
        onClose?.();
        setView('app-apply');
      } else {
        onClose?.();
      }
    } catch (error) { setError((error as Error).message); }
    finally { setWorking(false); }
  };

  const content = <div className="packet-editor">
    <p>{opportunity.company} · {opportunity.role}</p>
    {!profile.resumeParsed ? <>
      <p>Upload a résumé to generate a tailored packet grounded in your profile.</p>
      <button className="pill pill--light" onClick={() => { onClose?.(); setView('app-profile'); }}>Open profile</button>
    </> : <>
      <label>Tailored résumé bullets<textarea rows={7} value={bullets} onChange={(event) => setBullets(event.target.value)} disabled={working} /></label>
      <label>Cover letter draft<textarea rows={9} value={letter} onChange={(event) => setLetter(event.target.value)} disabled={working} /></label>
      {existing?.generationMetadata && <p className="match-note">Generation: {String(existing.generationMetadata.backend || 'deterministic')}{existing.generationMetadata.backend === 'deterministic' && ' (profile-grounded template; no hosted LLM)'}.</p>}
      {!!existing?.audit?.length && <details><summary>Claim audit</summary><ul>{existing.audit.map((note, index) => <li key={index}>{note}</li>)}</ul></details>}
      {error && <p className="upload-error" role="alert">{error}</p>}
      <div className="portal-inline-actions">
        <button className="pill" disabled={working || !letter.trim()} onClick={() => void save(false)}>Save draft</button>
        <button className="pill pill--light" disabled={working || !letter.trim() || opportunity.scamSignal || opportunity.eligible !== 'ELIGIBLE'} onClick={() => void save(true)}>
          {working ? 'Checking profile facts…' : 'Approve & record'}
        </button>
      </div>
    </>}
  </div>;
  if (modal && onClose) return <Modal title="Edit application packet" onClose={onClose} drawer>{content}</Modal>;
  return <div className="scene-copy portal-content"><div className="scene-index">03 // Profile-grounded studio</div><h1>Packet <em>studio.</em></h1>{content}</div>;
}
