import { api } from './http';
import { flushWorkspace } from '../workspaceSync';
import { useAppStore } from '../../store/useAppStore';
import type { TailoredPacket, TrackerItem } from '../../types';

export async function requestPacket(
  id: string,
  edits?: Pick<TailoredPacket, 'tailoredBullets' | 'coverLetter'>,
): Promise<TailoredPacket> {
  await flushWorkspace();
  const { profile, sources, packets, activeRunId } = useAppStore.getState();
  const existing = packets[id];
  const runId = existing?.runId || activeRunId;

  const run = runId
    ? await api(`agent/runs/${encodeURIComponent(runId)}`)
        .then((res) => res.json())
        .catch(() => null)
    : null;
  const reviewingRun = run?.status === 'awaiting_approval' ? runId : undefined;

  if (edits && reviewingRun) {
    try {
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
        generationMetadata: edited.generationMetadata,
        claims: edited.claims,
        audit: edited.audit,
      };
    } catch (err) {
      const msg = (err as Error).message || '';
      if (!msg.includes('Python backend URL is required')) {
        throw err;
      }
    }
  }

  const response = await api(edits ? 'drafts/verify' : 'drafts/generate', {
    opportunityId: id,
    profile,
    listing: sources.find((source) => source.id === id),
    ...edits,
  });
  const packet = (await response.json()) as TailoredPacket;
  return {
    ...packet,
    version: edits ? (existing?.version ?? 1) + 1 : (existing?.version ?? 1),
    ...(reviewingRun ? { runId: reviewingRun } : {}),
  };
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
    setActiveRunId(null);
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
