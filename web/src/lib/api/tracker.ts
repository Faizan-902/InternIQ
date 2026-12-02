import { api } from './http';
import { flushWorkspace } from '../workspaceSync';
import { useAppStore } from '../../store/useAppStore';
import type { ApplicationStatus, TailoredPacket, TrackerItem } from '../../types';
import { requestPacket, submitRunDecision } from './packets';

export async function recordDecision(opportunityId: string, status: ApplicationStatus, packet?: TailoredPacket) {
  await flushWorkspace();
  if (status === 'Packet Approved' || status === 'Applied') {
    if (!packet) throw new Error('Review a packet before confirming this status.');
    const audited = await requestPacket(opportunityId, {
      tailoredBullets: packet.tailoredBullets, coverLetter: packet.coverLetter,
    });
    useAppStore.getState().updatePacket(audited);
    if (!audited.profileFactsVerified || !audited.runId) throw new Error('Unsupported or unreviewed claims block this status change.');
    const result = await submitRunDecision({
      runId: audited.runId, opportunityId, decision: 'approve',
      action: status === 'Applied' ? 'update_tracker' : 'save_draft', packetVersion: audited.version,
    });
    if (!result.trackerRecord) throw new Error('The workflow did not confirm a tracker record. Reload the review before retrying.');
    return result.trackerRecord;
  }
  const response = await api('tracker/record', {
    opportunityId,
    status,
    confirmed: true,
    operationKey: crypto.randomUUID(),
    ...(packet ? { packet: { tailoredBullets: packet.tailoredBullets, coverLetter: packet.coverLetter } } : {}),
  });
  const record = (await response.json()) as TrackerItem;
  useAppStore.getState().addTrackerItem(record);
  return record;
}

export async function saveTrackerNotes(opportunityId: string, notes: string) {
  const response = await fetch('/api/tracker/record', {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ opportunityId, notes }),
  });
  if (!response.ok) throw Error('Notes could not be saved.');
  const record = (await response.json()) as TrackerItem;
  useAppStore.getState().addTrackerItem(record);
}

export async function deleteTrackerRecord(opportunityId: string) {
  const response = await fetch('/api/tracker/record', {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ opportunityId, confirmed: true }),
  });
  if (!response.ok) throw Error('The tracker record could not be deleted.');
  useAppStore.getState().removeTrackerItem(opportunityId);
}
