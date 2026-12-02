import { api } from './http';
import { flushWorkspace } from '../workspaceSync';
import { useAppStore } from '../../store/useAppStore';
import type { TailoredPacket, TrackerItem } from '../../types';
import { reviewingRunForPacket } from '../packetRun';
import { readPacketStream } from './packetStream';

export async function requestPacket(
  id: string,
  edits?: Pick<TailoredPacket, 'tailoredBullets' | 'coverLetter'>,
): Promise<TailoredPacket> {
  await flushWorkspace();
  const { profile, packets, activeRunId } = useAppStore.getState();
  const existing = packets[id];
  const runId = existing?.runId || activeRunId;

  const run = runId
    ? await api(`agent/runs/${encodeURIComponent(runId)}`)
        .then((res) => res.json())
        .catch(() => null)
    : null;
  let reviewingRun = reviewingRunForPacket(runId, run, id);

  if (!reviewingRun) {
    const response = await api('agent/packet', { opportunityId: id, profile });
    const prepared = await readPacketStream(response, id, event => {
      useAppStore.getState().addAgentLog(event);
    });
    if (!edits) return prepared;
    reviewingRun = prepared.runId;
  }

  if (edits && reviewingRun) {
    const response = await api(`agent/runs/${encodeURIComponent(reviewingRun)}/edit`, {
      opportunityId: id,
      tailoredBullets: edits.tailoredBullets,
      coverLetter: edits.coverLetter,
      profile,
    });
    const edited = (await response.json()) as TailoredPacket & {
      opportunityId: string;
      version: number;
      tailoredBullets: string[];
      coverLetter: string;
      profileFactsVerified: boolean;
      approved: boolean;
      audit?: string[];
    };
    return {
      opportunityId: edited.opportunityId,
      tailoredBullets: edited.tailoredBullets,
      coverLetter: edited.coverLetter,
      profileFactsVerified: edited.profileFactsVerified,
      approved: false,
      version: edited.version,
      runId: reviewingRun,
      verificationToken: edited.verificationToken,
      generationMetadata: edited.generationMetadata ?? existing?.generationMetadata,
      sourceVerification: edited.sourceVerification,
      claims: edited.claims,
      audit: edited.audit,
    };
  }

  // Existing reviewing packets are already backed by the canonical graph state.
  if (existing && reviewingRun) return { ...existing, runId: reviewingRun };
  if (reviewingRun) return readPacketStream(await api(`agent/runs/${encodeURIComponent(reviewingRun)}/events`), id, () => {});
  throw new Error('Reopen packet preparation before editing.');
}

export async function submitRunDecision(params: {
  runId: string;
  opportunityId: string;
  decision: 'approve' | 'reject';
  action: 'save_draft' | 'update_tracker';
  packetVersion?: number;
}): Promise<{ runId: string; status: string; recordedEventId: string | null; trackerRecord?: TrackerItem | null }> {
  await flushWorkspace();
  const { profile, packets, setActiveRunId, updatePacket, addTrackerItem } = useAppStore.getState();
  const response = await api(`agent/runs/${encodeURIComponent(params.runId)}/resume`, {
    opportunityId: params.opportunityId,
    userDecision: params.decision,
    action: params.action,
    packetVersion: params.packetVersion,
    profile,
  });
  const result = (await response.json()) as {
    runId: string;
    status: string;
    recordedEventId: string | null;
    trackerRecord?: TrackerItem | null;
  };
  if (result.trackerRecord) {
    addTrackerItem(result.trackerRecord);
  }
  if (result.status === 'recorded' || result.status === 'review_closed') {
    if (useAppStore.getState().activeRunId === params.runId) setActiveRunId(null);
    const currentPacket = packets[params.opportunityId];
    if (currentPacket) {
      updatePacket({
        ...currentPacket,
        ...(result.trackerRecord?.packetSnapshot ?? {}),
        approved: params.decision === 'approve',
        runId: undefined,
      });
    }
  }
  return result;
}
